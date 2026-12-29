"""Payment gateway adapters and payment orchestration.

Online providers use provider-hosted embedded card fields so raw card credentials never
pass through PhsarKhmer. The backend creates and signs provider requests, verifies
completion, and only then confirms the order and consumes its inventory reservation.
"""

from __future__ import annotations

import abc
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.settings import settings
from app.core.exceptions.http import PaymentException, ValidationException
from app.models.enums.order import OrderStatus
from app.models.enums.payment import PaymentProvider, PaymentStatus
from app.models.orders.order import Order
from app.models.orders.order_fulfillment import OrderFulfillment
from app.models.payments.payment import Payment
from app.repositories.order_repository import OrderRepository
from app.repositories.payment_repository import PaymentRepository
from app.repositories.payment_webhook_repository import PaymentWebhookEventRepository
from app.schemas.order import normalize_idempotency_key
from app.services.common import money

stripe: Any
try:
    import stripe as _stripe  # type: ignore[import-untyped]

    stripe = _stripe
except ImportError:  # pragma: no cover - depends on runtime package
    stripe = None

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PaymentAction:
    type: Literal[
        "none", "redirect", "form", "embedded", "paypal_card", "vendor_qr"
    ] = "none"
    url: str | None = None
    method: Literal["GET", "POST"] = "GET"
    fields: dict[str, str] | None = None
    client_secret: str | None = None
    client_token: str | None = None
    client_id: str | None = None
    vendor_qr_payments: list[dict[str, Any]] | None = None


@dataclass(frozen=True)
class ChargeRequest:
    order_id: UUID
    amount: Decimal
    currency: str
    description: str
    customer_email: str | None = None
    provider_customer_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    payment_method_token: str | None = None
    idempotency_key: str | None = None


@dataclass(frozen=True)
class CompletionRequest:
    order_id: UUID
    provider_payment_id: str
    amount: Decimal
    currency: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ChargeResult:
    success: bool
    provider_payment_id: str | None
    amount_charged: Decimal
    currency: str
    payment_status: PaymentStatus
    raw_response: dict[str, Any] = field(default_factory=dict)
    error_message: str | None = None
    confirm_order: bool = False
    action: PaymentAction = field(default_factory=PaymentAction)


@dataclass(frozen=True)
class RefundRequest:
    provider_payment_id: str
    amount: Decimal | None = None
    reason: str = "requested_by_customer"
    currency: str | None = None
    idempotency_key: str | None = None


