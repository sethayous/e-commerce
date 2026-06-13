from uuid import UUID

from pydantic import BaseModel


class RecommendationItem(BaseModel):
    product_id: UUID
    score: float
    strategy: str


class RecommendationResponse(BaseModel):
    recommendations: list[RecommendationItem]
    count: int
