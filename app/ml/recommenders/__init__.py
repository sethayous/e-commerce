"""Recommendation training and online serving interfaces."""

from app.ml.recommenders.engine import RecommendationEngine


# This import is intentionally lazy so the API image does not require scipy/sklearn.
def train_recommendation_bundle(*args, **kwargs):
    from app.ml.recommenders.trainer import train_recommendation_bundle as train

    return train(*args, **kwargs)


__all__ = ["RecommendationEngine", "train_recommendation_bundle"]
