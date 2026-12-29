"""Payment service lifecycle, refund, and webhook integrity tests."""

from __future__ import annotations

import json
import uuid
from decimal import Decimal

import pytest
import pytest_asyncio
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.contracts import RefundPaymentRequest
from app.core.database.session import Base
from app.core.exceptions.http import PaymentException, ValidationException
from app.models import (
    BehaviorEvent,
    EventType,
    Inventory,
    Order,
    OrderFulfillment,
    Payment,
    PaymentWebhookEvent,
    UserRole,
)
from app.models.enums.order import OrderStatus
from app.models.enums.payment import PaymentProvider, PaymentStatus
from app.services import payment_service as payment_service_module
from app.services.order_service import OrderService
from app.services.payment_service import (
    ChargeResult,
    PaymentAction,
    PaymentService,
)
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


class _FakeGateway:
    def __init__(
        self,
        *,
        charge_result=None,
        complete_result=None,
        refund_result=None,
        event=None,
        verify_error=None,
    ) -> None:
        self.charge_result = charge_result
        self.complete_result = complete_result
        self.refund_result = refund_result
        self.event = event
        self.verify_error = verify_error
        self.charge_requests = []
        self.complete_requests = []
        self.refund_requests = []
        self.verify_calls = 0

    @staticmethod
    def _resolve(value, request, default):
        if callable(value):
            return value(request)
        return value if value is not None else default

    async def charge(self, request):
        self.charge_requests.append(request)
        default = ChargeResult(
            success=True,
            provider_payment_id=f"cs_test_{request.order_id.hex[:8]}",
            amount_charged=request.amount,
            currency=request.currency,
            payment_status=PaymentStatus.PENDING,
            raw_response={"checkout_session_id": f"cs_test_{request.order_id.hex[:8]}"},
            action=PaymentAction(type="embedded", client_secret="cs_test_secret"),
        )
        result = self._resolve(self.charge_result, request, default)
        if isinstance(result, Exception):
            raise result
        return result

    async def complete(self, request):
        self.complete_requests.append(request)
        default = ChargeResult(
            success=True,
            provider_payment_id=request.provider_payment_id,
            amount_charged=request.amount,
            currency=request.currency,
            payment_status=PaymentStatus.SUCCEEDED,
            raw_response={"verified": True},
            confirm_order=True,
        )
        result = self._resolve(self.complete_result, request, default)
        if isinstance(result, Exception):
            raise result
        return result

    async def refund(self, request):
        self.refund_requests.append(request)
        default = ChargeResult(
            success=True,
            provider_payment_id=f"re_{uuid.uuid4().hex[:8]}",
            amount_charged=request.amount or Decimal("0.00"),
            currency=request.currency or "USD",
            payment_status=PaymentStatus.REFUNDED,
            raw_response={"status": "succeeded"},
        )
        result = self._resolve(self.refund_result, request, default)
        if isinstance(result, Exception):
            raise result
        return result

    async def verify_webhook(self, payload: bytes, signature: str) -> dict:
        self.verify_calls += 1
        if self.verify_error is not None:
            raise self.verify_error
        return self.event or {}


def _use_gateway(monkeypatch: pytest.MonkeyPatch, gateway: _FakeGateway) -> None:
    monkeypatch.setattr(payment_service_module, "get_gateway", lambda provider: gateway)


async def _fresh_order(db, order_id) -> Order:
    db.expire_all()
    return await OrderService(db).get_order(order_id)


async def _make_order(
    db,
    *,
    vendor_qr: str | None = "/static/vendor-qr/test.png",
    price: Decimal = Decimal("20.00"),
    quantity: int = 1,
    confirmed: bool = False,
):
    vendor = await seed_user(db, role=UserRole.VENDOR, aba_qr_url=vendor_qr)
    customer = await seed_user(db)
    variant = await seed_variant(db, vendor.id, price=price, stock=20)
    await add_to_cart(db, customer.id, variant, quantity=quantity)
    order = await OrderService(db).checkout(customer.id, checkout_payload())
    if confirmed:
        await OrderService(db).confirm_order(order.id)
        order = await _fresh_order(db, order.id)
    return vendor, customer, variant, order


async def _add_payment(
    db,
    order: Order,
    *,
    provider: PaymentProvider = PaymentProvider.STRIPE,
    status: PaymentStatus = PaymentStatus.PENDING,
    provider_payment_id: str | None = "cs_initial",
    amount: Decimal | None = None,
    currency: str = "USD",
    refunded_amount: Decimal = Decimal("0.00"),
    gateway_data: dict | None = None,
) -> Payment:
    payment = Payment(
        order=order,
        provider=provider,
        provider_payment_id=provider_payment_id,
        amount=amount if amount is not None else order.total_amount,
        currency=currency,
        status=status,
        refunded_amount=refunded_amount,
        gateway_data=gateway_data or {},
    )
    db.add(payment)
    await db.flush()
    return payment


async def _payment_count(db, order_id) -> int:
    result = await db.execute(
        select(func.count(Payment.id)).where(Payment.order_id == order_id)
    )
    return int(result.scalar_one())


async def _inventory_for(db, variant_id) -> Inventory:
    db.expire_all()
    result = await db.execute(
        select(Inventory).where(Inventory.variant_id == variant_id)
    )
    return result.scalar_one()


