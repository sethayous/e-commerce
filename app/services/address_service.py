"""Customer address service."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import NotFoundException, ValidationException
from app.models.auth.address import Address
from app.repositories.address_repository import AddressRepository
from app.schemas.address import AddressCreateRequest, AddressUpdateRequest


class AddressService:
    """Manage user-owned shipping and billing addresses."""

    def __init__(self, db: AsyncSession) -> None:
        self._addresses = AddressRepository(db)

    async def list_for_user(self, user_id: UUID) -> list[Address]:
        return await self._addresses.list_for_user(user_id)

    async def get(self, user_id: UUID, address_id: UUID) -> Address:
        address = await self._addresses.get_for_user(address_id, user_id)
        if address is None:
            raise NotFoundException("Address", address_id)
        return address

    async def create(
        self,
        user_id: UUID,
        payload: AddressCreateRequest,
    ) -> Address:
        existing = await self._addresses.list_for_user(user_id)
        make_default = payload.is_default or not existing
        if make_default:
            await self._addresses.clear_default_for_user(user_id)

        return await self._addresses.create(
            user_id=user_id,
            **payload.model_dump(exclude={"is_default"}),
            is_default=make_default,
        )

    async def update(
        self,
        user_id: UUID,
        address_id: UUID,
        payload: AddressUpdateRequest,
    ) -> Address:
        address = await self.get(user_id, address_id)
        values = payload.model_dump(exclude_unset=True)
        if not values:
            raise ValidationException("At least one address field must be provided")

        if values.get("is_default") is True:
            await self._addresses.clear_default_for_user(
                user_id,
                exclude_address_id=address_id,
            )
        elif values.get("is_default") is False and address.is_default:
            raise ValidationException(
                "Set another address as default before unsetting the current default"
            )

        return await self._addresses.update(address, values)

    async def set_default(self, user_id: UUID, address_id: UUID) -> Address:
        address = await self.get(user_id, address_id)
        await self._addresses.clear_default_for_user(
            user_id,
            exclude_address_id=address_id,
        )
        return await self._addresses.update(address, is_default=True)

    async def delete(self, user_id: UUID, address_id: UUID) -> None:
        address = await self.get(user_id, address_id)
        was_default = address.is_default
        await self._addresses.delete(address)

        if was_default:
            remaining = await self._addresses.list_for_user(user_id)
            if remaining:
                await self._addresses.update(remaining[0], is_default=True)
