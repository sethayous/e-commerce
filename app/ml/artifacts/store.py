"""Atomic compressed-JSON storage for trained recommendation bundles."""

from __future__ import annotations

import gzip
import json
import os
from pathlib import Path
from typing import Any


def save_bundle(bundle: dict[str, Any], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with gzip.open(temporary, "wt", encoding="utf-8") as file:
        json.dump(bundle, file, separators=(",", ":"), ensure_ascii=False)
    os.replace(temporary, path)
    return path


def load_bundle(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    with gzip.open(path, "rt", encoding="utf-8") as file:
        data = json.load(file)
    return data if isinstance(data, dict) else None
