"""Unit tests for persistent payment webhook idempotency."""

from __future__ import annotations

import json
import uuid
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.database.session import Base
from app.core.exceptions.http import PaymentException
from app.models import (
    Order,
    Payment,
    PaymentWebhookEvent,
    User,
    UserRole,
)
from app.models.enums.order import OrderStatus
from app.models.enums.payment import PaymentProvider, PaymentStatus
from app.repositories.payment_webhook_repository import PaymentWebhookEventRepository
from app.services import payment_service as payment_service_module
from app.services.payment_service import ChargeResult, PaymentService

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"


@pytest_asyncio.fixture(scope="module")
async def engine():
    eng = create_async_engine(TEST_DB_URL, echo=False)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def db(engine) -> AsyncSession:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
        await session.rollback()


async def _seed_payment(
    db: AsyncSession,
    *,
    provider: PaymentProvider,
    provider_payment_id: str,
    status: PaymentStatus = PaymentStatus.PENDING,
) -> Payment:
    suffix = uuid.uuid4().hex[:10]
    user = User(
        email=f"webhook_{suffix}@test.com",
        username=f"webhook_{suffix}",
        hashed_password="hashed-for-test",
        full_name="Webhook Test",
        role=UserRole.CUSTOMER,
        is_active=True,
        is_email_verified=True,
    )
    db.add(user)
    await db.flush()

    order = Order(
        order_number=f"EC-{suffix}",
        user_id=user.id,
        status=OrderStatus.PENDING,
        subtotal=Decimal("25.00"),
        total_amount=Decimal("25.00"),
        shipping_address={
            "full_name": "Webhook Test",
            "address_line1": "1 Test St",
            "city": "Testville",
            "country": "US",
            "postal_code": "00000",
        },
    )
    db.add(order)
    await db.flush()

    payment = Payment(
        order_id=order.id,
        provider=provider,
        provider_payment_id=provider_payment_id,
        amount=Decimal("25.00"),
        currency="USD",
        status=status,
        refunded_amount=Decimal("0.00"),
    )
    db.add(payment)
    await db.flush()
    return payment


class _FakeGateway:
    def __init__(
        self,
        event: dict,
        *,
        status: PaymentStatus = PaymentStatus.SUCCEEDED,
        verify_error: Exception | None = None,
        complete_error: Exception | None = None,
    ) -> None:
        self.event = event
        self.status = status
        self.verify_error = verify_error
        self.complete_error = complete_error
        self.verify_calls = 0
        self.complete_calls = 0

    async def verify_webhook(self, payload: bytes, signature: str) -> dict:
        self.verify_calls += 1
        if self.verify_error is not None:
            raise self.verify_error
        return self.event

    async def complete(self, request) -> ChargeResult:
        self.complete_calls += 1
        if self.complete_error is not None:
            raise self.complete_error
        return ChargeResult(
            success=self.status == PaymentStatus.SUCCEEDED,
            provider_payment_id=request.provider_payment_id,
            amount_charged=request.amount,
            currency=request.currency,
            payment_status=self.status,
            confirm_order=False,
        )


def _use_gateway(monkeypatch: pytest.MonkeyPatch, gateway: _FakeGateway) -> None:
    monkeypatch.setattr(
        payment_service_module,
        "get_gateway",
        lambda provider: gateway,
    )


async def _webhook_rows(db: AsyncSession) -> list[PaymentWebhookEvent]:
    result = await db.execute(select(PaymentWebhookEvent))
    return list(result.scalars().all())


