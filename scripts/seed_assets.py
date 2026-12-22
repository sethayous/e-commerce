#!/usr/bin/env python3
"""Create deterministic local demo artwork for categories, stores and products.

The seed pipeline prefers local assets so a demonstration does not depend on
third-party image hosts. When ``SEED_DOWNLOAD_IMAGES=true`` (the default), the
script first attempts to download a relevant freely licensed photo from
Wikimedia Commons. If the network is unavailable or no suitable photo is
found, it writes a unique SVG catalog image instead. Existing assets are reused
on later runs.
"""

from __future__ import annotations

import asyncio
import hashlib
import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from app.core.config.paths import STATIC_DIR

SEED_STATIC_DIR = STATIC_DIR / "seed"
CATEGORY_ASSET_DIR = SEED_STATIC_DIR / "categories"
VENDOR_ASSET_DIR = SEED_STATIC_DIR / "vendors"
PRODUCT_ASSET_DIR = SEED_STATIC_DIR / "products"

for directory in (CATEGORY_ASSET_DIR, VENDOR_ASSET_DIR, PRODUCT_ASSET_DIR):
    directory.mkdir(parents=True, exist_ok=True)

_DOWNLOAD_IMAGES = os.getenv("SEED_DOWNLOAD_IMAGES", "true").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}

_CATEGORY_EMOJI = {
    "electronics": "⚡",
    "clothing": "👕",
    "books": "📚",
    "home-garden": "🏡",
    "sports": "🏃",
    "beauty": "✨",
    "toys": "🧸",
    "food-grocery": "🥬",
}


@dataclass(frozen=True)
class AssetRequest:
    """One local asset that should exist after seeding."""

    kind: str
    key: str
    title: str
    subtitle: str
    query: str
    category_slug: str
    width: int = 900
    height: int = 900


class _DownloadLimiter:
    semaphore = asyncio.Semaphore(8)


