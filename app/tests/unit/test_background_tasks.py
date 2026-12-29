"""Task-level tests for Celery expiry and purchase analytics jobs."""

from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.workers.tasks as tasks_module
from app.core.config.settings import settings
from app.core.database.session import Base
from app.models import (
    BehaviorEvent,
    EventType,
    Inventory,
    Order,
    Payment,
    UserRole,
)
from app.models.enums.order import OrderStatus
from app.models.enums.payment import PaymentProvider, PaymentStatus
from app.services.order_service import OrderService
from app.tests.factories import (
    add_to_cart,
    checkout_payload,
    seed_user,
    seed_variant,
)


def _db_url(path: Path) -> str:
    return f"sqlite+aiosqlite:///{path.as_posix()}"


async def _create_schema(path: Path) -> None:
    engine = create_async_engine(_db_url(path))
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()


def _patch_task_session(monkeypatch, path: Path) -> None:
    @asynccontextmanager
    async def fake_task_session():
        engine = create_async_engine(_db_url(path))
        factory = async_sessionmaker(
            engine, expire_on_commit=False, autoflush=False
        )
        try:
            async with factory() as session:
                try:
                    yield session
                    await session.commit()
                except BaseException:
                    await session.rollback()
                    raise
        finally:
            await engine.dispose()

    monkeypatch.setattr(tasks_module, "_task_session", fake_task_session)


async def _with_file_session(path: Path, callback):
    engine = create_async_engine(_db_url(path))
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            result = await callback(session)
            await session.commit()
            return result
    finally:
        await engine.dispose()


def test_expire_stale_unpaid_orders_task_skips_when_disabled(monkeypatch):
    monkeypatch.setattr(settings, "UNPAID_ORDER_EXPIRY_ENABLED", False)
    result = tasks_module.expire_stale_unpaid_orders()
    assert result == {
        "status": "skipped",
        "reason": "unpaid_order_expiry_disabled",
    }


def test_expire_stale_unpaid_orders_task_cancels_and_commits(
    tmp_path: Path, monkeypatch
):
    path = tmp_path / "expiry-task.db"

    async def setup():
        await _create_schema(path)

        async def seed(db):
            vendor = await seed_user(db, role=UserRole.VENDOR)
            customer = await seed_user(db)
            variant = await seed_variant(
                db, vendor.id, price=Decimal("20.00"), stock=10
            )
            await add_to_cart(db, customer.id, variant, quantity=2)
            order = await OrderService(db).checkout(
                customer.id, checkout_payload()
            )
            order.created_at = datetime.now(UTC) - timedelta(hours=2)
            db.add(order)
            await db.flush()
            return order.id, variant.id

        return await _with_file_session(path, seed)

    order_id, variant_id = asyncio.run(setup())
    _patch_task_session(monkeypatch, path)

    result = tasks_module.expire_stale_unpaid_orders()

    assert result == {
        "status": "completed",
        "examined": 1,
        "cancelled": 1,
        "skipped": 0,
        "failed": 0,
    }

    async def verify():
        async def check(db):
            order = (
                await db.execute(
                    select(Order)
                    .where(Order.id == order_id)
                    .execution_options(populate_existing=True)
                )
            ).scalar_one()
            inventory = (
                await db.execute(
                    select(Inventory)
                    .where(Inventory.variant_id == variant_id)
                    .execution_options(populate_existing=True)
                )
            ).scalar_one()
            return order.status, inventory.quantity_on_hand, inventory.quantity_reserved

        return await _with_file_session(path, check)

    status, on_hand, reserved = asyncio.run(verify())
    assert status == OrderStatus.CANCELLED
    assert on_hand == 10
    assert reserved == 0


def test_track_purchase_event_task_records_once_for_paid_order(
    tmp_path: Path, monkeypatch
):
    path = tmp_path / "purchase-task.db"

    async def setup():
        await _create_schema(path)

        async def seed(db):
            vendor = await seed_user(db, role=UserRole.VENDOR)
            customer = await seed_user(db)
            variant = await seed_variant(
                db, vendor.id, price=Decimal("20.00"), stock=10
            )
            await add_to_cart(db, customer.id, variant, quantity=1)
            paid_order = await OrderService(db).checkout(
                customer.id, checkout_payload()
            )
            db.add(
                Payment(
                    order_id=paid_order.id,
                    provider=PaymentProvider.STRIPE,
                    amount=paid_order.total_amount,
                    currency="USD",
                    status=PaymentStatus.SUCCEEDED,
                    refunded_amount=Decimal("0.00"),
                    gateway_data={},
                )
            )
            await db.flush()

            await add_to_cart(db, customer.id, variant, quantity=1)
            unpaid_order = await OrderService(db).checkout(
                customer.id, checkout_payload()
            )
            db.add(
                Payment(
                    order_id=unpaid_order.id,
                    provider=PaymentProvider.STRIPE,
                    amount=unpaid_order.total_amount,
                    currency="USD",
                    status=PaymentStatus.PENDING,
                    refunded_amount=Decimal("0.00"),
                    gateway_data={},
                )
            )
            await db.flush()
            return paid_order.id, unpaid_order.id

        return await _with_file_session(path, seed)

    paid_order_id, unpaid_order_id = asyncio.run(setup())
    _patch_task_session(monkeypatch, path)

    recorded = tasks_module.track_purchase_event(str(paid_order_id))
    assert recorded == {
        "status": "recorded",
        "order_id": str(paid_order_id),
        "events_created": 1,
    }
    duplicate = tasks_module.track_purchase_event(str(paid_order_id))
    assert duplicate["events_created"] == 0

    unpaid = tasks_module.track_purchase_event(str(unpaid_order_id))
    assert unpaid == {"status": "skipped", "reason": "order_not_paid"}

    missing = tasks_module.track_purchase_event(str(uuid.uuid4()))
    assert missing == {"status": "skipped", "reason": "order_not_found"}

    async def verify():
        async def check(db):
            events = (
                await db.execute(
                    select(BehaviorEvent).where(
                        BehaviorEvent.event_type == EventType.PURCHASE
                    )
                )
            ).scalars().all()
            total = (
                await db.execute(select(func.count(Order.id)))
            ).scalar_one()
            return events, total

        return await _with_file_session(path, check)

    events, order_count = asyncio.run(verify())
    assert order_count == 2
    assert len(events) == 1
    assert events[0].user_id is not None
    assert events[0].dedupe_key.startswith(f"purchase:{paid_order_id}:")