class TestRefundRequestValidation:
    def test_rejects_unknown_fields_and_bad_currency(self):
        with pytest.raises(ValidationError):
            RefundPaymentRequest(amount="5.00", unexpected="value")

        with pytest.raises(ValidationError):
            RefundPaymentRequest(currency="US")
        with pytest.raises(ValidationError):
            RefundPaymentRequest(currency="US1")

    def test_normalizes_idempotency_key_and_currency_pattern(self):
        payload = RefundPaymentRequest(
            amount="5.00",
            currency="usd",
            idempotency_key="  refund-key:1  ",
        )
        assert payload.currency == "usd"
        assert payload.idempotency_key == "refund-key:1"

        with pytest.raises(ValidationError):
            RefundPaymentRequest(idempotency_key="bad key with spaces")
        with pytest.raises(ValidationError):
            RefundPaymentRequest(idempotency_key="x" * 129)
        assert RefundPaymentRequest(idempotency_key="   ").idempotency_key is None


class TestProcessPaymentIntegrity:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "terminal_status", [OrderStatus.CANCELLED, OrderStatus.REFUNDED]
    )
    async def test_rejects_terminal_orders_without_calling_gateway(
        self, db, monkeypatch, terminal_status
    ):
        _vendor, _customer, _variant, order = await _make_order(db)
        order.status = terminal_status
        await db.flush()
        gateway = _FakeGateway()
        _use_gateway(monkeypatch, gateway)

        with pytest.raises(PaymentException, match="cannot be paid"):
            await PaymentService(db).process_payment(order, PaymentProvider.STRIPE)

        assert gateway.charge_requests == []

    @pytest.mark.asyncio
    async def test_returns_existing_success_without_new_gateway_call(
        self, db, monkeypatch
    ):
        _vendor, _customer, _variant, order = await _make_order(db, confirmed=True)
        payment = await _add_payment(
            db, order, status=PaymentStatus.SUCCEEDED, provider_payment_id="cs_paid"
        )
        gateway = _FakeGateway()
        _use_gateway(monkeypatch, gateway)

        returned, action = await PaymentService(db).process_payment(
            order, PaymentProvider.STRIPE
        )

        assert returned.id == payment.id
        assert action.type == "none"
        assert gateway.charge_requests == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "status", [PaymentStatus.PARTIALLY_REFUNDED, PaymentStatus.REFUNDED]
    )
    async def test_rejects_reinitializing_refunded_payments(
        self, db, monkeypatch, status
    ):
        _vendor, _customer, _variant, order = await _make_order(db)
        await _add_payment(db, order, status=status)
        gateway = _FakeGateway()
        _use_gateway(monkeypatch, gateway)

        with pytest.raises(PaymentException, match="Refunded payments"):
            await PaymentService(db).process_payment(order, PaymentProvider.STRIPE)
        assert gateway.charge_requests == []

    @pytest.mark.asyncio
    async def test_attempt_counter_refreshes_gateway_data_and_idempotency_key(
        self, db, monkeypatch
    ):
        _vendor, _customer, _variant, order = await _make_order(db)
        existing = await _add_payment(
            db,
            order,
            status=PaymentStatus.FAILED,
            provider_payment_id="cs_old",
            gateway_data={"attempt": 2, "stale": "drop-me"},
        )
        gateway = _FakeGateway()
        _use_gateway(monkeypatch, gateway)

        payment, action = await PaymentService(db).process_payment(
            order, PaymentProvider.STRIPE
        )

        assert payment.id == existing.id
        assert payment.status == PaymentStatus.PENDING
        assert payment.provider_payment_id == f"cs_test_{order.id.hex[:8]}"
        assert payment.gateway_data == {
            "attempt": 3,
            "checkout_session_id": f"cs_test_{order.id.hex[:8]}",
        }
        assert action.type == "embedded"
        assert len(gateway.charge_requests) == 1
        request = gateway.charge_requests[0]
        assert request.idempotency_key == f"pk-{order.id.hex}-3"
        assert request.amount == order.total_amount
        assert request.currency == "USD"

        # A second failed attempt creates the next deterministic key.
        await db.refresh(payment)
        payment.status = PaymentStatus.FAILED
        await db.flush()
        await PaymentService(db).process_payment(order, PaymentProvider.STRIPE)
        assert gateway.charge_requests[-1].idempotency_key == f"pk-{order.id.hex}-4"

    @pytest.mark.asyncio
    async def test_initial_attempt_uses_attempt_one_and_ignores_bad_counter(
        self, db, monkeypatch
    ):
        _vendor, _customer, _variant, order = await _make_order(db)
        await _add_payment(
            db, order, status=PaymentStatus.FAILED, gateway_data={"attempt": "nope"}
        )
        gateway = _FakeGateway()
        _use_gateway(monkeypatch, gateway)

        payment, _ = await PaymentService(db).process_payment(
            order, PaymentProvider.STRIPE
        )

        assert payment.gateway_data["attempt"] == 1
        assert gateway.charge_requests[0].idempotency_key == f"pk-{order.id.hex}-1"

    @pytest.mark.asyncio
    async def test_gateway_failure_marks_payment_failed_and_preserves_attempt(
        self, db, monkeypatch
    ):
        _vendor, _customer, _variant, order = await _make_order(db)
        gateway = _FakeGateway(
            charge_result=lambda request: ChargeResult(
                success=False,
                provider_payment_id=None,
                amount_charged=request.amount,
                currency=request.currency,
                payment_status=PaymentStatus.FAILED,
                raw_response={"decline_code": "card_declined"},
                error_message="Card was declined",
            )
        )
        _use_gateway(monkeypatch, gateway)

        with pytest.raises(PaymentException, match="Card was declined"):
            await PaymentService(db).process_payment(order, PaymentProvider.STRIPE)

        payment = (await db.execute(select(Payment))).scalar_one()
        assert payment.status == PaymentStatus.FAILED
        assert payment.gateway_data == {
            "attempt": 1,
            "decline_code": "card_declined",
        }

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("amount", "currency"),
        [(Decimal("1.00"), "USD"), (Decimal("20.00"), "EUR")],
    )
    async def test_rejects_gateway_charge_amount_or_currency_mismatch(
        self, db, monkeypatch, amount, currency
    ):
        _vendor, _customer, _variant, order = await _make_order(db)
        gateway = _FakeGateway(
            charge_result=ChargeResult(
                success=True,
                provider_payment_id="cs_mismatch",
                amount_charged=amount,
                currency=currency,
                payment_status=PaymentStatus.PENDING,
                raw_response={"checkout_session_id": "cs_mismatch"},
            )
        )
        _use_gateway(monkeypatch, gateway)

        with pytest.raises(PaymentException, match="amount or currency"):
            await PaymentService(db).process_payment(order, PaymentProvider.STRIPE)

    @pytest.mark.asyncio
    async def test_cod_confirms_order_and_consumes_inventory(self, db):
        _vendor, _customer, variant, order = await _make_order(db, quantity=2)

        payment, action = await PaymentService(db).process_payment(
            order, PaymentProvider.COD
        )

        assert action.type == "none"
        assert payment.provider == PaymentProvider.COD
        assert payment.provider_payment_id == f"cod_{order.id.hex}"
        assert payment.gateway_data["attempt"] == 1
        refreshed = await _fresh_order(db, order.id)
        assert refreshed.status == OrderStatus.CONFIRMED
        inventory = await _inventory_for(db, variant.id)
        assert inventory.quantity_on_hand == 18
        assert inventory.quantity_reserved == 0

    @pytest.mark.asyncio
    async def test_aba_instructions_only_include_unpaid_fulfillments_and_preserve_confirmations(
        self, db, monkeypatch
    ):
        vendor_a = await seed_user(
            db, role=UserRole.VENDOR, aba_qr_url="/static/vendor-qr/a.png"
        )
        vendor_b = await seed_user(
            db, role=UserRole.VENDOR, aba_qr_url="/static/vendor-qr/b.png"
        )
        customer = await seed_user(db)
        variant_a = await seed_variant(db, vendor_a.id)
        variant_b = await seed_variant(db, vendor_b.id)
        await add_to_cart(db, customer.id, variant_a)
        await add_to_cart(db, customer.id, variant_b)
        order = await OrderService(db).checkout(customer.id, checkout_payload())
        gateway = _FakeGateway()
        _use_gateway(monkeypatch, gateway)
        service = PaymentService(db)

        payment, action = await service.process_payment(
            order, PaymentProvider.ABA_PAYWAY
        )
        assert payment.status == PaymentStatus.PENDING
        assert payment.provider_payment_id is None
        assert payment.gateway_data == {
            "attempt": 1,
            "payment_mode": "vendor_static_khqr",
            "vendor_count": 2,
        }
        assert action.type == "vendor_qr"
        instructions = action.vendor_qr_payments or []
        assert {entry["vendor_id"] for entry in instructions} == {
            vendor_a.id,
            vendor_b.id,
        }
        assert all(entry["qr_url"] for entry in instructions)

        order_id = order.id
        vendor_a_id = vendor_a.id
        vendor_b_id = vendor_b.id
        db.expire_all()
        await OrderService(db).confirm_vendor_aba_payment(vendor_a_id, order_id)
        order = await _fresh_order(db, order_id)
        payment, action = await service.process_payment(
            order, PaymentProvider.ABA_PAYWAY
        )

        assert payment.gateway_data["attempt"] == 2
        assert payment.gateway_data["vendor_count"] == 1
        assert payment.gateway_data["confirmed_vendor_ids"] == [str(vendor_a_id)]
        assert "payment_mode" in payment.gateway_data
        instructions = action.vendor_qr_payments or []
        assert len(instructions) == 1
        assert instructions[0]["vendor_id"] == vendor_b_id
        assert gateway.charge_requests == []

    @pytest.mark.asyncio
    async def test_aba_missing_qr_or_no_unpaid_fulfillments_rejected_before_mutation(
        self, db, monkeypatch
    ):
        _vendor, _customer, _variant, order = await _make_order(db, vendor_qr=None)
        gateway = _FakeGateway()
        _use_gateway(monkeypatch, gateway)
        service = PaymentService(db)

        with pytest.raises(PaymentException, match="ABA KHQR is not configured"):
            await service.process_payment(order, PaymentProvider.ABA_PAYWAY)
        assert await _payment_count(db, order.id) == 0
        assert gateway.charge_requests == []

        vendor2, _customer2, _variant2, order2 = await _make_order(db)
        existing = await _add_payment(
            db,
            order2,
            provider=PaymentProvider.ABA_PAYWAY,
            status=PaymentStatus.PENDING,
            provider_payment_id=None,
            gateway_data={"attempt": 1, "payment_mode": "vendor_static_khqr"},
        )
        fulfillment = (
            await db.execute(
                select(OrderFulfillment).where(OrderFulfillment.order_id == order2.id)
            )
        ).scalar_one()
        fulfillment.payment_status = PaymentStatus.SUCCEEDED
        await db.flush()

        with pytest.raises(PaymentException, match="No unpaid vendor payments"):
            await service.process_payment(order2, PaymentProvider.ABA_PAYWAY)
        await db.refresh(existing)
        assert existing.gateway_data["attempt"] == 1
        assert vendor2 is not None


