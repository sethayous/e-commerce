"""Shared validation and safe persistence helpers for uploaded images."""

from __future__ import annotations

import logging
import re
import uuid
from pathlib import Path

from fastapi import UploadFile

from app.core.exceptions.http import ValidationException

logger = logging.getLogger(__name__)

ALLOWED_IMAGE_TYPES: dict[str, str] = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
MAX_IMAGE_BYTES = 5 * 1024 * 1024
_SAFE_PREFIX = re.compile(r"^[A-Za-z0-9._-]+$")


def _matches_signature(content: bytes, extension: str) -> bool:
    if extension == ".jpg":
        return content.startswith(b"\xff\xd8\xff")
    if extension == ".png":
        return content.startswith(b"\x89PNG\r\n\x1a\n")
    if extension == ".webp":
        return (
            len(content) >= 12
            and content[:4] == b"RIFF"
            and content[8:12] == b"WEBP"
        )
    return False


def _normalized_content_type(content_type: str | None) -> str:
    return (content_type or "").split(";", 1)[0].strip().lower()


async def validate_image_upload(
    file: UploadFile,
    *,
    label: str = "Images",
    max_bytes: int = MAX_IMAGE_BYTES,
) -> tuple[bytes, str]:
    """Read and validate an uploaded image, returning ``(content, extension)``."""
    extension = ALLOWED_IMAGE_TYPES.get(_normalized_content_type(file.content_type))
    if extension is None:
        raise ValidationException("Only JPEG, PNG, and WebP images are supported")

    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise ValidationException(
            f"{label} cannot exceed {max_bytes // (1024 * 1024)} MB"
        )
    if not content:
        raise ValidationException("The uploaded image is empty")
    if not _matches_signature(content, extension):
        raise ValidationException("The uploaded file is not a valid image")
    return content, extension


def persist_image(
    content: bytes,
    extension: str,
    destination_dir: Path,
    prefix: str,
) -> tuple[Path, str]:
    """Write validated bytes with a collision-resistant, safe filename."""
    destination_dir = Path(destination_dir)
    destination_dir.mkdir(parents=True, exist_ok=True)
    safe_prefix = prefix if _SAFE_PREFIX.fullmatch(prefix) else uuid.uuid4().hex
    filename = f"{safe_prefix}_{uuid.uuid4().hex}{extension}"
    destination = destination_dir / filename
    destination.write_bytes(content)
    return destination, filename


async def save_image_upload(
    file: UploadFile,
    destination_dir: Path,
    prefix: str,
    *,
    label: str = "Images",
    max_bytes: int = MAX_IMAGE_BYTES,
) -> tuple[Path, str]:
    """Validate an ``UploadFile`` and persist it under ``destination_dir``."""
    content, extension = await validate_image_upload(
        file, label=label, max_bytes=max_bytes
    )
    return persist_image(content, extension, destination_dir, prefix)


def remove_managed_image(
    url: str | None,
    *,
    url_prefix: str,
    upload_dir: Path,
    filename_prefix: str | None = None,
) -> bool:
    """Delete a previously managed upload referenced by a stored URL.

    Only files directly inside ``upload_dir`` whose URL starts with
    ``url_prefix`` and (when given) whose filename starts with
    ``filename_prefix_`` are removed; external URLs, other owners' files, and
    traversal attempts are ignored.
    """
    if not url or not url.startswith(url_prefix):
        return False
    filename = url[len(url_prefix) :].split("?", 1)[0].split("#", 1)[0]
    if (
        not filename
        or "/" in filename
        or "\\" in filename
        or filename in {".", ".."}
    ):
        return False
    if filename_prefix is not None and not filename.startswith(
        f"{filename_prefix}_"
    ):
        return False

    try:
        base = Path(upload_dir).resolve()
        candidate = (base / filename).resolve()
        if candidate.parent != base:
            return False
        candidate.unlink(missing_ok=True)
        return True
    except (OSError, RuntimeError):
        logger.warning("Failed to remove replaced upload %s", filename, exc_info=True)
        return False
