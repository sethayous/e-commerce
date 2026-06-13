"""
Payment abstraction layer.

Implements the Gateway pattern: a common PaymentGateway interface with
concrete implementations for each provider. The PaymentService selects
the correct gateway at runtime based on the provider name.

Adding a new payment provider:
  1. Create a class that extends PaymentGateway
  2. Implement the three abstract methods
  3. Register it in GATEWAY_REGISTRY

This design allows swapping / adding gateways without touching business logic.
"""

from __future__ import annotations

import abc
import logging
from dataclasses import dataclass, field
from decimal import Decimal
from uuid import UUID

import stripe
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.settings import settings
from app.core.exceptions.http import PaymentException
from app.models.enums.payment import PaymentProvider, PaymentStatus
from app.models.orders.order import Order
from app.models.payments.payment import Payment

logger = logging.getLogger(__name__)


# ── Value objects ─────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ChargeRequest:
    order_id: UUID
    amount: Decimal  # in the currency's major unit (USD dollars, not cents)
    currency: str  # ISO 4217: USD, EUR, KHR …
    description: str
    customer_email: str
    metadata: dict = field(default_factory=dict)
    payment_method_token: str | None = None  # e.g. Stripe PaymentMethod ID


@dataclass(frozen=True)
class ChargeResult:
    success: bool
    provider_payment_id: str
    amount_charged: Decimal
    currency: str
    status: str
    raw_response: dict = field(default_factory=dict)
    error_message: str | None = None


@dataclass(frozen=True)
class RefundRequest:
    provider_payment_id: str
    amount: Decimal | None = None  # None = full refund
    reason: str = "requested_by_customer"


# ── Abstract gateway ──────────────────────────────────────────────────────────


class PaymentGateway(abc.ABC):
    """Common interface every payment provider must implement."""

    @abc.abstractmethod
    async def charge(self, request: ChargeRequest) -> ChargeResult:
        """Initiate a payment charge."""
        ...

    @abc.abstractmethod
    async def refund(self, request: RefundRequest) -> ChargeResult:
        """Issue a full or partial refund."""
        ...

    @abc.abstractmethod
    async def verify_webhook(self, payload: bytes, signature: str) -> dict:
        """
        Verify and parse an incoming webhook event from the gateway.
        Raises PaymentException on invalid signature.
        Returns the parsed event dict.
        """
        ...


# ── Stripe implementation ────────────────────────────────────────────────────


class StripeGateway(PaymentGateway):
    def __init__(self) -> None:
        stripe.api_key = settings.STRIPE_SECRET_KEY

    async def charge(self, request: ChargeRequest) -> ChargeResult:
        try:
            amount_cents = int(request.amount * 100)
            intent = stripe.PaymentIntent.create(
                amount=amount_cents,
                currency=request.currency.lower(),
                payment_method=request.payment_method_token,
                confirm=True,
                description=request.description,
                receipt_email=request.customer_email,
                metadata={
                    "order_id": str(request.order_id),
                    **request.metadata,
                },
                automatic_payment_methods={"enabled": True, "allow_redirects": "never"},
            )
            success = intent.status in ("succeeded", "requires_capture")
            return ChargeResult(
                success=success,
                provider_payment_id=intent.id,
                amount_charged=Decimal(intent.amount) / 100,
                currency=intent.currency.upper(),
                status=intent.status,
                raw_response=dict(intent),
            )
        except stripe.CardError as exc:
            raise PaymentException(
                f"Card declined: {exc.user_message}",
                details={"code": exc.code, "decline_code": exc.decline_code},
            )
        except stripe.StripeError as exc:
            logger.error("Stripe error: %s", exc)
            raise PaymentException(f"Payment processing failed: {exc.user_message}")

    async def refund(self, request: RefundRequest) -> ChargeResult:
        try:
            params: dict = {
                "payment_intent": request.provider_payment_id,
                "reason": request.reason,
            }
            if request.amount is not None:
                params["amount"] = int(request.amount * 100)

            refund = stripe.Refund.create(**params)
            return ChargeResult(
                success=refund.status == "succeeded",
                provider_payment_id=refund.id,
                amount_charged=Decimal(refund.amount) / 100,
                currency=refund.currency.upper(),
                status=refund.status,
                raw_response=dict(refund),
            )
        except stripe.StripeError as exc:
            raise PaymentException(f"Refund failed: {exc.user_message}")

    async def verify_webhook(self, payload: bytes, signature: str) -> dict:
        try:
            event = stripe.Webhook.construct_event(
                payload, signature, settings.STRIPE_WEBHOOK_SECRET
            )
            return dict(event)
        except stripe.SignatureVerificationError:
            raise PaymentException("Invalid Stripe webhook signature")


# ── PayPal implementation (stub – integrate paypalrestsdk or paypalhttp) ─────


