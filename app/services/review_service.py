"""
Review service.

Handles product review submission, validation, listing, and
automatic update of product aggregate rating (average + count).

Business rules:
  - One review per user per product (enforced at DB level + service level)
  - Review can only be submitted if user has purchased the product
    (is_verified_purchase flag set automatically)
  - Approved reviews visible immediately; admin can un-approve
  - Product average_rating and review_count are kept in sync on each write
"""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import (
    ConflictException,
    NotFoundException,
    ValidationException,
)
from app.models.catalog.product import Product
from app.models.catalog.review import Review
from app.models.enums.order import OrderStatus
from app.models.orders.order import Order
from app.models.orders.order_item import OrderItem


class ReviewService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def submit_review(
        self,
        user_id: UUID,
        product_id: UUID,
        rating: int,
        title: str | None = None,
        body: str | None = None,
    ) -> Review:
        """
        Submit a product review.

        Validates:
        - Product exists and is active
        - User has not already reviewed this product
        - Rating is 1–5

        Sets is_verified_purchase = True if user has a delivered order
        containing this product.
        """
        if not 1 <= rating <= 5:
            raise ValidationException("Rating must be between 1 and 5")

        # Confirm product exists
        product = await self._get_product_or_raise(product_id)

        # Check for duplicate review
        existing = await self._db.execute(
            select(Review).where(
                Review.user_id == user_id,
                Review.product_id == product_id,
            )
        )
        if existing.scalar_one_or_none():
            raise ConflictException("You have already reviewed this product")

        # Check if user has purchased this product
        is_verified = await self._has_purchased(user_id, product_id)

        review = Review(
            user_id=user_id,
            product_id=product_id,
            rating=rating,
            title=title,
            body=body,
            is_verified_purchase=is_verified,
            is_approved=True,
        )
        self._db.add(review)
        await self._db.flush()

        # Update product aggregates
        await self._refresh_product_rating(product_id, product)

        return review

    async def list_reviews(
        self,
        product_id: UUID,
        page: int = 1,
        page_size: int = 10,
        approved_only: bool = True,
    ) -> dict:
        """Return paginated reviews for a product."""
        filters = [Review.product_id == product_id]
        if approved_only:
            filters.append(Review.is_approved)

        total_result = await self._db.execute(
            select(func.count(Review.id)).where(*filters)
        )
        total = total_result.scalar_one() or 0

        result = await self._db.execute(
            select(Review)
            .where(*filters)
            .order_by(Review.helpful_votes.desc(), Review.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        reviews = list(result.scalars().all())

        return {
            "items": reviews,
            "total": total,
            "page": page,
            "page_size": page_size,
            "pages": (total + page_size - 1) // page_size,
        }

    async def mark_helpful(self, review_id: UUID, user_id: UUID) -> Review:
        """Increment the helpful_votes counter for a review."""
        result = await self._db.execute(
            select(Review).where(Review.id == review_id, Review.is_approved)
        )
        review = result.scalar_one_or_none()
        if not review:
            raise NotFoundException("Review", review_id)

        review.helpful_votes += 1
        self._db.add(review)
        await self._db.flush()
        return review

    async def moderate_review(
        self,
        review_id: UUID,
        approved: bool,
    ) -> Review:
        """Admin: approve or reject a review. Refreshes product rating after."""
        result = await self._db.execute(select(Review).where(Review.id == review_id))
        review = result.scalar_one_or_none()
        if not review:
            raise NotFoundException("Review", review_id)

        review.is_approved = approved
        self._db.add(review)
        await self._db.flush()

        product = await self._get_product_or_raise(review.product_id)
        await self._refresh_product_rating(review.product_id, product)

        return review

    # ── Private helpers ───────────────────────────────────────────────────────

    async def _get_product_or_raise(self, product_id: UUID) -> Product:
        result = await self._db.execute(
            select(Product).where(Product.id == product_id, Product.is_active)
        )
        product = result.scalar_one_or_none()
        if not product:
            raise NotFoundException("Product", product_id)
        return product

    async def _has_purchased(self, user_id: UUID, product_id: UUID) -> bool:
        """Return True if the user has a delivered order containing this product."""
        result = await self._db.execute(
            select(OrderItem.id)
            .join(Order, Order.id == OrderItem.order_id)
            .where(
                Order.user_id == user_id,
                OrderItem.product_id == product_id,
                Order.status == OrderStatus.DELIVERED,
            )
            .limit(1)
        )
        return result.scalar_one_or_none() is not None

    async def _refresh_product_rating(self, product_id: UUID, product: Product) -> None:
        """Recompute and persist average_rating and review_count from approved reviews."""
        result = await self._db.execute(
            select(
                func.avg(Review.rating).label("avg_rating"),
                func.count(Review.id).label("count"),
            ).where(
                Review.product_id == product_id,
                Review.is_approved,
            )
        )
        row = result.one()
        avg = row.avg_rating or Decimal("0.00")
        count = row.count or 0

        product.average_rating = Decimal(str(round(float(avg), 2)))
        product.review_count = count
        self._db.add(product)
        await self._db.flush()
