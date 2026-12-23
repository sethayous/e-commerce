"""Payment webhook idempotency persistence."""

from __future__ import annotations

import uuid

from sqlalchemy import insert
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.payments.webhook_event import PaymentWebhookEvent


class PaymentWebhookEventRepository:
    """Atomically claim verified webhook deliveries so retries are harmless."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def claim(
        self,
        *,
        provider: str,
        event_id: str,
        event_type: str | None = None,
    ) -> bool:
        """Insert a delivery claim, returning False when it was already seen.

        Uses ``ON CONFLICT DO NOTHING`` so duplicate/concurrent deliveries do
        not abort the caller's transaction with an integrity error, and the
        claim stays atomic with any payment/order updates made by the request.
        """
        values = {
            "id": uuid.uuid4(),
            "provider": provider,
            "event_id": event_id,
            "event_type": event_type,
        }
        dialect = self._db.get_bind().dialect.name
        if dialect == "postgresql":
            statement = postgresql_insert(PaymentWebhookEvent).values(**values)
        elif dialect == "sqlite":
            statement = sqlite_insert(PaymentWebhookEvent).values(**values)
        else:  # pragma: no cover - only PostgreSQL and SQLite are supported
            statement = insert(PaymentWebhookEvent).values(**values)

        if dialect in {"postgresql", "sqlite"}:
            statement = statement.on_conflict_do_nothing(
                index_elements=["provider", "event_id"]
            )
        result = await self._db.execute(statement)
        return (result.rowcount or 0) == 1
