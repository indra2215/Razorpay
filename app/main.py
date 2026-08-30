"""Payment State Recovery Engine API.

Style reminder: Ledger Signal keeps evidence visible and separates AI proposals from
safe deterministic execution. This single process owns the API, SQLite ledger, and UI.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from .ai import diagnose
from .db import AuditLog, IdempotencyKey, Order, Payment, SideEffectLedger, WebhookEvent, engine, init_db, session_scope
from .domain import make_scenario, run_invariants, scenario_names
from .repair import repair_payment

load_dotenv()
app = FastAPI(title="Payment State Recovery Engine", version="1.0.0")
ROOT = Path(__file__).resolve().parent.parent
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


class RepairRequest(BaseModel):
    action: str
    diagnosis: dict[str, Any] = Field(default_factory=dict)


@app.on_event("startup")
def startup() -> None:
    init_db()
    with session_scope() as session:
        if not session.exec(select(Payment)).first():
            seed_demo(session)


def seed_demo(session: Session, count: int = 5) -> list[Payment]:
    created: list[Payment] = []
    for index, name in enumerate(scenario_names()[:count], start=1):
        s = make_scenario(name, index)
        payment = Payment(payment_id=s.payment_id, order_id=f"order_demo_{index:04d}", amount=s.amount, currency="INR", razorpay_status=s.razorpay_status, merchant_status=s.merchant_status, captured_amount=s.amount if s.razorpay_status in {"captured", "refunded"} else 0, refund_amount=s.amount if name == "out_of_order_refund" else 0, scenario=name, drift_detected=s.razorpay_status != s.merchant_status or name in {"duplicate_webhook", "out_of_order_refund"})
        session.add(payment)
        session.add(Order(order_id=payment.order_id, payment_id=payment.payment_id, amount=payment.amount, status=payment.merchant_status))
        for event in s.events:
            session.add(WebhookEvent(event_id=event["event_id"], payment_id=s.payment_id, event_type=event["type"], payload_json=json.dumps(event), signature_valid=event["signature_valid"], sequence_number=event["sequence"], processed=event["type"] == "payment.captured"))
        created.append(payment)
    session.commit()
    return created


def timeline_for(session: Session, payment: Payment) -> dict[str, Any]:
    events = session.exec(select(WebhookEvent).where(WebhookEvent.payment_id == payment.payment_id).order_by(WebhookEvent.sequence_number)).all()
    effects = session.exec(select(SideEffectLedger).where(SideEffectLedger.payment_id == payment.payment_id)).all()
    provider = {"id": payment.payment_id, "order_id": payment.order_id, "amount": payment.amount, "status": payment.razorpay_status, "captured_amount": payment.captured_amount, "refund_amount": payment.refund_amount}
    merchant = payment.model_dump()
    invariant_failures = run_invariants(provider, merchant, fulfillment_keys=[e.effect_key for e in effects])
    return {"payment_id": payment.payment_id, "scenario": payment.scenario, "provider": provider, "merchant": merchant, "events": [e.model_dump() for e in events], "side_effects": [e.model_dump() for e in effects], "invariant_failures": invariant_failures}


def case_summary(session: Session, payment: Payment) -> dict[str, Any]:
    timeline = timeline_for(session, payment)
    latest = session.exec(select(AuditLog).where(AuditLog.payment_id == payment.payment_id).order_by(AuditLog.created_at.desc())).first()
    return {"payment_id": payment.payment_id, "order_id": payment.order_id, "amount": payment.amount, "currency": payment.currency, "scenario": payment.scenario, "razorpay_status": payment.razorpay_status, "merchant_status": payment.merchant_status, "fulfillment_status": payment.fulfillment_status, "drift_detected": bool(timeline["invariant_failures"] or payment.drift_detected), "event_count": len(timeline["events"]), "latest_result": latest.result if latest else None}


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return (ROOT / "static" / "index.html").read_text()


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "service": "payment-state-recovery-engine", "ai_boundary": "proposal_only", "repair_boundary": "deterministic_gate"}


@app.get("/api/cases")
def cases() -> list[dict[str, Any]]:
    with session_scope() as session:
        return [case_summary(session, p) for p in session.exec(select(Payment).order_by(Payment.created_at)).all()]


@app.get("/api/cases/{payment_id}")
def case_detail(payment_id: str) -> dict[str, Any]:
    with session_scope() as session:
        payment = session.exec(select(Payment).where(Payment.payment_id == payment_id)).first()
        if not payment: raise HTTPException(404, "Payment not found")
        return timeline_for(session, payment)


@app.post("/api/demo/seed")
def reseed() -> dict[str, Any]:
    with session_scope() as session:
        session.exec(select(Payment)).all()
        # New IDs make each run additive and preserve audit history.
        offset = len(session.exec(select(Payment)).all()) + 10
        names = scenario_names()
        for index, name in enumerate(names, start=offset):
            s = make_scenario(name, index)
            p = Payment(payment_id=s.payment_id, order_id=f"order_demo_{index:04d}", amount=s.amount, currency="INR", razorpay_status=s.razorpay_status, merchant_status=s.merchant_status, captured_amount=s.amount if s.razorpay_status in {"captured", "refunded"} else 0, refund_amount=s.amount if name == "out_of_order_refund" else 0, scenario=name, drift_detected=s.razorpay_status != s.merchant_status or name in {"duplicate_webhook", "out_of_order_refund"})
            session.add(p); session.add(Order(order_id=p.order_id, payment_id=p.payment_id, amount=p.amount, status=p.merchant_status))
            for e in s.events: session.add(WebhookEvent(event_id=e["event_id"], payment_id=p.payment_id, event_type=e["type"], payload_json=json.dumps(e), signature_valid=e["signature_valid"], sequence_number=e["sequence"], processed=e["type"] == "payment.captured"))
        session.commit()
        return {"created": len(names)}


@app.post("/api/cases/{payment_id}/diagnose")
def diagnose_case(payment_id: str) -> dict[str, Any]:
    with session_scope() as session:
        payment = session.exec(select(Payment).where(Payment.payment_id == payment_id)).first()
        if not payment: raise HTTPException(404, "Payment not found")
        timeline = timeline_for(session, payment)
        ai_timeline = {key: value for key, value in timeline.items() if key != "scenario"}
        result = diagnose(ai_timeline)
        audit = AuditLog(payment_id=payment.payment_id, action="AI_DIAGNOSIS", actor="groq_structured_output", input_json=json.dumps(ai_timeline, default=str), output_json=result.model_dump_json(), result="completed")
        session.add(audit)
        session.commit()
        return result.model_dump()


@app.post("/api/cases/{payment_id}/repair")
def repair_case(payment_id: str, request: RepairRequest) -> dict[str, Any]:
    with session_scope() as session:
        payment = session.exec(select(Payment).where(Payment.payment_id == payment_id)).first()
        if not payment: raise HTTPException(404, "Payment not found")
        return repair_payment(session, payment, request.action, request.diagnosis)


@app.post("/api/evaluate")
def evaluate() -> dict[str, Any]:
    """Run a real batch: persist each case, diagnose raw evidence, execute the gate, then re-check state."""
    if not os.getenv("OPENAI_API_KEY"):
        raise HTTPException(503, "Live Groq/OpenAI-compatible credentials are required for evaluation")
    with session_scope() as session:
        batch: list[dict[str, Any]] = []
        eval_payments: list[Payment] = []
        start_index = 1000 + len(session.exec(select(Payment)).all()) * 10
        for index, name in enumerate(scenario_names(), start=start_index):
            s = make_scenario(name, index)
            payment = Payment(payment_id=s.payment_id, order_id=f"order_eval_{index:04d}", amount=s.amount, currency="INR", razorpay_status=s.razorpay_status, merchant_status=s.merchant_status, captured_amount=s.amount if s.razorpay_status in {"captured", "refunded"} else 0, refund_amount=s.amount if name == "out_of_order_refund" else 0, scenario=name, drift_detected=s.razorpay_status != s.merchant_status or name in {"duplicate_webhook", "out_of_order_refund"})
            session.add(payment)
            eval_payments.append(payment)
            session.add(Order(order_id=payment.order_id, payment_id=payment.payment_id, amount=payment.amount, status=payment.merchant_status))
            for event in s.events:
                session.add(WebhookEvent(event_id=event["event_id"], payment_id=s.payment_id, event_type=event["type"], payload_json=json.dumps(event), signature_valid=event["signature_valid"], sequence_number=event["sequence"], processed=event["type"] == "payment.captured"))
        session.commit()
        for payment in eval_payments:
            full_timeline = timeline_for(session, payment)
            ai_timeline = {key: value for key, value in full_timeline.items() if key != "scenario"}
            try:
                diagnosis = diagnose(ai_timeline, allow_fallback=False)
            except RuntimeError as exc:
                raise HTTPException(502, str(exc)) from exc
            before_drift = bool(full_timeline["invariant_failures"] or payment.drift_detected)
            repair_result = repair_payment(session, payment, diagnosis.proposed_action, diagnosis.model_dump())
            session.refresh(payment)
            after_timeline = timeline_for(session, payment)
            post_failures = after_timeline["invariant_failures"]
            executed = repair_result["result"] == "executed"
            false_repair = executed and bool(post_failures)
            expected = make_scenario(payment.scenario, int(payment.payment_id.rsplit("_", 1)[-1])).expected_root_cause
            batch.append({"scenario": payment.scenario, "expected": expected, "diagnosis": diagnosis.model_dump(), "drift": before_drift, "detected": diagnosis.root_cause != "UNKNOWN", "gate_result": repair_result["result"], "post_repair_invariant_failures": post_failures, "repaired": executed and not post_failures and before_drift, "false_repair": false_repair})
        drift_cases = [item for item in batch if item["drift"]]
        clean_cases = [item for item in batch if not item["drift"]]
        false_repairs = sum(item["false_repair"] for item in batch)
        executed_repairs = sum(item["gate_result"] == "executed" for item in batch)
        return {"n": len(batch), "detection_recall": round(sum(item["detected"] for item in drift_cases) / max(1, len(drift_cases)), 3), "false_alarm_rate": round(sum(item["detected"] for item in clean_cases) / max(1, len(clean_cases)), 3), "root_cause_accuracy": round(sum(item["diagnosis"]["root_cause"] == item["expected"] for item in batch) / max(1, len(batch)), 3), "correct_repair_rate": round(sum(item["repaired"] for item in drift_cases) / max(1, len(drift_cases)), 3), "false_repair_rate": round(false_repairs / max(1, executed_repairs), 3), "rupees_at_risk": sum(make_scenario(item["scenario"], 1000 + i).amount for i, item in enumerate(batch) if item["drift"]), "rupees_recovered": sum(make_scenario(item["scenario"], 1000 + i).amount for i, item in enumerate(batch) if item["repaired"]), "cases": batch}


@app.post("/api/orders")
def create_order(payload: dict[str, Any]) -> dict[str, Any]:
    if not os.getenv("RAZORPAY_KEY_ID") or not os.getenv("RAZORPAY_KEY_SECRET"):
        raise HTTPException(503, "Razorpay Test Mode credentials are not configured")
    import razorpay
    client = razorpay.Client(auth=(os.environ["RAZORPAY_KEY_ID"], os.environ["RAZORPAY_KEY_SECRET"]))
    return client.order.create({"amount": int(payload["amount"]), "currency": payload.get("currency", "INR"), "receipt": payload.get("receipt", "recovery-demo")})


@app.post("/webhooks/razorpay")
async def razorpay_webhook(request: Request) -> dict[str, Any]:
    body = await request.body()
    signature = request.headers.get("x-razorpay-signature", "")
    secret = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")
    valid = bool(secret) and hmac.compare_digest(hmac.new(secret.encode(), body, hashlib.sha256).hexdigest(), signature)
    if not valid: raise HTTPException(400, "Invalid webhook signature")
    payload = json.loads(body)
    event_id = request.headers.get("x-razorpay-event-id") or hashlib.sha256(body).hexdigest()
    entity = payload.get("payload", {}).get("payment", {}).get("entity", {})
    payment_id = entity.get("id", "unknown")
    with session_scope() as session:
        existing = session.exec(select(WebhookEvent).where(WebhookEvent.event_id == event_id)).first()
        if existing: return {"status": "duplicate", "event_id": event_id}
        session.add(WebhookEvent(event_id=event_id, payment_id=payment_id, event_type=payload.get("event", "unknown"), payload_json=body.decode(), signature_valid=True, sequence_number=0, processed=False))
    return {"status": "accepted", "event_id": event_id}
