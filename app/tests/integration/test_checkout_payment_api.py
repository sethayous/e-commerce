"""Integration tests for checkout/payment API integrity and ownership."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.database.session import Base, get_db
from app.main import create_app
from app.models import (
    Cart,
    CartItem,
    Inventory,
    Order,
    Payment,
    Product,
    ProductVariant,
    SavedPaymentMethod,
    UserRole,
)
from app.models.enums.order import OrderStatus
from app.models.enums.payment import PaymentProvider, PaymentStatus
from app.services import saved_payment_method_service as saved_method_module
from app.services.order_service import OrderService
from app.services.payment_service import PaymentService
from app.tests.factories import (
    add_to_cart,
    checkout_payload,
    checkout_payload_dict,
    seed_user,
    seed_variant,
)

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"
pytestmark = pytest.mark.integration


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


@pytest_asyncio.fixture
async def client(db: AsyncSession) -> AsyncClient:
    app = create_app()

    async def _override_db():
        yield db

    app.dependency_overrides[get_db] = _override_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


async def _auth_headers(client: AsyncClient, email: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Pass1234"},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def _order_count(db: AsyncSession, *, user_id=None) -> int:
    stmt = select(func.count(Order.id))
    if user_id is not None:
        stmt = stmt.where(Order.user_id == user_id)
    return int((await db.execute(stmt)).scalar_one())


async def _cart_item_count(db: AsyncSession, *, user_id) -> int:
    stmt = (
        select(func.count(CartItem.id))
        .join(Cart, CartItem.cart_id == Cart.id)
        .where(Cart.user_id == user_id)
    )
    return int((await db.execute(stmt)).scalar_one())


async def _seed_order(
    db: AsyncSession,
    *,
    price: Decimal = Decimal("25.00"),
    quantity: int = 1,
) -> tuple:
    vendor = await seed_user(
        db, role=UserRole.VENDOR, aba_qr_url="/static/vendor-qr/test.png"
    )
    customer = await seed_user(db)
    variant = await seed_variant(db, vendor.id, price=price, stock=10)
    await add_to_cart(db, customer.id, variant, quantity=quantity)
    order = await OrderService(db).checkout(customer.id, checkout_payload())
    return vendor, customer, variant, order


class TestCheckoutApiIntegrity:
    @pytest.mark.asyncio
    async def test_header_idempotency_replays_after_cart_cleared(self, client, db):
        vendor = await seed_user(
            db, role=UserRole.VENDOR, aba_qr_url="/static/vendor-qr/test.png"
        )
        customer = await seed_user(db)
        variant = await seed_variant(db, vendor.id, price=Decimal("25.00"), stock=5)
        await add_to_cart(db, customer.id, variant, quantity=2)
        headers = await _auth_headers(client, customer.email)
        headers["Idempotency-Key"] = "checkout-key-1"

        first = await client.post(
            "/api/v1/orders/checkout",
            headers=headers,
            json=checkout_payload_dict(),
        )
        assert first.status_code == 201, first.text
        first_body = first.json()
        assert Decimal(str(first_body["subtotal"])) == Decimal("50.00")
        assert first_body["items"][0]["quantity"] == 2
        assert await _cart_item_count(db, user_id=customer.id) == 0

        second = await client.post(
            "/api/v1/orders/checkout",
            headers=headers,
            json=checkout_payload_dict(),
        )
        assert second.status_code == 201, second.text
        assert second.json()["id"] == first_body["id"]
        assert len(second.json()["items"]) == 1
        assert await _order_count(db, user_id=customer.id) == 1

        fetched = await client.get(
            f"/api/v1/orders/{first_body['id']}",
            headers={"Authorization": headers["Authorization"]},
        )
        assert fetched.status_code == 200
        assert fetched.json()["id"] == first_body["id"]

    @pytest.mark.asyncio
    async def test_payload_and_header_key_precedence_and_conflict(self, client, db):
        vendor = await seed_user(
            db, role=UserRole.VENDOR, aba_qr_url="/static/vendor-qr/test.png"
        )
        customer = await seed_user(db)
        variant = await seed_variant(db, vendor.id, stock=5)
        await add_to_cart(db, customer.id, variant)
        auth = await _auth_headers(client, customer.email)

        mismatch = await client.post(
            "/api/v1/orders/checkout",
            headers={**auth, "Idempotency-Key": "key-b"},
            json=checkout_payload_dict(idempotency_key="key-a"),
        )
        assert mismatch.status_code == 422, mismatch.text

        bad_header = await client.post(
            "/api/v1/orders/checkout",
            headers={**auth, "Idempotency-Key": "bad key"},
            json=checkout_payload_dict(),
        )
        assert bad_header.status_code == 422, bad_header.text
        assert await _order_count(db, user_id=customer.id) == 0
        assert await _cart_item_count(db, user_id=customer.id) == 1

        created = await client.post(
            "/api/v1/orders/checkout",
            headers={**auth, "Idempotency-Key": "key-a"},
            json=checkout_payload_dict(idempotency_key="  key-a  "),
        )
        assert created.status_code == 201, created.text
        order_id = created.json()["id"]

        order = (
            await db.execute(select(Order).where(Order.id == uuid.UUID(order_id)))
        ).scalar_one()
        assert order.idempotency_key == "key-a"

        replay = await client.post(
            "/api/v1/orders/checkout",
            headers=auth,
            json=checkout_payload_dict(idempotency_key="key-a"),
        )
        assert replay.status_code == 201, replay.text
        assert replay.json()["id"] == order_id
        assert await _order_count(db, user_id=customer.id) == 1

    @pytest.mark.asyncio
    async def test_strict_checkout_rejects_injected_totals_and_bad_address(
        self, client, db
    ):
        vendor = await seed_user(
            db, role=UserRole.VENDOR, aba_qr_url="/static/vendor-qr/test.png"
        )
        customer = await seed_user(db)
        variant = await seed_variant(db, vendor.id, price=Decimal("25.00"), stock=5)
        await add_to_cart(db, customer.id, variant)
        headers = await _auth_headers(client, customer.email)
        base = checkout_payload_dict()

        extra_total = await client.post(
            "/api/v1/orders/checkout",
            headers=headers,
            json={**base, "total_amount": "0.01"},
        )
        assert extra_total.status_code == 422, extra_total.text

        injected_items = await client.post(
            "/api/v1/orders/checkout",
            headers=headers,
            json={
                **base,
                "items": [
                    {
                        "variant_id": str(variant.id),
                        "quantity": 1,
                        "unit_price": "0.01",
                    }
                ],
            },
        )
        assert injected_items.status_code == 422, injected_items.text

        missing_address_field = dict(base["shipping_address"])
        missing_address_field.pop("postal_code")
        bad_address = await client.post(
            "/api/v1/orders/checkout",
            headers=headers,
            json={**base, "shipping_address": missing_address_field},
        )
        assert bad_address.status_code == 422, bad_address.text

        extra_address_field = {
            **base["shipping_address"],
            "delivery_instructions": "leave at door",
        }
        unknown_address = await client.post(
            "/api/v1/orders/checkout",
            headers=headers,
            json={**base, "shipping_address": extra_address_field},
        )
        assert unknown_address.status_code == 422, unknown_address.text

        blank_city = {**base["shipping_address"], "city": "   "}
        blank_city_response = await client.post(
            "/api/v1/orders/checkout",
            headers=headers,
            json={**base, "shipping_address": blank_city},
        )
        assert blank_city_response.status_code == 422, blank_city_response.text
        assert await _order_count(db, user_id=customer.id) == 0
        assert await _cart_item_count(db, user_id=customer.id) == 1

        valid = await client.post(
            "/api/v1/orders/checkout", headers=headers, json=base
        )
        assert valid.status_code == 201, valid.text
        body = valid.json()
        assert Decimal(str(body["items"][0]["unit_price"])) == Decimal("25.00")
        assert Decimal(str(body["subtotal"])) == Decimal("25.00")

    @pytest.mark.asyncio
    async def test_failed_checkout_rolls_back_reservations_and_keeps_cart(
        self, client, db
    ):
        vendor = await seed_user(
            db, role=UserRole.VENDOR, aba_qr_url="/static/vendor-qr/test.png"
        )
        customer = await seed_user(db)
        variant = await seed_variant(db, vendor.id, stock=5)
        await add_to_cart(db, customer.id, variant, quantity=2)
        headers = await _auth_headers(client, customer.email)

        failed = await client.post(
            "/api/v1/orders/checkout",
            headers=headers,
            json=checkout_payload_dict(coupon_code="DOES-NOT-EXIST"),
        )
        assert failed.status_code == 422, failed.text
        assert await _order_count(db, user_id=customer.id) == 0
        assert await _cart_item_count(db, user_id=customer.id) == 1
        inventory = (
            await db.execute(
                select(Inventory)
                .where(Inventory.variant_id == variant.id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        assert inventory.quantity_reserved == 0

        created = await client.post(
            "/api/v1/orders/checkout",
            headers=headers,
            json=checkout_payload_dict(),
        )
        assert created.status_code == 201, created.text
        refreshed = (
            await db.execute(
                select(Inventory)
                .where(Inventory.variant_id == variant.id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        assert refreshed.quantity_reserved == 2
        assert refreshed.quantity_on_hand == 5


class TestOrderPaymentApiOwnership:
    @pytest.mark.asyncio
    async def test_customers_cannot_access_or_mutate_another_customers_order(
        self, client, db
    ):
        _vendor, customer_a, _variant, order = await _seed_order(db)
        customer_b = await seed_user(db)
        order_id = order.id
        headers_a = await _auth_headers(client, customer_a.email)
        headers_b = await _auth_headers(client, customer_b.email)

        unauthenticated = await client.get(f"/api/v1/orders/{order_id}")
        assert unauthenticated.status_code == 401

        listed = await client.get("/api/v1/orders", headers=headers_b)
        assert listed.status_code == 200
        assert listed.json()["items"] == []

        assert (
            await client.get(f"/api/v1/orders/{order_id}", headers=headers_b)
        ).status_code == 404
        assert (
            await client.post(f"/api/v1/orders/{order_id}/cancel", headers=headers_b)
        ).status_code == 404
        assert (
            await client.get(f"/api/v1/payments/orders/{order_id}", headers=headers_b)
        ).status_code == 404
        assert (
            await client.post(
                "/api/v1/payments/process",
                headers=headers_b,
                json={"order_id": str(order_id), "provider": "cod"},
            )
        ).status_code == 404
        assert (
            await client.post(
                "/api/v1/payments/complete",
                headers=headers_b,
                json={"order_id": str(order_id), "provider": "cod"},
            )
        ).status_code == 404
        assert (
            await client.post(
                f"/api/v1/payments/orders/{order_id}/aba-submitted",
                headers=headers_b,
            )
        ).status_code == 404
        assert (
            await client.get(
                f"/api/v1/shipments/orders/{order_id}", headers=headers_b
            )
        ).status_code == 404
        assert (
            await client.post(
                f"/api/v1/orders/{order_id}/confirm", headers=headers_b
            )
        ).status_code == 403

        owner_view = await client.get(
            f"/api/v1/orders/{order_id}", headers=headers_a
        )
        assert owner_view.status_code == 200
        assert owner_view.json()["status"] == OrderStatus.PENDING.value
        assert await _order_count(db, user_id=customer_b.id) == 0
        assert await _order_count(db, user_id=customer_a.id) == 1

    @pytest.mark.asyncio
    async def test_payment_process_and_complete_enforce_ownership_and_cod_confirms(
        self, client, db
    ):
        _vendor, customer_a, _variant, order = await _seed_order(db)
        customer_b = await seed_user(db)
        order_id = order.id
        headers_a = await _auth_headers(client, customer_a.email)
        headers_b = await _auth_headers(client, customer_b.email)

        foreign_process = await client.post(
            "/api/v1/payments/process",
            headers=headers_b,
            json={"order_id": str(order_id), "provider": "cod"},
        )
        assert foreign_process.status_code == 404, foreign_process.text

        initiated = await client.post(
            "/api/v1/payments/process",
            headers=headers_a,
            json={"order_id": str(order_id), "provider": "cod"},
        )
        assert initiated.status_code == 200, initiated.text
        body = initiated.json()
        assert body["payment"]["provider"] == "cod"
        assert body["payment"]["status"] == PaymentStatus.PENDING.value
        assert body["action"]["type"] == "none"
        payment_id = body["payment"]["id"]
        await db.refresh(order, ["payment"])

        confirmed = await client.get(
            f"/api/v1/orders/{order_id}", headers=headers_a
        )
        assert confirmed.status_code == 200
        assert confirmed.json()["status"] == OrderStatus.CONFIRMED.value

        payment_count = (
            await db.execute(
                select(func.count(Payment.id)).where(Payment.order_id == order_id)
            )
        ).scalar_one()
        assert payment_count == 1

        foreign_read = await client.get(
            f"/api/v1/payments/orders/{order_id}", headers=headers_b
        )
        assert foreign_read.status_code == 404
        foreign_complete = await client.post(
            "/api/v1/payments/complete",
            headers=headers_b,
            json={"order_id": str(order_id), "provider": "cod"},
        )
        assert foreign_complete.status_code == 404

        owner_payment = await client.get(
            f"/api/v1/payments/orders/{order_id}", headers=headers_a
        )
        assert owner_payment.status_code == 200
        assert owner_payment.json()["id"] == payment_id

        owner_complete = await client.post(
            "/api/v1/payments/complete",
            headers=headers_a,
            json={"order_id": str(order_id), "provider": "cod"},
        )
        assert owner_complete.status_code == 200, owner_complete.text
        assert owner_complete.json()["id"] == payment_id

        foreign_aba = await client.post(
            f"/api/v1/payments/orders/{order_id}/aba-submitted",
            headers=headers_b,
        )
        assert foreign_aba.status_code == 404
        owner_aba = await client.post(
            f"/api/v1/payments/orders/{order_id}/aba-submitted",
            headers=headers_a,
        )
        assert owner_aba.status_code == 402, owner_aba.text

    @pytest.mark.asyncio
    async def test_refund_route_is_admin_only_strict_and_forwards_fields(
        self, client, db, monkeypatch
    ):
        _vendor, customer, _variant, order = await _seed_order(db)
        admin = await seed_user(db, role=UserRole.ADMIN)
        order_id = order.id
        payment = Payment(
            order_id=order_id,
            provider=PaymentProvider.STRIPE,
            provider_payment_id="cs_ref_api",
            amount=order.total_amount,
            currency="USD",
            status=PaymentStatus.SUCCEEDED,
            refunded_amount=Decimal("0.00"),
            gateway_data={},
        )
        db.add(payment)
        await db.flush()
        await db.refresh(payment)
        await db.refresh(order, ["payment"])
        payment_id = payment.id

        customer_headers = await _auth_headers(client, customer.email)
        admin_headers = await _auth_headers(client, admin.email)
        url = f"/api/v1/payments/orders/{order_id}/refund"

        forbidden = await client.post(
            url,
            headers=customer_headers,
            json={"amount": "5.00"},
        )
        assert forbidden.status_code == 403

        for payload in (
            {"amount": "5.00", "unexpected": "value"},
            {"amount": "5.00", "currency": "US"},
            {"amount": "5.00", "idempotency_key": "bad key"},
        ):
            invalid = await client.post(url, headers=admin_headers, json=payload)
            assert invalid.status_code == 422, invalid.text

        captured: dict = {}

        async def fake_refund(
            self,
            target,
            amount,
            *,
            currency=None,
            idempotency_key=None,
            performed_by=None,
        ):
            captured.update(
                {
                    "payment_id": target.id,
                    "amount": amount,
                    "currency": currency,
                    "idempotency_key": idempotency_key,
                    "performed_by": performed_by,
                }
            )
            return target

        monkeypatch.setattr(PaymentService, "refund_payment", fake_refund)
        refunded = await client.post(
            url,
            headers=admin_headers,
            json={
                "amount": "5.00",
                "currency": "usd",
                "idempotency_key": "  refund-key-1  ",
            },
        )
        assert refunded.status_code == 200, refunded.text
        assert refunded.json()["id"] == str(payment_id)
        assert captured == {
            "payment_id": payment_id,
            "amount": Decimal("5.00"),
            "currency": "usd",
            "idempotency_key": "refund-key-1",
            "performed_by": admin.id,
        }

    @pytest.mark.asyncio
    async def test_admin_order_status_is_role_guarded_and_follows_state_machine(
        self, client, db
    ):
        vendor, customer, _variant, order = await _seed_order(db)
        admin = await seed_user(db, role=UserRole.ADMIN)
        order_id = order.id
        admin_headers = await _auth_headers(client, admin.email)
        vendor_headers = await _auth_headers(client, vendor.email)
        customer_headers = await _auth_headers(client, customer.email)
        url = f"/api/v1/orders/{order_id}/status"

        customer_attempt = await client.patch(
            url, headers=customer_headers, json={"status": "processing"}
        )
        assert customer_attempt.status_code == 403
        vendor_attempt = await client.patch(
            url, headers=vendor_headers, json={"status": "processing"}
        )
        assert vendor_attempt.status_code == 403

        skipped = await client.patch(
            url, headers=admin_headers, json={"status": "processing"}
        )
        assert skipped.status_code == 422, skipped.text

        confirmed = await client.patch(
            url, headers=admin_headers, json={"status": "confirmed"}
        )
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["status"] == OrderStatus.CONFIRMED.value

        processing = await client.patch(
            url, headers=admin_headers, json={"status": "processing"}
        )
        assert processing.status_code == 200, processing.text
        assert processing.json()["status"] == OrderStatus.PROCESSING.value

        downgrade = await client.patch(
            url, headers=admin_headers, json={"status": "confirmed"}
        )
        assert downgrade.status_code == 422, downgrade.text

        cancel = await client.post(
            f"/api/v1/orders/{order_id}/cancel", headers=customer_headers
        )
        assert cancel.status_code == 422, cancel.text


class TestCustomerResourceOwnership:
    @pytest.mark.asyncio
    async def test_addresses_are_scoped_to_owner(self, client, db):
        customer_a = await seed_user(db)
        customer_b = await seed_user(db)
        headers_a = await _auth_headers(client, customer_a.email)
        headers_b = await _auth_headers(client, customer_b.email)

        created = await client.post(
            "/api/v1/users/me/addresses",
            headers=headers_a,
            json={
                "label": "Home",
                "full_name": "Alice Buyer",
                "phone": "+123456789",
                "address_line1": "1 Main St",
                "city": "Testville",
                "state": "TS",
                "country": "US",
                "postal_code": "10001",
                "is_default": True,
            },
        )
        assert created.status_code == 201, created.text
        address_id = created.json()["id"]

        foreign_list = await client.get(
            "/api/v1/users/me/addresses", headers=headers_b
        )
        assert foreign_list.status_code == 200
        assert foreign_list.json() == []
        assert (
            await client.get(
                f"/api/v1/users/me/addresses/{address_id}", headers=headers_b
            )
        ).status_code == 404
        assert (
            await client.patch(
                f"/api/v1/users/me/addresses/{address_id}",
                headers=headers_b,
                json={"city": "Hacked"},
            )
        ).status_code == 404
        assert (
            await client.put(
                f"/api/v1/users/me/addresses/{address_id}/default",
                headers=headers_b,
            )
        ).status_code == 404
        assert (
            await client.delete(
                f"/api/v1/users/me/addresses/{address_id}", headers=headers_b
            )
        ).status_code == 404

        owner_view = await client.get(
            f"/api/v1/users/me/addresses/{address_id}", headers=headers_a
        )
        assert owner_view.status_code == 200
        assert owner_view.json()["city"] == "Testville"
        owner_list = await client.get(
            "/api/v1/users/me/addresses", headers=headers_a
        )
        assert [entry["id"] for entry in owner_list.json()] == [address_id]

    @pytest.mark.asyncio
    async def test_saved_payment_methods_are_scoped_to_owner(
        self, client, db, monkeypatch
    ):
        customer_a = await seed_user(db)
        customer_b = await seed_user(db)
        headers_a = await _auth_headers(client, customer_a.email)
        headers_b = await _auth_headers(client, customer_b.email)
        method = SavedPaymentMethod(
            user_id=customer_a.id,
            provider="stripe",
            provider_customer_id="cus_owner",
            provider_payment_method_id=f"pm_{uuid.uuid4().hex}",
            label="Original card",
            card_brand="visa",
            card_last4="4242",
            exp_month=12,
            exp_year=2030,
            is_default=True,
        )
        db.add(method)
        await db.flush()
        await db.refresh(method)
        method_id = method.id

        sentinel = object()
        monkeypatch.setattr(
            saved_method_module, "_stripe_ready", lambda: sentinel
        )

        foreign_list = await client.get(
            "/api/v1/users/me/payment-methods", headers=headers_b
        )
        assert foreign_list.status_code == 200
        assert foreign_list.json() == []
        assert (
            await client.patch(
                f"/api/v1/users/me/payment-methods/{method_id}",
                headers=headers_b,
                json={"label": "Stolen"},
            )
        ).status_code == 404
        assert (
            await client.put(
                f"/api/v1/users/me/payment-methods/{method_id}/default",
                headers=headers_b,
            )
        ).status_code == 404
        assert (
            await client.delete(
                f"/api/v1/users/me/payment-methods/{method_id}", headers=headers_b
            )
        ).status_code == 404

        owner_list = await client.get(
            "/api/v1/users/me/payment-methods", headers=headers_a
        )
        assert owner_list.status_code == 200
        assert [entry["id"] for entry in owner_list.json()] == [
            str(method_id)
        ]
        renamed = await client.patch(
            f"/api/v1/users/me/payment-methods/{method_id}",
            headers=headers_a,
            json={"label": "Renamed card"},
        )
        assert renamed.status_code == 200, renamed.text
        assert renamed.json()["label"] == "Renamed card"
        assert renamed.json()["is_default"] is True


class TestVendorResourceOwnership:
    @pytest.mark.asyncio
    async def test_vendor_cannot_manage_other_vendors_products_or_orders(
        self, client, db
    ):
        vendor_a = await seed_user(
            db, role=UserRole.VENDOR, aba_qr_url="/static/vendor-qr/a.png"
        )
        vendor_b = await seed_user(
            db, role=UserRole.VENDOR, aba_qr_url="/static/vendor-qr/b.png"
        )
        customer = await seed_user(db)
        variant = await seed_variant(
            db, vendor_a.id, price=Decimal("25.00"), stock=10, name="Original"
        )
        product = variant.product
        product_id = product.id
        variant_id = variant.id
        original_product_name = product.name
        original_variant_name = variant.name

        await add_to_cart(db, customer.id, variant)
        order = await OrderService(db).checkout(customer.id, checkout_payload())
        order_id = order.id

        headers_a = await _auth_headers(client, vendor_a.email)
        headers_b = await _auth_headers(client, vendor_b.email)
        customer_headers = await _auth_headers(client, customer.email)

        assert (
            await client.get(
                f"/api/v1/vendor/products/{product_id}", headers=headers_b
            )
        ).status_code == 403
        assert (
            await client.patch(
                f"/api/v1/products/{product_id}",
                headers=headers_b,
                json={"name": "Hijacked"},
            )
        ).status_code == 403
        assert (
            await client.delete(
                f"/api/v1/products/{product_id}", headers=headers_b
            )
        ).status_code == 403
        assert (
            await client.patch(
                f"/api/v1/products/variants/{variant_id}",
                headers=headers_b,
                json={"name": "Hijacked"},
            )
        ).status_code == 403
        assert (
            await client.delete(
                f"/api/v1/products/variants/{variant_id}", headers=headers_b
            )
        ).status_code == 403

        refreshed_product = (
            await db.execute(
                select(Product)
                .where(Product.id == product_id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        assert refreshed_product.name == original_product_name
        assert refreshed_product.is_active is True
        refreshed_variant = (
            await db.execute(
                select(ProductVariant)
                .where(ProductVariant.id == variant_id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        assert refreshed_variant.name == original_variant_name
        assert refreshed_variant.is_active is True

        foreign_status = await client.patch(
            f"/api/v1/vendor/orders/{order_id}/status",
            headers=headers_b,
            json={"status": "processing"},
        )
        assert foreign_status.status_code == 404, foreign_status.text
        foreign_confirm = await client.post(
            f"/api/v1/vendor/orders/{order_id}/confirm-aba-payment",
            headers=headers_b,
        )
        assert foreign_confirm.status_code == 404, foreign_confirm.text

        owner_invalid_transition = await client.patch(
            f"/api/v1/vendor/orders/{order_id}/status",
            headers=headers_a,
            json={"status": "processing"},
        )
        assert owner_invalid_transition.status_code == 422, (
            owner_invalid_transition.text
        )
        refreshed_order = (
            await db.execute(
                select(Order)
                .where(Order.id == order_id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        assert refreshed_order.status == OrderStatus.PENDING

        customer_vendor = await client.get(
            "/api/v1/vendor/profile", headers=customer_headers
        )
        assert customer_vendor.status_code == 403
        vendor_admin = await client.get(
            "/api/v1/admin/vendors", headers=headers_a
        )
        assert vendor_admin.status_code == 403
