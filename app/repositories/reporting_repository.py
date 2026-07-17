"""Read-optimized administrative and vendor dashboard queries."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import distinct, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth.user import User
from app.models.catalog.product import Product
from app.models.catalog.product_variant import ProductVariant
from app.models.enums.order import OrderStatus
from app.models.enums.user import UserRole
from app.models.inventory.inventory import Inventory
from app.models.orders.order import Order
from app.models.orders.order_fulfillment import OrderFulfillment
from app.models.orders.order_item import OrderItem
from app.models.payments.payment import Payment

_REVENUE_STATUSES = {
    OrderStatus.CONFIRMED,
    OrderStatus.PROCESSING,
    OrderStatus.SHIPPED,
    OrderStatus.DELIVERED,
}
_ONGOING_STATUSES = {
    OrderStatus.CONFIRMED,
    OrderStatus.PROCESSING,
    OrderStatus.SHIPPED,
}


class ReportingRepository:
    """Centralize dashboard projections so API routers remain query-free."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def _list_accounts(
        self,
        role: UserRole,
        *,
        page: int = 1,
        page_size: int = 20,
        active_only: bool = False,
        search: str | None = None,
    ) -> dict:
        filters = [User.role == role]
        if active_only:
            filters.append(User.is_active.is_(True))
        if search and search.strip():
            term = f"%{search.strip()}%"
            filters.append(
                or_(
                    User.full_name.ilike(term),
                    User.email.ilike(term),
                    User.username.ilike(term),
                    User.phone.ilike(term),
                )
            )
        total = int(
            await self._db.scalar(select(func.count(User.id)).where(*filters)) or 0
        )
        result = await self._db.execute(
            select(User)
            .where(*filters)
            .order_by(User.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return {
            "items": list(result.scalars().all()),
            "total": total,
            "page": page,
            "page_size": page_size,
            "pages": (total + page_size - 1) // page_size,
        }

    async def list_vendors(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        active_only: bool = False,
        search: str | None = None,
    ) -> dict:
        return await self._list_accounts(
            UserRole.VENDOR,
            page=page,
            page_size=page_size,
            active_only=active_only,
            search=search,
        )

    async def list_customers(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        active_only: bool = False,
        search: str | None = None,
    ) -> dict:
        return await self._list_accounts(
            UserRole.CUSTOMER,
            page=page,
            page_size=page_size,
            active_only=active_only,
            search=search,
        )

    async def platform_metrics(self, *, days: int = 30) -> dict:
        since = datetime.now(UTC) - timedelta(days=days)
        vendor_count = await self._db.scalar(
            select(func.count(User.id)).where(
                User.role == UserRole.VENDOR,
                User.is_active.is_(True),
            )
        )
        customer_count = await self._db.scalar(
            select(func.count(User.id)).where(
                User.role == UserRole.CUSTOMER,
                User.is_active.is_(True),
            )
        )
        product_count = await self._db.scalar(
            select(func.count(Product.id)).where(Product.is_active.is_(True))
        )
        revenue = await self._db.scalar(
            select(func.coalesce(func.sum(Order.total_amount), 0)).where(
                Order.status.in_(_REVENUE_STATUSES),
                Order.created_at >= since,
            )
        )
        order_count = await self._db.scalar(
            select(func.count(Order.id)).where(Order.created_at >= since)
        )
        return {
            "vendors": int(vendor_count or 0),
            "customers": int(customer_count or 0),
            "products": int(product_count or 0),
            "revenue_30d": Decimal(str(revenue or 0)),
            "orders_30d": int(order_count or 0),
        }

    async def store_summaries(self, *, days: int = 30) -> list[dict]:
        since = datetime.now(UTC) - timedelta(days=days)
        product_counts = (
            select(
                Product.vendor_id.label("vendor_id"),
                func.count(Product.id).label("product_count"),
            )
            .where(Product.is_active.is_(True))
            .group_by(Product.vendor_id)
            .subquery()
        )
        sales = (
            select(
                Product.vendor_id.label("vendor_id"),
                func.count(distinct(OrderItem.order_id)).label("order_count"),
                func.coalesce(func.sum(OrderItem.total_price), 0).label("revenue"),
            )
            .join(OrderItem, OrderItem.product_id == Product.id)
            .join(Order, Order.id == OrderItem.order_id)
            .where(
                Order.status.in_(_REVENUE_STATUSES),
                Order.created_at >= since,
            )
            .group_by(Product.vendor_id)
            .subquery()
        )
        result = await self._db.execute(
            select(
                User.id.label("vendor_id"),
                User.full_name.label("vendor_name"),
                User.email.label("vendor_email"),
                func.coalesce(product_counts.c.product_count, 0).label("product_count"),
                func.coalesce(sales.c.order_count, 0).label("order_count"),
                func.coalesce(sales.c.revenue, 0).label("revenue"),
            )
            .outerjoin(product_counts, product_counts.c.vendor_id == User.id)
            .outerjoin(sales, sales.c.vendor_id == User.id)
            .where(User.role == UserRole.VENDOR)
            .order_by(func.coalesce(sales.c.revenue, 0).desc(), User.created_at.desc())
        )
        return [dict(row) for row in result.mappings().all()]

    async def store_detail(self, vendor_id: UUID, *, days: int = 30) -> dict:
        since = datetime.now(UTC) - timedelta(days=days)
        daily_result = await self._db.execute(
            select(
                func.date_trunc("day", Order.created_at).label("period"),
                func.count(distinct(Order.id)).label("orders"),
                func.coalesce(func.sum(OrderItem.total_price), 0).label("revenue"),
            )
            .join(OrderItem, OrderItem.order_id == Order.id)
            .join(Product, Product.id == OrderItem.product_id)
            .where(
                Product.vendor_id == vendor_id,
                Order.status.in_(_REVENUE_STATUSES),
                Order.created_at >= since,
            )
            .group_by(func.date_trunc("day", Order.created_at))
            .order_by(func.date_trunc("day", Order.created_at))
        )
        top_result = await self._db.execute(
            select(
                Product.id.label("product_id"),
                OrderItem.product_name.label("name"),
                func.sum(OrderItem.quantity).label("units_sold"),
                func.coalesce(func.sum(OrderItem.total_price), 0).label("revenue"),
            )
            .join(Product, Product.id == OrderItem.product_id)
            .join(Order, Order.id == OrderItem.order_id)
            .where(
                Product.vendor_id == vendor_id,
                Order.status.in_(_REVENUE_STATUSES),
                Order.created_at >= since,
            )
            .group_by(Product.id, OrderItem.product_name)
            .order_by(func.sum(OrderItem.total_price).desc())
            .limit(10)
        )
        daily = []
        for row in daily_result.mappings().all():
            period = row["period"]
            daily.append(
                {
                    "date": period.date() if hasattr(period, "date") else period,
                    "orders": int(row["orders"] or 0),
                    "revenue": Decimal(str(row["revenue"] or 0)),
                }
            )
        top = [
            {
                "product_id": row["product_id"],
                "name": row["name"],
                "units_sold": int(row["units_sold"] or 0),
                "revenue": Decimal(str(row["revenue"] or 0)),
            }
            for row in top_result.mappings().all()
        ]
        return {"daily_revenue": daily, "top_products": top}

    async def vendor_dashboard(self, vendor_id: UUID) -> dict:
        now = datetime.now(UTC)
        day_start = datetime.combine(now.date(), datetime.min.time(), tzinfo=UTC)
        month_start = datetime.combine(
            now.date().replace(day=1), datetime.min.time(), tzinfo=UTC
        )
        return {
            "revenue_today": await self._vendor_revenue(vendor_id, day_start),
            "revenue_month": await self._vendor_revenue(vendor_id, month_start),
            "total_orders": await self._vendor_order_count(vendor_id),
            "completed_orders": await self._vendor_order_count(
                vendor_id, {OrderStatus.DELIVERED}
            ),
            "ongoing_orders": await self._vendor_order_count(
                vendor_id, _ONGOING_STATUSES
            ),
            "pending_orders": await self._vendor_order_count(
                vendor_id, {OrderStatus.PENDING}
            ),
            "product_count": int(
                await self._db.scalar(
                    select(func.count(Product.id)).where(
                        Product.vendor_id == vendor_id,
                        Product.is_active.is_(True),
                    )
                )
                or 0
            ),
            "low_stock_variants": int(
                await self._db.scalar(
                    select(func.count(Inventory.id))
                    .join(ProductVariant, ProductVariant.id == Inventory.variant_id)
                    .join(Product, Product.id == ProductVariant.product_id)
                    .where(
                        Product.vendor_id == vendor_id,
                        Product.is_active.is_(True),
                        ProductVariant.is_active.is_(True),
                        (Inventory.quantity_on_hand - Inventory.quantity_reserved)
                        <= Inventory.reorder_point,
                    )
                )
                or 0
            ),
        }

    async def vendor_revenue_series(
        self, vendor_id: UUID, *, days: int | None = None, months: int | None = None
    ) -> list[dict]:
        if months is not None:
            since = datetime.now(UTC) - timedelta(days=months * 31)
            expression = func.date_trunc("month", Order.created_at)
        else:
            since = datetime.now(UTC) - timedelta(days=days or 30)
            expression = func.date_trunc("day", Order.created_at)
        result = await self._db.execute(
            select(
                expression.label("period"),
                func.count(distinct(OrderFulfillment.id)).label("orders"),
                func.coalesce(func.sum(OrderItem.total_price), 0).label("revenue"),
            )
            .join(OrderFulfillment, OrderFulfillment.order_id == Order.id)
            .join(OrderItem, OrderItem.fulfillment_id == OrderFulfillment.id)
            .where(
                OrderFulfillment.vendor_id == vendor_id,
                OrderFulfillment.status.in_(_REVENUE_STATUSES),
                Order.created_at >= since,
            )
            .group_by(expression)
            .order_by(expression)
        )
        rows = []
        for row in result.mappings().all():
            period = row["period"]
            rows.append(
                {
                    "period": period.date() if hasattr(period, "date") else period,
                    "orders": int(row["orders"] or 0),
                    "revenue": Decimal(str(row["revenue"] or 0)),
                }
            )
        return rows

    async def vendor_order_status_counts(self, vendor_id: UUID) -> dict[str, int]:
        result = await self._db.execute(
            select(OrderFulfillment.status, func.count(OrderFulfillment.id))
            .where(OrderFulfillment.vendor_id == vendor_id)
            .group_by(OrderFulfillment.status)
        )
        counts = {status.value: 0 for status in OrderStatus}
        for fulfillment_status, count in result.all():
            counts[fulfillment_status.value] = int(count or 0)
        return counts

    async def vendor_has_order(self, vendor_id: UUID, order_id: UUID) -> bool:
        count = await self._db.scalar(
            select(func.count(OrderFulfillment.id)).where(
                OrderFulfillment.order_id == order_id,
                OrderFulfillment.vendor_id == vendor_id,
            )
        )
        return bool(count)

    async def vendor_orders(
        self,
        vendor_id: UUID,
        *,
        page: int = 1,
        page_size: int = 20,
        status: OrderStatus | None = None,
    ) -> dict:
        filters = [OrderFulfillment.vendor_id == vendor_id]
        if status is not None:
            filters.append(OrderFulfillment.status == status)
        total = int(
            await self._db.scalar(
                select(func.count(OrderFulfillment.id)).where(*filters)
            )
            or 0
        )
        id_result = await self._db.execute(
            select(
                OrderFulfillment.id,
                OrderFulfillment.order_id,
                Order.created_at,
            )
            .join(Order, Order.id == OrderFulfillment.order_id)
            .where(*filters)
            .order_by(Order.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        selected = list(id_result.all())
        fulfillment_ids = [row.id for row in selected]
        if not fulfillment_ids:
            return {
                "items": [],
                "total": total,
                "page": page,
                "page_size": page_size,
                "pages": (total + page_size - 1) // page_size,
            }
        result = await self._db.execute(
            select(Order, OrderFulfillment, OrderItem, Payment.provider)
            .join(OrderFulfillment, OrderFulfillment.order_id == Order.id)
            .join(OrderItem, OrderItem.fulfillment_id == OrderFulfillment.id)
            .outerjoin(Payment, Payment.order_id == Order.id)
            .where(OrderFulfillment.id.in_(fulfillment_ids))
            .order_by(Order.created_at.desc(), OrderItem.id)
        )
        grouped: dict[UUID, dict] = {}
        for order, fulfillment, item, payment_provider in result.all():
            entry = grouped.setdefault(
                fulfillment.id,
                {
                    "id": order.id,
                    "fulfillment_id": fulfillment.id,
                    "order_number": order.order_number,
                    "status": fulfillment.status,
                    "payment_status": fulfillment.payment_status,
                    "payment_provider": payment_provider,
                    "payment_submitted_at": fulfillment.payment_submitted_at,
                    "vendor_total": fulfillment.total_amount,
                    "total_amount": fulfillment.total_amount,
                    "shipping_address": order.shipping_address,
                    "created_at": order.created_at,
                    "items": [],
                },
            )
            entry["items"].append(item)
        items = [grouped[row.id] for row in selected if row.id in grouped]
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "pages": (total + page_size - 1) // page_size,
        }

    async def vendor_products(
        self,
        vendor_id: UUID,
        *,
        page: int = 1,
        page_size: int = 100,
        search: str | None = None,
    ) -> dict:
        stock = (
            select(
                ProductVariant.product_id.label("product_id"),
                func.coalesce(func.sum(Inventory.quantity_on_hand), 0).label(
                    "quantity_on_hand"
                ),
                func.coalesce(func.sum(Inventory.quantity_reserved), 0).label(
                    "quantity_reserved"
                ),
            )
            .outerjoin(Inventory, Inventory.variant_id == ProductVariant.id)
            .group_by(ProductVariant.product_id)
            .subquery()
        )
        filters = [Product.vendor_id == vendor_id]
        if search and search.strip():
            term = f"%{search.strip()}%"
            filters.append(or_(Product.name.ilike(term), Product.sku.ilike(term)))
        total = int(
            await self._db.scalar(select(func.count(Product.id)).where(*filters)) or 0
        )
        result = await self._db.execute(
            select(
                Product,
                func.coalesce(stock.c.quantity_on_hand, 0).label("quantity_on_hand"),
                func.coalesce(stock.c.quantity_reserved, 0).label("quantity_reserved"),
            )
            .outerjoin(stock, stock.c.product_id == Product.id)
            .where(*filters)
            .order_by(Product.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = []
        for product, on_hand, reserved in result.all():
            on_hand_i = int(on_hand or 0)
            reserved_i = int(reserved or 0)
            items.append(
                {
                    "id": product.id,
                    "name": product.name,
                    "slug": product.slug,
                    "sku": product.sku,
                    "base_price": product.base_price,
                    "sale_price": product.sale_price,
                    "is_active": product.is_active,
                    "is_featured": product.is_featured,
                    "quantity_on_hand": on_hand_i,
                    "quantity_reserved": reserved_i,
                    "quantity_available": max(0, on_hand_i - reserved_i),
                    "stock": max(0, on_hand_i - reserved_i),
                    "average_rating": product.average_rating,
                    "review_count": product.review_count,
                    "view_count": product.view_count,
                }
            )
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "pages": (total + page_size - 1) // page_size,
        }

    async def vendor_export_rows(
        self, vendor_id: UUID, *, days: int = 30
    ) -> list[dict]:
        since = datetime.now(UTC) - timedelta(days=days)
        result = await self._db.execute(
            select(
                Order.order_number,
                Order.created_at,
                OrderFulfillment.status,
                OrderItem.product_name,
                OrderItem.sku,
                OrderItem.quantity,
                OrderItem.unit_price,
                OrderItem.total_price,
            )
            .join(OrderFulfillment, OrderFulfillment.order_id == Order.id)
            .join(OrderItem, OrderItem.fulfillment_id == OrderFulfillment.id)
            .where(
                OrderFulfillment.vendor_id == vendor_id,
                Order.created_at >= since,
            )
            .order_by(Order.created_at.desc())
        )
        return [dict(row) for row in result.mappings().all()]

    async def _vendor_revenue(self, vendor_id: UUID, since: datetime) -> Decimal:
        value = await self._db.scalar(
            select(func.coalesce(func.sum(OrderItem.total_price), 0))
            .join(
                OrderFulfillment,
                OrderFulfillment.id == OrderItem.fulfillment_id,
            )
            .join(Order, Order.id == OrderFulfillment.order_id)
            .where(
                OrderFulfillment.vendor_id == vendor_id,
                OrderFulfillment.status.in_(_REVENUE_STATUSES),
                Order.created_at >= since,
            )
        )
        return Decimal(str(value or 0))

    async def _vendor_order_count(
        self, vendor_id: UUID, statuses: set[OrderStatus] | None = None
    ) -> int:
        stmt = select(func.count(OrderFulfillment.id)).where(
            OrderFulfillment.vendor_id == vendor_id
        )
        if statuses:
            stmt = stmt.where(OrderFulfillment.status.in_(statuses))
        return int(await self._db.scalar(stmt) or 0)

