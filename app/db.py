"""Ledger Signal — persistence primitives.

Style reminder: this module follows the Ledger Signal philosophy: explicit, auditable
records with no hidden side effects. Every operational decision must be traceable.
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, text
from sqlmodel import Field, SQLModel, Session, create_engine as sqlmodel_engine

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./recovery.db")
if not DATABASE_URL.startswith("sqlite"):
    DATABASE_URL = "sqlite:///./recovery.db"
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = sqlmodel_engine(DATABASE_URL, echo=False, connect_args=connect_args)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Payment(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    payment_id: str = Field(index=True, unique=True)
    order_id: str = Field(index=True)
    amount: int
    currency: str = "INR"
    razorpay_status: str = "created"
    merchant_status: str = "created"
    captured_amount: int = 0
    refund_amount: int = 0
    fulfillment_status: str = "pending"
    scenario: str = "clean"
    drift_detected: bool = False
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class WebhookEvent(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    event_id: str = Field(index=True, unique=True)
    payment_id: str = Field(index=True)
    event_type: str
    payload_json: str
    signature_valid: bool = False
    sequence_number: int = 0
    received_at: datetime = Field(default_factory=utcnow)
    processed: bool = False


class Order(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    order_id: str = Field(index=True, unique=True)
    payment_id: str = Field(index=True)
    amount: int
    status: str = "created"
    fulfillment_status: str = "pending"
    created_at: datetime = Field(default_factory=utcnow)


class SideEffectLedger(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    payment_id: str = Field(index=True)
    effect_type: str
    effect_key: str = Field(index=True)
    status: str = "completed"
    amount: int = 0
    created_at: datetime = Field(default_factory=utcnow)


class AuditLog(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    payment_id: str = Field(index=True)
    action: str
    actor: str
    input_json: str
    output_json: str
    result: str
    created_at: datetime = Field(default_factory=utcnow)


class IdempotencyKey(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    key: str = Field(index=True, unique=True)
    payment_id: str = Field(index=True)
    action: str
    consumed: bool = False
    consumed_at: datetime | None = None


def init_db() -> None:
    SQLModel.metadata.create_all(engine)


@contextmanager
def session_scope() -> Iterator[Session]:
    with Session(engine) as session:
        yield session
        session.commit()
