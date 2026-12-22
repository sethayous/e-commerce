"""Unit tests for hosted payment gateway adapters."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import uuid
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import SecretStr

from app.core.config.settings import settings
from app.core.exceptions.http import PaymentException
from app.models.enums.payment import PaymentProvider, PaymentStatus
from app.services.payment_service import (
    ABAPayWayGateway,
    CashOnDeliveryGateway,
    ChargeRequest,
    CompletionRequest,
    PayPalGateway,
    RefundRequest,
    StripeGateway,
    get_gateway,
)


@pytest.fixture(autouse=True)
def payment_settings(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "STRIPE_SECRET_KEY", SecretStr("sk_test_phsarkhmer"))
    monkeypatch.setattr(settings, "STRIPE_WEBHOOK_SECRET", SecretStr("whsec_test"))
    monkeypatch.setattr(settings, "PAYPAL_CLIENT_ID", "paypal-client")
    monkeypatch.setattr(settings, "PAYPAL_CLIENT_SECRET", SecretStr("paypal-secret"))
    monkeypatch.setattr(settings, "PAYPAL_MODE", "sandbox")
    monkeypatch.setattr(settings, "PAYPAL_API_BASE_URL", "")
    monkeypatch.setattr(settings, "ABA_PAYWAY_API_KEY", SecretStr("aba-secret"))
    monkeypatch.setattr(settings, "ABA_PAYWAY_MERCHANT_ID", "ec000001")
    monkeypatch.setattr(settings, "ABA_PAYWAY_MODE", "sandbox")
    monkeypatch.setattr(settings, "ABA_PAYWAY_BASE_URL", "")
    monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:3000")
    monkeypatch.setattr(settings, "BACKEND_URL", "http://localhost:8000")


@pytest.fixture
def charge_request() -> ChargeRequest:
    return ChargeRequest(
        order_id=uuid.uuid4(),
        amount=Decimal("99.99"),
        currency="USD",
        description="PhsarKhmer order PK-1001",
        customer_email="customer@example.com",
        metadata={
            "order_number": "PK-1001",
            "shipping_address": {
                "full_name": "Sok Dara",
                "phone": "012345678",
                "address_line1": "Phnom Penh",
                "city": "Phnom Penh",
                "country": "KH",
                "postal_code": "12000",
            },
            "items": [{"name": "Khmer Product", "quantity": 1, "price": 99.99}],
        },
    )


class TestGatewayFactory:
    def test_supported_gateways(self):
        assert isinstance(get_gateway(PaymentProvider.STRIPE), StripeGateway)
        assert isinstance(get_gateway(PaymentProvider.PAYPAL), PayPalGateway)
        assert isinstance(get_gateway(PaymentProvider.ABA_PAYWAY), ABAPayWayGateway)
        assert isinstance(get_gateway(PaymentProvider.COD), CashOnDeliveryGateway)

    def test_unknown_provider(self):
        with pytest.raises(PaymentException, match="Unsupported payment provider"):
            get_gateway("bitcoin")

    def test_gateways_default_to_sandbox_base_urls(self):
        assert PayPalGateway()._base_url == "https://api-m.sandbox.paypal.com"
        assert ABAPayWayGateway()._base_url == "https://checkout-sandbox.payway.com.kh"

    def test_gateways_derive_live_base_urls_from_mode(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(settings, "PAYPAL_MODE", "live")
        monkeypatch.setattr(settings, "ABA_PAYWAY_MODE", "live")

        assert PayPalGateway()._base_url == "https://api-m.paypal.com"
        assert ABAPayWayGateway()._base_url == "https://checkout.payway.com.kh"

    def test_gateways_allow_base_url_override(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(settings, "PAYPAL_API_BASE_URL", "https://proxy.test/paypal/")
        monkeypatch.setattr(settings, "ABA_PAYWAY_BASE_URL", "https://proxy.test/aba/")

        assert PayPalGateway()._base_url == "https://proxy.test/paypal"
        assert ABAPayWayGateway()._base_url == "https://proxy.test/aba"


class TestStripeGateway:
    @pytest.mark.asyncio
    async def test_creates_embedded_checkout_session(
        self,
        monkeypatch: pytest.MonkeyPatch,
        charge_request: ChargeRequest,
    ):
        create = MagicMock(
            return_value=SimpleNamespace(
                id="cs_test_123",
                client_secret="cs_test_123_secret_abc",
                status="open",
            )
        )
        monkeypatch.setattr(
            "app.services.payment_service.stripe.checkout.Session.create", create
        )

        result = await StripeGateway().charge(charge_request)

        assert result.payment_status == PaymentStatus.PENDING
        assert result.provider_payment_id == "cs_test_123"
        assert result.action.type == "embedded"
        assert result.action.client_secret == "cs_test_123_secret_abc"
        assert create.call_args.kwargs["ui_mode"] == "embedded"
        assert create.call_args.kwargs["payment_method_types"] == ["card"]
        return_url = create.call_args.kwargs["return_url"]
        assert "{CHECKOUT_SESSION_ID}" in return_url
        assert "%7BCHECKOUT_SESSION_ID%7D" not in return_url

    @pytest.mark.asyncio
    async def test_completes_paid_checkout_session(
        self,
        monkeypatch: pytest.MonkeyPatch,
        charge_request: ChargeRequest,
    ):
        session = SimpleNamespace(
            id="cs_test_123",
            metadata={"order_id": str(charge_request.order_id)},
            client_reference_id=str(charge_request.order_id),
            amount_total=9999,
            currency="usd",
            payment_status="paid",
            status="complete",
            payment_intent="pi_test_123",
        )
        retrieve = MagicMock(return_value=session)
        monkeypatch.setattr(
            "app.services.payment_service.stripe.checkout.Session.retrieve",
            retrieve,
        )

        result = await StripeGateway().complete(
            CompletionRequest(
                order_id=charge_request.order_id,
                provider_payment_id="cs_test_123",
                amount=charge_request.amount,
                currency="USD",
            )
        )

        assert result.success is True
        assert result.confirm_order is True
        assert result.payment_status == PaymentStatus.SUCCEEDED
        assert result.raw_response["payment_intent_id"] == "pi_test_123"

    @pytest.mark.asyncio
    async def test_refund_resolves_checkout_session_to_payment_intent(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ):
        monkeypatch.setattr(
            "app.services.payment_service.stripe.checkout.Session.retrieve",
            MagicMock(return_value=SimpleNamespace(payment_intent="pi_test_123")),
        )
        create_refund = MagicMock(
            return_value=SimpleNamespace(
                id="re_test_123",
                status="succeeded",
                amount=4999,
                currency="usd",
            )
        )
        monkeypatch.setattr(
            "app.services.payment_service.stripe.Refund.create", create_refund
        )

        result = await StripeGateway().refund(
            RefundRequest(provider_payment_id="cs_test_123", amount=Decimal("49.99"))
        )

        assert result.payment_status == PaymentStatus.REFUNDED
        assert result.amount_charged == Decimal("49.99")
        assert create_refund.call_args.kwargs["payment_intent"] == "pi_test_123"


class TestPayPalGateway:
    @pytest.mark.asyncio
    async def test_creates_paypal_order(self, charge_request: ChargeRequest):
        gateway = PayPalGateway()
        gateway._authorized_request = AsyncMock(  # type: ignore[method-assign]
            side_effect=[
                {"client_token": "paypal-client-token-123"},
                {
                    "id": "5O190127TN364715T",
                    "status": "CREATED",
                },
            ]
        )

        result = await gateway.charge(charge_request)

        assert result.provider_payment_id == "5O190127TN364715T"
        assert result.action.type == "paypal_card"
        assert result.action.client_token == "paypal-client-token-123"
        payload = gateway._authorized_request.call_args_list[1].kwargs["json_body"]  # type: ignore[attr-defined]
        assert payload["purchase_units"][0]["custom_id"] == str(charge_request.order_id)
        assert payload["purchase_units"][0]["amount"]["value"] == "99.99"

    @pytest.mark.asyncio
    async def test_captures_approved_paypal_order(self, charge_request: ChargeRequest):
        gateway = PayPalGateway()
        gateway._authorized_request = AsyncMock(  # type: ignore[method-assign]
            side_effect=[
                {
                    "id": "PAYPAL-ORDER-1",
                    "status": "APPROVED",
                    "purchase_units": [{"custom_id": str(charge_request.order_id)}],
                },
                {
                    "id": "PAYPAL-ORDER-1",
                    "status": "COMPLETED",
                    "purchase_units": [
                        {
                            "custom_id": str(charge_request.order_id),
                            "payments": {
                                "captures": [
                                    {
                                        "id": "CAPTURE-1",
                                        "amount": {
                                            "value": "99.99",
                                            "currency_code": "USD",
                                        },
                                    }
                                ]
                            },
                        }
                    ],
                },
            ]
        )

        result = await gateway.complete(
            CompletionRequest(
                order_id=charge_request.order_id,
                provider_payment_id="PAYPAL-ORDER-1",
                amount=charge_request.amount,
                currency="USD",
            )
        )

        assert result.payment_status == PaymentStatus.SUCCEEDED
        assert result.confirm_order is True
        assert result.raw_response["paypal_capture_id"] == "CAPTURE-1"


class TestABAPayWayGateway:
    @pytest.mark.asyncio
    async def test_creates_signed_hosted_form(self, charge_request: ChargeRequest):
        result = await ABAPayWayGateway().charge(charge_request)

        assert result.action.type == "form"
        assert result.action.method == "POST"
        assert result.action.url and result.action.url.endswith(
            "/api/payment-gateway/v1/payments/purchase"
        )
        assert result.action.fields is not None
        assert result.action.fields["merchant_id"] == "ec000001"
        assert result.action.fields["amount"] == "99.99"
        assert result.action.fields["currency"] == "USD"
        assert result.action.fields["hash"]

    @pytest.mark.asyncio
    async def test_verifies_callback_signature(self):
        body = {"tran_id": "12345", "status": "0", "return_params": "order-id"}
        concatenated = "".join(str(body[key]) for key in sorted(body))
        signature = base64.b64encode(
            hmac.new(
                b"aba-secret",
                concatenated.encode("utf-8"),
                hashlib.sha512,
            ).digest()
        ).decode("ascii")

        event = await ABAPayWayGateway().verify_webhook(
            json.dumps(body).encode("utf-8"),
            signature,
        )
        assert event == body


class TestCashOnDeliveryGateway:
    @pytest.mark.asyncio
    async def test_cod_confirms_order_without_online_redirect(
        self,
        charge_request: ChargeRequest,
    ):
        result = await CashOnDeliveryGateway().charge(charge_request)

        assert result.success is True
        assert result.confirm_order is True
        assert result.payment_status == PaymentStatus.PENDING
        assert result.action.type == "none"
        assert result.provider_payment_id.startswith("cod_")


class TestChargeRequest:
    def test_is_immutable(self, charge_request: ChargeRequest):
        with pytest.raises((AttributeError, TypeError)):
            charge_request.amount = Decimal("1.00")  # type: ignore[misc]
