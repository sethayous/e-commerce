#!/usr/bin/env python3
"""Verify imports, ORM mappings, routes, and lightweight ML serving dependencies."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
import sys

from sqlalchemy.orm import configure_mappers

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    import app.models  # noqa: F401

    configure_mappers()

    from app.core.config.settings import settings
    from app.main import app

    schema = app.openapi()
    paths = schema.get("paths", {})
    operation_ids: list[str] = []
    for path_item in paths.values():
        if not isinstance(path_item, dict):
            continue
        for method, operation in path_item.items():
            if method.lower() not in {
                "get",
                "post",
                "put",
                "patch",
                "delete",
                "options",
                "head",
                "trace",
            }:
                continue
            if isinstance(operation, dict) and operation.get("operationId"):
                operation_ids.append(str(operation["operationId"]))

    duplicates = [
        operation_id
        for operation_id, count in Counter(operation_ids).items()
        if count > 1
    ]
    if duplicates:
        print(f"Duplicate OpenAPI operation IDs: {duplicates}", file=sys.stderr)
        return 1

    heavy_modules = ("numpy", "pandas", "scipy", "sklearn")
    imported_heavy = {
        name: any(
            module == name or module.startswith(f"{name}.") for module in sys.modules
        )
        for name in heavy_modules
    }
    if any(imported_heavy.values()):
        print(
            f"The API imported heavyweight offline-ML modules: {imported_heavy}",
            file=sys.stderr,
        )
        return 1

    print("Backend verification passed")
    print("  ORM mappings: configured")
    print(f"  API paths: {len(paths)}")
    print(f"  API operations: {len(operation_ids)}")
    print("  OpenAPI operation IDs: unique")
    print("  API heavyweight ML imports: none")
    print(f"  ML artifact path: {settings.ML_ARTIFACT_PATH}")
    print(
        "  ML artifact status: "
        + ("available" if settings.ML_ARTIFACT_PATH.exists() else "not trained")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
