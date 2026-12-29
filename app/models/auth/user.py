# ═════════════════════════════════════════════════════════════════════════════
# USERS
# ═════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import UUID, Boolean, DateTime, Enum, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database.session import Base
from app.models.enums.user import UserRole
from app.models.mixins.timestamp import TimestampMixin

if TYPE_CHECKING:
    from app.models.analytics.behavior_event import BehaviorEvent
    from app.models.analytics.chatbot_conversation import ChatbotConversation
    from app.models.auth.address import Address
    from app.models.auth.refresh_token import RefreshToken
    from app.models.cart.cart import Cart
    from app.models.catalog.product import Product
    from app.models.catalog.review import Review
    from app.models.catalog.wishlist_item import WishlistItem
    from app.models.orders.order import Order
    from app.models.orders.order_fulfillment import OrderFulfillment
    from app.models.payments.saved_payment_method import SavedPaymentMethod
    from app.models.notifications.push_device import PushNotificationDevice


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False, index=True
    )
    username: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(30))
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole), default=UserRole.CUSTOMER, nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_email_verified: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    token_version: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    avatar_url: Mapped[Optional[str]] = mapped_column(String(500))
    aba_qr_url: Mapped[Optional[str]] = mapped_column(String(500))
    stripe_customer_id: Mapped[Optional[str]] = mapped_column(
        String(255), unique=True, index=True
    )
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    # ── relationships ─────────────────────────────────────────────────────────
    addresses: Mapped[list["Address"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    orders: Mapped[list["Order"]] = relationship(
        back_populates="user",
        passive_deletes=True,
    )

    order_fulfillments: Mapped[list["OrderFulfillment"]] = relationship(
        foreign_keys="OrderFulfillment.vendor_id",
        back_populates="vendor",
        passive_deletes=True,
    )

    products: Mapped[list["Product"]] = relationship(
        foreign_keys="Product.vendor_id",
        back_populates="vendor",
        passive_deletes=True,
    )
    cart: Mapped[Optional["Cart"]] = relationship(
        back_populates="user",
        uselist=False,
        passive_deletes=True,
    )
    reviews: Mapped[list["Review"]] = relationship(
        back_populates="user",
        passive_deletes=True,
    )
    wishlist_items: Mapped[list["WishlistItem"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    saved_payment_methods: Mapped[list["SavedPaymentMethod"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    push_notification_devices: Mapped[list["PushNotificationDevice"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    behavior_events: Mapped[list["BehaviorEvent"]] = relationship(back_populates="user")
    chatbot_conversations: Mapped[list["ChatbotConversation"]] = relationship(
        back_populates="user"
    )
