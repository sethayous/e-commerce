#!/usr/bin/env python3
"""
System health check script.

Checks connectivity to all required external services:
  PostgreSQL · Redis · RabbitMQ · Elasticsearch

Usage:
    docker compose exec api python scripts/check_health.py
    python scripts/check_health.py --json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


async def check_postgres() -> dict:
    start = time.perf_counter()
    try:
        import asyncpg

        from app.core.config.settings import settings

        conn = await asyncio.wait_for(
            asyncpg.connect(
                host=settings.POSTGRES_HOST,
                port=settings.POSTGRES_PORT,
                user=settings.POSTGRES_USER,
                password=settings.POSTGRES_PASSWORD,
                database=settings.POSTGRES_DB,
            ),
            timeout=5.0,
        )
        version = await conn.fetchval("SELECT version()")
        await conn.close()
        return {
            "status": "ok",
            "latency_ms": round((time.perf_counter() - start) * 1000, 1),
            "info": version.split(",")[0],
        }
    except Exception as exc:
        return {"status": "error", "latency_ms": None, "error": str(exc)}


async def check_redis() -> dict:
    start = time.perf_counter()
    try:
        import redis.asyncio as aioredis

        from app.core.config.settings import settings

        r = aioredis.from_url(settings.REDIS_URL, socket_timeout=5)
        await asyncio.wait_for(r.ping(), timeout=5.0)
        info = await r.info("server")
        await r.aclose()
        return {
            "status": "ok",
            "latency_ms": round((time.perf_counter() - start) * 1000, 1),
            "info": f"Redis {info.get('redis_version', '?')}",
        }
    except Exception as exc:
        return {"status": "error", "latency_ms": None, "error": str(exc)}


async def check_rabbitmq() -> dict:
    start = time.perf_counter()
    try:
        import aio_pika

        from app.core.config.settings import settings

        conn = await asyncio.wait_for(
            aio_pika.connect_robust(settings.CELERY_BROKER_URL),
            timeout=5.0,
        )
        await conn.close()
        return {
            "status": "ok",
            "latency_ms": round((time.perf_counter() - start) * 1000, 1),
        }
    except Exception as exc:
        return {"status": "error", "latency_ms": None, "error": str(exc)}


async def check_elasticsearch() -> dict:
    start = time.perf_counter()
    try:
        import httpx

        from app.core.config.settings import settings

        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{settings.ELASTICSEARCH_URL}/_cluster/health")
            data = resp.json()
        return {
            "status": "ok",
            "latency_ms": round((time.perf_counter() - start) * 1000, 1),
            "info": f"ES {data.get('status', '?')} — {data.get('number_of_nodes', '?')} node(s)",
        }
    except Exception as exc:
        return {"status": "error", "latency_ms": None, "error": str(exc)}


async def run_checks() -> dict[str, dict]:
    results = {}
    checks = {
        "PostgreSQL": check_postgres,
        "Redis": check_redis,
        "RabbitMQ": check_rabbitmq,
        "Elasticsearch": check_elasticsearch,
    }
    for name, fn in checks.items():
        results[name] = await fn()
    return results


def print_results(results: dict[str, dict], as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(results, indent=2))
        return

    print("\n🔍 Service Health Check\n" + "─" * 40)
    all_ok = True
    for service, result in results.items():
        ok = result["status"] == "ok"
        if not ok:
            all_ok = False
        icon = "✅" if ok else "❌"
        lat = f"{result['latency_ms']}ms" if result.get("latency_ms") else "—"
        info = result.get("info", result.get("error", ""))
        print(f"  {icon} {service:<18} {lat:<10} {info}")

    print("─" * 40)
    if all_ok:
        print("  ✅ All services healthy\n")
    else:
        print("  ⚠️  Some services are unavailable\n")
        sys.exit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Check health of all platform services"
    )
    parser.add_argument("--json", action="store_true", help="Output results as JSON")
    args = parser.parse_args()

    results = asyncio.run(run_checks())
    print_results(results, as_json=args.json)
