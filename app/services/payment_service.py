"""Payment gateway abstraction and payment orchestration."""

from __future__ import annotations

import abc
import asyncio
import logging
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.settings import settings
from app.core.exceptions.http import PaymentException, ValidationException
from app.models.enums.order import OrderStatus
from app.models.enums.payment import PaymentProvider, PaymentStatus
from app.models.orders.order import Order
from app.models.payments.payment import Payment
from app.repositories.order_repository import OrderRepository
from app.repositories.payment_repository import PaymentRepository
from app.services.common import money

try:
    import stripe  # type: ignore
except ImportError:  # pragma: no cover - depends on optional runtime package
    stripe = None

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChargeRequest:
    order_id: UUID
    amount: Decimal
    currency: str
    description: str
    customer_email: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    payment_method_token: str | None = None


@dataclass(frozen=True)
class ChargeResult:
    success: bool
    provider_payment_id: str | None
    amount_charged: Decimal
    currency: str
    payment_status: PaymentStatus
    raw_response: dict[str, Any] = field(default_factory=dict)
    error_message: str | None = None
    confirm_order: bool = True


@dataclass(frozen=True)
class RefundRequest:
    provider_payment_id: str
    amount: Decimal | None = None
    reason: str = "requested_by_customer"


class PaymentGateway(abc.ABC):
    @abc.abstractmethod
    async def charge(self, request: ChargeRequest) -> ChargeResult:
        """Initiate or register a payment."""

    @abc.abstractmethod
    async def refund(self, request: RefundRequest) -> ChargeResult:
        """Issue a full or partial refund."""

    @abc.abstractmethod
    async def verify_webhook(self, payload: bytes, signature: str) -> dict:
        """Verify and parse an incoming webhook."""


class StripeGateway(PaymentGateway):
    def __init__(self) -> None:
        if stripe is None:
            raise PaymentException(
                "Stripe support is unavailable because the stripe package is not installed"
            )
        stripe.api_key = getattr(settings, "STRIPE_SECRET_KEY", None)

    async def charge(self, request: ChargeRequest) -> ChargeResult:
        if not request.payment_method_token:
            raise PaymentException("A Stripe payment method token is required")

        def _create_intent():
            return stripe.PaymentIntent.create(
                amount=int(money(request.amount) * 100),
                currency=request.currency.lower(),
                payment_method=request.payment_method_token,
                confirm=True,
                description=request.description,
                receipt_email=request.customer_email,
                metadata={
                    "order_id": str(request.order_id),
                    **request.metadata,
                },
                automatic_payment_methods={
                    "enabled": True,
                    "allow_redirects": "never",
                },
            )

        try:
            intent = await asyncio.to_thread(_create_intent)
        except Exception as exc:
            logger.exception("Stripe charge failed")
            message = getattr(exc, "user_message", None) or str(exc)
            raise PaymentException(f"Stripe payment failed: {message}") from exc

        status = str(intent.status)
        succeeded = status in {"succeeded", "requires_capture"}
        return ChargeResult(
            success=succeeded,
            provider_payment_id=str(intent.id),
            amount_charged=Decimal(str(intent.amount)) / Decimal("100"),
            currency=str(intent.currency).upper(),
            payment_status=(
                PaymentStatus.SUCCEEDED if succeeded else PaymentStatus.FAILED
            ),
            raw_response=dict(intent),
            error_message=None if succeeded else f"Stripe returned status '{status}'",
        )

    async def refund(self, request: RefundRequest) -> ChargeResult:
        def _create_refund():
            params: dict[str, Any] = {
                "payment_intent": request.provider_payment_id,
                "reason": request.reason,
            }
            if request.amount is not None:
                params["amount"] = int(money(request.amount) * 100)
            return stripe.Refund.create(**params)

        try:
            refund = await asyncio.to_thread(_create_refund)
        except Exception as exc:
            logger.exception("Stripe refund failed")
            message = getattr(exc, "user_message", None) or str(exc)
            raise PaymentException(f"Stripe refund failed: {message}") from exc

        succeeded = str(refund.status) == "succeeded"
        return ChargeResult(
            success=succeeded,
            provider_payment_id=str(refund.id),
            amount_charged=Decimal(str(refund.amount)) / Decimal("100"),
            currency=str(refund.currency).upper(),
            payment_status=(
                PaymentStatus.REFUNDED if succeeded else PaymentStatus.FAILED
            ),
            raw_response=dict(refund),
            error_message=None if succeeded else "Stripe refund was not completed",
            confirm_order=False,
        )

    async def verify_webhook(self, payload: bytes, signature: str) -> dict:
        secret = getattr(settings, "STRIPE_WEBHOOK_SECRET", None)
        try:
            event = await asyncio.to_thread(
                stripe.Webhook.construct_event,
                payload,
                signature,
                secret,
            )
        except Exception as exc:
            raise PaymentException("Invalid Stripe webhook signature") from exc
        return dict(event)


class CashOnDeliveryGateway(PaymentGateway):
    """Register an offline COD payment while confirming the order."""

    async def charge(self, request: ChargeRequest) -> ChargeResult:
        reference = f"cod_{request.order_id.hex}"
        return ChargeResult(
            success=True,
            provider_payment_id=reference,
            amount_charged=request.amount,
            currency=request.currency.upper(),
            payment_status=PaymentStatus.PENDING,
            raw_response={"mode": "cash_on_delivery"},
            confirm_order=True,
        )

    async def refund(self, request: RefundRequest) -> ChargeResult:
        raise PaymentException("Cash-on-delivery payments cannot be refunded online")

    async def verify_webhook(self, payload: bytes, signature: str) -> dict:
        raise PaymentException("Cash on delivery does not support webhooks")


