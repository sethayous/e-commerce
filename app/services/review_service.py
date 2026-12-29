"""Product-review service."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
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
from app.repositories.base import PageResult
from app.repositories.product_repository import ProductRepository
from app.repositories.review_repository import ReviewRepository
from app.schemas.review import (
    ReviewCreateRequest,
    ReviewUpdateRequest,
    normalize_review_body,
    normalize_review_title,
)
from app.services.common import money


class ReviewService:
    """Submit, update, moderate, and aggregate product reviews."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._reviews = ReviewRepository(db)
        self._products = ProductRepository(db)

    async def submit_review(
        self,
        user_id: UUID,
        product_id: UUID,
        rating: int,
        title: str | None = None,
        body: str | None = None,
    ) -> Review:
        if not 1 <= rating <= 5:
            raise ValidationException("Rating must be between 1 and 5")
        try:
            title = normalize_review_title(title)
            body = normalize_review_body(body)
        except ValueError as exc:
            raise ValidationException(str(exc)) from exc

        product = await self._products.get_by_id(product_id)
        if product is None or not product.is_active:
            raise NotFoundException("Product", product_id)
        if await self._reviews.get_for_user_product(user_id, product_id):
            raise ConflictException("You have already reviewed this product")

        review = await self._reviews.create(
            user_id=user_id,
            product_id=product_id,
            rating=rating,
            title=title,
            body=body,
            is_verified_purchase=await self._has_purchased(user_id, product_id),
            is_approved=True,
            refresh=False,
        )
        await self._refresh_product_rating(product)
        return review

    async def submit(
        self,
        user_id: UUID,
        payload: ReviewCreateRequest,
    ) -> Review:
        return await self.submit_review(
            user_id,
            payload.product_id,
            payload.rating,
            payload.title,
            payload.body,
        )

    async def list_reviews(
        self,
        product_id: UUID,
        page: int = 1,
        page_size: int = 10,
        approved_only: bool = True,
    ) -> PageResult[Review]:
        if await self._products.get_by_id(product_id) is None:
            raise NotFoundException("Product", product_id)
        return await self._reviews.list_for_product(
            product_id,
            page=page,
            page_size=page_size,
            approved_only=approved_only,
        )

    async def update(
        self,
        review_id: UUID,
        user_id: UUID,
        payload: ReviewUpdateRequest,
    ) -> Review:
        review = await self._reviews.get_by_id(review_id)
        if review is None or review.user_id != user_id:
            raise NotFoundException("Review", review_id)

        values = payload.model_dump(exclude_unset=True)
        if not values:
            raise ValidationException("At least one review field must be provided")
        if "rating" in values and (
            values["rating"] is None or not 1 <= values["rating"] <= 5
        ):
            raise ValidationException("Rating must be between 1 and 5")
        try:
            if "title" in values:
                values["title"] = normalize_review_title(values["title"])
            if "body" in values:
                values["body"] = normalize_review_body(values["body"])
        except ValueError as exc:
            raise ValidationException(str(exc)) from exc
        # Edited content returns to moderation; purchase verification stays intact.
        values["is_approved"] = False
        review = await self._reviews.update(review, values)

        product = await self._products.get_or_raise(review.product_id)
        await self._refresh_product_rating(product)
        return review

    async def delete(self, review_id: UUID, user_id: UUID) -> None:
        review = await self._reviews.get_by_id(review_id)
        if review is None or review.user_id != user_id:
            raise NotFoundException("Review", review_id)

        product = await self._products.get_or_raise(review.product_id)
        await self._reviews.delete(review)
        await self._refresh_product_rating(product)

    async def mark_helpful(self, review_id: UUID, user_id: UUID) -> Review:
        if user_id is None:
            raise ValidationException("Authentication is required to vote")
        review = await self._reviews.get_by_id(review_id, for_update=True)
        if review is None or not review.is_approved:
            raise NotFoundException("Review", review_id)

        if await self._reviews.has_helpful_vote(review_id, user_id):
            return review
        try:
            async with self._db.begin_nested():
                await self._reviews.add_helpful_vote(review_id, user_id)
        except IntegrityError:
            # A concurrent request recorded the same vote and incremented the
            # counter; reload the row so the response reflects the winner.
            await self._db.refresh(review)
            return review

        review.helpful_votes = (review.helpful_votes or 0) + 1
        return await self._reviews.update(review)

    async def moderate_review(
        self,
        review_id: UUID,
        approved: bool,
    ) -> Review:
        review = await self._reviews.get_by_id(review_id)
        if review is None:
            raise NotFoundException("Review", review_id)

        review = await self._reviews.update(
            review,
            is_approved=approved,
        )
        product = await self._products.get_or_raise(review.product_id)
        await self._refresh_product_rating(product)
        return review

    async def _has_purchased(self, user_id: UUID, product_id: UUID) -> bool:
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

    async def _refresh_product_rating(self, product: Product) -> None:
        result = await self._db.execute(
            select(
                func.avg(Review.rating),
                func.count(Review.id),
            ).where(
                Review.product_id == product.id,
                Review.is_approved.is_(True),
            )
        )
        average, count = result.one()
        product.average_rating = money(Decimal(str(average or Decimal("0.00"))))
        product.review_count = int(count or 0)
        await self._products.update(product, refresh=False)
