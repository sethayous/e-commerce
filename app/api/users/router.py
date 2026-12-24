"""User profile and address endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.contracts import ChangePasswordRequest, ProfileUpdateRequest
from app.core.database.session import get_db
from app.core.security.cookies import clear_refresh_cookie
from app.core.security.dependencies import CurrentUser, CustomerUser
from app.schemas.address import (
    AddressCreateRequest,
    AddressResponse,
    AddressUpdateRequest,
)
from app.schemas.saved_payment_method import (
    PaymentMethodSetupResponse,
    PaymentMethodSyncRequest,
    SavedPaymentMethodResponse,
    SavedPaymentMethodUpdateRequest,
)
from app.schemas.user import UserResponse
from app.services.address_service import AddressService
from app.services.saved_payment_method_service import SavedPaymentMethodService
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
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> None:
    await UserService(db).change_password(
        current_user.id,
        payload.current_password,
        payload.new_password,
    )
    clear_refresh_cookie(response)
    response.headers["Cache-Control"] = "no-store"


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


@router.get(
    "/me/payment-methods",
    response_model=list[SavedPaymentMethodResponse],
)
async def list_saved_payment_methods(
    current_user: CustomerUser,
    db: AsyncSession = Depends(get_db),
):
    return await SavedPaymentMethodService(db).list_for_user(current_user.id)


@router.post(
    "/me/payment-methods/setup-intent",
    response_model=PaymentMethodSetupResponse,
)
async def create_payment_method_setup_intent(
    current_user: CustomerUser,
    db: AsyncSession = Depends(get_db),
):
    client_secret = await SavedPaymentMethodService(db).create_setup_intent(
        current_user
    )
    return {"client_secret": client_secret}


@router.post(
    "/me/payment-methods/sync",
    response_model=SavedPaymentMethodResponse,
    status_code=status.HTTP_201_CREATED,
)
async def sync_saved_payment_method(
    payload: PaymentMethodSyncRequest,
    current_user: CustomerUser,
    db: AsyncSession = Depends(get_db),
):
    return await SavedPaymentMethodService(db).sync_setup_intent(current_user, payload)


@router.patch(
    "/me/payment-methods/{payment_method_id}",
    response_model=SavedPaymentMethodResponse,
)
async def update_saved_payment_method(
    payment_method_id: UUID,
    payload: SavedPaymentMethodUpdateRequest,
    current_user: CustomerUser,
    db: AsyncSession = Depends(get_db),
):
    return await SavedPaymentMethodService(db).update(
        current_user.id, payment_method_id, payload
    )


@router.put(
    "/me/payment-methods/{payment_method_id}/default",
    response_model=SavedPaymentMethodResponse,
)
async def set_default_payment_method(
    payment_method_id: UUID,
    current_user: CustomerUser,
    db: AsyncSession = Depends(get_db),
):
    return await SavedPaymentMethodService(db).set_default(
        current_user.id, payment_method_id
    )


@router.delete(
    "/me/payment-methods/{payment_method_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_saved_payment_method(
    payment_method_id: UUID,
    current_user: CustomerUser,
    db: AsyncSession = Depends(get_db),
) -> None:
    await SavedPaymentMethodService(db).delete(current_user.id, payment_method_id)