class TestStripeWebhookIdempotency:
    @pytest.mark.asyncio
    async def test_duplicate_event_is_processed_once(self, db, monkeypatch):
        reference = f"cs_test_{uuid.uuid4().hex[:10]}"
        payment = await _seed_payment(
            db,
            provider=PaymentProvider.STRIPE,
            provider_payment_id=reference,
        )
        event = {
            "id": f"evt_{uuid.uuid4().hex[:10]}",
            "type": "checkout.session.completed",
            "data": {"object": {"id": reference}},
        }
        gateway = _FakeGateway(event)
        _use_gateway(monkeypatch, gateway)
        payload = json.dumps(event).encode("utf-8")

        first = await PaymentService(db).handle_webhook("stripe", payload, "sig")
        assert first == {
            "received": True,
            "event_type": "checkout.session.completed",
        }
        assert gateway.complete_calls == 1

        await db.refresh(payment)
        assert payment.status == PaymentStatus.SUCCEEDED

        replay = await PaymentService(db).handle_webhook("stripe", payload, "sig")
        assert replay == {
            "received": True,
            "event_type": "checkout.session.completed",
            "duplicate": True,
        }
        assert gateway.complete_calls == 1
        # Signature verification still runs for every delivery.
        assert gateway.verify_calls == 2

        rows = await _webhook_rows(db)
        assert len(rows) == 1
        assert rows[0].provider == "stripe"
        assert rows[0].event_id == event["id"]
        assert rows[0].event_type == "checkout.session.completed"

    @pytest.mark.asyncio
    async def test_invalid_signature_does_not_claim_event(self, db, monkeypatch):
        gateway = _FakeGateway(
            {},
            verify_error=PaymentException("Invalid Stripe webhook signature"),
        )
        _use_gateway(monkeypatch, gateway)

        with pytest.raises(PaymentException, match="Invalid Stripe webhook signature"):
            await PaymentService(db).handle_webhook("stripe", b"{}", "bad-signature")

        assert await _webhook_rows(db) == []

    @pytest.mark.asyncio
    async def test_missing_event_id_falls_back_to_deterministic_payload_hash(
        self, db, monkeypatch
    ):
        reference = f"cs_test_{uuid.uuid4().hex[:10]}"
        await _seed_payment(
            db,
            provider=PaymentProvider.STRIPE,
            provider_payment_id=reference,
        )
        payload = json.dumps(
            {
                "type": "checkout.session.completed",
                "data": {"object": {"id": reference}},
            }
        ).encode("utf-8")
        gateway = _FakeGateway(
            {
                "type": "checkout.session.completed",
                "data": {"object": {"id": reference}},
            }
        )
        _use_gateway(monkeypatch, gateway)

        first = await PaymentService(db).handle_webhook("stripe", payload, "sig")
        replay = await PaymentService(db).handle_webhook("stripe", payload, "sig")

        assert "duplicate" not in first
        assert replay["duplicate"] is True
        rows = await _webhook_rows(db)
        assert len(rows) == 1
        assert rows[0].event_id.startswith("payload-sha256:")

    @pytest.mark.asyncio
    async def test_different_events_for_same_session_are_distinct_claims(
        self, db, monkeypatch
    ):
        reference = f"cs_test_{uuid.uuid4().hex[:10]}"
        await _seed_payment(
            db,
            provider=PaymentProvider.STRIPE,
            provider_payment_id=reference,
        )
        first_event = {
            "id": f"evt_{uuid.uuid4().hex[:10]}",
            "type": "checkout.session.completed",
            "data": {"object": {"id": reference}},
        }
        second_event = {
            "id": f"evt_{uuid.uuid4().hex[:10]}",
            "type": "checkout.session.async_payment_succeeded",
            "data": {"object": {"id": reference}},
        }
        gateway = _FakeGateway(first_event)
        _use_gateway(monkeypatch, gateway)

        await PaymentService(db).handle_webhook("stripe", b"first", "sig")
        gateway.event = second_event
        second = await PaymentService(db).handle_webhook("stripe", b"second", "sig")

        assert "duplicate" not in second
        rows = await _webhook_rows(db)
        assert {row.event_id for row in rows} == {
            first_event["id"],
            second_event["id"],
        }
        assert len(rows) == 2

    @pytest.mark.asyncio
    async def test_processing_failure_rolls_back_claim_so_provider_can_retry(
        self, db, monkeypatch
    ):
        reference = f"cs_test_{uuid.uuid4().hex[:10]}"
        payment = await _seed_payment(
            db,
            provider=PaymentProvider.STRIPE,
            provider_payment_id=reference,
        )
        await db.commit()

        event = {
            "id": f"evt_{uuid.uuid4().hex[:10]}",
            "type": "checkout.session.completed",
            "data": {"object": {"id": reference}},
        }
        gateway = _FakeGateway(
            event,
            complete_error=PaymentException("temporary Stripe failure"),
        )
        _use_gateway(monkeypatch, gateway)

        with pytest.raises(PaymentException, match="temporary Stripe failure"):
            await PaymentService(db).handle_webhook("stripe", b"payload", "sig")

        # The request dependency rolls the transaction back on exceptions.
        await db.rollback()
        assert await _webhook_rows(db) == []
        await db.refresh(payment)
        assert payment.status == PaymentStatus.PENDING

        gateway.complete_error = None
        result = await PaymentService(db).handle_webhook("stripe", b"payload", "sig")
        assert "duplicate" not in result
        await db.refresh(payment)
        assert payment.status == PaymentStatus.SUCCEEDED
        assert len(await _webhook_rows(db)) == 1


