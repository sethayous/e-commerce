"""Stripe-backed customer payment method management."""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.settings import settings
from app.core.exceptions.http import NotFoundException, PaymentException
from app.models.auth.user import User
from app.models.payments.saved_payment_method import SavedPaymentMethod
from app.repositories.saved_payment_method_repository import (
    SavedPaymentMethodRepository,
)
from app.repositories.user_repository import UserRepository
from app.schemas.saved_payment_method import (
    PaymentMethodSyncRequest,
    SavedPaymentMethodUpdateRequest,
)

try:
    import stripe  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover - runtime dependency
    stripe = None  # type: ignore[assignment]


def _value(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _stripe_ready() -> Any:
    if stripe is None:
        raise PaymentException(
            "Stripe support is unavailable because the stripe package is not installed"
        )
    secret = settings.STRIPE_SECRET_KEY.get_secret_value().strip()
    if not secret:
        raise PaymentException("STRIPE_SECRET_KEY is not configured")
    stripe.api_key = secret
    return stripe


class SavedPaymentMethodService:
    """Store only Stripe references and safe card summaries in PhsarKhmer."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._methods = SavedPaymentMethodRepository(db)
        self._users = UserRepository(db)

    async def list_for_user(self, user_id: UUID) -> list[SavedPaymentMethod]:
        return await self._methods.list_for_user(user_id)

    async def _get(
        self,
        user_id: UUID,
        payment_method_id: UUID,
        *,
        for_update: bool = False,
    ) -> SavedPaymentMethod:
        method = await self._methods.get_for_user(
            payment_method_id,
            user_id,
            for_update=for_update,
        )
        if method is None:
            raise NotFoundException("Saved payment method", payment_method_id)
        return method

    async def _ensure_stripe_customer(self, user: User) -> str:
        sdk = _stripe_ready()
        if user.stripe_customer_id:
            return user.stripe_customer_id

        try:
            customer = await asyncio.to_thread(
                sdk.Customer.create,
                email=user.email,
                name=user.full_name,
                metadata={"phsarkhmer_user_id": str(user.id)},
            )
        except Exception as exc:
            raise PaymentException(f"Could not create Stripe customer: {exc}") from exc

        customer_id = str(_value(customer, "id", ""))
        if not customer_id:
            raise PaymentException("Stripe did not return a customer reference")
        await self._users.update(user, stripe_customer_id=customer_id, refresh=True)
        return customer_id

    async def create_setup_intent(self, user: User) -> str:
        sdk = _stripe_ready()
        customer_id = await self._ensure_stripe_customer(user)
        try:
            intent = await asyncio.to_thread(
                sdk.SetupIntent.create,
                customer=customer_id,
                payment_method_types=["card"],
                usage="on_session",
                metadata={"phsarkhmer_user_id": str(user.id)},
            )
        except Exception as exc:
            raise PaymentException(
                f"Could not initialize saved card form: {exc}"
            ) from exc

        client_secret = str(_value(intent, "client_secret", "") or "")
        if not client_secret:
            raise PaymentException("Stripe did not return a setup client secret")
        return client_secret

    async def sync_setup_intent(
        self,
        user: User,
        payload: PaymentMethodSyncRequest,
    ) -> SavedPaymentMethod:
        sdk = _stripe_ready()
        customer_id = await self._ensure_stripe_customer(user)
        try:
            intent = await asyncio.to_thread(
                sdk.SetupIntent.retrieve,
                payload.setup_intent_id,
                expand=["payment_method"],
            )
        except Exception as exc:
            raise PaymentException(f"Could not verify the saved card: {exc}") from exc

        intent_customer = _value(intent, "customer")
        intent_customer_id = str(_value(intent_customer, "id", intent_customer) or "")
        metadata = _value(intent, "metadata", {}) or {}
        referenced_user = str(_value(metadata, "phsarkhmer_user_id", "") or "")
        if intent_customer_id != customer_id or (
            referenced_user and referenced_user != str(user.id)
        ):
            raise PaymentException("This saved card does not belong to your account")
        if str(_value(intent, "status", "")) != "succeeded":
            raise PaymentException("Card setup has not completed successfully")

        payment_method = _value(intent, "payment_method")
        payment_method_id = str(_value(payment_method, "id", payment_method) or "")
        if not payment_method_id:
            raise PaymentException("Stripe payment method reference is missing")
        if not hasattr(payment_method, "card") and not isinstance(payment_method, dict):
            payment_method = await asyncio.to_thread(
                sdk.PaymentMethod.retrieve,
                payment_method_id,
            )

        card = _value(payment_method, "card", {}) or {}
        billing = _value(payment_method, "billing_details", {}) or {}
        billing_address = _value(billing, "address", {}) or {}
        existing = await self._methods.get_by_provider_reference(
            user.id,
            "stripe",
            payment_method_id,
        )
        methods = await self._methods.list_for_user(user.id)
        make_default = (
            payload.is_default or not methods or bool(existing and existing.is_default)
        )

        values = {
            "provider_customer_id": customer_id,
            "label": payload.label.strip(),
            "card_brand": str(_value(card, "brand", "card") or "card"),
            "card_last4": str(_value(card, "last4", "") or "")[-4:],
            "exp_month": int(_value(card, "exp_month", 1) or 1),
            "exp_year": int(_value(card, "exp_year", 0) or 0),
            "cardholder_name": _value(billing, "name"),
            "billing_address": {
                key: _value(billing_address, key)
                for key in (
                    "line1",
                    "line2",
                    "city",
                    "state",
                    "postal_code",
                    "country",
                )
                if _value(billing_address, key) is not None
            }
            or None,
            "is_default": make_default,
        }

        if make_default:
            await self._methods.clear_default_for_user(
                user.id,
                exclude_payment_method_id=existing.id if existing else None,
            )
            try:
                await asyncio.to_thread(
                    sdk.Customer.modify,
                    customer_id,
                    invoice_settings={"default_payment_method": payment_method_id},
                )
            except Exception as exc:
                raise PaymentException(
                    f"Could not set the Stripe default card: {exc}"
                ) from exc

        if existing:
            return await self._methods.update(existing, values, refresh=True)
        return await self._methods.create(
            user_id=user.id,
            provider="stripe",
            provider_payment_method_id=payment_method_id,
            **values,
        )

    async def update(
        self,
        user_id: UUID,
        payment_method_id: UUID,
        payload: SavedPaymentMethodUpdateRequest,
    ) -> SavedPaymentMethod:
        sdk = _stripe_ready()
        method = await self._get(user_id, payment_method_id, for_update=True)
        values = payload.model_dump(exclude_unset=True)
        billing_updates: dict[str, Any] = {}
        if "cardholder_name" in values:
            billing_updates["name"] = values["cardholder_name"]
        if "billing_address" in values:
            address = values["billing_address"]
            billing_updates["address"] = address or {}
        if billing_updates:
            try:
                await asyncio.to_thread(
                    sdk.PaymentMethod.modify,
                    method.provider_payment_method_id,
                    billing_details=billing_updates,
                )
            except Exception as exc:
                raise PaymentException(
                    f"Could not update the Stripe payment method: {exc}"
                ) from exc
        return await self._methods.update(method, values, refresh=True)

    async def set_default(
        self,
        user_id: UUID,
        payment_method_id: UUID,
    ) -> SavedPaymentMethod:
        sdk = _stripe_ready()
        method = await self._get(user_id, payment_method_id, for_update=True)
        await self._methods.clear_default_for_user(
            user_id,
            exclude_payment_method_id=payment_method_id,
        )
        try:
            await asyncio.to_thread(
                sdk.Customer.modify,
                method.provider_customer_id,
                invoice_settings={
                    "default_payment_method": method.provider_payment_method_id
                },
            )
        except Exception as exc:
            raise PaymentException(f"Could not set the default card: {exc}") from exc
        return await self._methods.update(method, is_default=True, refresh=True)

    async def delete(self, user_id: UUID, payment_method_id: UUID) -> None:
        sdk = _stripe_ready()
        method = await self._get(user_id, payment_method_id, for_update=True)
        was_default = method.is_default
        customer_id = method.provider_customer_id
        try:
            await asyncio.to_thread(
                sdk.PaymentMethod.detach,
                method.provider_payment_method_id,
            )
        except Exception as exc:
            raise PaymentException(f"Could not remove the saved card: {exc}") from exc

        await self._methods.delete(method)
        if not was_default:
            return

        remaining = await self._methods.list_for_user(user_id)
        next_method = remaining[0] if remaining else None
        try:
            await asyncio.to_thread(
                sdk.Customer.modify,
                customer_id,
                invoice_settings={
                    "default_payment_method": (
                        next_method.provider_payment_method_id
                        if next_method is not None
                        else None
                    )
                },
            )
        except Exception as exc:
            raise PaymentException(
                f"Card was removed, but the Stripe default could not be updated: {exc}"
            ) from exc
        if next_method is not None:
            await self._methods.update(next_method, is_default=True, refresh=False)
