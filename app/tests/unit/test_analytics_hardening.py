"""Unit tests for analytics schema hardening and server-side purchases."""

from __future__ import annotations

from decimal import Decimal

import pytest
import pytest_asyncio
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database.session import Base
from app.models import BehaviorEvent, EventType, Payment, UserRole
from app.models.enums.order import OrderStatus
from app.models.enums.payment import PaymentProvider, PaymentStatus
from app.repositories.order_repository import OrderRepository
from app.schemas.analytics import BehaviorEventCreateRequest
from app.services.analytics_service import AnalyticsService
from app.services.order_service import OrderService
from app.tests.factories import (
    add_to_cart,
    checkout_payload,
    seed_user,
    seed_variant,
)

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"


@pytest_asyncio.fixture(scope="module")
async def engine():
    eng = create_async_engine(TEST_DB_URL, echo=False)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def db(engine):
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
        await session.rollback()


async def _checkout_single(db, *, quantity: int = 1):
    vendor = await seed_user(db, role=UserRole.VENDOR)
    customer = await seed_user(db)
    variant = await seed_variant(
        db, vendor.id, price=Decimal("20.00"), stock=10
    )
    await add_to_cart(db, customer.id, variant, quantity=quantity)
    order = await OrderService(db).checkout(customer.id, checkout_payload())
    return vendor, customer, variant, order


async def _add_payment(
    db,
    order,
    *,
    provider: PaymentProvider = PaymentProvider.STRIPE,
    status: PaymentStatus = PaymentStatus.PENDING,
) -> Payment:
    payment = Payment(
        order_id=order.id,
        provider=provider,
        amount=order.total_amount,
        currency="USD",
        status=status,
        refunded_amount=Decimal("0.00"),
        gateway_data={},
    )
    db.add(payment)
    await db.flush()
    return payment


async def _purchase_events(db) -> list[BehaviorEvent]:
    result = await db.execute(
        select(BehaviorEvent)
        .where(BehaviorEvent.event_type == EventType.PURCHASE)
        .order_by(BehaviorEvent.created_at.asc())
    )
    return list(result.scalars().all())


class TestAnalyticsSchemaHardening:
    def test_client_purchase_event_is_rejected(self):
        with pytest.raises(ValidationError, match="Purchase events"):
            BehaviorEventCreateRequest(event_type="purchase")

    def test_unknown_fields_are_rejected(self):
        with pytest.raises(ValidationError):
            BehaviorEventCreateRequest(event_type="view", unexpected=True)

    def test_session_id_is_bounded(self):
        request = BehaviorEventCreateRequest(
            event_type="view", session_id="  session-1  "
        )
        assert request.session_id == "session-1"

        assert BehaviorEventCreateRequest(
            event_type="view", session_id="   "
        ).session_id is None
        with pytest.raises(ValidationError):
            BehaviorEventCreateRequest(event_type="view", session_id="../bad")
        with pytest.raises(ValidationError):
            BehaviorEventCreateRequest(event_type="view", session_id="a" * 256)

    def test_event_metadata_is_strictly_bounded(self):
        valid = BehaviorEventCreateRequest(
            event_type="search",
            event_data={"query": "phone", "filters": ["a", 1, True, None]},
        )
        assert valid.event_data == {"query": "phone", "filters": ["a", 1, True, None]}

        with pytest.raises(ValidationError):
            BehaviorEventCreateRequest(
                event_type="click",
                event_data={f"k{i}": i for i in range(21)},
            )
        with pytest.raises(ValidationError):
            BehaviorEventCreateRequest(
                event_type="click",
                event_data={"a": {"b": {"c": {"d": 1}}}},
            )
        with pytest.raises(ValidationError):
            BehaviorEventCreateRequest(
                event_type="click",
                event_data={"long": "x" * 501},
            )
        with pytest.raises(ValidationError):
            BehaviorEventCreateRequest(
                event_type="click",
                event_data={f"k{i}": "x" * 400 for i in range(10)},
            )
        with pytest.raises(ValidationError):
            BehaviorEventCreateRequest(
                event_type="click",
                event_data={"bad": float("nan")},
            )
        with pytest.raises(ValidationError):
            BehaviorEventCreateRequest(
                event_type="click",
                event_data={"bad": object()},
            )