class TestABAPayWayWebhookIdempotency:
    @pytest.mark.asyncio
    async def test_duplicate_transaction_id_is_processed_once(self, db, monkeypatch):
        tran_id = f"ABA{uuid.uuid4().hex[:10]}"
        payment = await _seed_payment(
            db,
            provider=PaymentProvider.ABA_PAYWAY,
            provider_payment_id=tran_id,
        )
        event = {"tran_id": tran_id, "status": "0", "return_params": "order-id"}
        gateway = _FakeGateway(event)
        _use_gateway(monkeypatch, gateway)
        payload = json.dumps(event).encode("utf-8")

        first = await PaymentService(db).handle_webhook(
            "aba_payway", payload, "sig"
        )
        assert first == {"received": True, "tran_id": tran_id}
        assert gateway.complete_calls == 1

        await db.refresh(payment)
        assert payment.status == PaymentStatus.SUCCEEDED

        replay = await PaymentService(db).handle_webhook(
            "aba_payway", payload, "sig"
        )
        assert replay == {
            "received": True,
            "tran_id": tran_id,
            "duplicate": True,
        }
        assert gateway.complete_calls == 1

        rows = await _webhook_rows(db)
        assert len(rows) == 1
        assert rows[0].provider == "aba_payway"
        assert rows[0].event_id == tran_id
        assert rows[0].event_type == "0"

    @pytest.mark.asyncio
    async def test_missing_tran_id_is_rejected_without_claim(self, db, monkeypatch):
        gateway = _FakeGateway({"status": "0"})
        _use_gateway(monkeypatch, gateway)

        with pytest.raises(PaymentException, match="missing tran_id"):
            await PaymentService(db).handle_webhook("aba_payway", b"{}", "sig")

        assert gateway.complete_calls == 0
        assert await _webhook_rows(db) == []


class TestPaymentWebhookEventRepository:
    @pytest.mark.asyncio
    async def test_duplicate_claim_does_not_break_outer_transaction(self, db):
        repository = PaymentWebhookEventRepository(db)

        assert (
            await repository.claim(
                provider="stripe",
                event_id="evt_duplicate",
                event_type="checkout.session.completed",
            )
            is True
        )
        assert (
            await repository.claim(
                provider="stripe",
                event_id="evt_duplicate",
                event_type="checkout.session.completed",
            )
            is False
        )
        # The savepoint rollback must leave the session usable for new claims.
        assert (
            await repository.claim(
                provider="aba_payway",
                event_id="evt_duplicate",
                event_type="0",
            )
            is True
        )
        assert len(await _webhook_rows(db)) == 2
