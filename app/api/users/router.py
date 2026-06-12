"""Users API - profile management, addresses."""
from uuid import UUID
from typing import Optional
from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database.session import get_db
from app.core.security.dependencies import CurrentUser
from app.core.exceptions.http import NotFoundException
from app.models import Address, User
from app.schemas import UserResponse

router = APIRouter(prefix="/users", tags=["Users"])

@router.get("/me", response_model=UserResponse)
async def get_me(current_user: CurrentUser):
    return UserResponse.model_validate(current_user)

@router.patch("/me", response_model=UserResponse)
async def update_profile(
    full_name: Optional[str] = None,
    phone: Optional[str] = None,
    current_user: CurrentUser = None,
    db: AsyncSession = Depends(get_db),
):
    if full_name:
        current_user.full_name = full_name
    if phone:
        current_user.phone = phone
    db.add(current_user)
    await db.flush()
    return UserResponse.model_validate(current_user)

@router.get("/me/addresses")
async def list_addresses(current_user: CurrentUser, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Address).where(Address.user_id == current_user.id))
    return [{"id": str(a.id), "label": a.label, "city": a.city, "is_default": a.is_default} for a in result.scalars()]
