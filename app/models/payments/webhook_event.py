"""Verified payment webhook deliveries retained for idempotent replay handling."""

from __future__ import annotations

import uuid

from sqlalchemy import UUID, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database.session import Base
from app.models.mixins.timestamp import TimestampMixin


class PaymentWebhookEvent(TimestampMixin, Base):
    """One verified provider webhook delivery keyed by provider event/transaction."""

    __tablename__ = "payment_webhook_events"
    __table_args__ = (
        UniqueConstraint(
            "provider",
            "event_id",
            name="uq_payment_webhook_events_provider_event_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    event_id: Mapped[str] = mapped_column(String(255), nullable=False)
    event_type: Mapped[str | None] = mapped_column(String(100))
