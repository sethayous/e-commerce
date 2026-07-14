#!/usr/bin/env python3
"""Run the same dependency probes exposed by the FastAPI health endpoints."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config.settings import settings
from app.core.database.redis import close_redis
from app.core.database.session import close_database
from app.core.health import collect_health


async def run_checks() -> dict:
    results = await collect_health()
    artifact = settings.ML_ARTIFACT_PATH
    results["recommendation_artifact"] = {
        "status": "ok" if artifact.exists() else "not_trained",
        "path": str(artifact),
    }
    return results


def print_results(results: dict, *, as_json: bool) -> int:
    if as_json:
        print(json.dumps(results, indent=2))
    else:
        print("\nService Health Check\n" + "-" * 56)
        for name, result in results.items():
            status = result.get("status", "unknown")
            latency = result.get("latency_ms")
            suffix = f" ({latency} ms)" if latency is not None else ""
            print(f"{name:<28} {status}{suffix}")
        print("-" * 56)
    required_ok = results.get("database", {}).get("status") == "ok"
    return 0 if required_ok else 1


async def main(as_json: bool) -> int:
    try:
        return print_results(await run_checks(), as_json=as_json)
    finally:
        await close_redis()
        await close_database()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    arguments = parser.parse_args()
    raise SystemExit(asyncio.run(main(arguments.json)))