class TestCompletePaymentIntegrity:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "terminal_status", [OrderStatus.CANCELLED, OrderStatus.REFUNDED]
    )
    async def test_rejects_terminal_order(self, db, monkeypatch, terminal_status):
        _vendor, _customer, _variant, order = await _make_order(db)
        await _add_payment(db, order)
        order.status = terminal_status
        await db.flush()
        gateway = _FakeGateway()
        _use_gateway(monkeypatch, gateway)

        with pytest.raises(PaymentException, match="cannot be paid"):
            await PaymentService(db).complete_payment(
                order, PaymentProvider.STRIPE, "cs_initial"
            )
        assert gateway.complete_requests == []

    @pytest.mark.asyncio
    async def test_rejects_missing_or_mismatched_payment(self, db, monkeypatch):
        _vendor, _customer, _variant, order = await _make_order(db)
        gateway = _FakeGateway()
        _use_gateway(monkeypatch, gateway)
        service = PaymentService(db)

        with pytest.raises(PaymentException, match="No payment has been initialized"):
            await service.complete_payment(order, PaymentProvider.STRIPE, "cs_x")

        payment = await _add_payment(db, order, provider=PaymentProvider.STRIPE)
        with pytest.raises(PaymentException, match="provider does not match"):
            await service.complete_payment(order, PaymentProvider.PAYPAL, "cs_x")

        for status in (PaymentStatus.PARTIALLY_REFUNDED, PaymentStatus.REFUNDED):
            await db.refresh(payment)
            payment.status = status
            await db.flush()
            with pytest.raises(PaymentException, match="Refunded payments"):
                await service.complete_payment(order, PaymentProvider.STRIPE, "cs_x")
        assert gateway.complete_requests == []

    @pytest.mark.asyncio
    async def test_succeeded_and_cod_payments_are_idempotent(self, db, monkeypatch):
        _vendor, _customer, _variant, order = await _make_order(db, confirmed=True)
        payment = await _add_payment(
            db, order, status=PaymentStatus.SUCCEEDED, provider_payment_id="cs_paid"
        )
        gateway = _FakeGateway()
        _use_gateway(monkeypatch, gateway)

        returned = await PaymentService(db).complete_payment(
            order, PaymentProvider.STRIPE, "cs_paid"
        )
        assert returned.id == payment.id
        assert gateway.complete_requests == []

        _vendor2, _customer2, _variant2, order2 = await _make_order(db)
        cod = await _add_payment(
            db,
            order2,
            provider=PaymentProvider.COD,
            provider_payment_id=f"cod_{order2.id.hex}",
        )
        returned_cod = await PaymentService(db).complete_payment(
            order2, PaymentProvider.COD
        )
        assert returned_cod.id == cod.id
        assert gateway.complete_requests == []

    @pytest.mark.asyncio
    async def test_rejects_missing_or_mismatched_provider_references(self, db, monkeypatch):
        _vendor, _customer, _variant, order = await _make_order(db)
        payment = await _add_payment(
            db, order, provider=PaymentProvider.STRIPE, provider_payment_id="cs_1"
        )
        gateway = _FakeGateway()
        _use_gateway(monkeypatch, gateway)
        service = PaymentService(db)

        with pytest.raises(PaymentException, match="reference does not match"):
            await service.complete_payment(order, PaymentProvider.STRIPE, "cs_2")

        await db.refresh(payment)
        payment.provider = PaymentProvider.ABA_PAYWAY
        await db.flush()
        with pytest.raises(PaymentException, match="reference does not match"):
            await service.complete_payment(order, PaymentProvider.ABA_PAYWAY, "aba_2")

        await db.refresh(payment)
        payment.provider = PaymentProvider.PAYPAL
        payment.provider_payment_id = "PP-CAPTURE"
        payment.gateway_data = {"paypal_order_id": "PP-ORDER"}
        await db.flush()
        with pytest.raises(PaymentException, match="PayPal order reference"):
            await service.complete_payment(order, PaymentProvider.PAYPAL, "PP-OTHER")

        await db.refresh(payment)
        payment.provider = PaymentProvider.STRIPE
        payment.provider_payment_id = None
        payment.gateway_data = {}
        await db.flush()
        with pytest.raises(PaymentException, match="reference is missing"):
            await service.complete_payment(order, PaymentProvider.STRIPE, None)
        with pytest.raises(PaymentException, match="reference is missing"):
            await service.complete_payment(order, PaymentProvider.STRIPE, "cs_other")

        await db.refresh(payment)
        payment.provider = PaymentProvider.ABA_PAYWAY
        payment.provider_payment_id = None
        payment.gateway_data = {"payment_mode": "vendor_static_khqr"}
        await db.flush()
        with pytest.raises(PaymentException, match="confirmed by each vendor"):
            await service.complete_payment(
                order, PaymentProvider.ABA_PAYWAY, "aba_other"
            )
        payment.gateway_data = {}
        await db.flush()
        with pytest.raises(PaymentException, match="reference is missing"):
            await service.complete_payment(
                order, PaymentProvider.ABA_PAYWAY, "aba_other"
            )
        assert gateway.complete_requests == []

    @pytest.mark.asyncio
    async def test_success_validates_amount_confirms_order_and_records_gateway(
        self, db, monkeypatch
    ):
        _vendor, _customer, variant, order = await _make_order(db)
        order_id = order.id
        item_id = order.items[0].id
        payment = await _add_payment(
            db,
            order,
            provider=PaymentProvider.STRIPE,
            status=PaymentStatus.PROCESSING,
            provider_payment_id="cs_1",
            gateway_data={"attempt": 1, "checkout_session_id": "cs_1"},
        )
        gateway = _FakeGateway(
            complete_result=lambda request: ChargeResult(
                success=True,
                provider_payment_id="cs_1",
                amount_charged=order.total_amount,
                currency="USD",
                payment_status=PaymentStatus.SUCCEEDED,
                raw_response={"payment_intent_id": "pi_1"},
                confirm_order=True,
            )
        )
        _use_gateway(monkeypatch, gateway)

        returned = await PaymentService(db).complete_payment(
            order, PaymentProvider.STRIPE, "cs_1"
        )

        assert returned.status == PaymentStatus.SUCCEEDED
        assert returned.gateway_data == {
            "attempt": 1,
            "checkout_session_id": "cs_1",
            "payment_intent_id": "pi_1",
        }
        assert len(gateway.complete_requests) == 1
        request = gateway.complete_requests[0]
        assert request.order_id == order.id
        assert request.provider_payment_id == "cs_1"
        assert request.amount == payment.amount
        assert request.currency == "USD"
        refreshed = await _fresh_order(db, order.id)
        assert refreshed.status == OrderStatus.CONFIRMED
        assert refreshed.payment.status == PaymentStatus.SUCCEEDED
        inventory = await _inventory_for(db, variant.id)
        assert inventory.quantity_on_hand == 19
        assert inventory.quantity_reserved == 0
        purchase_events = (
            await db.execute(
                select(BehaviorEvent).where(
                    BehaviorEvent.event_type == EventType.PURCHASE
                )
            )
        ).scalars().all()
        assert len(purchase_events) == 1
        assert purchase_events[0].dedupe_key == f"purchase:{order_id}:{item_id}"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("amount", "currency"),
        [(Decimal("1.00"), "USD"), (Decimal("20.00"), "EUR")],
    )
    async def test_success_rejects_amount_or_currency_mismatch_without_confirmation(
        self, db, monkeypatch, amount, currency
    ):
        _vendor, _customer, _variant, order = await _make_order(db)
        payment = await _add_payment(
            db,
            order,
            status=PaymentStatus.PROCESSING,
            provider_payment_id="cs_1",
        )
        gateway = _FakeGateway(
            complete_result=ChargeResult(
                success=True,
                provider_payment_id="cs_1",
                amount_charged=amount,
                currency=currency,
                payment_status=PaymentStatus.SUCCEEDED,
                raw_response={"verified": True},
                confirm_order=True,
            )
        )
        _use_gateway(monkeypatch, gateway)

        with pytest.raises(PaymentException, match="amount or currency"):
            await PaymentService(db).complete_payment(
                order, PaymentProvider.STRIPE, "cs_1"
            )

        await db.refresh(payment)
        assert payment.status == PaymentStatus.PROCESSING
        assert payment.amount == order.total_amount
        refreshed = await _fresh_order(db, order.id)
        assert refreshed.status == OrderStatus.PENDING

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "result_status", [PaymentStatus.PENDING, PaymentStatus.FAILED]
    )
    async def test_pending_or_failed_result_preserves_amount_and_currency(
        self, db, monkeypatch, result_status
    ):
        _vendor, _customer, _variant, order = await _make_order(db)
        payment = await _add_payment(
            db,
            order,
            status=PaymentStatus.PROCESSING,
            provider_payment_id="cs_1",
            gateway_data={"attempt": 1},
        )
        gateway = _FakeGateway(
            complete_result=ChargeResult(
                success=False,
                provider_payment_id="cs_1",
                amount_charged=Decimal("999.99"),
                currency="EUR",
                payment_status=result_status,
                raw_response={"provider_status": result_status.value},
                confirm_order=result_status == PaymentStatus.SUCCEEDED,
            )
        )
        _use_gateway(monkeypatch, gateway)

        returned = await PaymentService(db).complete_payment(
            order, PaymentProvider.STRIPE, "cs_1"
        )

        assert returned.status == result_status
        assert returned.amount == payment.amount
        assert returned.currency == "USD"
        assert returned.gateway_data == {
            "attempt": 1,
            "provider_status": result_status.value,
        }
        refreshed = await _fresh_order(db, order.id)
        assert refreshed.status == OrderStatus.PENDING


