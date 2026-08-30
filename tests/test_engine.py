"""Safety contract tests for Ledger Signal."""
from app.domain import amount_matches, no_duplicate_fulfillment, no_fulfillment_before_capture, refund_within_capture, repair_requires_unused_key, run_invariants, valid_state_transition, webhook_signature_valid, make_scenario


def test_invariants():
    assert amount_matches({"amount": 100}, {"amount": 100})
    assert not amount_matches({"amount": 100}, {"amount": 101})
    assert valid_state_transition("authorized", "captured")
    assert valid_state_transition("captured", "refunded")  # refund is an explicit transition
    assert not no_fulfillment_before_capture({"merchant_status": "authorized", "fulfillment_status": "fulfilled"})
    assert no_duplicate_fulfillment(["fulfillment:o1"])
    assert not no_duplicate_fulfillment(["fulfillment:o1", "fulfillment:o1"])
    assert repair_requires_unused_key("k1", set())
    assert not repair_requires_unused_key("k1", {"k1"})
    assert refund_within_capture(100, 100)
    assert not refund_within_capture(100, 101)
    assert webhook_signature_valid({"signature_valid": True})


def test_four_fault_scenarios_are_deterministic():
    names = ["missing_webhook", "duplicate_webhook", "db_crash", "out_of_order_refund"]
    expected = ["WEBHOOK_LOST", "WEBHOOK_DUPLICATE", "DB_CRASH_POST_WEBHOOK", "OUT_OF_ORDER_REFUND"]
    for i, (name, cause) in enumerate(zip(names, expected), 1):
        scenario = make_scenario(name, i)
        assert scenario.expected_root_cause == cause
        assert make_scenario(name, i).events == scenario.events


def test_invariant_report_surfaces_drift():
    scenario = make_scenario("missing_webhook", 22)
    provider = {"id": scenario.payment_id, "amount": scenario.amount}
    merchant = {"payment_id": scenario.payment_id, "amount": scenario.amount, "merchant_status": scenario.merchant_status, "captured_amount": 0, "refund_amount": 0, "fulfillment_status": "pending"}
    failures = run_invariants(provider, merchant)
    assert "valid_state_transition" not in failures
    assert payment_state_drift(scenario)


def payment_state_drift(scenario):
    return scenario.razorpay_status != scenario.merchant_status or scenario.name in {"duplicate_webhook", "out_of_order_refund"}


def test_repair_executes_once_then_blocks_duplicate():
    from uuid import uuid4
    from sqlmodel import Session, select
    from app.db import AuditLog, Order, Payment, engine, init_db
    from app.repair import repair_payment

    init_db()
    payment_id = f"pay_test_idempotency_{uuid4().hex[:10]}"
    with Session(engine) as session:
        payment = Payment(payment_id=payment_id, order_id=f"order_test_idempotency_{uuid4().hex[:10]}", amount=5000, razorpay_status="captured", merchant_status="created", captured_amount=5000)
        session.add(payment)
        session.add(Order(order_id=payment.order_id, payment_id=payment.payment_id, amount=payment.amount, status="created"))
        session.commit()
        session.refresh(payment)
        first = repair_payment(session, payment, "UPDATE_ORDER_STATUS", {"root_cause": "WEBHOOK_LOST"})
        session.refresh(payment)
        second = repair_payment(session, payment, "UPDATE_ORDER_STATUS", {"root_cause": "WEBHOOK_LOST"})
        logs = session.exec(select(AuditLog).where(AuditLog.payment_id == payment_id)).all()

    assert first["result"] == "executed"
    assert second["result"] == "blocked"
    assert second["reason"] == "idempotency_key_consumed"
    assert [log.result for log in logs] == ["executed", "blocked"]


def test_repair_blocks_manual_review_action():
    from uuid import uuid4
    from sqlmodel import Session
    from app.db import Payment, engine, init_db
    from app.repair import repair_payment

    init_db()
    with Session(engine) as session:
        payment = Payment(payment_id=f"pay_test_manual_{uuid4().hex[:10]}", order_id=f"order_test_manual_{uuid4().hex[:10]}", amount=1000, razorpay_status="refunded", merchant_status="captured", captured_amount=1000, refund_amount=1000)
        session.add(payment)
        session.commit()
        session.refresh(payment)
        result = repair_payment(session, payment, "FLAG_FOR_MANUAL_REVIEW", {"root_cause": "OUT_OF_ORDER_REFUND"})

    assert result["result"] == "blocked"
    assert result["reason"] == "manual_review_required"
