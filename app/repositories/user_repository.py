"""User persistence queries."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.auth.user import User
from app.models.enums.user import UserRole
from app.repositories.base import BaseRepository, PageResult


class UserRepository(BaseRepository[User]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(User, db)

    async def get_by_email(self, email: str) -> User | None:
        normalized = email.strip().lower()
        result = await self._db.execute(
            select(User).where(func.lower(User.email) == normalized)
        )
        return result.scalar_one_or_none()

    async def get_by_username(self, username: str) -> User | None:
        normalized = username.strip()
        result = await self._db.execute(
            select(User).where(User.username == normalized)
        )
        return result.scalar_one_or_none()

    async def get_by_email_or_username(self, identifier: str) -> User | None:
        normalized = identifier.strip()
        result = await self._db.execute(
            select(User).where(
                or_(
                    func.lower(User.email) == normalized.lower(),
                    User.username == normalized,
                )
            )
        )
        return result.scalar_one_or_none()

    async def get_with_profile(self, user_id: UUID) -> User | None:
        return await self.get_by_id(
            user_id,
            options=[
                selectinload(User.addresses),
                selectinload(User.cart),
            ],
        )

    async def email_exists(self, email: str) -> bool:
        normalized = email.strip().lower()
        return await self.exists([func.lower(User.email) == normalized])

    async def username_exists(self, username: str) -> bool:
        return await self.exists([User.username == username.strip()])

    async def list_by_role(
        self,
        role: UserRole,
        *,
        page: int = 1,
        page_size: int = 20,
        active_only: bool = True,
    ) -> PageResult[User]:
        filters = [User.role == role]
        if active_only:
            filters.append(User.is_active.is_(True))

        return await self.paginate(
            page=page,
            page_size=page_size,
            filters=filters,
            order_by=User.created_at.desc(),
        )
