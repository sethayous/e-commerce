"""Unit tests for shared uploaded-image validation and cleanup."""

from __future__ import annotations

import io

import pytest

from app.core.exceptions.http import ValidationException
from app.core.security.uploads import (
    MAX_IMAGE_BYTES,
    persist_image,
    remove_managed_image,
    save_image_upload,
    validate_image_upload,
)

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 32
WEBP_BYTES = b"RIFF" + (24).to_bytes(4, "little") + b"WEBP" + b"\x00" * 16


class FakeUpload:
    def __init__(self, content: bytes, content_type: str | None) -> None:
        self._buffer = io.BytesIO(content)
        self.content_type = content_type
        self.filename = "upload.bin"
        self.closed = False

    async def read(self, size: int = -1) -> bytes:
        return self._buffer.read(size)

    async def close(self) -> None:
        self.closed = True


class TestValidateImageUpload:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("content_type", "content", "extension"),
        [
            ("image/jpeg", JPEG_BYTES, ".jpg"),
            ("image/png", PNG_BYTES, ".png"),
            ("image/webp", WEBP_BYTES, ".webp"),
            ("image/png; charset=binary", PNG_BYTES, ".png"),
        ],
    )
    async def test_accepts_valid_image_types_and_signatures(
        self, content_type, content, extension
    ):
        result, detected = await validate_image_upload(
            FakeUpload(content, content_type)
        )
        assert result == content
        assert detected == extension

    @pytest.mark.asyncio
    @pytest.mark.parametrize("content_type", ["image/gif", "text/plain", "", None])
    async def test_rejects_unsupported_content_types(self, content_type):
        with pytest.raises(ValidationException, match="Only JPEG, PNG, and WebP"):
            await validate_image_upload(FakeUpload(PNG_BYTES, content_type))

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("content_type", "content"),
        [
            ("image/png", JPEG_BYTES),
            ("image/jpeg", PNG_BYTES),
            ("image/webp", b"RIFF" + b"\x00" * 4 + b"WAVE" + b"\x00" * 16),
            ("image/webp", b"RIFF"),
        ],
    )
    async def test_rejects_spoofed_or_truncated_signatures(
        self, content_type, content
    ):
        with pytest.raises(ValidationException, match="not a valid image"):
            await validate_image_upload(FakeUpload(content, content_type))

    @pytest.mark.asyncio
    async def test_rejects_empty_upload(self):
        with pytest.raises(ValidationException, match="empty"):
            await validate_image_upload(FakeUpload(b"", "image/png"))

    @pytest.mark.asyncio
    async def test_rejects_oversized_upload(self):
        oversized = PNG_BYTES + b"0" * (MAX_IMAGE_BYTES + 1)
        with pytest.raises(ValidationException, match="Product images cannot exceed 5 MB"):
            await validate_image_upload(
                FakeUpload(oversized, "image/png"), label="Product images"
            )


class TestPersistAndCleanup:
    @pytest.mark.asyncio
    async def test_save_image_upload_writes_safe_unique_file(self, tmp_path):
        destination, filename = await save_image_upload(
            FakeUpload(PNG_BYTES, "image/png"),
            tmp_path / "profiles",
            "../../unsafe prefix",
            label="Store images",
        )

        assert destination.exists()
        assert destination.read_bytes() == PNG_BYTES
        assert destination.parent == (tmp_path / "profiles").resolve()
        assert filename.endswith(".png")
        assert "/" not in filename and "\\" not in filename and ".." not in filename

    def test_persist_image_uses_prefix_for_safe_names(self, tmp_path):
        destination, filename = persist_image(
            PNG_BYTES, ".png", tmp_path, "vendor-id"
        )
        assert destination.exists()
        assert filename.startswith("vendor-id_")
        assert filename.endswith(".png")

    def test_remove_managed_image_deletes_only_managed_paths(self, tmp_path):
        upload_dir = tmp_path / "profiles"
        upload_dir.mkdir()
        managed = upload_dir / "vendor_abc.png"
        managed.write_bytes(PNG_BYTES)
        outside = tmp_path / "secret.png"
        outside.write_bytes(PNG_BYTES)

        assert remove_managed_image(
            "/static/profiles/vendor_abc.png?v=1",
            url_prefix="/static/profiles/",
            upload_dir=upload_dir,
            filename_prefix="vendor",
        )
        assert not managed.exists()
        assert outside.exists()

        other_owner = upload_dir / "other_vendor.png"
        other_owner.write_bytes(PNG_BYTES)
        assert not remove_managed_image(
            "/static/profiles/other_vendor.png",
            url_prefix="/static/profiles/",
            upload_dir=upload_dir,
            filename_prefix="vendor",
        )
        assert other_owner.exists()

        assert not remove_managed_image(
            "/static/profiles/../secret.png",
            url_prefix="/static/profiles/",
            upload_dir=upload_dir,
        )
        assert not remove_managed_image(
            "/static/profiles/..\\secret.png",
            url_prefix="/static/profiles/",
            upload_dir=upload_dir,
        )
        assert not remove_managed_image(
            "https://cdn.example.com/static/profiles/vendor_abc.png",
            url_prefix="/static/profiles/",
            upload_dir=upload_dir,
        )
        assert not remove_managed_image(
            "/static/vendor-qr/vendor_abc.png",
            url_prefix="/static/profiles/",
            upload_dir=upload_dir,
        )
        assert not remove_managed_image(
            None, url_prefix="/static/profiles/", upload_dir=upload_dir
        )
        assert outside.exists()
