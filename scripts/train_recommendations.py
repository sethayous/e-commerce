#!/usr/bin/env python3
"""Train and publish the recommendation model immediately.

Run this in the ML image because it requires NumPy, SciPy, and scikit-learn:
    docker compose exec ml-worker python scripts/train_recommendations.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys

import redis.asyncio as aioredis

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config.settings import settings
from app.core.database.session import AsyncSessionLocal, close_database
from app.ml.training import train_and_publish


async def main() -> None:
    redis = aioredis.from_url(
        settings.REDIS_URL,
        encoding="utf-8",
        decode_responses=True,
    )
    try:
        async with AsyncSessionLocal() as db:
            result = await train_and_publish(db, redis)
        print(json.dumps(result, indent=2, default=str))
    finally:
        await redis.aclose()
        await close_database()


if __name__ == "__main__":
    asyncio.run(main())
