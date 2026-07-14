"""Offline ranking metrics for recommendation experiments."""

from __future__ import annotations


def precision_at_k(recommended: list[str], relevant: set[str], k: int) -> float:
    if k <= 0:
        raise ValueError("k must be positive")
    if not relevant:
        return 0.0
    selected = recommended[:k]
    return len(set(selected) & relevant) / k


def recall_at_k(recommended: list[str], relevant: set[str], k: int) -> float:
    if k <= 0:
        raise ValueError("k must be positive")
    if not relevant:
        return 0.0
    return len(set(recommended[:k]) & relevant) / len(relevant)


def catalog_coverage(
    recommendations: dict[str, list[dict]],
    catalog_size: int,
) -> float:
    if catalog_size <= 0:
        return 0.0
    recommended_ids = {
        item["product_id"]
        for items in recommendations.values()
        for item in items
        if item.get("product_id")
    }
    return min(1.0, len(recommended_ids) / catalog_size)
