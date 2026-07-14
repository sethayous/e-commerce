"""User profile and address endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.contracts import ChangePasswordRequest, ProfileUpdateRequest
from app.core.database.session import get_db
from app.core.security.dependencies import CurrentUser
from app.schemas.address import (
    AddressCreateRequest,
    AddressResponse,
    AddressUpdateRequest,
)
from app.schemas.user import UserResponse
from app.services.address_service import AddressService
from app.services.user_service import UserService

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=UserResponse)
async def get_profile(current_user: CurrentUser, db: AsyncSession = Depends(get_db)):
    return await UserService(db).get_profile(current_user.id)


@router.patch("/me", response_model=UserResponse)
async def update_profile(
    payload: ProfileUpdateRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    return await UserService(db).update_profile(
        current_user.id,
        payload.model_dump(exclude_unset=True),
    )


@router.post("/me/change-password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    payload: ChangePasswordRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> None:
    await UserService(db).change_password(
        current_user.id,
        payload.current_password,
        payload.new_password,
    )


@router.get("/me/addresses", response_model=list[AddressResponse])
async def list_addresses(current_user: CurrentUser, db: AsyncSession = Depends(get_db)):
    return await AddressService(db).list_for_user(current_user.id)


@router.post(
    "/me/addresses", response_model=AddressResponse, status_code=status.HTTP_201_CREATED
)
async def create_address(
    payload: AddressCreateRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    return await AddressService(db).create(current_user.id, payload)


@router.get("/me/addresses/{address_id}", response_model=AddressResponse)
async def get_address(
    address_id: UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
):
    return await AddressService(db).get(current_user.id, address_id)


@router.patch("/me/addresses/{address_id}", response_model=AddressResponse)
async def update_address(
    address_id: UUID,
    payload: AddressUpdateRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    return await AddressService(db).update(current_user.id, address_id, payload)


@router.put("/me/addresses/{address_id}/default", response_model=AddressResponse)
async def set_default_address(
    address_id: UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
):
    return await AddressService(db).set_default(current_user.id, address_id)


@router.delete("/me/addresses/{address_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_address(
    address_id: UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> None:
    await AddressService(db).delete(current_user.id, address_id)
