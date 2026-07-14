"""Offline hybrid recommendation training."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

import numpy as np
from scipy.sparse import csr_matrix
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.neighbors import NearestNeighbors

from app.ml.evaluation import catalog_coverage, precision_at_k, recall_at_k
from app.ml.preprocessing.interactions import build_interaction_matrix, product_document
from app.ml.types import InteractionRecord, ProductRecord


def _nearest_neighbors(
    vectors: csr_matrix,
    item_ids: list[str],
    *,
    neighbors: int,
) -> dict[str, list[tuple[str, float]]]:
    output: dict[str, list[tuple[str, float]]] = {item_id: [] for item_id in item_ids}
    if len(item_ids) <= 1 or vectors.shape[1] == 0 or vectors.nnz == 0:
        return output

    count = min(neighbors + 1, len(item_ids))
    model = NearestNeighbors(metric="cosine", algorithm="brute", n_neighbors=count)
    model.fit(vectors)
    distances, indices = model.kneighbors(vectors, return_distance=True)

    for row_index, item_id in enumerate(item_ids):
        candidates: list[tuple[str, float]] = []
        for distance, neighbor_index in zip(distances[row_index], indices[row_index]):
            neighbor_id = item_ids[int(neighbor_index)]
            if neighbor_id == item_id or not np.isfinite(distance):
                continue
            score = max(0.0, 1.0 - float(distance))
            if score > 0:
                candidates.append((neighbor_id, score))
        output[item_id] = candidates[:neighbors]
    return output


def _content_neighbors(
    products: list[ProductRecord],
    *,
    neighbors: int,
) -> dict[str, list[tuple[str, float]]]:
    product_ids = [product.product_id for product in products]
    if len(products) <= 1:
        return {product_id: [] for product_id in product_ids}
    documents = [product_document(product) for product in products]
    try:
        matrix = TfidfVectorizer(
            lowercase=True,
            ngram_range=(1, 2),
            min_df=1,
            max_features=20000,
        ).fit_transform(documents)
    except ValueError:
        return {product_id: [] for product_id in product_ids}
    return _nearest_neighbors(matrix.tocsr(), product_ids, neighbors=neighbors)


def _blend_neighbors(
    collaborative: dict[str, list[tuple[str, float]]],
    content: dict[str, list[tuple[str, float]]],
    *,
    limit: int,
) -> dict[str, list[dict[str, Any]]]:
    output: dict[str, list[dict[str, Any]]] = {}
    for product_id in set(collaborative) | set(content):
        cf_values = dict(collaborative.get(product_id, []))
        content_values = dict(content.get(product_id, []))
        scores: dict[str, float] = {}
        candidates = set(cf_values) | set(content_values)
        for candidate in candidates:
            cf_score = cf_values.get(candidate)
            content_score = content_values.get(candidate)
            if cf_score is None:
                score = float(content_score or 0.0)
            elif content_score is None:
                score = float(cf_score)
            else:
                score = 0.75 * float(cf_score) + 0.25 * float(content_score)
            scores[candidate] = score
        ranked = sorted(scores.items(), key=lambda entry: entry[1], reverse=True)[
            :limit
        ]
        output[product_id] = [
            {
                "product_id": candidate,
                "score": round(score, 8),
                "strategy": (
                    "hybrid_item"
                    if candidate in cf_values and candidate in content_values
                    else "collaborative_item"
                    if candidate in cf_values
                    else "content"
                ),
            }
            for candidate, score in ranked
            if score > 0
        ]
    return output


def _popular_recommendations(
    product_ids: list[str],
    popularity: np.ndarray,
    products: list[ProductRecord],
    *,
    limit: int,
) -> list[dict[str, Any]]:
    product_by_id = {product.product_id: product for product in products}
    ranked: list[tuple[str, float]] = []
    for index, product_id in enumerate(product_ids):
        product = product_by_id[product_id]
        behavior_score = float(popularity[index])
        quality_prior = max(0.0, product.average_rating) * 0.05
        featured_prior = 0.25 if product.is_featured else 0.0
        ranked.append((product_id, behavior_score + quality_prior + featured_prior))
    ranked.sort(key=lambda entry: entry[1], reverse=True)
    return [
        {
            "product_id": product_id,
            "score": round(score, 8),
            "strategy": "popular",
        }
        for product_id, score in ranked[:limit]
    ]


def _personalized_recommendations(
    matrix: csr_matrix,
    user_ids: list[str],
    product_ids: list[str],
    item_neighbors: dict[str, list[dict[str, Any]]],
    popular: list[dict[str, Any]],
    *,
    min_interactions: int,
    limit: int,
) -> dict[str, list[dict[str, Any]]]:
    product_index = {product_id: index for index, product_id in enumerate(product_ids)}
    output: dict[str, list[dict[str, Any]]] = {}
    max_popular_score = (
        max((float(item["score"]) for item in popular), default=1.0) or 1.0
    )

    for user_index, user_id in enumerate(user_ids):
        row = matrix.getrow(user_index)
        seen_indices = set(map(int, row.indices))
        seen_ids = {product_ids[index] for index in seen_indices}
        scores: dict[str, float] = {}
        strategy_by_product: dict[str, str] = {}

        for index, strength in zip(row.indices, row.data):
            source_id = product_ids[int(index)]
            source_weight = math.log1p(float(strength))
            for neighbor in item_neighbors.get(source_id, []):
                candidate = str(neighbor["product_id"])
                if candidate in seen_ids:
                    continue
                score = source_weight * float(neighbor["score"])
                scores[candidate] = scores.get(candidate, 0.0) + score
                strategy_by_product[candidate] = str(neighbor["strategy"])

        is_warm = len(seen_indices) >= min_interactions
        popularity_weight = 0.10 if is_warm else 0.40
        for item in popular:
            candidate = str(item["product_id"])
            if candidate in seen_ids:
                continue
            scores[candidate] = (
                scores.get(candidate, 0.0)
                + (float(item["score"]) / max_popular_score) * popularity_weight
            )
            strategy_by_product.setdefault(candidate, "cold_start_popular")

        ranked = sorted(scores.items(), key=lambda entry: entry[1], reverse=True)[
            :limit
        ]
        output[user_id] = [
            {
                "product_id": product_id,
                "score": round(score, 8),
                "strategy": (
                    f"personalized_{strategy_by_product.get(product_id, 'hybrid')}"
                    if is_warm
                    else strategy_by_product.get(product_id, "cold_start_popular")
                ),
            }
            for product_id, score in ranked
            if product_id in product_index and score > 0
        ]
    return output


def _temporal_validation_split(
    interactions: list[InteractionRecord],
) -> tuple[list[InteractionRecord], dict[str, set[str]]]:
    """Hold out one latest, previously unseen high-intent item per user."""
    indexed_by_user: dict[str, list[tuple[int, InteractionRecord]]] = {}
    for index, record in enumerate(interactions):
        indexed_by_user.setdefault(record.user_id, []).append((index, record))

    holdout_indices: set[int] = set()
    relevant: dict[str, set[str]] = {}
    high_intent = {"click", "wishlist", "add_to_cart", "purchase"}
    for user_id, indexed_records in indexed_by_user.items():
        ordered = sorted(indexed_records, key=lambda item: item[1].created_at)
        if len(ordered) < 2:
            continue
        for position in range(len(ordered) - 1, 0, -1):
            original_index, candidate = ordered[position]
            if candidate.event_type not in high_intent:
                continue
            earlier_products = {record.product_id for _, record in ordered[:position]}
            if candidate.product_id in earlier_products:
                continue
            holdout_indices.add(original_index)
            relevant[user_id] = {candidate.product_id}
            break

    training = [
        record
        for index, record in enumerate(interactions)
        if index not in holdout_indices
    ]
    return training, relevant


def _offline_validation_metrics(
    interactions: list[InteractionRecord],
    products: list[ProductRecord],
    *,
    half_life_days: int,
    min_interactions: int,
    neighbors_per_item: int,
    max_recommendations: int,
) -> dict[str, float | int]:
    training, relevant_by_user = _temporal_validation_split(interactions)
    if not relevant_by_user:
        return {
            "validation_users": 0,
            "precision_at_10": 0.0,
            "recall_at_10": 0.0,
        }

    matrix, user_ids, product_ids, popularity_vector = build_interaction_matrix(
        training,
        products,
        half_life_days=half_life_days,
    )
    collaborative = _nearest_neighbors(
        matrix.transpose().tocsr(),
        product_ids,
        neighbors=neighbors_per_item,
    )
    content = _content_neighbors(products, neighbors=neighbors_per_item)
    item_neighbors = _blend_neighbors(
        collaborative,
        content,
        limit=max_recommendations,
    )
    popular = _popular_recommendations(
        product_ids,
        popularity_vector,
        products,
        limit=max_recommendations,
    )
    rankings = _personalized_recommendations(
        matrix,
        user_ids,
        product_ids,
        item_neighbors,
        popular,
        min_interactions=min_interactions,
        limit=max_recommendations,
    )

    precisions: list[float] = []
    recalls: list[float] = []
    for user_id, relevant in relevant_by_user.items():
        recommended = [str(item["product_id"]) for item in rankings.get(user_id, [])]
        precisions.append(precision_at_k(recommended, relevant, 10))
        recalls.append(recall_at_k(recommended, relevant, 10))
    return {
        "validation_users": len(relevant_by_user),
        "precision_at_10": round(sum(precisions) / len(precisions), 6),
        "recall_at_10": round(sum(recalls) / len(recalls), 6),
    }


def train_recommendation_bundle(
    interactions: list[InteractionRecord],
    products: list[ProductRecord],
    *,
    half_life_days: int,
    min_interactions: int,
    neighbors_per_item: int,
    max_recommendations: int,
) -> dict[str, Any]:
    """Train hybrid item neighbors and precompute per-user rankings."""
    generated_at = datetime.now(UTC)
    matrix, user_ids, product_ids, popularity_vector = build_interaction_matrix(
        interactions,
        products,
        half_life_days=half_life_days,
        now=generated_at,
    )

    collaborative_neighbors = _nearest_neighbors(
        matrix.transpose().tocsr(),
        product_ids,
        neighbors=neighbors_per_item,
    )
    content_neighbors = _content_neighbors(products, neighbors=neighbors_per_item)
    item_neighbors = _blend_neighbors(
        collaborative_neighbors,
        content_neighbors,
        limit=max_recommendations,
    )
    popular = _popular_recommendations(
        product_ids,
        popularity_vector,
        products,
        limit=max_recommendations,
    )
    users = _personalized_recommendations(
        matrix,
        user_ids,
        product_ids,
        item_neighbors,
        popular,
        min_interactions=min_interactions,
        limit=max_recommendations,
    )

    metrics = {
        "users": len(user_ids),
        "products": len(product_ids),
        "events": sum(record.count for record in interactions),
        "event_groups": len(interactions),
        "nonzero_interactions": int(matrix.nnz),
        "matrix_density": (
            round(float(matrix.nnz) / (matrix.shape[0] * matrix.shape[1]), 10)
            if matrix.shape[0] and matrix.shape[1]
            else 0.0
        ),
        "catalog_coverage": round(catalog_coverage(users, len(product_ids)), 6),
        **_offline_validation_metrics(
            interactions,
            products,
            half_life_days=half_life_days,
            min_interactions=min_interactions,
            neighbors_per_item=neighbors_per_item,
            max_recommendations=max_recommendations,
        ),
    }

    return {
        "version": generated_at.strftime("%Y%m%dT%H%M%S%fZ"),
        "generated_at": generated_at.isoformat(),
        "metrics": metrics,
        "popular": popular,
        "users": users,
        "products": item_neighbors,
    }
