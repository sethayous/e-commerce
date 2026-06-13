"""Categories API."""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.session import get_db
from app.models.catalog.category import Category

router = APIRouter(prefix="/categories", tags=["Categories"])


@router.get("")
async def list_categories(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Category).where(Category.is_active == True).order_by(Category.sort_order)
    )
    return [
        {
            "id": str(c.id),
            "name": c.name,
            "slug": c.slug,
            "parent_id": str(c.parent_id) if c.parent_id else None,
        }
        for c in result.scalars()
    ]


@router.get("/{slug}")
async def get_category(slug: str, db: AsyncSession = Depends(get_db)):
    from app.core.exceptions.http import NotFoundException

    result = await db.execute(select(Category).where(Category.slug == slug))
    cat = result.scalar_one_or_none()
    if not cat:
        raise NotFoundException("Category", slug)
    return {
        "id": str(cat.id),
        "name": cat.name,
        "slug": cat.slug,
        "description": cat.description,
    }
