"""Public category browsing and administrative category management."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.session import get_db
from app.core.security.dependencies import AdminUser
from app.schemas.category import (
    CategoryCreateRequest,
    CategoryResponse,
    CategoryUpdateRequest,
)
from app.services.category_service import CategoryService

router = APIRouter(prefix="/categories", tags=["Categories"])


@router.get("", response_model=list[CategoryResponse])
async def list_categories(
    include_children: bool = Query(default=True),
    db: AsyncSession = Depends(get_db),
):
    return await CategoryService(db).list_roots(
        active_only=True,
        include_children=include_children,
    )


@router.get("/{category_id}/children", response_model=list[CategoryResponse])
async def list_children(category_id: UUID, db: AsyncSession = Depends(get_db)):
    return await CategoryService(db).list_children(category_id, active_only=True)


@router.get("/slug/{slug}", response_model=CategoryResponse)
async def get_category(slug: str, db: AsyncSession = Depends(get_db)):
    return await CategoryService(db).get_by_slug(slug)


@router.post("", response_model=CategoryResponse, status_code=status.HTTP_201_CREATED)
async def create_category(
    payload: CategoryCreateRequest,
    current_user: AdminUser,
    db: AsyncSession = Depends(get_db),
):
    return await CategoryService(db).create(payload)


@router.patch("/{category_id}", response_model=CategoryResponse)
async def update_category(
    category_id: UUID,
    payload: CategoryUpdateRequest,
    current_user: AdminUser,
    db: AsyncSession = Depends(get_db),
):
    return await CategoryService(db).update(category_id, payload)


@router.delete("/{category_id}", response_model=CategoryResponse)
async def deactivate_category(
    category_id: UUID, current_user: AdminUser, db: AsyncSession = Depends(get_db)
):
    return await CategoryService(db).deactivate(category_id)
