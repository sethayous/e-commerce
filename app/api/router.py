"""Aggregate all API modules into a single router."""

from fastapi import APIRouter

from app.api.admin.router import router as admin_router
from app.api.analytics.router import router as analytics_router
from app.api.auth.router import router as auth_router
from app.api.cart.router import router as cart_router
from app.api.categories.router import router as categories_router
from app.api.chatbot.router import router as chatbot_router
from app.api.coupons.router import router as coupons_router
from app.api.inventory.router import router as inventory_router
from app.api.logistics.router import router as logistics_router
from app.api.notifications.router import router as notifications_router
from app.api.orders.router import router as orders_router
from app.api.payments.router import router as payments_router
from app.api.products.router import router as products_router
from app.api.recommendations.router import router as recommendations_router
from app.api.reviews.router import router as reviews_router
from app.api.users.router import router as users_router
from app.api.vendor.router import router as vendor_router
from app.api.wishlist.router import router as wishlist_router

api_router = APIRouter()
for child_router in (
    auth_router,
    users_router,
    categories_router,
    products_router,
    reviews_router,
    wishlist_router,
    inventory_router,
    cart_router,
    coupons_router,
    orders_router,
    payments_router,
    logistics_router,
    notifications_router,
    recommendations_router,
    analytics_router,
    chatbot_router,
    vendor_router,
    admin_router,
):
    api_router.include_router(child_router)
