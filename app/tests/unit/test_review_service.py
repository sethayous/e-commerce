"""Unit tests for ReviewService."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database.session import Base
from app.core.exceptions.http import ConflictException, ValidationException
from app.core.security.tokens import hash_password
from app.models import (
    Category,
    Order,
    OrderFulfillment,
    OrderItem,
    OrderStatus,
    Product,
    User,
    UserRole,
)
from app.services.review_service import ReviewService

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


# ── Seed helpers ──────────────────────────────────────────────────────────────

async def _user(db, role=UserRole.CUSTOMER) -> User:
    u = User(
        email=f"u_{uuid.uuid4().hex[:6]}@test.com",
        username=uuid.uuid4().hex[:12],
        hashed_password=hash_password("Pass1234"),
        full_name="Test",
        role=role,
    )
    db.add(u)
    await db.flush()
    return u


async def _product(db, vendor_id) -> Product:
    cat = Category(name=f"C{uuid.uuid4().hex[:4]}", slug=uuid.uuid4().hex[:10])
    db.add(cat)
    await db.flush()
    p = Product(
        vendor_id=vendor_id, category_id=cat.id,
        name=f"Prod {uuid.uuid4().hex[:6]}",
        slug=uuid.uuid4().hex[:12],
        sku=uuid.uuid4().hex[:8],
        base_price=Decimal("29.99"),
        is_active=True,
    )
    db.add(p)
    await db.flush()
    return p


async def _delivered_order(db, user_id, vendor_id, product_id) -> Order:
    order = Order(
        order_number=f"EC-{uuid.uuid4().hex[:10]}",
        user_id=user_id,
        status=OrderStatus.DELIVERED,
        subtotal=Decimal("29.99"),
        total_amount=Decimal("29.99"),
        shipping_address={"full_name": "Test", "address_line1": "1 St", "city": "X", "country": "US", "postal_code": "00000"},
    )
    db.add(order)
    await db.flush()
    fulfillment = OrderFulfillment(
        order_id=order.id,
        vendor_id=vendor_id,
        status=OrderStatus.DELIVERED,
        subtotal=Decimal("29.99"),
        total_amount=Decimal("29.99"),
    )
    db.add(fulfillment)
    await db.flush()
    item = OrderItem(
        order_id=order.id,
        vendor_id=vendor_id,
        fulfillment_id=fulfillment.id,
        product_id=product_id,
        product_name="Prod",
        sku="SKU-001",
        quantity=1,
        unit_price=Decimal("29.99"),
        total_price=Decimal("29.99"),
    )
    db.add(item)
    await db.flush()
    return order


# ═════════════════════════════════════════════════════════════════════════════
# Tests
# ═════════════════════════════════════════════════════════════════════════════

class TestReviewSubmission:
    @pytest.mark.asyncio
    async def test_submit_review_success(self, db):
        vendor = await _user(db, UserRole.VENDOR)
        customer = await _user(db)
        product = await _product(db, vendor.id)

        service = ReviewService(db)
        review = await service.submit_review(
            user_id=customer.id,
            product_id=product.id,
            rating=5,
            title="Excellent!",
            body="Really loved this product.",
        )

        assert review.id is not None
        assert review.rating == 5
        assert review.title == "Excellent!"
        assert review.user_id == customer.id
        assert review.product_id == product.id

    @pytest.mark.asyncio
    async def test_review_without_purchase_not_verified(self, db):
        vendor = await _user(db, UserRole.VENDOR)
        customer = await _user(db)
        product = await _product(db, vendor.id)

        service = ReviewService(db)
        review = await service.submit_review(customer.id, product.id, rating=4)
        assert review.is_verified_purchase is False

    @pytest.mark.asyncio
    async def test_review_after_purchase_is_verified(self, db):
        vendor = await _user(db, UserRole.VENDOR)
        customer = await _user(db)
        product = await _product(db, vendor.id)
        await _delivered_order(db, customer.id, vendor.id, product.id)

        service = ReviewService(db)
        review = await service.submit_review(customer.id, product.id, rating=5)
        assert review.is_verified_purchase is True

    @pytest.mark.asyncio
    async def test_duplicate_review_raises_conflict(self, db):
        vendor = await _user(db, UserRole.VENDOR)
        customer = await _user(db)
        product = await _product(db, vendor.id)

        service = ReviewService(db)
        await service.submit_review(customer.id, product.id, rating=3)

        with pytest.raises(ConflictException):
            await service.submit_review(customer.id, product.id, rating=4)

    @pytest.mark.asyncio
    async def test_invalid_rating_raises_validation_error(self, db):
        vendor = await _user(db, UserRole.VENDOR)
        customer = await _user(db)
        product = await _product(db, vendor.id)

        service = ReviewService(db)
        with pytest.raises(ValidationException):
            await service.submit_review(customer.id, product.id, rating=6)

        with pytest.raises(ValidationException):
            await service.submit_review(customer.id, product.id, rating=0)

    @pytest.mark.asyncio
    async def test_review_updates_product_rating(self, db):
        from sqlalchemy import select
        vendor = await _user(db, UserRole.VENDOR)
        customer1 = await _user(db)
        customer2 = await _user(db)
        product = await _product(db, vendor.id)

        service = ReviewService(db)
        await service.submit_review(customer1.id, product.id, rating=4)
        await service.submit_review(customer2.id, product.id, rating=2)

        result = await db.execute(select(Product).where(Product.id == product.id))
        p = result.scalar_one()
        assert p.review_count == 2
        assert float(p.average_rating) == pytest.approx(3.0, abs=0.01)

    @pytest.mark.asyncio
    async def test_nonexistent_product_raises_not_found(self, db):
        customer = await _user(db)
        service = ReviewService(db)
        with pytest.raises(Exception):  # NotFoundException
            await service.submit_review(customer.id, uuid.uuid4(), rating=3)


class TestListReviews:
    @pytest.mark.asyncio
    async def test_list_reviews_returns_approved_only(self, db):
        vendor = await _user(db, UserRole.VENDOR)
        customer1 = await _user(db)
        customer2 = await _user(db)
        product = await _product(db, vendor.id)

        service = ReviewService(db)
        await service.submit_review(customer1.id, product.id, rating=5)
        r2 = await service.submit_review(customer2.id, product.id, rating=2)

        # Reject second review
        await service.moderate_review(r2.id, approved=False)

        result = await service.list_reviews(product.id, approved_only=True)
        assert result["total"] == 1
        assert all(r.is_approved for r in result["items"])

    @pytest.mark.asyncio
    async def test_list_reviews_pagination(self, db):
        vendor = await _user(db, UserRole.VENDOR)
        product = await _product(db, vendor.id)
        service = ReviewService(db)

        # Create 5 reviews from 5 different users
        for _ in range(5):
            customer = await _user(db)
            await service.submit_review(customer.id, product.id, rating=4)

        result = await service.list_reviews(product.id, page=1, page_size=3)
        assert len(result["items"]) == 3
        assert result["total"] == 5
        assert result["pages"] == 2


class TestModerationAndHelpful:
    @pytest.mark.asyncio
    async def test_mark_helpful_increments_counter(self, db):
        vendor = await _user(db, UserRole.VENDOR)
        customer = await _user(db)
        voter = await _user(db)
        product = await _product(db, vendor.id)

        service = ReviewService(db)
        review = await service.submit_review(customer.id, product.id, rating=5)
        assert review.helpful_votes == 0

        updated = await service.mark_helpful(review.id, user_id=voter.id)
        assert updated.helpful_votes == 1

        duplicate = await service.mark_helpful(review.id, user_id=voter.id)
        assert duplicate.helpful_votes == 1

        other_voter = await _user(db)
        second = await service.mark_helpful(review.id, user_id=other_voter.id)
        assert second.helpful_votes == 2

    @pytest.mark.asyncio
    async def test_mark_helpful_requires_user_and_approved_review(self, db):
        from app.core.exceptions.http import NotFoundException

        vendor = await _user(db, UserRole.VENDOR)
        customer = await _user(db)
        product = await _product(db, vendor.id)

        service = ReviewService(db)
        review = await service.submit_review(customer.id, product.id, rating=5)

        with pytest.raises(ValidationException):
            await service.mark_helpful(review.id, user_id=None)  # type: ignore[arg-type]

        await service.moderate_review(review.id, approved=False)
        with pytest.raises(NotFoundException):
            await service.mark_helpful(review.id, user_id=customer.id)

    @pytest.mark.asyncio
    async def test_update_review_resets_approval_and_preserves_verification(self, db):
        from app.schemas.review import ReviewUpdateRequest

        vendor = await _user(db, UserRole.VENDOR)
        customer = await _user(db)
        product = await _product(db, vendor.id)
        await _delivered_order(db, customer.id, vendor.id, product.id)

        service = ReviewService(db)
        review = await service.submit_review(
            customer.id, product.id, rating=5, title="  Great  ", body="  Body  "
        )
        assert review.is_verified_purchase is True
        assert review.title == "Great"
        assert review.body == "Body"

        updated = await service.update(
            review.id,
            customer.id,
            ReviewUpdateRequest(rating=2, title="  Changed  ", body=""),
        )
        assert updated.is_approved is False
        assert updated.is_verified_purchase is True
        assert updated.rating == 2
        assert updated.title == "Changed"
        assert updated.body is None
        await db.refresh(product)
        assert product.review_count == 0

    @pytest.mark.asyncio
    async def test_moderate_reject_updates_rating(self, db):
        from sqlalchemy import select
        vendor = await _user(db, UserRole.VENDOR)
        c1 = await _user(db)
        c2 = await _user(db)
        product = await _product(db, vendor.id)

        service = ReviewService(db)
        await service.submit_review(c1.id, product.id, rating=5)
        r2 = await service.submit_review(c2.id, product.id, rating=1)

        # Before rejection: avg = (5+1)/2 = 3.0
        result = await db.execute(select(Product).where(Product.id == product.id))
        assert float(result.scalar_one().average_rating) == pytest.approx(3.0, abs=0.01)

        # Reject the 1-star review
        await service.moderate_review(r2.id, approved=False)

        # After rejection: avg = 5.0
        result = await db.execute(select(Product).where(Product.id == product.id))
        p = result.scalar_one()
        assert float(p.average_rating) == pytest.approx(5.0, abs=0.01)
        assert p.review_count == 1

    @pytest.mark.asyncio
    async def test_mark_helpful_tolerates_concurrent_vote_race(self, db, monkeypatch):
        from sqlalchemy.exc import IntegrityError

        vendor = await _user(db, UserRole.VENDOR)
        customer = await _user(db)
        voter = await _user(db)
        product = await _product(db, vendor.id)
        service = ReviewService(db)
        review = await service.submit_review(customer.id, product.id, rating=5)

        async def duplicate_vote(*_args, **_kwargs):
            raise IntegrityError("insert", {}, Exception("unique constraint"))

        monkeypatch.setattr(service._reviews, "add_helpful_vote", duplicate_vote)
        result = await service.mark_helpful(review.id, voter.id)
        assert result.helpful_votes == 0

    @pytest.mark.asyncio
    async def test_service_bounds_review_content_on_submit_and_update(self, db):
        from app.schemas.review import ReviewUpdateRequest

        vendor = await _user(db, UserRole.VENDOR)
        customer = await _user(db)
        product = await _product(db, vendor.id)
        service = ReviewService(db)

        with pytest.raises(ValidationException):
            await service.submit_review(
                customer.id, product.id, rating=5, body="x" * 5001
            )
        with pytest.raises(ValidationException):
            await service.submit_review(
                customer.id, product.id, rating=5, title="x" * 256
            )

        review = await service.submit_review(customer.id, product.id, rating=5)
        with pytest.raises(ValidationException):
            await service.update(
                review.id,
                customer.id,
                ReviewUpdateRequest.model_construct(title="x" * 300),
            )