class UnsupportedGateway(PaymentGateway):
    def __init__(self, provider: PaymentProvider) -> None:
        self._provider = provider

    async def charge(self, request: ChargeRequest) -> ChargeResult:
        raise PaymentException(
            f"{self._provider.value} gateway is not implemented yet"
        )

    async def refund(self, request: RefundRequest) -> ChargeResult:
        raise PaymentException(
            f"{self._provider.value} refund support is not implemented yet"
        )

    async def verify_webhook(self, payload: bytes, signature: str) -> dict:
        raise PaymentException(
            f"{self._provider.value} webhook support is not implemented yet"
        )


def _normalize_provider(provider: str | PaymentProvider) -> PaymentProvider:
    try:
        return (
            provider
            if isinstance(provider, PaymentProvider)
            else PaymentProvider(str(provider))
        )
    except ValueError as exc:
        raise PaymentException(
            f"Unsupported payment provider: '{provider}'"
        ) from exc


def get_gateway(provider: str | PaymentProvider) -> PaymentGateway:
    normalized = _normalize_provider(provider)
    if normalized == PaymentProvider.STRIPE:
        return StripeGateway()
    if normalized == PaymentProvider.COD:
        return CashOnDeliveryGateway()
    return UnsupportedGateway(normalized)


class PaymentService:
    """Create payment records, invoke gateways, confirm orders, and refund."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._payments = PaymentRepository(db)
        self._orders = OrderRepository(db)

    async def process_payment(
        self,
        order: Order,
        provider: str | PaymentProvider,
        payment_method_token: str | None = None,
        *,
        customer_email: str | None = None,
    ) -> Payment:
        if order.status not in {OrderStatus.PENDING, OrderStatus.CONFIRMED}:
            raise PaymentException(
                f"Order in '{order.status}' status cannot be paid"
            )

        normalized = _normalize_provider(provider)
        existing = await self._payments.get_by_order_id(
            order.id,
            for_update=True,
        )
        if existing is not None and existing.status == PaymentStatus.SUCCEEDED:
            raise PaymentException("This order has already been paid")

        payment = existing or await self._payments.create(
            order_id=order.id,
            provider=normalized,
            amount=order.total_amount,
            currency="USD",
            status=PaymentStatus.PENDING,
            refunded_amount=Decimal("0.00"),
            refresh=False,
        )
        if existing is not None:
            payment = await self._payments.update(
                payment,
                provider=normalized,
                amount=order.total_amount,
                status=PaymentStatus.PROCESSING,
                refresh=False,
            )

        gateway = get_gateway(normalized)
        result = await gateway.charge(
            ChargeRequest(
                order_id=order.id,
                amount=order.total_amount,
                currency=payment.currency,
                description=f"Order {order.order_number}",
                customer_email=customer_email,
                payment_method_token=payment_method_token,
                metadata={"order_number": order.order_number},
            )
        )

        payment = await self._payments.update(
            payment,
            provider_payment_id=result.provider_payment_id,
            amount=money(result.amount_charged),
            currency=result.currency.upper(),
            status=result.payment_status,
            gateway_data=result.raw_response,
            refresh=False,
        )

        if not result.success:
            raise PaymentException(
                result.error_message or "Payment failed",
                details={"provider_payment_id": result.provider_payment_id},
            )

        if result.confirm_order and order.status == OrderStatus.PENDING:
            from app.services.order_service import OrderService

            await OrderService(self._db).confirm_order(order.id)

        logger.info(
            "Payment processed for order %s using %s",
            order.id,
            normalized.value,
        )
        return payment

    async def refund_payment(
        self,
        payment: Payment,
        amount: Decimal | None = None,
    ) -> Payment:
        payment = (
            await self._payments.get_by_order_id(
                payment.order_id,
                for_update=True,
            )
            or payment
        )
        if payment.status not in {
            PaymentStatus.SUCCEEDED,
            PaymentStatus.PARTIALLY_REFUNDED,
        }:
            raise PaymentException(
                f"Payment in '{payment.status}' status cannot be refunded"
            )
        if not payment.provider_payment_id:
            raise PaymentException("Payment provider reference is missing")

        remaining = payment.amount - payment.refunded_amount
        refund_amount = remaining if amount is None else money(amount)
        if refund_amount <= 0:
            raise ValidationException("Refund amount must be greater than zero")
        if refund_amount > remaining:
            raise ValidationException("Refund amount exceeds the refundable balance")

        result = await get_gateway(payment.provider).refund(
            RefundRequest(
                provider_payment_id=payment.provider_payment_id,
                amount=refund_amount,
            )
        )
        if not result.success:
            raise PaymentException(result.error_message or "Refund failed")

        new_refunded_amount = money(
            payment.refunded_amount + refund_amount
        )
        new_status = (
            PaymentStatus.REFUNDED
            if new_refunded_amount >= payment.amount
            else PaymentStatus.PARTIALLY_REFUNDED
        )
        payment = await self._payments.update(
            payment,
            refunded_amount=new_refunded_amount,
            status=new_status,
            refresh=False,
        )

        order = payment.order
        if new_status == PaymentStatus.REFUNDED and order is not None:
            await self._orders.update(
                order,
                status=OrderStatus.REFUNDED,
                refresh=False,
            )
        return payment

    async def handle_webhook(
        self,
        provider: str | PaymentProvider,
        payload: bytes,
        signature: str,
    ) -> dict:
        event = await get_gateway(provider).verify_webhook(payload, signature)
        return {
            "received": True,
            "event_type": event.get("type"),
            "event": event,
        }