class TestRefundPaymentIntegrity:
    @pytest.mark.asyncio
    async def test_guards_status_reference_currency_and_amount(self, db, monkeypatch):
        _vendor, _customer, _variant, order = await _make_order(db)
        gateway = _FakeGateway()
        _use_gateway(monkeypatch, gateway)
        service = PaymentService(db)

        pending = await _add_payment(db, order, status=PaymentStatus.PENDING)
        with pytest.raises(PaymentException, match="cannot be refunded"):
            await service.refund_payment(pending, Decimal("1.00"))

        await db.refresh(pending)
        pending.status = PaymentStatus.SUCCEEDED
        pending.provider_payment_id = None
        await db.flush()
        with pytest.raises(PaymentException, match="reference is missing"):
            await service.refund_payment(pending, Decimal("1.00"))

        await db.refresh(pending)
        pending.provider_payment_id = "cs_ref"
        await db.flush()
        with pytest.raises(ValidationException, match="currency does not match"):
            await service.refund_payment(
                pending, Decimal("1.00"), currency="EUR"
            )
        with pytest.raises(ValidationException, match="greater than zero"):
            await service.refund_payment(pending, Decimal("0.00"))
        with pytest.raises(ValidationException, match="exceeds the refundable"):
            await service.refund_payment(pending, order.total_amount + Decimal("1.00"))
        with pytest.raises(ValidationException, match="idempotency_key"):
            await service.refund_payment(
                pending, Decimal("1.00"), idempotency_key="bad key"
            )
        assert gateway.refund_requests == []

    @pytest.mark.asyncio
    async def test_stripe_partial_then_full_refund_updates_payment_and_order(
        self, db, monkeypatch
    ):
        _vendor, _customer, _variant, order = await _make_order(db)
        payment = await _add_payment(
            db,
            order,
            provider=PaymentProvider.STRIPE,
            status=PaymentStatus.SUCCEEDED,
            provider_payment_id="cs_ref",
            amount=Decimal("20.00"),
        )
        await OrderService(db).confirm_order(order.id)
        order = await _fresh_order(db, order.id)
        gateway = _FakeGateway()
        _use_gateway(monkeypatch, gateway)
        service = PaymentService(db)

        partial = await service.refund_payment(
            payment,
            Decimal("5.00"),
            currency="usd",
            idempotency_key=" refund-key-1 ",
            performed_by=None,
        )
        assert partial.status == PaymentStatus.PARTIALLY_REFUNDED
        assert partial.refunded_amount == Decimal("5.00")
        first_request = gateway.refund_requests[0]
        assert first_request.provider_payment_id == "cs_ref"
        assert first_request.amount == Decimal("5.00")
        assert first_request.currency == "USD"
        assert first_request.idempotency_key == "refund-key-1"
        partial_order = await _fresh_order(db, order.id)
        assert partial_order.status == OrderStatus.CONFIRMED
        assert partial_order.payment.status == PaymentStatus.PARTIALLY_REFUNDED
        assert all(
            fulfillment.payment_status == PaymentStatus.PARTIALLY_REFUNDED
            for fulfillment in partial_order.fulfillments
        )

        # Invalid key syntax is rejected by the API contract, but direct service
        # callers without a key get a stable derived idempotency key.
        full = await service.refund_payment(partial)
        assert full.status == PaymentStatus.REFUNDED
        assert full.refunded_amount == Decimal("20.00")
        second_request = gateway.refund_requests[1]
        assert second_request.amount == Decimal("15.00")
        assert second_request.currency == "USD"
        assert second_request.idempotency_key.startswith("rf-")
        full_order = await _fresh_order(db, order.id)
        assert full_order.status == OrderStatus.REFUNDED
        assert full_order.payment.status == PaymentStatus.REFUNDED
        assert all(
            fulfillment.status == OrderStatus.REFUNDED
            and fulfillment.payment_status == PaymentStatus.REFUNDED
            for fulfillment in full_order.fulfillments
        )

        with pytest.raises(PaymentException, match="cannot be refunded"):
            await service.refund_payment(full, Decimal("1.00"))

    @pytest.mark.asyncio
    async def test_paypal_uses_capture_reference_currency_and_idempotency_key(
        self, db, monkeypatch
    ):
        _vendor, _customer, _variant, order = await _make_order(db)
        payment = await _add_payment(
            db,
            order,
            provider=PaymentProvider.PAYPAL,
            status=PaymentStatus.SUCCEEDED,
            provider_payment_id="ORDER-1",
            amount=Decimal("30.00"),
            gateway_data={"paypal_capture_id": "CAPTURE-1"},
        )
        gateway = _FakeGateway()
        _use_gateway(monkeypatch, gateway)

        refunded = await PaymentService(db).refund_payment(
            payment,
            Decimal("3.50"),
            currency="USD",
            idempotency_key="refund-pp-1",
        )

        assert refunded.status == PaymentStatus.PARTIALLY_REFUNDED
        assert refunded.refunded_amount == Decimal("3.50")
        request = gateway.refund_requests[0]
        assert request.provider_payment_id == "CAPTURE-1"
        assert request.amount == Decimal("3.50")
        assert request.currency == "USD"
        assert request.idempotency_key == "refund-pp-1"

    @pytest.mark.asyncio
    async def test_refund_gateway_failure_and_mismatch_leave_payment_unchanged(
        self, db, monkeypatch
    ):
        _vendor, _customer, _variant, order = await _make_order(db)
        gateway = _FakeGateway(
            refund_result=ChargeResult(
                success=False,
                provider_payment_id=None,
                amount_charged=Decimal("0.00"),
                currency="USD",
                payment_status=PaymentStatus.FAILED,
                error_message="Gateway declined refund",
            )
        )
        _use_gateway(monkeypatch, gateway)
        payment = await _add_payment(
            db,
            order,
            status=PaymentStatus.SUCCEEDED,
            provider_payment_id="cs_ref",
        )
        with pytest.raises(PaymentException, match="Gateway declined refund"):
            await PaymentService(db).refund_payment(payment, Decimal("1.00"))
        await db.refresh(payment)
        assert payment.status == PaymentStatus.SUCCEEDED
        assert payment.refunded_amount == Decimal("0.00")

        gateway.refund_result = ChargeResult(
            success=True,
            provider_payment_id="re_1",
            amount_charged=Decimal("9.00"),
            currency="USD",
            payment_status=PaymentStatus.REFUNDED,
            raw_response={"status": "succeeded"},
        )
        with pytest.raises(PaymentException, match="Refund amount or currency"):
            await PaymentService(db).refund_payment(payment, Decimal("1.00"))
        await db.refresh(payment)
        assert payment.status == PaymentStatus.SUCCEEDED
        assert payment.refunded_amount == Decimal("0.00")