def _require_value(value: str, label: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise PaymentException(f"{label} is not configured")
    return normalized


def _require_secret(value: Any, label: str) -> str:
    return _require_value(value.get_secret_value(), label)


def _plain(value: Any) -> Any:
    """Convert SDK response objects into JSON-compatible values."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if hasattr(value, "to_dict_recursive"):
        return _plain(value.to_dict_recursive())
    try:
        return _plain(dict(value))
    except (TypeError, ValueError):
        return str(value)


def _compact_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _b64(value: str) -> str:
    return base64.b64encode(value.encode("utf-8")).decode("ascii")


def _currency_amount(value: Decimal) -> str:
    return f"{money(value):.2f}"


def _frontend_result_url(
    provider: PaymentProvider, order_id: UUID, **params: str
) -> str:
    from urllib.parse import urlencode

    query = {"provider": provider.value, "order_id": str(order_id), **params}
    encoded = urlencode(query)
    # Stripe replaces this literal placeholder after a hosted Checkout completes.
    encoded = encoded.replace("%7BCHECKOUT_SESSION_ID%7D", "{CHECKOUT_SESSION_ID}")
    return f"{settings.FRONTEND_URL.rstrip('/')}/checkout/payment-result?{encoded}"


class PaymentGateway(abc.ABC):
    @abc.abstractmethod
    async def charge(self, request: ChargeRequest) -> ChargeResult:
        """Initiate or register a payment."""

    @abc.abstractmethod
    async def complete(self, request: CompletionRequest) -> ChargeResult:
        """Verify/capture a provider payment after the customer returns."""

    @abc.abstractmethod
    async def refund(self, request: RefundRequest) -> ChargeResult:
        """Issue a full or partial refund."""

    @abc.abstractmethod
    async def verify_webhook(self, payload: bytes, signature: str) -> dict[str, Any]:
        """Verify and parse an incoming webhook."""


class StripeGateway(PaymentGateway):
    def __init__(self) -> None:
        if stripe is None:
            raise PaymentException(
                "Stripe support is unavailable because the stripe package is not installed"
            )
        stripe.api_key = _require_secret(
            settings.STRIPE_SECRET_KEY, "STRIPE_SECRET_KEY"
        )

    async def charge(self, request: ChargeRequest) -> ChargeResult:
        return_url = _frontend_result_url(
            PaymentProvider.STRIPE,
            request.order_id,
            session_id="{CHECKOUT_SESSION_ID}",
        )

        stripe_metadata = {
            "order_id": str(request.order_id),
            "order_number": str(request.metadata.get("order_number", ""))[:100],
        }

        def _create_session():
            customer_options: dict[str, Any] = {}
            if request.provider_customer_id:
                customer_options["customer"] = request.provider_customer_id
                customer_options["saved_payment_method_options"] = {
                    "allow_redisplay_filters": [
                        "always",
                        "limited",
                        "unspecified",
                    ],
                    "payment_method_remove": "enabled",
                    "payment_method_save": "enabled",
                }
            elif request.customer_email:
                customer_options["customer_email"] = request.customer_email

            params: dict[str, Any] = {
                "mode": "payment",
                "ui_mode": "embedded",
                "client_reference_id": str(request.order_id),
                "return_url": return_url,
                "payment_method_types": ["card"],
                "line_items": [
                    {
                        "price_data": {
                            "currency": request.currency.lower(),
                            "unit_amount": int(money(request.amount) * 100),
                            "product_data": {"name": request.description},
                        },
                        "quantity": 1,
                    }
                ],
                "metadata": stripe_metadata,
                "payment_intent_data": {"metadata": stripe_metadata},
                **customer_options,
            }
            if request.idempotency_key:
                params["idempotency_key"] = request.idempotency_key
            return stripe.checkout.Session.create(**params)

        try:
            session = await asyncio.to_thread(_create_session)
        except Exception as exc:
            logger.exception("Stripe embedded Checkout Session creation failed")
            message = getattr(exc, "user_message", None) or str(exc)
            raise PaymentException(
                f"Stripe payment initialization failed: {message}"
            ) from exc

        session_id = str(session.id)
        client_secret = str(getattr(session, "client_secret", "") or "")
        if not client_secret:
            raise PaymentException(
                "Stripe did not return an embedded checkout client secret"
            )

        return ChargeResult(
            success=True,
            provider_payment_id=session_id,
            amount_charged=money(request.amount),
            currency=request.currency.upper(),
            payment_status=PaymentStatus.PENDING,
            raw_response={
                "checkout_session_id": session_id,
                "checkout_status": str(session.status or "open"),
                "ui_mode": "embedded",
            },
            action=PaymentAction(type="embedded", client_secret=client_secret),
        )

    async def complete(self, request: CompletionRequest) -> ChargeResult:
        try:
            session = await asyncio.to_thread(
                stripe.checkout.Session.retrieve,
                request.provider_payment_id,
            )
        except Exception as exc:
            logger.exception("Stripe Checkout Session retrieval failed")
            raise PaymentException(f"Could not verify Stripe payment: {exc}") from exc

        metadata = _plain(getattr(session, "metadata", {}) or {})
        referenced_order = metadata.get("order_id") or getattr(
            session, "client_reference_id", None
        )
        if referenced_order and str(referenced_order) != str(request.order_id):
            raise PaymentException("Stripe payment does not belong to this order")

        amount_total = int(getattr(session, "amount_total", 0) or 0)
        expected = int(money(request.amount) * 100)
        currency = str(getattr(session, "currency", request.currency)).upper()
        if amount_total != expected or currency != request.currency.upper():
            raise PaymentException(
                "Stripe payment amount or currency does not match the order"
            )

        payment_status = str(getattr(session, "payment_status", ""))
        session_status = str(getattr(session, "status", ""))
        succeeded = payment_status == "paid" and session_status == "complete"
        failed = session_status == "expired"
        status = (
            PaymentStatus.SUCCEEDED
            if succeeded
            else PaymentStatus.FAILED
            if failed
            else PaymentStatus.PENDING
        )
        return ChargeResult(
            success=succeeded,
            provider_payment_id=str(session.id),
            amount_charged=Decimal(amount_total) / Decimal("100"),
            currency=currency,
            payment_status=status,
            raw_response={
                "checkout_session_id": str(session.id),
                "checkout_status": session_status,
                "payment_status": payment_status,
                "payment_intent_id": str(getattr(session, "payment_intent", "") or ""),
            },
            error_message="Stripe payment was not completed" if failed else None,
            confirm_order=succeeded,
        )

    async def refund(self, request: RefundRequest) -> ChargeResult:
        payment_intent_id = request.provider_payment_id
        if payment_intent_id.startswith("cs_"):
            try:
                session = await asyncio.to_thread(
                    stripe.checkout.Session.retrieve,
                    payment_intent_id,
                )
                payment_intent_id = str(session.payment_intent or "")
            except Exception as exc:
                raise PaymentException(
                    f"Could not retrieve Stripe payment: {exc}"
                ) from exc
        if not payment_intent_id:
            raise PaymentException("Stripe PaymentIntent reference is missing")

        def _create_refund():
            params: dict[str, Any] = {
                "payment_intent": payment_intent_id,
                "reason": request.reason,
            }
            if request.amount is not None:
                params["amount"] = int(money(request.amount) * 100)
            if request.idempotency_key:
                params["idempotency_key"] = request.idempotency_key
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
            payment_status=PaymentStatus.REFUNDED
            if succeeded
            else PaymentStatus.FAILED,
            raw_response=_plain(refund),
            error_message=None if succeeded else "Stripe refund was not completed",
        )

    async def verify_webhook(self, payload: bytes, signature: str) -> dict[str, Any]:
        secret = _require_secret(
            settings.STRIPE_WEBHOOK_SECRET, "STRIPE_WEBHOOK_SECRET"
        )
        try:
            event = await asyncio.to_thread(
                stripe.Webhook.construct_event,
                payload,
                signature,
                secret,
            )
        except Exception as exc:
            raise PaymentException("Invalid Stripe webhook signature") from exc
        return _plain(event)


class PayPalGateway(PaymentGateway):
    def __init__(self) -> None:
        self._client_id = _require_value(settings.PAYPAL_CLIENT_ID, "PAYPAL_CLIENT_ID")
        self._client_secret = _require_secret(
            settings.PAYPAL_CLIENT_SECRET, "PAYPAL_CLIENT_SECRET"
        )
        self._base_url = settings.EFFECTIVE_PAYPAL_API_BASE_URL

    async def _access_token(self, client: httpx.AsyncClient) -> str:
        try:
            response = await client.post(
                f"{self._base_url}/v1/oauth2/token",
                auth=(self._client_id, self._client_secret),
                data={"grant_type": "client_credentials"},
                headers={"Accept": "application/json"},
            )
            response.raise_for_status()
            return _require_value(
                response.json().get("access_token", ""), "PayPal access token"
            )
        except (httpx.HTTPError, ValueError) as exc:
            detail = response.text if "response" in locals() else str(exc)
            raise PaymentException(
                f"Could not authenticate with PayPal: {detail}"
            ) from exc

    async def _authorized_request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=30.0) as client:
            token = await self._access_token(client)
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Prefer": "return=representation",
            }
            if request_id:
                headers["PayPal-Request-Id"] = request_id
            try:
                response = await client.request(
                    method,
                    f"{self._base_url}{path}",
                    headers=headers,
                    json=json_body,
                )
                response.raise_for_status()
                return response.json() if response.content else {}
            except (httpx.HTTPError, ValueError) as exc:
                detail = response.text if "response" in locals() else str(exc)
                raise PaymentException(f"PayPal request failed: {detail}") from exc

    async def charge(self, request: ChargeRequest) -> ChargeResult:
        token_data = await self._authorized_request(
            "POST",
            "/v1/identity/generate-token",
            json_body={},
        )
        client_token = _require_value(
            str(token_data.get("client_token", "")), "PayPal client token"
        )

        payload = {
            "intent": "CAPTURE",
            "purchase_units": [
                {
                    "reference_id": str(request.order_id),
                    "custom_id": str(request.order_id),
                    "invoice_id": str(
                        request.metadata.get("order_number", request.order_id)
                    ),
                    "description": request.description,
                    "amount": {
                        "currency_code": request.currency.upper(),
                        "value": _currency_amount(request.amount),
                    },
                }
            ],
        }
        data = await self._authorized_request(
            "POST",
            "/v2/checkout/orders",
            json_body=payload,
            request_id=request.idempotency_key or f"phsarkhmer-{request.order_id}",
        )
        order_id = _require_value(str(data.get("id", "")), "PayPal order ID")
        return ChargeResult(
            success=True,
            provider_payment_id=order_id,
            amount_charged=money(request.amount),
            currency=request.currency.upper(),
            payment_status=PaymentStatus.PENDING,
            raw_response={
                "paypal_order_id": order_id,
                "paypal_status": data.get("status"),
                "ui_mode": "card_fields",
            },
            action=PaymentAction(
                type="paypal_card",
                client_token=client_token,
                client_id=self._client_id,
            ),
        )

    @staticmethod
    def _capture_details(data: dict[str, Any]) -> tuple[str | None, Decimal, str]:
        units = data.get("purchase_units") or []
        captures = (
            ((units[0].get("payments") or {}).get("captures") or []) if units else []
        )
        capture = captures[0] if captures else {}
        amount = capture.get("amount") or {}
        value = Decimal(str(amount.get("value", "0")))
        currency = str(amount.get("currency_code", "USD")).upper()
        return (str(capture.get("id")) if capture.get("id") else None, value, currency)

    async def complete(self, request: CompletionRequest) -> ChargeResult:
        paypal_order_id = request.provider_payment_id
        current = await self._authorized_request(
            "GET", f"/v2/checkout/orders/{paypal_order_id}"
        )
        status = str(current.get("status", ""))
        data = current
        if status == "APPROVED":
            data = await self._authorized_request(
                "POST",
                f"/v2/checkout/orders/{paypal_order_id}/capture",
                json_body={},
                request_id=f"phsarkhmer-capture-{request.order_id}",
            )
            status = str(data.get("status", ""))

        custom_id = ""
        units = data.get("purchase_units") or current.get("purchase_units") or []
        if units:
            custom_id = str(
                units[0].get("custom_id") or units[0].get("reference_id") or ""
            )
        if custom_id and custom_id != str(request.order_id):
            raise PaymentException("PayPal payment does not belong to this order")

        capture_id, captured_amount, currency = self._capture_details(data)
        succeeded = status == "COMPLETED" and capture_id is not None
        failed = status in {"VOIDED", "PAYER_ACTION_REQUIRED"} and not succeeded
        if succeeded and (
            money(captured_amount) != money(request.amount)
            or currency != request.currency.upper()
        ):
            raise PaymentException(
                "PayPal payment amount or currency does not match the order"
            )

        return ChargeResult(
            success=succeeded,
            provider_payment_id=capture_id or paypal_order_id,
            amount_charged=money(captured_amount if succeeded else request.amount),
            currency=currency if succeeded else request.currency.upper(),
            payment_status=(
                PaymentStatus.SUCCEEDED
                if succeeded
                else PaymentStatus.FAILED
                if failed
                else PaymentStatus.PENDING
            ),
            raw_response={
                "paypal_order_id": paypal_order_id,
                "paypal_capture_id": capture_id,
                "paypal_status": status,
            },
            error_message="PayPal payment was not completed" if failed else None,
            confirm_order=succeeded,
        )

    async def refund(self, request: RefundRequest) -> ChargeResult:
        body = None
        if request.amount is not None:
            body = {
                "amount": {
                    "value": _currency_amount(request.amount),
                    "currency_code": (request.currency or "USD").upper(),
                }
            }
        request_id = request.idempotency_key or (
            "rf-"
            + hashlib.sha256(
                f"{request.provider_payment_id}:{request.amount}:{request.currency}".encode()
            ).hexdigest()[:28]
        )
        data = await self._authorized_request(
            "POST",
            f"/v2/payments/captures/{request.provider_payment_id}/refund",
            json_body=body or {},
            request_id=request_id,
        )
        status = str(data.get("status", ""))
        amount_data = data.get("amount") or {}
        refunded = Decimal(str(amount_data.get("value", request.amount or "0")))
        currency = str(
            amount_data.get("currency_code", request.currency or "USD")
        ).upper()
        succeeded = status == "COMPLETED"
        return ChargeResult(
            success=succeeded,
            provider_payment_id=str(data.get("id") or request.provider_payment_id),
            amount_charged=money(refunded),
            currency=currency,
            payment_status=PaymentStatus.REFUNDED
            if succeeded
            else PaymentStatus.FAILED,
            raw_response=data,
            error_message=None if succeeded else "PayPal refund was not completed",
        )

    async def verify_webhook(self, payload: bytes, signature: str) -> dict[str, Any]:
        raise PaymentException(
            "PayPal webhooks are not enabled for this integration; completion is verified through the Orders API"
        )


class ABAPayWayGateway(PaymentGateway):
    PURCHASE_PATH = "/api/payment-gateway/v1/payments/purchase"
    CHECK_PATH = "/api/payment-gateway/v1/payments/check-transaction-2"

    def __init__(self) -> None:
        self._api_key = _require_secret(
            settings.ABA_PAYWAY_API_KEY, "ABA_PAYWAY_API_KEY"
        )
        self._merchant_id = _require_value(
            settings.ABA_PAYWAY_MERCHANT_ID, "ABA_PAYWAY_MERCHANT_ID"
        )
        self._base_url = settings.EFFECTIVE_ABA_PAYWAY_BASE_URL

    def _signature(self, values: list[str]) -> str:
        digest = hmac.new(
            self._api_key.encode("utf-8"),
            "".join(values).encode("utf-8"),
            hashlib.sha512,
        ).digest()
        return base64.b64encode(digest).decode("ascii")

    @staticmethod
    def _transaction_id() -> str:
        return f"{datetime.now(UTC):%y%m%d%H%M%S}{secrets.randbelow(10000):04d}"

    async def charge(self, request: ChargeRequest) -> ChargeResult:
        req_time = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
        tran_id = self._transaction_id()
        address = request.metadata.get("shipping_address") or {}
        full_name = str(address.get("full_name") or "Customer").strip()
        first_name, _, last_name = full_name.partition(" ")
        last_name = last_name or first_name
        items = request.metadata.get("items") or [
            {"name": request.description, "quantity": 1, "price": float(request.amount)}
        ]
        callback_url = (
            f"{settings.BACKEND_URL.rstrip('/')}{settings.API_V1_PREFIX}"
            "/payments/webhooks/aba-payway"
        )
        success_url = _frontend_result_url(PaymentProvider.ABA_PAYWAY, request.order_id)
        cancel_url = _frontend_result_url(
            PaymentProvider.ABA_PAYWAY,
            request.order_id,
            cancelled="true",
        )

        # PayWay requires the hash to contain every posted field in API order.
        ordered_fields: list[tuple[str, str]] = [
            ("req_time", req_time),
            ("merchant_id", self._merchant_id),
            ("tran_id", tran_id),
            ("firstname", first_name[:50]),
            ("lastname", last_name[:50]),
            ("email", (request.customer_email or "")[:100]),
            ("phone", str(address.get("phone") or "")[:30]),
            ("type", "purchase"),
            ("payment_option", ""),
            ("items", _b64(_compact_json(items))),
            ("shipping", _b64(_compact_json(address))),
            ("amount", _currency_amount(request.amount)),
            ("currency", request.currency.upper()),
            ("return_url", _b64(callback_url)),
            ("cancel_url", _b64(cancel_url)),
            ("skip_success_page", "1"),
            ("continue_success_url", _b64(success_url)),
            ("return_params", _b64(str(request.order_id))),
        ]
        fields = dict(ordered_fields)
        fields["hash"] = self._signature([value for _, value in ordered_fields])

        return ChargeResult(
            success=True,
            provider_payment_id=tran_id,
            amount_charged=money(request.amount),
            currency=request.currency.upper(),
            payment_status=PaymentStatus.PENDING,
            raw_response={"aba_tran_id": tran_id, "aba_req_time": req_time},
            action=PaymentAction(
                type="form",
                url=f"{self._base_url}{self.PURCHASE_PATH}",
                method="POST",
                fields=fields,
            ),
        )

    async def complete(self, request: CompletionRequest) -> ChargeResult:
        req_time = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
        values = [req_time, self._merchant_id, request.provider_payment_id]
        payload = {
            "req_time": req_time,
            "merchant_id": self._merchant_id,
            "tran_id": request.provider_payment_id,
            "hash": self._signature(values),
        }
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    f"{self._base_url}{self.CHECK_PATH}",
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            detail = response.text if "response" in locals() else str(exc)
            raise PaymentException(
                f"Could not verify ABA PayWay payment: {detail}"
            ) from exc

        status_block = data.get("status") or {}
        payment_data = data.get("data") or {}
        status_code = str(status_block.get("code", ""))
        payment_status = str(payment_data.get("payment_status", "")).upper()
        payment_status_code = payment_data.get("payment_status_code")
        succeeded = status_code == "00" and (
            payment_status_code == 0 or payment_status == "APPROVED"
        )
        failed = payment_status in {
            "DECLINED",
            "CANCELLED",
            "CANCELED",
            "FAILED",
            "REJECTED",
        }
        amount_value = Decimal(str(payment_data.get("payment_amount", request.amount)))
        currency = str(payment_data.get("payment_currency", request.currency)).upper()
        if succeeded and (
            money(amount_value) != money(request.amount)
            or currency != request.currency.upper()
        ):
            raise PaymentException(
                "ABA PayWay payment amount or currency does not match the order"
            )

        return ChargeResult(
            success=succeeded,
            provider_payment_id=request.provider_payment_id,
            amount_charged=money(amount_value),
            currency=currency,
            payment_status=(
                PaymentStatus.SUCCEEDED
                if succeeded
                else PaymentStatus.FAILED
                if failed
                else PaymentStatus.PENDING
            ),
            raw_response={
                "aba_tran_id": request.provider_payment_id,
                "aba_status": status_block,
                "aba_payment": payment_data,
            },
            error_message="ABA PayWay payment was not completed" if failed else None,
            confirm_order=succeeded,
        )

    async def refund(self, request: RefundRequest) -> ChargeResult:
        raise PaymentException(
            "ABA PayWay refunds require merchant-contract-specific fields and must be initiated from the PayWay merchant portal"
        )

    async def verify_webhook(self, payload: bytes, signature: str) -> dict[str, Any]:
        if not signature:
            raise PaymentException("Missing ABA PayWay callback signature")
        try:
            body = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise PaymentException("Invalid ABA PayWay callback payload") from exc
        if not isinstance(body, dict):
            raise PaymentException("Invalid ABA PayWay callback payload")

        concatenated = ""
        for key in sorted(body):
            value = body[key]
            concatenated += (
                _compact_json(value) if isinstance(value, (dict, list)) else str(value)
            )
        expected = base64.b64encode(
            hmac.new(
                self._api_key.encode("utf-8"),
                concatenated.encode("utf-8"),
                hashlib.sha512,
            ).digest()
        ).decode("ascii")
        if not hmac.compare_digest(expected, signature):
            raise PaymentException("Invalid ABA PayWay callback signature")
        return body


class CashOnDeliveryGateway(PaymentGateway):
    """Register an offline COD payment and immediately confirm the order."""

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

    async def complete(self, request: CompletionRequest) -> ChargeResult:
        return ChargeResult(
            success=True,
            provider_payment_id=request.provider_payment_id,
            amount_charged=request.amount,
            currency=request.currency.upper(),
            payment_status=PaymentStatus.PENDING,
            raw_response={"mode": "cash_on_delivery"},
            confirm_order=True,
        )

    async def refund(self, request: RefundRequest) -> ChargeResult:
        raise PaymentException("Cash-on-delivery payments cannot be refunded online")

    async def verify_webhook(self, payload: bytes, signature: str) -> dict[str, Any]:
        raise PaymentException("Cash on delivery does not support webhooks")


def _normalize_provider(provider: str | PaymentProvider) -> PaymentProvider:
    try:
        return (
            provider
            if isinstance(provider, PaymentProvider)
            else PaymentProvider(str(provider))
        )
    except ValueError as exc:
        raise PaymentException(f"Unsupported payment provider: '{provider}'") from exc


def get_gateway(provider: str | PaymentProvider) -> PaymentGateway:
    normalized = _normalize_provider(provider)
    if normalized == PaymentProvider.STRIPE:
        return StripeGateway()
    if normalized == PaymentProvider.PAYPAL:
        return PayPalGateway()
    if normalized == PaymentProvider.ABA_PAYWAY:
        return ABAPayWayGateway()
    if normalized == PaymentProvider.COD:
        return CashOnDeliveryGateway()
    raise PaymentException(f"Unsupported payment provider: '{normalized.value}'")


class PaymentService:
    """Create payment records, invoke gateways, confirm orders, and refund."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._payments = PaymentRepository(db)
        self._webhook_events = PaymentWebhookEventRepository(db)
        self._orders = OrderRepository(db)

    async def _claim_webhook(
        self,
        provider: PaymentProvider,
        event_id: str,
        event_type: str | None,
    ) -> bool:
        return await self._webhook_events.claim(
            provider=provider.value,
            event_id=event_id[:255],
            event_type=event_type[:100] if event_type else None,
        )

    async def _locked_order(self, order: Order) -> Order:
        locked = await self._orders.get_with_details(order.id, for_update=True)
        return locked or order

    async def _record_order_purchase(self, order: Order) -> None:
        from app.services.analytics_service import AnalyticsService

        detailed = await self._orders.get_with_details(order.id) or order
        await AnalyticsService(self._db).record_purchase(detailed)

    @staticmethod
    def _validate_charge_result(
        result: ChargeResult,
        *,
        amount: Decimal,
        currency: str,
    ) -> None:
        if (
            money(result.amount_charged) != money(amount)
            or result.currency.upper() != currency.upper()
        ):
            raise PaymentException(
                "Payment amount or currency does not match the order"
            )

    @staticmethod
    def _charge_request(
        order: Order,
        *,
        customer_email: str | None,
        payment_method_token: str | None,
        provider_customer_id: str | None,
        idempotency_key: str | None = None,
    ) -> ChargeRequest:
        return ChargeRequest(
            order_id=order.id,
            amount=order.total_amount,
            currency="USD",
            description=f"PhsarKhmer order {order.order_number}",
            customer_email=customer_email,
            provider_customer_id=provider_customer_id,
            payment_method_token=payment_method_token,
            idempotency_key=idempotency_key,
            metadata={
                "order_number": order.order_number,
                "shipping_address": dict(order.shipping_address or {}),
                "items": [
                    {
                        "name": item.product_name,
                        "quantity": item.quantity,
                        "price": float(item.unit_price),
                    }
                    for item in order.items
                ],
            },
        )

    @staticmethod
    def _unpaid_fulfillments(order: Order) -> list[OrderFulfillment]:
        return [
            fulfillment
            for fulfillment in order.fulfillments
            if fulfillment.status
            not in {OrderStatus.CANCELLED, OrderStatus.REFUNDED}
            and fulfillment.payment_status
            not in {
                PaymentStatus.SUCCEEDED,
                PaymentStatus.PARTIALLY_REFUNDED,
                PaymentStatus.REFUNDED,
            }
        ]

    async def process_payment(
        self,
        order: Order,
        provider: str | PaymentProvider,
        payment_method_token: str | None = None,
        *,
        customer_email: str | None = None,
        provider_customer_id: str | None = None,
    ) -> tuple[Payment, PaymentAction]:
        order = await self._locked_order(order)
        if order.status not in {OrderStatus.PENDING, OrderStatus.CONFIRMED}:
            raise PaymentException(f"Order in '{order.status}' status cannot be paid")

        normalized = _normalize_provider(provider)
        existing = await self._payments.get_by_order_id(order.id, for_update=True)
        if existing is not None and existing.status == PaymentStatus.SUCCEEDED:
            return existing, PaymentAction()
        if existing is not None and existing.status in {
            PaymentStatus.PARTIALLY_REFUNDED,
            PaymentStatus.REFUNDED,
        }:
            raise PaymentException("Refunded payments cannot be re-initialized")

        unpaid_fulfillments: list[OrderFulfillment] = []
        if normalized == PaymentProvider.ABA_PAYWAY:
            unpaid_fulfillments = self._unpaid_fulfillments(order)
            if not unpaid_fulfillments:
                raise PaymentException("No unpaid vendor payments remain for this order")
            missing_qr = [
                fulfillment.vendor_name
                for fulfillment in unpaid_fulfillments
                if not fulfillment.aba_qr_url
            ]
            if missing_qr:
                stores = ", ".join(sorted(missing_qr))
                raise PaymentException(
                    f"ABA KHQR is not configured for: {stores}. "
                    "Choose another payment method or contact the store."
                )

        previous_data = dict(existing.gateway_data or {}) if existing is not None else {}
        try:
            attempt = int(previous_data.get("attempt") or 0) + 1
        except (TypeError, ValueError):
            attempt = 1
        preserved: dict[str, Any] = {"attempt": attempt}
        if normalized == PaymentProvider.ABA_PAYWAY and previous_data.get(
            "confirmed_vendor_ids"
        ):
            preserved["confirmed_vendor_ids"] = previous_data["confirmed_vendor_ids"]

        if normalized == PaymentProvider.ABA_PAYWAY:
            values: dict[str, Any] = {
                "provider": normalized,
                "amount": order.total_amount,
                "currency": "USD",
                "status": PaymentStatus.PENDING,
                "provider_payment_id": None,
                "gateway_data": {
                    **preserved,
                    "payment_mode": "vendor_static_khqr",
                    "vendor_count": len(unpaid_fulfillments),
                },
            }
            if existing is None:
                payment = await self._payments.create(
                    order_id=order.id,
                    refunded_amount=Decimal("0.00"),
                    refresh=True,
                    **values,
                )
            else:
                payment = await self._payments.update(existing, refresh=True, **values)
            instructions = [
                {
                    "fulfillment_id": fulfillment.id,
                    "vendor_id": fulfillment.vendor_id,
                    "vendor_name": fulfillment.vendor_name,
                    "vendor_username": fulfillment.vendor_username,
                    "qr_url": fulfillment.aba_qr_url,
                    "amount": fulfillment.total_amount,
                    "currency": "USD",
                }
                for fulfillment in unpaid_fulfillments
            ]
            return payment, PaymentAction(
                type="vendor_qr", vendor_qr_payments=instructions
            )

        idempotency_key = f"pk-{order.id.hex}-{attempt}"
        if existing is None:
            payment = await self._payments.create(
                order_id=order.id,
                provider=normalized,
                amount=order.total_amount,
                currency="USD",
                status=PaymentStatus.PROCESSING,
                refunded_amount=Decimal("0.00"),
                gateway_data=preserved,
                refresh=False,
            )
        else:
            payment = await self._payments.update(
                existing,
                provider=normalized,
                amount=order.total_amount,
                currency="USD",
                status=PaymentStatus.PROCESSING,
                provider_payment_id=None,
                gateway_data=preserved,
                refresh=False,
            )

        result = await get_gateway(normalized).charge(
            self._charge_request(
                order,
                customer_email=customer_email,
                payment_method_token=payment_method_token,
                provider_customer_id=provider_customer_id,
                idempotency_key=idempotency_key,
            )
        )
        if not result.success:
            await self._payments.update(
                payment,
                status=PaymentStatus.FAILED,
                gateway_data={**preserved, **result.raw_response},
                refresh=False,
            )
            raise PaymentException(
                result.error_message or "Payment initialization failed"
            )
        self._validate_charge_result(
            result,
            amount=order.total_amount,
            currency="USD",
        )

        payment = await self._payments.update(
            payment,
            provider_payment_id=result.provider_payment_id,
            amount=money(result.amount_charged),
            currency=result.currency.upper(),
            status=result.payment_status,
            gateway_data={**preserved, **result.raw_response},
            refresh=True,
        )

        if result.confirm_order and order.status == OrderStatus.PENDING:
            from app.services.order_service import OrderService

            await OrderService(self._db).confirm_order(order.id)
        if payment.status == PaymentStatus.SUCCEEDED:
            await self._record_order_purchase(order)

        logger.info(
            "Payment initiated for order %s using %s", order.id, normalized.value
        )
        return payment, result.action

    async def complete_payment(
        self,
        order: Order,
        provider: str | PaymentProvider,
        provider_payment_id: str | None = None,
    ) -> Payment:
        order = await self._locked_order(order)
        if order.status in {OrderStatus.CANCELLED, OrderStatus.REFUNDED}:
            raise PaymentException(f"Order in '{order.status}' status cannot be paid")

        normalized = _normalize_provider(provider)
        payment = await self._payments.get_by_order_id(order.id, for_update=True)
        if payment is None:
            raise PaymentException("No payment has been initialized for this order")
        if payment.provider != normalized:
            raise PaymentException(
                "Payment provider does not match the initialized payment"
            )
        if payment.status in {
            PaymentStatus.PARTIALLY_REFUNDED,
            PaymentStatus.REFUNDED,
        }:
            raise PaymentException("Refunded payments cannot be completed")
        if payment.status == PaymentStatus.SUCCEEDED:
            return payment
        if normalized == PaymentProvider.COD:
            return payment

        if normalized in {PaymentProvider.STRIPE, PaymentProvider.ABA_PAYWAY}:
            if not payment.provider_payment_id:
                if (
                    normalized == PaymentProvider.ABA_PAYWAY
                    and (payment.gateway_data or {}).get("payment_mode")
                    == "vendor_static_khqr"
                ):
                    raise PaymentException(
                        "Vendor KHQR payments are confirmed by each vendor"
                    )
                raise PaymentException("Payment provider reference is missing")
            if (
                provider_payment_id
                and provider_payment_id != payment.provider_payment_id
            ):
                raise PaymentException("Payment reference does not match this order")
        reference = provider_payment_id or payment.provider_payment_id
        if not reference:
            raise PaymentException("Payment provider reference is missing")
        if normalized == PaymentProvider.PAYPAL:
            initiated_id = str(
                (payment.gateway_data or {}).get("paypal_order_id")
                or payment.provider_payment_id
                or ""
            )
            if (
                provider_payment_id
                and initiated_id
                and provider_payment_id != initiated_id
            ):
                raise PaymentException(
                    "PayPal order reference does not match this order"
                )
            reference = initiated_id or reference

        result = await get_gateway(normalized).complete(
            CompletionRequest(
                order_id=order.id,
                provider_payment_id=reference,
                amount=payment.amount,
                currency=payment.currency,
                metadata=dict(payment.gateway_data or {}),
            )
        )
        if result.payment_status == PaymentStatus.SUCCEEDED:
            self._validate_charge_result(
                result,
                amount=payment.amount,
                currency=payment.currency,
            )
            payment = await self._payments.update(
                payment,
                provider_payment_id=result.provider_payment_id
                or payment.provider_payment_id,
                amount=money(result.amount_charged),
                currency=result.currency.upper(),
                status=PaymentStatus.SUCCEEDED,
                gateway_data={
                    **dict(payment.gateway_data or {}),
                    **result.raw_response,
                },
                refresh=True,
            )
            if result.confirm_order and order.status in {
                OrderStatus.PENDING,
                OrderStatus.CONFIRMED,
            }:
                from app.services.order_service import OrderService

                await OrderService(self._db).confirm_order(order.id)
            await self._record_order_purchase(order)
            return payment

        if result.payment_status in {PaymentStatus.PENDING, PaymentStatus.FAILED}:
            return await self._payments.update(
                payment,
                provider_payment_id=result.provider_payment_id
                or payment.provider_payment_id,
                status=result.payment_status,
                gateway_data={
                    **dict(payment.gateway_data or {}),
                    **result.raw_response,
                },
                refresh=True,
            )
        raise PaymentException("Unexpected payment completion status")

    async def refund_payment(
        self,
        payment: Payment,
        amount: Decimal | None = None,
        *,
        currency: str | None = None,
        idempotency_key: str | None = None,
        performed_by: UUID | None = None,
    ) -> Payment:
        await self._orders.get_with_details(payment.order_id, for_update=True)
        payment = (
            await self._payments.get_by_order_id(payment.order_id, for_update=True)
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
        if currency is not None and currency.upper() != payment.currency.upper():
            raise ValidationException(
                "Refund currency does not match the payment currency"
            )

        remaining = payment.amount - payment.refunded_amount
        refund_amount = remaining if amount is None else money(amount)
        if refund_amount <= 0:
            raise ValidationException("Refund amount must be greater than zero")
        if refund_amount > remaining:
            raise ValidationException("Refund amount exceeds the refundable balance")

        refund_reference = payment.provider_payment_id
        if payment.provider == PaymentProvider.PAYPAL:
            refund_reference = str(
                (payment.gateway_data or {}).get("paypal_capture_id")
                or payment.provider_payment_id
            )
        try:
            normalized_key = normalize_idempotency_key(idempotency_key)
        except ValueError as exc:
            raise ValidationException(str(exc)) from exc
        refund_key = normalized_key or (
            "rf-"
            + hashlib.sha256(
                f"{payment.id}:{money(payment.refunded_amount)}:{refund_amount}".encode()
            ).hexdigest()[:28]
        )
        result = await get_gateway(payment.provider).refund(
            RefundRequest(
                provider_payment_id=refund_reference,
                amount=refund_amount,
                currency=payment.currency,
                idempotency_key=refund_key,
            )
        )
        if not result.success:
            raise PaymentException(result.error_message or "Refund failed")
        if (
            money(result.amount_charged) != refund_amount
            or result.currency.upper() != payment.currency.upper()
        ):
            raise PaymentException(
                "Refund amount or currency does not match the payment"
            )

        new_refunded_amount = money(payment.refunded_amount + refund_amount)
        new_status = (
            PaymentStatus.REFUNDED
            if new_refunded_amount >= payment.amount
            else PaymentStatus.PARTIALLY_REFUNDED
        )
        payment = await self._payments.update(
            payment,
            refunded_amount=new_refunded_amount,
            status=new_status,
            gateway_data={
                **dict(payment.gateway_data or {}),
                "last_refund": result.raw_response,
            },
            refresh=True,
        )

        from app.services.order_service import OrderService

        order_service = OrderService(self._db)
        if new_status == PaymentStatus.REFUNDED:
            await order_service.apply_full_refund_payment(
                payment.order_id,
                performed_by=performed_by,
            )
        else:
            await order_service.apply_partial_refund_payment(payment.order_id)
        return payment

    async def handle_webhook(
        self,
        provider: str | PaymentProvider,
        payload: bytes,
        signature: str,
    ) -> dict[str, Any]:
        normalized = _normalize_provider(provider)
        gateway = get_gateway(normalized)
        event = await gateway.verify_webhook(payload, signature)

        if normalized == PaymentProvider.STRIPE:
            event_type = str(event.get("type", "")).strip()
            event_id = str(event.get("id") or "").strip() or (
                f"payload-sha256:{hashlib.sha256(payload).hexdigest()}"
            )
            if not await self._claim_webhook(normalized, event_id, event_type):
                logger.info("Ignoring duplicate Stripe webhook %s", event_id)
                return {
                    "received": True,
                    "event_type": event_type,
                    "duplicate": True,
                }
            session = (event.get("data") or {}).get("object") or {}
            session_id = str(session.get("id", ""))
            if (
                event_type
                in {
                    "checkout.session.completed",
                    "checkout.session.async_payment_succeeded",
                }
                and session_id
            ):
                payment = await self._payments.get_by_provider_payment_id(
                    normalized, session_id
                )
                if payment is not None and payment.order is not None:
                    if (
                        payment.order.status
                        in {OrderStatus.CANCELLED, OrderStatus.REFUNDED}
                        or payment.status
                        in {
                            PaymentStatus.PARTIALLY_REFUNDED,
                            PaymentStatus.REFUNDED,
                        }
                    ):
                        logger.info(
                            "Ignoring Stripe webhook %s for terminal order %s",
                            event_type,
                            payment.order_id,
                        )
                        return {
                            "received": True,
                            "event_type": event_type,
                            "ignored": True,
                        }
                    await self.complete_payment(payment.order, normalized, session_id)
            elif (
                event_type
                in {"checkout.session.expired", "checkout.session.async_payment_failed"}
                and session_id
            ):
                payment = await self._payments.get_by_provider_payment_id(
                    normalized, session_id
                )
                if (
                    payment is not None
                    and payment.order is not None
                    and payment.order.status
                    not in {OrderStatus.CANCELLED, OrderStatus.REFUNDED}
                    and payment.status
                    in {PaymentStatus.PENDING, PaymentStatus.PROCESSING}
                ):
                    await self._payments.update(
                        payment,
                        status=PaymentStatus.FAILED,
                        gateway_data={
                            **dict(payment.gateway_data or {}),
                            "stripe_event": event_type,
                        },
                        refresh=False,
                    )
            return {"received": True, "event_type": event_type}

        if normalized == PaymentProvider.ABA_PAYWAY:
            tran_id = str(event.get("tran_id", "")).strip()
            if not tran_id:
                raise PaymentException("ABA PayWay callback is missing tran_id")
            status_code = str(event.get("status", "")).strip() or "callback"
            event_type = status_code
            claim_event_id = (
                tran_id if status_code == "0" else f"{tran_id}:{status_code}"
            )
            if not await self._claim_webhook(normalized, claim_event_id, event_type):
                logger.info("Ignoring duplicate ABA PayWay webhook for %s", tran_id)
                return {"received": True, "tran_id": tran_id, "duplicate": True}
            payment = await self._payments.get_by_provider_payment_id(
                normalized, tran_id
            )
            if payment is not None and payment.order is not None:
                if (
                    payment.order.status in {OrderStatus.CANCELLED, OrderStatus.REFUNDED}
                    or payment.status
                    in {
                        PaymentStatus.PARTIALLY_REFUNDED,
                        PaymentStatus.REFUNDED,
                    }
                ):
                    logger.info(
                        "Ignoring ABA PayWay webhook for terminal order %s",
                        payment.order_id,
                    )
                    return {
                        "received": True,
                        "tran_id": tran_id,
                        "ignored": True,
                    }
                await self.complete_payment(payment.order, normalized, tran_id)
            return {"received": True, "tran_id": tran_id}

        return {"received": True}
