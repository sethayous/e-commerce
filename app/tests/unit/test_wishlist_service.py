from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import NotFoundException
from app.services.wishlist_service import WishlistService


@pytest.fixture
def service() -> WishlistService:
    instance = WishlistService(MagicMock(spec=AsyncSession))
    instance._products = MagicMock()
    instance._wishlist = MagicMock()
    return instance


@pytest.mark.asyncio
async def test_adds_a_product_to_the_customer_wishlist(service: WishlistService):
    user_id = uuid4()
    product_id = uuid4()
    created = SimpleNamespace(id=uuid4(), user_id=user_id, product_id=product_id)
    service._products.get_with_details = AsyncMock(
        return_value=SimpleNamespace(id=product_id)
    )
    service._wishlist.get_for_user_product = AsyncMock(side_effect=[None, created])
    service._wishlist.add = AsyncMock()

    result = await service.add(user_id, product_id)

    assert result is created
    service._wishlist.add.assert_awaited_once()


@pytest.mark.asyncio
async def test_add_is_idempotent(service: WishlistService):
    user_id = uuid4()
    product_id = uuid4()
    existing = SimpleNamespace(id=uuid4(), user_id=user_id, product_id=product_id)
    service._products.get_with_details = AsyncMock(
        return_value=SimpleNamespace(id=product_id)
    )
    service._wishlist.get_for_user_product = AsyncMock(return_value=existing)
    service._wishlist.add = AsyncMock()

    result = await service.add(user_id, product_id)

    assert result is existing
    service._wishlist.add.assert_not_awaited()


@pytest.mark.asyncio
async def test_rejects_an_unavailable_product(service: WishlistService):
    service._products.get_with_details = AsyncMock(return_value=None)

    with pytest.raises(NotFoundException):
        await service.add(uuid4(), uuid4())


@pytest.mark.asyncio
async def test_remove_is_idempotent(service: WishlistService):
    service._wishlist.get_for_user_product = AsyncMock(return_value=None)
    service._wishlist.delete = AsyncMock()

    await service.remove(uuid4(), uuid4())

    service._wishlist.delete.assert_not_awaited()
