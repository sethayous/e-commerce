"""Feature preparation for implicit-feedback recommendations."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Iterable

import numpy as np
from scipy.sparse import csr_matrix

from app.ml.types import InteractionRecord, ProductRecord

EVENT_WEIGHTS: dict[str, float] = {
    "view": 1.0,
    "click": 1.5,
    "wishlist": 2.0,
    "add_to_cart": 3.0,
    "purchase": 5.0,
}


def event_score(
    record: InteractionRecord,
    *,
    now: datetime,
    half_life_days: int,
) -> float:
    base = EVENT_WEIGHTS.get(record.event_type, 0.0)
    if base <= 0:
        return 0.0
    event_time = record.created_at
    if event_time.tzinfo is None:
        event_time = event_time.replace(tzinfo=UTC)
    age_days = max(0.0, (now - event_time).total_seconds() / 86400)
    decay = math.exp(-math.log(2) * age_days / half_life_days)
    return base * decay * max(1, int(record.count))


def build_interaction_matrix(
    interactions: Iterable[InteractionRecord],
    products: list[ProductRecord],
    *,
    half_life_days: int,
    now: datetime | None = None,
) -> tuple[csr_matrix, list[str], list[str], np.ndarray]:
    """Build a sparse user-product matrix and popularity vector."""
    current_time = now or datetime.now(UTC)
    product_ids = [product.product_id for product in products]
    product_index = {product_id: index for index, product_id in enumerate(product_ids)}

    interaction_list = list(interactions)
    user_ids = sorted({record.user_id for record in interaction_list if record.user_id})
    user_index = {user_id: index for index, user_id in enumerate(user_ids)}

    aggregated: dict[tuple[int, int], float] = {}
    popularity = np.zeros(len(product_ids), dtype=np.float64)
    for record in interaction_list:
        product_position = product_index.get(record.product_id)
        user_position = user_index.get(record.user_id)
        if product_position is None or user_position is None:
            continue
        score = event_score(
            record,
            now=current_time,
            half_life_days=half_life_days,
        )
        if score <= 0:
            continue
        key = (user_position, product_position)
        aggregated[key] = aggregated.get(key, 0.0) + score
        popularity[product_position] += score

    if not aggregated:
        matrix = csr_matrix((len(user_ids), len(product_ids)), dtype=np.float64)
        return matrix, user_ids, product_ids, popularity

    rows, columns, values = zip(
        *((row, column, value) for (row, column), value in aggregated.items())
    )
    matrix = csr_matrix(
        (values, (rows, columns)),
        shape=(len(user_ids), len(product_ids)),
        dtype=np.float64,
    )
    return matrix, user_ids, product_ids, popularity


def product_document(product: ProductRecord) -> str:
    attribute_tokens: list[str] = []
    for key, value in sorted((product.attributes or {}).items()):
        if isinstance(value, (str, int, float, bool)):
            attribute_tokens.append(f"{key} {value}")
        elif isinstance(value, list):
            attribute_tokens.append(f"{key} {' '.join(map(str, value))}")
    featured = "featured" if product.is_featured else ""
    return " ".join(
        part
        for part in (
            product.name,
            f"category_{product.category_id}",
            " ".join(attribute_tokens),
            featured,
        )
        if part
    )
