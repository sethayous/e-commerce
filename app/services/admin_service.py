"""Administrative account and platform-reporting service."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import ConflictException, NotFoundException
from app.core.security.tokens import hash_password
from app.models.auth.user import User
from app.models.enums.user import UserRole
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.repositories.reporting_repository import ReportingRepository
from app.repositories.user_repository import UserRepository


class AdminService:
    def __init__(self, db: AsyncSession) -> None:
        self._users = UserRepository(db)
        self._reports = ReportingRepository(db)
        self._tokens = RefreshTokenRepository(db)

    async def _set_account_active(self, user: User, is_active: bool) -> User:
        values: dict[str, object] = {"is_active": is_active}
        if not is_active:
            values["token_version"] = user.token_version + 1
        updated = await self._users.update(user, values)
        if not is_active:
            await self._tokens.revoke_all_for_user(user.id)
        return updated

    async def create_vendor(
        self,
        *,
        email: str,
        username: str,
        password: str,
        full_name: str,
        phone: str | None = None,
    ) -> User:
        normalized_email = email.strip().lower()
        normalized_username = username.strip()
        if await self._users.email_exists(normalized_email):
            raise ConflictException(f"Email '{normalized_email}' is already registered")
        if await self._users.username_exists(normalized_username):
            raise ConflictException(
                f"Username '{normalized_username}' is already taken"
            )
        return await self._users.create(
            email=normalized_email,
            username=normalized_username,
            hashed_password=hash_password(password),
            full_name=full_name.strip(),
            phone=phone.strip() if phone else None,
            role=UserRole.VENDOR,
            is_active=True,
            is_email_verified=True,
        )

    async def list_vendors(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        active_only: bool = False,
        search: str | None = None,
    ):
        return await self._reports.list_vendors(
            page=page,
            page_size=page_size,
            active_only=active_only,
            search=search,
        )

    async def set_vendor_active(self, vendor_id: UUID, is_active: bool) -> User:
        vendor = await self._users.get_by_id(vendor_id)
        if vendor is None or vendor.role != UserRole.VENDOR:
            raise NotFoundException("Vendor", vendor_id)
        return await self._set_account_active(vendor, is_active)

    async def list_customers(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        active_only: bool = False,
        search: str | None = None,
    ):
        return await self._reports.list_customers(
            page=page,
            page_size=page_size,
            active_only=active_only,
            search=search,
        )

    async def set_customer_active(self, customer_id: UUID, is_active: bool) -> User:
        customer = await self._users.get_by_id(customer_id)
        if customer is None or customer.role != UserRole.CUSTOMER:
            raise NotFoundException("Customer", customer_id)
        return await self._set_account_active(customer, is_active)

    async def platform_metrics(self) -> dict:
        return await self._reports.platform_metrics(days=30)

    async def store_summaries(self, *, days: int = 30) -> list[dict]:
        return await self._reports.store_summaries(days=days)

    async def store_detail(self, vendor_id: UUID, *, days: int = 30) -> dict:
        vendor = await self._users.get_by_id(vendor_id)
        if vendor is None or vendor.role != UserRole.VENDOR:
            raise NotFoundException("Vendor", vendor_id)
        report = await self._reports.store_detail(vendor_id, days=days)
        return {
            "vendor": {
                "id": vendor.id,
                "name": vendor.full_name,
                "email": vendor.email,
                "is_active": vendor.is_active,
            },
            "period_days": days,
            **report,
        }