def _safe_filename(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", value.strip().lower())
    return cleaned.strip("-") or "seed-image"


def _palette(key: str) -> tuple[str, str, str]:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    hue = int(digest[:4], 16) % 360
    secondary = (hue + 42 + int(digest[4:6], 16) % 70) % 360
    accent = (hue + 180) % 360
    return (
        f"hsl({hue} 70% 54%)",
        f"hsl({secondary} 76% 42%)",
        f"hsl({accent} 82% 82%)",
    )


def _public_url(path: Path) -> str:
    relative = path.relative_to(STATIC_DIR).as_posix()
    return f"/static/{relative}"


def _write_svg(path: Path, request: AssetRequest) -> None:
    primary, secondary, accent = _palette(request.key)
    title = html.escape(request.title[:54])
    subtitle = html.escape(request.subtitle[:68])
    emoji = _CATEGORY_EMOJI.get(request.category_slug, "🛍️")
    is_vendor = request.kind == "vendor"

    width = request.width
    height = request.height
    radius = 80 if is_vendor else 56
    center_x = width // 2
    center_y = int(height * 0.40)
    object_size = int(min(width, height) * (0.30 if is_vendor else 0.25))

    # This SVG intentionally uses simple, portable primitives. It behaves like
    # a local uploaded catalog image and works without Pillow or network access.
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="{primary}"/>
      <stop offset="1" stop-color="{secondary}"/>
    </linearGradient>
    <radialGradient id="glow" cx="50%" cy="42%" r="52%">
      <stop offset="0" stop-color="white" stop-opacity=".42"/>
      <stop offset="1" stop-color="white" stop-opacity="0"/>
    </radialGradient>
    <filter id="shadow" x="-30%" y="-30%" width="160%" height="160%">
      <feDropShadow dx="0" dy="22" stdDeviation="18" flood-color="#111827" flood-opacity=".28"/>
    </filter>
  </defs>
  <rect width="{width}" height="{height}" rx="{radius}" fill="url(#bg)"/>
  <circle cx="{int(width * 0.80)}" cy="{int(height * 0.18)}" r="{int(width * 0.22)}" fill="{accent}" opacity=".25"/>
  <circle cx="{int(width * 0.18)}" cy="{int(height * 0.26)}" r="{int(width * 0.13)}" fill="white" opacity=".12"/>
  <rect x="{int(width * 0.09)}" y="{int(height * 0.08)}" width="{int(width * 0.82)}" height="{int(height * 0.62)}" rx="{int(radius * 0.75)}" fill="url(#glow)"/>
  <g filter="url(#shadow)">
    <circle cx="{center_x}" cy="{center_y}" r="{object_size}" fill="white" opacity=".92"/>
    <text x="{center_x}" y="{center_y + int(object_size * 0.22)}" text-anchor="middle" font-size="{int(object_size * 0.90)}" font-family="Arial, sans-serif">{emoji}</text>
  </g>
  <rect x="{int(width * 0.08)}" y="{int(height * 0.73)}" width="{int(width * 0.84)}" height="{int(height * 0.19)}" rx="32" fill="#111827" opacity=".84"/>
  <text x="{center_x}" y="{int(height * 0.805)}" text-anchor="middle" fill="white" font-size="{int(width * 0.041)}" font-weight="700" font-family="Arial, sans-serif">{title}</text>
  <text x="{center_x}" y="{int(height * 0.86)}" text-anchor="middle" fill="#e5e7eb" font-size="{int(width * 0.025)}" font-family="Arial, sans-serif">{subtitle}</text>
  <text x="{int(width * 0.08)}" y="{int(height * 0.965)}" fill="white" opacity=".72" font-size="{int(width * 0.019)}" font-family="Arial, sans-serif">PhsarKhmer Demo Catalog</text>
</svg>"""
    path.write_text(svg, encoding="utf-8")


def _commons_user_agent() -> str:
    return (
        "PhsarKhmerSeeder/1.0 "
        "(https://github.com/sethayous/e-commerce; product catalog demo seeder)"
    )


def _commons_request(params: dict[str, str]) -> dict:
    query = urllib.parse.urlencode({"format": "json", **params})
    request = urllib.request.Request(
        f"https://commons.wikimedia.org/w/api.php?{query}",
        headers={
            "User-Agent": _commons_user_agent(),
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def _commons_photo_url(query: str, width: int) -> str | None:
    """Find a freely licensed landscape-ish product photo on Wikimedia Commons."""

    search = query.replace(" product photography", "").strip()
    titles: list[str] = []
    for attempt in range(3):
        try:
            payload = _commons_request(
                {
                    "action": "query",
                    "list": "search",
                    "srsearch": f"{search} filetype:bitmap",
                    "srnamespace": "6",
                    "srlimit": "8",
                }
            )
        except (OSError, TimeoutError, urllib.error.URLError, urllib.error.HTTPError):
            return None
        if "error" not in payload:
            titles = [
                item["title"]
                for item in payload.get("query", {}).get("search", [])
                if item.get("title", "").lower().endswith((".jpg", ".jpeg"))
            ]
            break
        time.sleep(1.5 * (attempt + 1))
    if not titles:
        return None

    try:
        payload = _commons_request(
            {
                "action": "query",
                "titles": "|".join(titles[:6]),
                "prop": "imageinfo",
                "iiprop": "url|mime|size",
                "iiurlwidth": str(width),
            }
        )
    except (OSError, TimeoutError, urllib.error.URLError, urllib.error.HTTPError):
        return None

    pages = sorted(
        payload.get("query", {}).get("pages", {}).values(),
        key=lambda page: page.get("index", 999),
    )
    for page in pages:
        info = (page.get("imageinfo") or [{}])[0]
        mime = info.get("mime", "")
        if mime != "image/jpeg":
            continue
        if (info.get("width") or 0) < 400 or (info.get("height") or 0) < 400:
            continue
        url = info.get("thumburl") or info.get("url")
        if url:
            return url
    return None


def _download_photo(destination: Path, request: AssetRequest) -> bool:
    if not _DOWNLOAD_IMAGES:
        return False

    url = _commons_photo_url(request.query, request.width)
    if not url:
        return False
    http_request = urllib.request.Request(
        url,
        headers={
            "User-Agent": _commons_user_agent(),
            "Accept": "image/jpeg,image/png,image/webp,*/*;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(http_request, timeout=20) as response:
            content_type = response.headers.get("Content-Type", "")
            data = response.read(5_000_000)
        if not content_type.startswith("image/") or len(data) < 4_000:
            return False
        destination.write_bytes(data)
        return True
    except (OSError, TimeoutError, urllib.error.URLError, urllib.error.HTTPError):
        return False


async def ensure_asset(request: AssetRequest) -> str:
    """Return a local ``/static/...`` URL, creating the image when needed."""

    directory = {
        "category": CATEGORY_ASSET_DIR,
        "vendor": VENDOR_ASSET_DIR,
        "product": PRODUCT_ASSET_DIR,
    }[request.kind]
    base = directory / _safe_filename(request.key)
    photo_path = base.with_suffix(".jpg")
    fallback_path = base.with_suffix(".svg")

    if photo_path.exists() and photo_path.stat().st_size > 4_000:
        return _public_url(photo_path)
    if fallback_path.exists() and not _DOWNLOAD_IMAGES:
        return _public_url(fallback_path)

    async with _DownloadLimiter.semaphore:
        downloaded = await asyncio.to_thread(_download_photo, photo_path, request)
    if downloaded:
        fallback_path.unlink(missing_ok=True)
        return _public_url(photo_path)

    if not fallback_path.exists():
        _write_svg(fallback_path, request)
    return _public_url(fallback_path)


async def ensure_assets(requests: list[AssetRequest]) -> dict[str, str]:
    """Create many assets concurrently and return ``request.key -> URL``."""

    urls = await asyncio.gather(*(ensure_asset(request) for request in requests))
    return {request.key: url for request, url in zip(requests, urls, strict=True)}