class PayPalGateway(PaymentGateway):
    async def charge(self, request: ChargeRequest) -> ChargeResult:
        # TODO: Implement PayPal Orders API v2
        # 1. Create order via PayPal API
        # 2. Capture the order after buyer approval
        raise NotImplementedError("PayPal gateway not yet implemented")

    async def refund(self, request: RefundRequest) -> ChargeResult:
        raise NotImplementedError("PayPal refund not yet implemented")

    async def verify_webhook(self, payload: bytes, signature: str) -> dict:
        raise NotImplementedError("PayPal webhook verification not yet implemented")


# ── ABA PayWay (Cambodia) ─────────────────────────────────────────────────────


class ABAPayWayGateway(PaymentGateway):
    """
    ABA PayWay integration for Cambodian market.
    Docs: https://www.payway.com.kh/developers

    Supports: KHQR, cards, ABA Pay
    """

    ABA_API_URL = "https://checkout.payway.com.kh/api/payment-gateway/v1"

    async def charge(self, request: ChargeRequest) -> ChargeResult:
        # TODO: Implement ABA PayWay charge
        # 1. Generate HMAC-SHA512 hash of transaction data
        # 2. POST to ABA PayWay checkout API
        # 3. Parse response and return ChargeResult
        raise NotImplementedError("ABA PayWay gateway not yet implemented")

    async def refund(self, request: RefundRequest) -> ChargeResult:
        raise NotImplementedError("ABA PayWay refund not yet implemented")

    async def verify_webhook(self, payload: bytes, signature: str) -> dict:
        # Verify using HMAC-SHA512 with ABA_PAYWAY_API_KEY
        raise NotImplementedError("ABA PayWay webhook verification not yet implemented")


# ── Gateway registry ──────────────────────────────────────────────────────────

GATEWAY_REGISTRY: dict[str, type[PaymentGateway]] = {
    PaymentProvider.STRIPE: StripeGateway,
    PaymentProvider.PAYPAL: PayPalGateway,
    PaymentProvider.ABA_PAYWAY: ABAPayWayGateway,
}


def get_gateway(provider: str) -> PaymentGateway:
    """Factory: returns the correct gateway instance for the given provider name."""
    gateway_cls = GATEWAY_REGISTRY.get(provider)
    if not gateway_cls:
        raise PaymentException(
            f"Unsupported payment provider: '{provider}'. "
            f"Supported: {list(GATEWAY_REGISTRY.keys())}"
        )
    return gateway_cls()


# ── Payment service ────────────────────────────────────────────────────────────


class PaymentService:
    """
    Orchestrates the full payment lifecycle:
      charge → persist → handle webhook → refund
    """

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def process_payment(
        self,
        order: Order,
        provider: str,
        payment_method_token: str | None = None,
    ) -> Payment:
        """
        Charge the customer and persist the payment record.
        Raises PaymentException on failure.
        """
        gateway = get_gateway(provider)

        charge_req = ChargeRequest(
            order_id=order.id,
            amount=order.total_amount,
            currency="USD",
            description=f"Order {order.order_number}",
            customer_email=order.user.email if hasattr(order, "user") else "",
            payment_method_token=payment_method_token,
            metadata={"order_number": order.order_number},
        )

        result = await gateway.charge(charge_req)

        payment = Payment(
            order_id=order.id,
            provider=provider,
            provider_payment_id=result.provider_payment_id,
            amount=result.amount_charged,
            currency=result.currency,
            status=PaymentStatus.SUCCEEDED if result.success else PaymentStatus.FAILED,
            gateway_data=result.raw_response,
        )
        self._db.add(payment)
        await self._db.flush()

        if not result.success:
            raise PaymentException(
                result.error_message or "Payment failed",
                details={"provider_payment_id": result.provider_payment_id},
            )

        # Update order status
        order.status = "confirmed"
        self._db.add(order)

        logger.info(
            "Payment succeeded",
            order_id=str(order.id),
            provider=provider,
            provider_payment_id=result.provider_payment_id,
            amount=str(result.amount_charged),
        )

        return payment

    async def refund_payment(
        self,
        payment: Payment,
        amount: Decimal | None = None,
    ) -> Payment:
        """Issue a full or partial refund."""
        gateway = get_gateway(payment.provider)

        refund_req = RefundRequest(
            provider_payment_id=payment.provider_payment_id,
            amount=amount,
        )
        await gateway.refund(refund_req)

        refunded = amount or payment.amount
        payment.refunded_amount += refunded
        payment.status = (
            PaymentStatus.REFUNDED
            if payment.refunded_amount >= payment.amount
            else PaymentStatus.PARTIALLY_REFUNDED
        )
        self._db.add(payment)
        await self._db.flush()

        return payment

    async def handle_webhook(
        self, provider: str, payload: bytes, signature: str
    ) -> dict:
        """
        Validate and process a gateway webhook event.
        Called from the payments webhook endpoint.
        """
        gateway = get_gateway(provider)
        event = await gateway.verify_webhook(payload, signature)

        # Dispatch Celery task for async processing (keeps webhook response fast)
        from app.workers.tasks import process_payment_webhook

        process_payment_webhook.delay(provider, event)

        return {"received": True, "event_type": event.get("type")}