class TestPaymentWebhookIntegrity:
    @staticmethod
    async def _seed_order_payment(
        db,
        *,
        provider: PaymentProvider,
        provider_payment_id: str,
        status: PaymentStatus = PaymentStatus.PENDING,
        order_status: OrderStatus = OrderStatus.PENDING,
    ):
        _vendor, _customer, _variant, order = await _make_order(db)
        order.status = order_status
        await db.flush()
        payment = await _add_payment(
            db,
            order,
            provider=provider,
            status=status,
            provider_payment_id=provider_payment_id,
        )
        return order, payment

    @staticmethod
    async def _webhook_rows(db):
        db.expire_all()
        return list((await db.execute(select(PaymentWebhookEvent))).scalars().all())

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "order_status",
        [OrderStatus.CANCELLED, OrderStatus.REFUNDED],
    )
    async def test_stripe_terminal_order_event_is_claimed_and_ignored(
        self, db, monkeypatch, order_status
    ):
        reference = f"cs_test_{uuid.uuid4().hex[:10]}"
        _order, payment = await self._seed_order_payment(
            db,
            provider=PaymentProvider.STRIPE,
            provider_payment_id=reference,
            order_status=order_status,
        )
        event = {
            "id": f"evt_{uuid.uuid4().hex[:10]}",
            "type": "checkout.session.completed",
            "data": {"object": {"id": reference}},
        }
        gateway = _FakeGateway(event=event)
        _use_gateway(monkeypatch, gateway)
        payload = json.dumps(event).encode()

        first = await PaymentService(db).handle_webhook("stripe", payload, "sig")
        assert first == {
            "received": True,
            "event_type": "checkout.session.completed",
            "ignored": True,
        }
        assert gateway.complete_requests == []
        await db.refresh(payment)
        assert payment.status == PaymentStatus.PENDING

        replay = await PaymentService(db).handle_webhook("stripe", payload, "sig")
        assert replay == {
            "received": True,
            "event_type": "checkout.session.completed",
            "duplicate": True,
        }
        assert len(await self._webhook_rows(db)) == 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "payment_status",
        [
            PaymentStatus.SUCCEEDED,
            PaymentStatus.PARTIALLY_REFUNDED,
            PaymentStatus.REFUNDED,
        ],
    )
    async def test_stripe_failure_events_never_downgrade_paid_or_refunded_payments(
        self, db, monkeypatch, payment_status
    ):
        reference = f"cs_test_{uuid.uuid4().hex[:10]}"
        _order, payment = await self._seed_order_payment(
            db,
            provider=PaymentProvider.STRIPE,
            provider_payment_id=reference,
            status=payment_status,
            order_status=OrderStatus.CONFIRMED,
        )
        event = {
            "id": f"evt_{uuid.uuid4().hex[:10]}",
            "type": "checkout.session.expired",
            "data": {"object": {"id": reference}},
        }
        gateway = _FakeGateway(event=event)
        _use_gateway(monkeypatch, gateway)

        response = await PaymentService(db).handle_webhook(
            "stripe", b"payload", "sig"
        )
        assert response == {
            "received": True,
            "event_type": "checkout.session.expired",
        }
        await db.refresh(payment)
        assert payment.status == payment_status
        assert "stripe_event" not in payment.gateway_data

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "initial_status", [PaymentStatus.PENDING, PaymentStatus.PROCESSING]
    )
    async def test_stripe_failure_events_mark_pending_or_processing_failed(
        self, db, monkeypatch, initial_status
    ):
        reference = f"cs_test_{uuid.uuid4().hex[:10]}"
        _order, payment = await self._seed_order_payment(
            db,
            provider=PaymentProvider.STRIPE,
            provider_payment_id=reference,
            status=initial_status,
        )
        event = {
            "id": f"evt_{uuid.uuid4().hex[:10]}",
            "type": "checkout.session.async_payment_failed",
            "data": {"object": {"id": reference}},
        }
        _use_gateway(monkeypatch, _FakeGateway(event=event))

        response = await PaymentService(db).handle_webhook(
            "stripe", b"payload", "sig"
        )
        assert response == {
            "received": True,
            "event_type": "checkout.session.async_payment_failed",
        }
        await db.refresh(payment)
        assert payment.status == PaymentStatus.FAILED
        assert payment.gateway_data["stripe_event"] == (
            "checkout.session.async_payment_failed"
        )

    @pytest.mark.asyncio
    async def test_stripe_terminal_payment_ignores_async_success_event(
        self, db, monkeypatch
    ):
        reference = f"cs_test_{uuid.uuid4().hex[:10]}"
        _order, payment = await self._seed_order_payment(
            db,
            provider=PaymentProvider.STRIPE,
            provider_payment_id=reference,
            status=PaymentStatus.PARTIALLY_REFUNDED,
            order_status=OrderStatus.CONFIRMED,
        )
        event = {
            "id": f"evt_{uuid.uuid4().hex[:10]}",
            "type": "checkout.session.async_payment_succeeded",
            "data": {"object": {"id": reference}},
        }
        gateway = _FakeGateway(event=event)
        _use_gateway(monkeypatch, gateway)

        response = await PaymentService(db).handle_webhook(
            "stripe", b"payload", "sig"
        )
        assert response["ignored"] is True
        assert gateway.complete_requests == []
        await db.refresh(payment)
        assert payment.status == PaymentStatus.PARTIALLY_REFUNDED

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("order_status", "payment_status"),
        [
            (OrderStatus.CANCELLED, PaymentStatus.PENDING),
            (OrderStatus.REFUNDED, PaymentStatus.SUCCEEDED),
            (OrderStatus.CONFIRMED, PaymentStatus.REFUNDED),
        ],
    )
    async def test_aba_terminal_order_or_refunded_payment_is_claimed_and_ignored(
        self, db, monkeypatch, order_status, payment_status
    ):
        tran_id = f"ABA{uuid.uuid4().hex[:10]}"
        _order, payment = await self._seed_order_payment(
            db,
            provider=PaymentProvider.ABA_PAYWAY,
            provider_payment_id=tran_id,
            status=payment_status,
            order_status=order_status,
        )
        event = {"tran_id": tran_id, "status": "0"}
        gateway = _FakeGateway(event=event)
        _use_gateway(monkeypatch, gateway)
        payload = json.dumps(event).encode()

        first = await PaymentService(db).handle_webhook(
            "aba_payway", payload, "sig"
        )
        assert first == {"received": True, "tran_id": tran_id, "ignored": True}
        assert gateway.complete_requests == []
        rows = await self._webhook_rows(db)
        assert len(rows) == 1
        assert rows[0].event_id == tran_id

        replay = await PaymentService(db).handle_webhook(
            "aba_payway", payload, "sig"
        )
        assert replay == {
            "received": True,
            "tran_id": tran_id,
            "duplicate": True,
        }
        await db.refresh(payment)
        assert payment.status == payment_status

    @pytest.mark.asyncio
    async def test_aba_nonzero_status_uses_composite_claim_key(self, db, monkeypatch):
        tran_id = f"ABA{uuid.uuid4().hex[:10]}"
        _order, _payment = await self._seed_order_payment(
            db,
            provider=PaymentProvider.ABA_PAYWAY,
            provider_payment_id=tran_id,
        )
        event = {"tran_id": tran_id, "status": "1"}
        gateway = _FakeGateway(
            event=event,
            complete_result=lambda request: ChargeResult(
                success=False,
                provider_payment_id=request.provider_payment_id,
                amount_charged=request.amount,
                currency=request.currency,
                payment_status=PaymentStatus.PENDING,
                raw_response={"aba_status": {"code": "1"}},
            ),
        )
        _use_gateway(monkeypatch, gateway)
        payload = json.dumps(event).encode()

        first = await PaymentService(db).handle_webhook(
            "aba_payway", payload, "sig"
        )
        assert first == {"received": True, "tran_id": tran_id}
        rows = await self._webhook_rows(db)
        assert len(rows) == 1
        assert rows[0].event_id == f"{tran_id}:1"
        assert rows[0].event_type == "1"

        replay = await PaymentService(db).handle_webhook(
            "aba_payway", payload, "sig"
        )
        assert replay["duplicate"] is True
        assert len(gateway.complete_requests) == 1
