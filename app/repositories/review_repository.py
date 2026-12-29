"""Product-review persistence queries."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.catalog.review import Review, ReviewHelpfulVote
from app.repositories.base import BaseRepository, PageResult


class ReviewRepository(BaseRepository[Review]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Review, db)

    async def has_helpful_vote(self, review_id: UUID, user_id: UUID) -> bool:
        return await self.exists(
            [
                ReviewHelpfulVote.review_id == review_id,
                ReviewHelpfulVote.user_id == user_id,
            ]
        )

    async def add_helpful_vote(
        self, review_id: UUID, user_id: UUID
    ) -> ReviewHelpfulVote:
        vote = ReviewHelpfulVote(review_id=review_id, user_id=user_id)
        self._db.add(vote)
        await self._db.flush()
        return vote

    async def get_for_user_product(
        self,
        user_id: UUID,
        product_id: UUID,
    ) -> Review | None:
        result = await self._db.execute(
            select(Review).where(
                Review.user_id == user_id,
                Review.product_id == product_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_for_product(
        self,
        product_id: UUID,
        *,
        page: int = 1,
        page_size: int = 20,
        approved_only: bool = True,
    ) -> PageResult[Review]:
        filters = [Review.product_id == product_id]
        if approved_only:
            filters.append(Review.is_approved.is_(True))

        return await self.paginate(
            page=page,
            page_size=page_size,
            filters=filters,
            order_by=Review.created_at.desc(),
            options=[selectinload(Review.user)],
        )

    async def list_for_user(
        self,
        user_id: UUID,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> PageResult[Review]:
        return await self.paginate(
            page=page,
            page_size=page_size,
            filters=[Review.user_id == user_id],
            order_by=Review.created_at.desc(),
            options=[selectinload(Review.product)],
        )

    async def list_pending(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> PageResult[Review]:
        return await self.paginate(
            page=page,
            page_size=page_size,
            filters=[Review.is_approved.is_(False)],
            order_by=Review.created_at.asc(),
            options=[selectinload(Review.user), selectinload(Review.product)],
        )
