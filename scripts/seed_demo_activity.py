#!/usr/bin/env python3
"""Seed reviews, wishlists and behavior events for analytics/ML demonstrations.

No fake Stripe/PayPal cards or gateway payments are inserted. Payment-method
records must always originate from the real provider integration.
"""

from __future__ import annotations

import asyncio
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.analytics.behavior_event import BehaviorEvent
from app.models.auth.user import User
from app.models.catalog.product import Product
from app.models.catalog.review import Review
from app.models.catalog.wishlist_item import WishlistItem
from app.models.enums.analytics import EventType
from utils import build_engine_and_factory, round_money, seeded_rng, step, success

REVIEW_TITLES = [
    "Excellent quality",
    "Worth the price",
    "Good everyday product",
    "Matches the description",
    "Would buy again",
]
REVIEW_BODIES = [
    "The product matched the description and the selected variant arrived correctly.",
    "Good quality for the price. The store prepared the order carefully.",
    "The option selector made it easy to choose the exact size and color I needed.",
    "I am satisfied with the quality and would consider purchasing another variant.",
    "A reliable product and a smooth PhsarKhmer shopping experience.",
]


async def seed_demo_activity(
    session: AsyncSession,
    *,
    customers: list[User],
    products: list[Product],
) -> None:
    step("📊 Seeding wishlist, review and ML behavior data…")
    products_by_vendor: dict = defaultdict(list)
    for product in products:
        products_by_vendor[product.vendor_id].append(product)

    # ── Wishlists ──────────────────────────────────────────────────────────
    wishlist_result = await session.execute(
        select(WishlistItem).where(
            WishlistItem.user_id.in_([user.id for user in customers])
        )
    )
    wishlist_pairs = {
        (item.user_id, item.product_id): item
        for item in wishlist_result.scalars().all()
    }
    wishlist_created = 0
    for customer_index, customer in enumerate(customers):
        rng = seeded_rng(f"wishlist:{customer.username}")
        selected = rng.sample(products, k=min(6, len(products)))
        for product in selected:
            if (customer.id, product.id) not in wishlist_pairs:
                session.add(WishlistItem(user_id=customer.id, product_id=product.id))
                wishlist_created += 1

    # ── Reviews ────────────────────────────────────────────────────────────
    review_result = await session.execute(
        select(Review).where(Review.user_id.in_([user.id for user in customers]))
    )
    reviews_by_pair = {
        (review.user_id, review.product_id): review
        for review in review_result.scalars().all()
    }
    review_created = 0
    ratings_by_product: dict = defaultdict(list)
    for customer_index, customer in enumerate(customers):
        rng = seeded_rng(f"reviews:{customer.username}")
        # Each customer reviews products from several stores, creating useful
        # cross-store collaborative-filtering signals.
        selected = rng.sample(products, k=min(8, len(products)))
        for product_index, product in enumerate(selected):
            rating = rng.choices([3, 4, 5], weights=[1, 4, 7], k=1)[0]
            review = reviews_by_pair.get((customer.id, product.id))
            if review is None:
                review = Review(
                    user_id=customer.id, product_id=product.id, rating=rating
                )
                session.add(review)
                review_created += 1
            review.rating = rating
            review.title = REVIEW_TITLES[
                (customer_index + product_index) % len(REVIEW_TITLES)
            ]
            review.body = REVIEW_BODIES[
                (customer_index * 2 + product_index) % len(REVIEW_BODIES)
            ]
            review.is_verified_purchase = product_index < 5
            review.is_approved = True
            review.helpful_votes = rng.randint(0, 28)
            ratings_by_product[product.id].append(rating)

    # Products without a seeded review still receive a plausible neutral value
    # so product cards are visually complete.
    for product in products:
        ratings = ratings_by_product.get(product.id, [])
        if ratings:
            product.review_count = len(ratings)
            product.average_rating = round_money(
                Decimal(sum(ratings)) / Decimal(len(ratings))
            )
        else:
            product.review_count = 0
            product.average_rating = Decimal("0.00")

    # ── Behavior events for analytics and recommendation training ─────────
    await session.execute(
        delete(BehaviorEvent).where(BehaviorEvent.session_id.like("seed-demo-%"))
    )
    now = datetime.now(timezone.utc)
    event_count = 0
    for customer_index, customer in enumerate(customers, start=1):
        rng = seeded_rng(f"events:{customer.username}")
        preferred_vendor_ids = {
            products[(customer_index * 7) % len(products)].vendor_id,
            products[(customer_index * 13) % len(products)].vendor_id,
        }
        preferred_products = [
            product for product in products if product.vendor_id in preferred_vendor_ids
        ]
        discovery_products = rng.sample(products, k=min(24, len(products)))
        journey_products = list(
            dict.fromkeys(preferred_products[:14] + discovery_products)
        )

        for product_position, product in enumerate(journey_products):
            age_days = rng.randint(0, 150)
            base_time = now - timedelta(days=age_days, hours=rng.randint(0, 23))
            session_id = f"seed-demo-{customer.username}-{age_days:03d}"
            event_plan = [EventType.VIEW]
            if rng.random() < 0.78:
                event_plan.append(EventType.CLICK)
            if rng.random() < 0.34:
                event_plan.append(EventType.WISHLIST)
            if rng.random() < 0.28:
                event_plan.append(EventType.ADD_TO_CART)
            if rng.random() < 0.14 or product_position < 2:
                event_plan.append(EventType.PURCHASE)

            for offset, event_type in enumerate(event_plan):
                session.add(
                    BehaviorEvent(
                        user_id=customer.id,
                        session_id=session_id,
                        product_id=product.id,
                        event_type=event_type,
                        event_data={
                            "source": "development_seed",
                            "variant_demo": True,
                            "quantity": 1,
                            "position": product_position,
                        },
                        created_at=base_time + timedelta(minutes=offset * 3),
                    )
                )
                event_count += 1

        # Search and page-view events make the analytics funnel less sparse.
        for query_index, query in enumerate(
            ["wireless", "t-shirt", "khmer books", "beauty", "deals"]
        ):
            session.add(
                BehaviorEvent(
                    user_id=customer.id,
                    session_id=f"seed-demo-{customer.username}-search",
                    event_type=EventType.SEARCH,
                    event_data={"query": query, "results_count": 12 + query_index},
                    created_at=now - timedelta(days=query_index + customer_index),
                )
            )
            event_count += 1

    await session.flush()
    success(
        f"Demo activity ready ({wishlist_created} wishlist items, "
        f"{review_created} reviews and {event_count} behavior events inserted)."
    )


async def _run_standalone() -> None:
    engine, factory = build_engine_and_factory()
    async with factory() as session:
        customers = list(
            (await session.execute(select(User).where(User.username.like("customer%"))))
            .scalars()
            .all()
        )
        products = list((await session.execute(select(Product))).scalars().all())
        if not customers or not products:
            raise RuntimeError("Seed customers and products before demo activity.")
        await seed_demo_activity(session, customers=customers, products=products)
        await session.commit()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_run_standalone())
