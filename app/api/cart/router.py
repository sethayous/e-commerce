"""Shopping Cart API."""

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database.session import get_db
from app.core.exceptions.http import NotFoundException
from app.core.security.dependencies import CurrentUser
from app.models.cart.cart import Cart
from app.models.cart.cart_item import CartItem
from app.models.catalog.product import Product
from app.schemas.cart import CartItemRequest

router = APIRouter(prefix="/cart", tags=["Cart"])


@router.get("")
async def get_cart(current_user: CurrentUser, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Cart)
        .where(Cart.user_id == current_user.id)
        .options(selectinload(Cart.items))
    )
    cart = result.scalar_one_or_none()
    if not cart:
        return {"items": [], "subtotal": 0}
    subtotal = sum(item.unit_price * item.quantity for item in cart.items)
    return {
        "id": str(cart.id),
        "items": [
            {
                "id": str(i.id),
                "product_id": str(i.product_id),
                "quantity": i.quantity,
                "unit_price": float(i.unit_price),
            }
            for i in cart.items
        ],
        "subtotal": float(subtotal),
    }


@router.post("/items", status_code=status.HTTP_201_CREATED)
async def add_to_cart(
    payload: CartItemRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    # Get or create cart
    result = await db.execute(select(Cart).where(Cart.user_id == current_user.id))
    cart = result.scalar_one_or_none()
    if not cart:
        cart = Cart(user_id=current_user.id)
        db.add(cart)
        await db.flush()

    # Get product price
    prod_result = await db.execute(
        select(Product).where(Product.id == payload.product_id)
    )
    product = prod_result.scalar_one_or_none()
    if not product:
        raise NotFoundException("Product", payload.product_id)

    # Upsert cart item
    item_result = await db.execute(
        select(CartItem).where(
            CartItem.cart_id == cart.id, CartItem.product_id == payload.product_id
        )
    )
    item = item_result.scalar_one_or_none()
    unit_price = product.sale_price or product.base_price
    if item:
        item.quantity += payload.quantity
    else:
        item = CartItem(
            cart_id=cart.id,
            product_id=payload.product_id,
            variant_id=payload.variant_id,
            quantity=payload.quantity,
            unit_price=unit_price,
        )
        db.add(item)
    await db.flush()
    return {
        "message": "Item added to cart",
        "product_id": str(payload.product_id),
        "quantity": item.quantity,
    }


@router.delete("/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_from_cart(
    item_id: UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(CartItem)
        .join(Cart)
        .where(CartItem.id == item_id, Cart.user_id == current_user.id)
    )
    item = result.scalar_one_or_none()
    if not item:
        raise NotFoundException("Cart item", item_id)
    await db.delete(item)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def clear_cart(current_user: CurrentUser, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Cart)
        .where(Cart.user_id == current_user.id)
        .options(selectinload(Cart.items))
    )
    cart = result.scalar_one_or_none()
    if cart:
        for item in cart.items:
            await db.delete(item)
