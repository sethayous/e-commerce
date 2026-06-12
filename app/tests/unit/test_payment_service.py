"""
Unit tests for the payment gateway abstraction layer.

Tests the gateway factory, Stripe error mapping, and PaymentService orchestration.
Stripe API calls are fully mocked — no real network requests.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.exceptions.http import PaymentException
from app.services.payment_service import (
    ABAPayWayGateway,
    ChargeRequest,
    ChargeResult,
    PayPalGateway,
    RefundRequest,
    StripeGateway,
    get_gateway,
)
from app.models import PaymentProvider


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def charge_request():
    return ChargeRequest(
        order_id=uuid.uuid4(),
        amount=Decimal("99.99"),
        currency="USD",
        description="Order EC-20250101-ABC123",
        customer_email="customer@test.com",
        payment_method_token="pm_test_visa",
    )


@pytest.fixture
def refund_request():
    return RefundRequest(
        provider_payment_id="pi_test_abc123",
        amount=Decimal("49.99"),
        reason="requested_by_customer",
    )


# ══════════════════════════════════════════════════════════════════════════════
# Gateway factory
# ══════════════════════════════════════════════════════════════════════════════

class TestGatewayFactory:
    def test_get_stripe_gateway(self):
        gateway = get_gateway(PaymentProvider.STRIPE)
        assert isinstance(gateway, StripeGateway)

    def test_get_paypal_gateway(self):
        gateway = get_gateway(PaymentProvider.PAYPAL)
        assert isinstance(gateway, PayPalGateway)

    def test_get_aba_payway_gateway(self):
        gateway = get_gateway(PaymentProvider.ABA_PAYWAY)
        assert isinstance(gateway, ABAPayWayGateway)

    def test_unknown_provider_raises_payment_exception(self):
        with pytest.raises(PaymentException) as exc_info:
            get_gateway("bitcoin")
        assert "Unsupported payment provider" in str(exc_info.value.detail["message"])
        assert "bitcoin" in str(exc_info.value.detail["message"])

    def test_all_supported_providers_are_registered(self):
        for provider in [PaymentProvider.STRIPE, PaymentProvider.PAYPAL, PaymentProvider.ABA_PAYWAY]:
            gateway = get_gateway(provider)
            assert gateway is not None


# ══════════════════════════════════════════════════════════════════════════════
# Stripe gateway
# ══════════════════════════════════════════════════════════════════════════════

class TestStripeGateway:
    @patch("app.services.payment_service.stripe.PaymentIntent")
    @pytest.mark.asyncio
    async def test_successful_charge(self, mock_intent_cls, charge_request):
        """A succeeded PaymentIntent should return ChargeResult with success=True."""
        mock_intent = MagicMock()
        mock_intent.id = "pi_test_success"
        mock_intent.status = "succeeded"
        mock_intent.amount = 9999          # cents
        mock_intent.currency = "usd"
        mock_intent_cls.create.return_value = mock_intent

        gateway = StripeGateway()
        result = await gateway.charge(charge_request)

        assert result.success is True
        assert result.provider_payment_id == "pi_test_success"
        assert result.amount_charged == Decimal("99.99")
        assert result.currency == "USD"

    @patch("app.services.payment_service.stripe.PaymentIntent")
    @pytest.mark.asyncio
    async def test_failed_charge_status(self, mock_intent_cls, charge_request):
        """A payment_failed status should return ChargeResult with success=False."""
        mock_intent = MagicMock()
        mock_intent.id = "pi_test_failed"
        mock_intent.status = "payment_failed"
        mock_intent.amount = 9999
        mock_intent.currency = "usd"
        mock_intent_cls.create.return_value = mock_intent

        gateway = StripeGateway()
        result = await gateway.charge(charge_request)

        assert result.success is False

    @patch("app.services.payment_service.stripe.PaymentIntent")
    @pytest.mark.asyncio
    async def test_card_declined_raises_payment_exception(self, mock_intent_cls, charge_request):
        """stripe.CardError should be converted to PaymentException."""
        import stripe as stripe_module

        card_error = stripe_module.CardError(
            message="Your card was declined.",
            param="card",
            code="card_declined",
            http_body="{}",
            http_status=402,
            json_body={"error": {"code": "card_declined"}},
        )
        mock_intent_cls.create.side_effect = card_error

        gateway = StripeGateway()
        with pytest.raises(PaymentException) as exc_info:
            await gateway.charge(charge_request)
        assert "declined" in exc_info.value.detail["message"].lower()

    @patch("app.services.payment_service.stripe.Refund")
    @pytest.mark.asyncio
    async def test_partial_refund(self, mock_refund_cls, refund_request):
        """Partial refunds should return the refunded amount."""
        mock_refund = MagicMock()
        mock_refund.id = "re_test_partial"
        mock_refund.status = "succeeded"
        mock_refund.amount = 4999     # $49.99 in cents
        mock_refund.currency = "usd"
        mock_refund_cls.create.return_value = mock_refund

        gateway = StripeGateway()
        result = await gateway.refund(refund_request)

        assert result.success is True
        assert result.amount_charged == Decimal("49.99")

    @patch("app.services.payment_service.stripe.Refund")
    @pytest.mark.asyncio
    async def test_full_refund_no_amount(self, mock_refund_cls):
        """Refund with amount=None should be treated as a full refund."""
        mock_refund = MagicMock()
        mock_refund.id = "re_test_full"
        mock_refund.status = "succeeded"
        mock_refund.amount = 9999
        mock_refund.currency = "usd"
        mock_refund_cls.create.return_value = mock_refund

        gateway = StripeGateway()
        result = await gateway.refund(
            RefundRequest(provider_payment_id="pi_test_abc", amount=None)
        )

        assert result.success is True
        # Verify no 'amount' key was sent (full refund)
        call_kwargs = mock_refund_cls.create.call_args.kwargs
        assert "amount" not in call_kwargs

    @patch("app.services.payment_service.stripe.Webhook")
    def test_valid_webhook_signature(self, mock_webhook_cls):
        """Valid webhook should be parsed without raising."""
        mock_event = {"type": "payment_intent.succeeded", "id": "evt_test_123"}
        mock_webhook_cls.construct_event.return_value = mock_event

        gateway = StripeGateway()
        # Using asyncio.run since we're in a sync test
        import asyncio
        result = asyncio.run(gateway.verify_webhook(b'{"payload": true}', "stripe_sig_abc"))
        assert result["type"] == "payment_intent.succeeded"

    @patch("app.services.payment_service.stripe.Webhook")
    def test_invalid_webhook_signature_raises(self, mock_webhook_cls):
        """Invalid signature should raise PaymentException."""
        import stripe as stripe_module
        mock_webhook_cls.construct_event.side_effect = stripe_module.SignatureVerificationError(
            "Invalid signature", "bad_sig"
        )
        gateway = StripeGateway()
        import asyncio
        with pytest.raises(PaymentException) as exc_info:
            asyncio.run(gateway.verify_webhook(b"payload", "bad_sig"))
        assert "signature" in exc_info.value.detail["message"].lower()


# ══════════════════════════════════════════════════════════════════════════════
# Stub gateways (not yet implemented)
# ══════════════════════════════════════════════════════════════════════════════

class TestPayPalGateway:
    @pytest.mark.asyncio
    async def test_charge_raises_not_implemented(self, charge_request):
        gateway = PayPalGateway()
        with pytest.raises(NotImplementedError):
            await gateway.charge(charge_request)

    @pytest.mark.asyncio
    async def test_refund_raises_not_implemented(self, refund_request):
        gateway = PayPalGateway()
        with pytest.raises(NotImplementedError):
            await gateway.refund(refund_request)


class TestABAPayWayGateway:
    @pytest.mark.asyncio
    async def test_charge_raises_not_implemented(self, charge_request):
        gateway = ABAPayWayGateway()
        with pytest.raises(NotImplementedError):
            await gateway.charge(charge_request)


# ══════════════════════════════════════════════════════════════════════════════
# ChargeRequest value object
# ══════════════════════════════════════════════════════════════════════════════

class TestChargeRequest:
    def test_charge_request_is_immutable(self):
        req = ChargeRequest(
            order_id=uuid.uuid4(),
            amount=Decimal("50.00"),
            currency="USD",
            description="Test",
            customer_email="t@t.com",
        )
        with pytest.raises((AttributeError, TypeError)):
            req.amount = Decimal("100.00")   # type: ignore

    def test_charge_request_with_optional_token(self):
        req = ChargeRequest(
            order_id=uuid.uuid4(),
            amount=Decimal("25.00"),
            currency="KHR",
            description="KHQR Test",
            customer_email="kh@test.com",
        )
        assert req.payment_method_token is None
        assert req.metadata == {}
