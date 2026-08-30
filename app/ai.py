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


def diagnose(timeline: dict[str, Any], *, allow_fallback: bool = True) -> Diagnosis:
    if not os.getenv("OPENAI_API_KEY"):
        if allow_fallback:
            return fallback_diagnosis(timeline)
        raise RuntimeError("A live Groq/OpenAI-compatible API key is required for evaluation")
    try:
        from openai import OpenAI
        api_key = os.getenv("GROQ_API_KEY") or os.getenv("OPENAI_API_KEY")
        configured_base = os.getenv("OPENAI_API_BASE")
        base_url = "https://api.groq.com/openai/v1" if api_key and api_key.startswith("gsk_") else (configured_base or None)
        model = os.getenv("GROQ_MODEL") or os.getenv("OPENAI_MODEL") or ("llama-3.3-70b-versatile" if api_key and api_key.startswith("gsk_") else "gpt-5-mini")
        client = OpenAI(api_key=api_key, base_url=base_url)
        diagnosis_schema = {"type": "object", "properties": {"root_cause": {"type": "string", "enum": ROOT_CAUSES}, "confidence": {"type": "number", "minimum": 0, "maximum": 1}, "explanation": {"type": "string"}, "proposed_action": {"type": "string", "enum": REPAIR_ACTIONS}}, "required": ["root_cause", "confidence", "explanation", "proposed_action"], "additionalProperties": False}
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "Diagnose payment state drift from the evidence. You must call payment_diagnosis exactly once. Never invent values outside the enums. AI cannot execute changes."},
                {"role": "user", "content": json.dumps(timeline, default=str)},
            ],
            tools=[{"type": "function", "function": {"name": "payment_diagnosis", "description": "Return the typed diagnosis and proposed repair action.", "parameters": diagnosis_schema, "strict": True}}],
            tool_choice="required",
            max_tokens=500,
        )
        if getattr(response, "error", None):
            raise RuntimeError(str(response.error))
        if not response.choices:
            raise ValueError("Model returned no choices")
        tool_calls = response.choices[0].message.tool_calls or []
        if not tool_calls:
            raise ValueError("Model returned no structured diagnosis tool call")
        return Diagnosis.model_validate_json(tool_calls[0].function.arguments)
    except Exception as exc:
        raise RuntimeError(f"Live diagnosis failed: {exc}") from exc
