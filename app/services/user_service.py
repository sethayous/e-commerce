"""User profile and administration service."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import (
    ConflictException,
    NotFoundException,
    ValidationException,
)
from app.core.security.password_policy import validate_password_strength
from app.core.security.tokens import hash_password, verify_password
from app.models.auth.user import User
from app.models.enums.user import UserRole
from app.repositories.base import PageResult
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.repositories.user_repository import UserRepository


class UserService:
    """Manage profile fields and administrative user state."""

    PROFILE_FIELDS = {"full_name", "phone", "avatar_url"}

    def __init__(self, db: AsyncSession) -> None:
        self._users = UserRepository(db)
        self._tokens = RefreshTokenRepository(db)

    async def get_profile(self, user_id: UUID) -> User:
        user = await self._users.get_with_profile(user_id)
        if user is None:
            raise NotFoundException("User", user_id)
        return user

    async def update_profile(
        self,
        user_id: UUID,
        changes: Mapping[str, Any],
    ) -> User:
        unknown = set(changes) - self.PROFILE_FIELDS
        if unknown:
            raise ValidationException(
                f"Unsupported profile fields: {', '.join(sorted(unknown))}"
            )
        user = await self._users.get_or_raise(user_id)
        values = dict(changes)
        if "full_name" in values:
            full_name = str(values["full_name"]).strip()
            if not full_name:
                raise ValidationException("full_name cannot be empty")
            values["full_name"] = full_name
        if "phone" in values and values["phone"] is not None:
            values["phone"] = str(values["phone"]).strip() or None
        if "avatar_url" in values and values["avatar_url"] is not None:
            values["avatar_url"] = str(values["avatar_url"]).strip() or None
        return await self._users.update(user, values)

    async def change_password(
        self,
        user_id: UUID,
        current_password: str,
        new_password: str,
    ) -> None:
        try:
            validate_password_strength(new_password)
        except ValueError as exc:
            raise ValidationException(str(exc)) from exc
        user = await self._users.get_or_raise(user_id)
        if not verify_password(current_password, user.hashed_password):
            raise ValidationException("Current password is incorrect")
        if new_password == current_password:
            raise ValidationException(
                "New password must be different from the current password"
            )
        await self._users.update(
            user,
            hashed_password=hash_password(new_password),
            token_version=user.token_version + 1,
            refresh=False,
        )
        await self._tokens.revoke_all_for_user(user_id)

    async def set_active(self, user_id: UUID, is_active: bool) -> User:
        user = await self._users.get_or_raise(user_id)
        values: dict[str, Any] = {"is_active": is_active}
        if not is_active:
            values["token_version"] = user.token_version + 1
        updated = await self._users.update(user, values)
        if not is_active:
            await self._tokens.revoke_all_for_user(user_id)
        return updated

    async def set_role(self, user_id: UUID, role: UserRole) -> User:
        user = await self._users.get_or_raise(user_id)
        role_changed = user.role != role
        values: dict[str, Any] = {"role": role}
        if role_changed:
            values["token_version"] = user.token_version + 1
        updated = await self._users.update(user, values)
        if role_changed:
            await self._tokens.revoke_all_for_user(user_id)
        return updated

    async def update_email(self, user_id: UUID, email: str) -> User:
        normalized = email.strip().lower()
        user = await self._users.get_or_raise(user_id)
        existing = await self._users.get_by_email(normalized)
        if existing is not None and existing.id != user_id:
            raise ConflictException(f"Email '{normalized}' is already registered")
        return await self._users.update(
            user,
            email=normalized,
            is_email_verified=False,
        )

    async def list_by_role(
        self,
        role: UserRole,
        *,
        page: int = 1,
        page_size: int = 20,
        active_only: bool = True,
    ) -> PageResult[User]:
        return await self._users.list_by_role(
            role,
            page=page,
            page_size=page_size,
            active_only=active_only,
        )
