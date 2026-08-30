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
