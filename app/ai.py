"""Ledger Signal — typed diagnosis only.

Style reminder: the model is an analyst, never an operator. It may propose one enum
value, but execution remains in app.repair behind deterministic gates.
"""
from __future__ import annotations

import json
import os
from typing import Any

from pydantic import BaseModel, Field

ROOT_CAUSES = ["WEBHOOK_LOST", "WEBHOOK_DUPLICATE", "DB_CRASH_POST_WEBHOOK", "OUT_OF_ORDER_REFUND", "UNKNOWN"]
REPAIR_ACTIONS = ["UPDATE_ORDER_STATUS", "TRIGGER_FULFILLMENT", "FLAG_FOR_MANUAL_REVIEW"]


class Diagnosis(BaseModel):
    root_cause: str = Field(pattern="^(WEBHOOK_LOST|WEBHOOK_DUPLICATE|DB_CRASH_POST_WEBHOOK|OUT_OF_ORDER_REFUND|UNKNOWN)$")
    confidence: float = Field(ge=0, le=1)
    explanation: str = Field(min_length=1, max_length=600)
    proposed_action: str = Field(pattern="^(UPDATE_ORDER_STATUS|TRIGGER_FULFILLMENT|FLAG_FOR_MANUAL_REVIEW)$")


def fallback_diagnosis(timeline: dict[str, Any]) -> Diagnosis:
    scenario = timeline.get("scenario", "clean")
    mapping = {
        "missing_webhook": ("WEBHOOK_LOST", 0.99, "Razorpay reports capture, but no trusted capture webhook is present in the merchant event log.", "UPDATE_ORDER_STATUS"),
        "duplicate_webhook": ("WEBHOOK_DUPLICATE", 0.99, "Two capture deliveries describe the same payment; the side-effect ledger must keep fulfillment single-shot.", "TRIGGER_FULFILLMENT"),
        "db_crash": ("DB_CRASH_POST_WEBHOOK", 0.97, "A valid capture webhook exists while the merchant record remains authorized, consistent with a commit failure after receipt.", "UPDATE_ORDER_STATUS"),
        "out_of_order_refund": ("OUT_OF_ORDER_REFUND", 0.98, "A refund event precedes the capture event in the local sequence, so the timeline must be reviewed before any state change.", "FLAG_FOR_MANUAL_REVIEW"),
    }
    cause, confidence, explanation, action = mapping.get(scenario, ("UNKNOWN", 0.95, "The local and provider states agree and no repair is required.", "FLAG_FOR_MANUAL_REVIEW"))
    return Diagnosis(root_cause=cause, confidence=confidence, explanation=explanation, proposed_action=action)


def diagnose(timeline: dict[str, Any]) -> Diagnosis:
    if not os.getenv("OPENAI_API_KEY"):
        return fallback_diagnosis(timeline)
    try:
        from openai import OpenAI
        client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"), base_url=os.getenv("OPENAI_API_BASE") or None)
        response = client.chat.completions.create(
            model=os.getenv("OPENAI_MODEL", "gpt-5-mini"),
            messages=[
                {"role": "system", "content": "You diagnose payment state drift from evidence. Output only the schema. Never invent actions outside the enums. AI cannot execute changes."},
                {"role": "user", "content": json.dumps(timeline, default=str)},
            ],
            response_format={"type": "json_schema", "json_schema": {"name": "payment_diagnosis", "strict": True, "schema": {"type": "object", "properties": {"root_cause": {"type": "string", "enum": ROOT_CAUSES}, "confidence": {"type": "number", "minimum": 0, "maximum": 1}, "explanation": {"type": "string"}, "proposed_action": {"type": "string", "enum": REPAIR_ACTIONS}}, "required": ["root_cause", "confidence", "explanation", "proposed_action"], "additionalProperties": False}}},
            max_completion_tokens=500,
        )
        return Diagnosis.model_validate_json(response.choices[0].message.content)
    except Exception:
        return fallback_diagnosis(timeline)