class TestServerSidePurchaseEvents:
    @pytest.mark.asyncio
    async def test_record_purchase_is_idempotent_per_order_item(self, db):
        _vendor, _customer, _variant, order = await _checkout_single(
            db, quantity=2
        )
        detailed = await OrderRepository(db).get_with_details(order.id)
        assert detailed is not None
        service = AnalyticsService(db)

        assert await service.record_purchase(detailed) == 1
        assert await service.record_purchase(detailed) == 0

        events = await _purchase_events(db)
        assert len(events) == 1
        assert events[0].user_id == order.user_id
        assert events[0].product_id == order.items[0].product_id
        assert events[0].event_data["order_id"] == str(order.id)
        assert events[0].event_data["quantity"] == 2
        assert events[0].dedupe_key == f"purchase:{order.id}:{order.items[0].id}"

    @pytest.mark.asyncio
    async def test_record_purchase_tolerates_concurrent_insert_race(
        self, db, monkeypatch
    ):
        _vendor, _customer, _variant, order = await _checkout_single(db)
        detailed = await OrderRepository(db).get_with_details(order.id)
        service = AnalyticsService(db)

        async def duplicate_insert(**_values):
            raise IntegrityError("insert", {}, Exception("unique constraint"))

        monkeypatch.setattr(service._events, "create", duplicate_insert)
        assert await service.record_purchase(detailed) == 0
        assert await _purchase_events(db) == []

    @pytest.mark.asyncio
    async def test_paid_confirm_records_purchase_once(self, db):
        _vendor, _customer, _variant, order = await _checkout_single(db)
        await _add_payment(db, order, status=PaymentStatus.SUCCEEDED)
        service = OrderService(db)

        await service.confirm_order(order.id)
        await service.confirm_order(order.id)

        events = await _purchase_events(db)
        assert len(events) == 1
        assert events[0].event_data["order_number"] == order.order_number

    @pytest.mark.asyncio
    async def test_unpaid_confirm_does_not_record_purchase(self, db):
        _vendor, _customer, _variant, order = await _checkout_single(db)
        await _add_payment(db, order, status=PaymentStatus.PENDING)

        await OrderService(db).confirm_order(order.id)

        assert await _purchase_events(db) == []

    @pytest.mark.asyncio
    async def test_cod_delivery_records_purchase_once(self, db):
        _vendor, _customer, _variant, order = await _checkout_single(db)
        await _add_payment(
            db,
            order,
            provider=PaymentProvider.COD,
            status=PaymentStatus.PENDING,
        )
        service = OrderService(db)
        await service.set_status(order.id, OrderStatus.CONFIRMED)
        await service.set_status(order.id, OrderStatus.PROCESSING)
        await service.set_status(order.id, OrderStatus.SHIPPED)
        assert await _purchase_events(db) == []

        delivered = await service.set_status(order.id, OrderStatus.DELIVERED)
        assert delivered.payment.status == PaymentStatus.SUCCEEDED
        await service.set_status(order.id, OrderStatus.DELIVERED)

        events = await _purchase_events(db)
        assert len(events) == 1

    @pytest.mark.asyncio
    async def test_purchase_event_counts_are_queryable(self, db):
        _vendor, _customer, _variant, order = await _checkout_single(db)
        await _add_payment(db, order, status=PaymentStatus.SUCCEEDED)
        await OrderService(db).confirm_order(order.id)

        count = (
            await db.execute(
                select(func.count(BehaviorEvent.id)).where(
                    BehaviorEvent.event_type == EventType.PURCHASE
                )
            )
        ).scalar_one()
        assert count == 1
