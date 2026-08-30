"""Ledger Signal — deterministic repair gate.

Style reminder: proposed actions are untrusted input until every gate passes. This
module never calls the model and generates no idempotency key from AI output.
"""
from __future__ import annotations

import json
import uuid
from typing import Any

from sqlmodel import Session, select

from .db import AuditLog, IdempotencyKey, Order, Payment, SideEffectLedger, utcnow
from .domain import REPAIR_ACTIONS, run_invariants


def deterministic_key(payment_id: str, action: str) -> str:
    return f"repair:{payment_id}:{action}"


def repair_payment(session: Session, payment: Payment, action: str, diagnosis: dict[str, Any]) -> dict[str, Any]:
    if action not in REPAIR_ACTIONS:
        return _audit(session, payment, action, diagnosis, "blocked", {"reason": "invalid_action"})
    key = deterministic_key(payment.payment_id, action)
    existing = session.exec(select(IdempotencyKey).where(IdempotencyKey.key == key)).first()
    if existing and existing.consumed:
        return _audit(session, payment, action, diagnosis, "blocked", {"reason": "idempotency_key_consumed", "key": key})
    merchant = payment.model_dump()
    provider = {"id": payment.payment_id, "amount": payment.amount, "status": payment.razorpay_status}
    failures = run_invariants(provider, merchant, repair_key=key, consumed_keys={key} if existing and existing.consumed else set())
    # A drifted merchant state is expected before repair; only safety invariants gate execution.
    unsafe = [f for f in failures if f in {"amount_matches", "no_fulfillment_before_capture", "no_duplicate_fulfillment", "refund_within_capture"}]
    if unsafe:
        return _audit(session, payment, action, diagnosis, "blocked", {"reason": "invariant_failure", "failures": unsafe})
    if not existing:
        existing = IdempotencyKey(key=key, payment_id=payment.payment_id, action=action)
        session.add(existing)
    if action == "UPDATE_ORDER_STATUS":
        payment.merchant_status = payment.razorpay_status
        payment.updated_at = utcnow()
        order = session.exec(select(Order).where(Order.payment_id == payment.payment_id)).first()
        if order:
            order.status = payment.merchant_status
            session.add(order)
    elif action == "TRIGGER_FULFILLMENT":
        if payment.merchant_status != "captured":
            payment.merchant_status = "captured"
        effect_key = f"fulfillment:{payment.order_id}"
        existing_effect = session.exec(select(SideEffectLedger).where(SideEffectLedger.effect_key == effect_key)).first()
        if not existing_effect:
            session.add(SideEffectLedger(payment_id=payment.payment_id, effect_type="fulfillment", effect_key=effect_key, amount=payment.amount))
            payment.fulfillment_status = "fulfilled"
    else:
        return _audit(session, payment, action, diagnosis, "blocked", {"reason": "manual_review_required"})
    existing.consumed = True
    existing.consumed_at = utcnow()
    session.add(existing)
    session.add(payment)
    return _audit(session, payment, action, diagnosis, "executed", {"key": key, "message": "Deterministic repair applied and key consumed."})


def _audit(session: Session, payment: Payment, action: str, diagnosis: dict[str, Any], result: str, output: dict[str, Any]) -> dict[str, Any]:
    record = AuditLog(payment_id=payment.payment_id, action=action, actor="deterministic_gate", input_json=json.dumps(diagnosis, default=str), output_json=json.dumps(output), result=result)
    session.add(record)
    session.commit()
    return {"payment_id": payment.payment_id, "action": action, "result": result, **output}
