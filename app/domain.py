"""Ledger Signal — deterministic domain rules and fault scenarios.

Style reminder: evidence and state transitions are explicit; this file contains no
LLM calls and no database writes.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any

VALID_STATES = {"created", "authorized", "captured", "refunded", "failed"}
TRANSITIONS = {
    "created": {"authorized", "captured", "failed"},
    "authorized": {"captured", "failed"},
    "captured": {"refunded"},
    "refunded": set(),
    "failed": set(),
}
ROOT_CAUSES = {"WEBHOOK_LOST", "WEBHOOK_DUPLICATE", "DB_CRASH_POST_WEBHOOK", "OUT_OF_ORDER_REFUND", "UNKNOWN"}
REPAIR_ACTIONS = {"UPDATE_ORDER_STATUS", "TRIGGER_FULFILLMENT", "FLAG_FOR_MANUAL_REVIEW"}


def payment_exists_in_both(razorpay: dict[str, Any], merchant: dict[str, Any]) -> bool:
    return bool(razorpay.get("id") and merchant.get("payment_id") == razorpay.get("id"))


def amount_matches(razorpay: dict[str, Any], merchant: dict[str, Any]) -> bool:
    return razorpay.get("amount") == merchant.get("amount")


def valid_state_transition(previous: str, current: str) -> bool:
    return previous in TRANSITIONS and (current == previous or current in TRANSITIONS[previous])


def no_fulfillment_before_capture(payment: dict[str, Any]) -> bool:
    return not (payment.get("fulfillment_status") == "fulfilled" and payment.get("merchant_status") != "captured")


def no_duplicate_fulfillment(effect_keys: list[str]) -> bool:
    return len(effect_keys) == len(set(effect_keys))


def repair_requires_unused_key(key: str, consumed_keys: set[str]) -> bool:
    return bool(key) and key not in consumed_keys


def refund_within_capture(captured_amount: int, refund_amount: int) -> bool:
    return 0 <= refund_amount <= captured_amount


def webhook_signature_valid(event: dict[str, Any]) -> bool:
    return event.get("signature_valid") is True


def run_invariants(razorpay: dict[str, Any], merchant: dict[str, Any], *, previous_state: str | None = None, consumed_keys: set[str] | None = None, repair_key: str | None = None, fulfillment_keys: list[str] | None = None, webhook: dict[str, Any] | None = None) -> list[str]:
    failures: list[str] = []
    if not payment_exists_in_both(razorpay, merchant): failures.append("payment_exists_in_both")
    if not amount_matches(razorpay, merchant): failures.append("amount_matches")
    if previous_state and not valid_state_transition(previous_state, merchant.get("merchant_status", "")): failures.append("valid_state_transition")
    if not no_fulfillment_before_capture(merchant): failures.append("no_fulfillment_before_capture")
    if not no_duplicate_fulfillment(fulfillment_keys or []): failures.append("no_duplicate_fulfillment")
    if repair_key is not None and not repair_requires_unused_key(repair_key, consumed_keys or set()): failures.append("repair_requires_unused_key")
    if not refund_within_capture(int(merchant.get("captured_amount", 0)), int(merchant.get("refund_amount", 0))): failures.append("refund_within_capture")
    if webhook is not None and not webhook_signature_valid(webhook): failures.append("webhook_signature_valid")
    return failures


@dataclass
class Scenario:
    name: str
    payment_id: str
    amount: int
    razorpay_status: str
    merchant_status: str
    events: list[dict[str, Any]]
    expected_root_cause: str


def make_scenario(name: str, index: int) -> Scenario:
    pid = f"pay_demo_{index:04d}"
    oid = f"order_demo_{index:04d}"
    base = {"id": pid, "order_id": oid, "amount": 12500 + index * 100, "currency": "INR"}
    captured = {**base, "status": "captured", "amount": base["amount"]}
    if name == "clean":
        events = [{"event_id": f"evt_{index}_1", "type": "payment.captured", "sequence": 1, "signature_valid": True}]
        return Scenario(name, pid, base["amount"], "captured", "captured", events, "UNKNOWN")
    if name == "missing_webhook":
        return Scenario(name, pid, base["amount"], "captured", "created", [], "WEBHOOK_LOST")
    if name == "duplicate_webhook":
        events = [{"event_id": f"evt_{index}_1", "type": "payment.captured", "sequence": 1, "signature_valid": True}, {"event_id": f"evt_{index}_1_dup", "type": "payment.captured", "sequence": 1, "signature_valid": True}]
        return Scenario(name, pid, base["amount"], "captured", "captured", events, "WEBHOOK_DUPLICATE")
    if name == "db_crash":
        events = [{"event_id": f"evt_{index}_1", "type": "payment.captured", "sequence": 1, "signature_valid": True}]
        return Scenario(name, pid, base["amount"], "captured", "authorized", events, "DB_CRASH_POST_WEBHOOK")
    events = [{"event_id": f"evt_{index}_refund", "type": "refund.created", "sequence": 2, "signature_valid": True}, {"event_id": f"evt_{index}_capture", "type": "payment.captured", "sequence": 1, "signature_valid": True}]
    return Scenario(name, pid, base["amount"], "refunded", "captured", events, "OUT_OF_ORDER_REFUND")


def scenario_names() -> list[str]:
    return ["clean", "missing_webhook", "duplicate_webhook", "db_crash", "out_of_order_refund"]


def scenario_dict(s: Scenario) -> dict[str, Any]:
    return asdict(s)
