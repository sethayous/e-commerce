"""Integration tests for product and vendor image uploads."""

from __future__ import annotations

import importlib
import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.database.session import Base, get_db
from app.core.exceptions.http import ConflictException
from app.core.security.tokens import hash_password
from app.main import create_app
from app.models import Category, Product, ProductImage, User, UserRole
from app.services.vendor_service import VendorService

products_router_module = importlib.import_module("app.api.products.router")
vendor_router_module = importlib.import_module("app.api.vendor.router")

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 64
WEBP_BYTES = b"RIFF" + (40).to_bytes(4, "little") + b"WEBP" + b"\x00" * 32


@pytest_asyncio.fixture(scope="module")
async def engine():
    eng = create_async_engine(TEST_DB_URL, echo=False)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def db(engine) -> AsyncSession:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
        await session.rollback()


@pytest_asyncio.fixture
async def client(db: AsyncSession):
    app = create_app()

    async def _override_db():
        yield db

    app.dependency_overrides[get_db] = _override_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


async def _seed_user(
    db: AsyncSession,
    email: str,
    *,
    password: str = "Pass1234",
    role: UserRole = UserRole.VENDOR,
) -> User:
    user = User(
        email=email,
        username=f"user_{uuid.uuid4().hex[:8]}",
        hashed_password=hash_password(password),
        full_name="Upload Tester",
        role=role,
        is_active=True,
        is_email_verified=True,
    )
    db.add(user)
    await db.flush()
    return user


async def _auth_headers(client: AsyncClient, email: str, password: str = "Pass1234") -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def _seed_product(db: AsyncSession, vendor_id) -> Product:
    category = Category(name=f"Cat_{uuid.uuid4().hex[:6]}", slug=uuid.uuid4().hex[:8])
    db.add(category)
    await db.flush()
    product = Product(
        vendor_id=vendor_id,
        category_id=category.id,
        name=f"Product_{uuid.uuid4().hex[:6]}",
        slug=uuid.uuid4().hex[:12],
        sku=uuid.uuid4().hex[:8],
        base_price="19.99",
        is_active=True,
    )
    db.add(product)
    await db.flush()
    return product


class TestVendorUploads:
    @pytest.mark.asyncio
    async def test_avatar_and_qr_uploads_validate_and_replace_files(
        self, client, db, tmp_path, monkeypatch
    ):
        profiles_dir = tmp_path / "profiles"
        qr_dir = tmp_path / "vendor-qr"
        monkeypatch.setattr(vendor_router_module, "PROFILE_UPLOAD_DIR", profiles_dir)
        monkeypatch.setattr(vendor_router_module, "VENDOR_QR_UPLOAD_DIR", qr_dir)

        email = f"vendor_{uuid.uuid4().hex[:6]}@example.com"
        await _seed_user(db, email)
        headers = await _auth_headers(client, email)

        first = await client.post(
            "/api/v1/vendor/profile/avatar",
            headers=headers,
            files={"file": ("avatar.png", PNG_BYTES, "image/png")},
        )
        assert first.status_code == 200, first.text
        first_url = first.json()["avatar_url"]
        assert first_url.startswith("/static/profiles/")
        first_path = profiles_dir / first_url.rsplit("/", 1)[1]
        assert first_path.exists()

        second = await client.post(
            "/api/v1/vendor/profile/avatar",
            headers=headers,
            files={"file": ("avatar.jpg", JPEG_BYTES, "image/jpeg")},
        )
        assert second.status_code == 200, second.text
        second_url = second.json()["avatar_url"]
        assert second_url != first_url
        assert second_url.endswith(".jpg")
        assert not first_path.exists()
        second_path = profiles_dir / second_url.rsplit("/", 1)[1]
        assert second_path.exists()

        spoofed = await client.post(
            "/api/v1/vendor/profile/avatar",
            headers=headers,
            files={"file": ("avatar.png", b"<html>not an image</html>", "image/png")},
        )
        assert spoofed.status_code == 422
        assert spoofed.json()["error"]["code"] == "VALIDATION_ERROR"
        assert second_path.exists()
        profile = await client.get("/api/v1/vendor/profile", headers=headers)
        assert profile.json()["avatar_url"] == second_url

        empty = await client.post(
            "/api/v1/vendor/profile/avatar",
            headers=headers,
            files={"file": ("avatar.png", b"", "image/png")},
        )
        assert empty.status_code == 422
        assert "empty" in empty.json()["error"]["message"].lower()

        unsupported = await client.post(
            "/api/v1/vendor/profile/avatar",
            headers=headers,
            files={"file": ("avatar.gif", b"GIF89a", "image/gif")},
        )
        assert unsupported.status_code == 422
        assert "JPEG, PNG, and WebP" in unsupported.json()["error"]["message"]

        qr_first = await client.post(
            "/api/v1/vendor/profile/aba-qr",
            headers=headers,
            files={"file": ("qr.webp", WEBP_BYTES, "image/webp")},
        )
        assert qr_first.status_code == 200, qr_first.text
        qr_first_url = qr_first.json()["aba_qr_url"]
        assert qr_first_url.startswith("/static/vendor-qr/")
        qr_first_path = qr_dir / qr_first_url.rsplit("/", 1)[1]
        assert qr_first_path.exists()

        qr_second = await client.post(
            "/api/v1/vendor/profile/aba-qr",
            headers=headers,
            files={"file": ("qr.png", PNG_BYTES, "image/png")},
        )
        assert qr_second.status_code == 200, qr_second.text
        qr_second_url = qr_second.json()["aba_qr_url"]
        assert qr_second_url != qr_first_url
        assert not qr_first_path.exists()
        qr_second_path = qr_dir / qr_second_url.rsplit("/", 1)[1]
        assert qr_second_path.exists()

        bad_qr = await client.post(
            "/api/v1/vendor/profile/aba-qr",
            headers=headers,
            files={"file": ("qr.png", JPEG_BYTES, "image/png")},
        )
        assert bad_qr.status_code == 422
        assert "not a valid image" in bad_qr.json()["error"]["message"]
        assert qr_second_path.exists()

    @pytest.mark.asyncio
    async def test_failed_db_update_cleans_new_upload_and_keeps_previous_file(
        self, client, db, tmp_path, monkeypatch
    ):
        profiles_dir = tmp_path / "profiles"
        monkeypatch.setattr(vendor_router_module, "PROFILE_UPLOAD_DIR", profiles_dir)
        email = f"vendor_{uuid.uuid4().hex[:6]}@example.com"
        await _seed_user(db, email)
        headers = await _auth_headers(client, email)

        first = await client.post(
            "/api/v1/vendor/profile/avatar",
            headers=headers,
            files={"file": ("avatar.png", PNG_BYTES, "image/png")},
        )
        assert first.status_code == 200, first.text
        first_url = first.json()["avatar_url"]
        first_path = profiles_dir / first_url.rsplit("/", 1)[1]
        assert first_path.exists()

        async def fail_update(*args, **kwargs):
            raise ConflictException("simulated profile update failure")

        monkeypatch.setattr(VendorService, "update_profile_asset", fail_update)

        failed = await client.post(
            "/api/v1/vendor/profile/avatar",
            headers=headers,
            files={"file": ("avatar.jpg", JPEG_BYTES, "image/jpeg")},
        )
        assert failed.status_code == 409, failed.text
        assert list(profiles_dir.iterdir()) == [first_path]
        profile = await client.get("/api/v1/vendor/profile", headers=headers)
        assert profile.json()["avatar_url"] == first_url

    @pytest.mark.asyncio
    async def test_commit_failure_cleans_new_upload_and_keeps_previous_file(
        self, client, db, tmp_path, monkeypatch
    ):
        profiles_dir = tmp_path / "profiles"
        monkeypatch.setattr(vendor_router_module, "PROFILE_UPLOAD_DIR", profiles_dir)
        email = f"vendor_{uuid.uuid4().hex[:6]}@example.com"
        await _seed_user(db, email)
        headers = await _auth_headers(client, email)

        first = await client.post(
            "/api/v1/vendor/profile/avatar",
            headers=headers,
            files={"file": ("avatar.png", PNG_BYTES, "image/png")},
        )
        assert first.status_code == 200, first.text
        first_url = first.json()["avatar_url"]
        first_path = profiles_dir / first_url.rsplit("/", 1)[1]
        assert first_path.exists()

        async def fail_commit(self):
            raise ConflictException("simulated commit failure")

        monkeypatch.setattr(AsyncSession, "commit", fail_commit)

        failed = await client.post(
            "/api/v1/vendor/profile/avatar",
            headers=headers,
            files={"file": ("avatar.jpg", JPEG_BYTES, "image/jpeg")},
        )
        assert failed.status_code == 409, failed.text
        assert list(profiles_dir.iterdir()) == [first_path]

        await db.rollback()
        profile = await client.get("/api/v1/vendor/profile", headers=headers)
        assert profile.json()["avatar_url"] == first_url

    @pytest.mark.asyncio
    async def test_upload_endpoints_require_vendor_role(self, client, db, tmp_path, monkeypatch):
        monkeypatch.setattr(
            vendor_router_module, "PROFILE_UPLOAD_DIR", tmp_path / "profiles"
        )
        email = f"customer_{uuid.uuid4().hex[:6]}@example.com"
        await _seed_user(db, email, role=UserRole.CUSTOMER)
        headers = await _auth_headers(client, email)

        response = await client.post(
            "/api/v1/vendor/profile/avatar",
            headers=headers,
            files={"file": ("avatar.png", PNG_BYTES, "image/png")},
        )
        assert response.status_code == 403
        unauthenticated = await client.post(
            "/api/v1/vendor/profile/avatar",
            files={"file": ("avatar.png", PNG_BYTES, "image/png")},
        )
        assert unauthenticated.status_code == 401


class TestProductImageUploads:
    @pytest.mark.asyncio
    async def test_product_image_upload_validates_cleans_up_and_enforces_owner(
        self, client, db, tmp_path, monkeypatch
    ):
        products_dir = tmp_path / "products"
        monkeypatch.setattr(
            products_router_module, "PRODUCT_UPLOAD_DIR", products_dir
        )
        vendor_email = f"vendor_{uuid.uuid4().hex[:6]}@example.com"
        other_vendor_email = f"vendor_{uuid.uuid4().hex[:6]}@example.com"
        vendor = await _seed_user(db, vendor_email)
        await _seed_user(db, other_vendor_email)
        product = await _seed_product(db, vendor.id)
        headers = await _auth_headers(client, vendor_email)
        other_headers = await _auth_headers(client, other_vendor_email)

        uploaded = await client.post(
            f"/api/v1/products/{product.id}/images/upload",
            headers=headers,
            files={"file": ("photo.png", PNG_BYTES, "image/png")},
            data={"alt_text": "Front view", "is_primary": "true"},
        )
        assert uploaded.status_code == 201, uploaded.text
        url = uploaded.json()["url"]
        assert url.startswith("/static/products/")
        saved_path = products_dir / url.rsplit("/", 1)[1]
        assert saved_path.exists()
        images = (
            await db.execute(select(ProductImage).where(ProductImage.product_id == product.id))
        ).scalars().all()
        assert len(images) == 1

        spoofed = await client.post(
            f"/api/v1/products/{product.id}/images/upload",
            headers=headers,
            files={"file": ("photo.png", b"not an image", "image/png")},
        )
        assert spoofed.status_code == 422
        assert spoofed.json()["error"]["code"] == "VALIDATION_ERROR"

        empty = await client.post(
            f"/api/v1/products/{product.id}/images/upload",
            headers=headers,
            files={"file": ("photo.png", b"", "image/png")},
        )
        assert empty.status_code == 422

        forbidden = await client.post(
            f"/api/v1/products/{product.id}/images/upload",
            headers=other_headers,
            files={"file": ("photo.png", PNG_BYTES, "image/png")},
        )
        assert forbidden.status_code == 403
        assert list(products_dir.iterdir()) == [saved_path]

        unauthenticated = await client.post(
            f"/api/v1/products/{product.id}/images/upload",
            files={"file": ("photo.png", PNG_BYTES, "image/png")},
        )
        assert unauthenticated.status_code == 401

    @pytest.mark.asyncio
    async def test_commit_failure_removes_uploaded_product_file(
        self, client, db, tmp_path, monkeypatch
    ):
        products_dir = tmp_path / "products"
        monkeypatch.setattr(
            products_router_module, "PRODUCT_UPLOAD_DIR", products_dir
        )
        vendor_email = f"vendor_{uuid.uuid4().hex[:6]}@example.com"
        vendor = await _seed_user(db, vendor_email)
        product = await _seed_product(db, vendor.id)
        headers = await _auth_headers(client, vendor_email)

        async def fail_commit(self):
            raise ConflictException("simulated commit failure")

        monkeypatch.setattr(AsyncSession, "commit", fail_commit)

        failed = await client.post(
            f"/api/v1/products/{product.id}/images/upload",
            headers=headers,
            files={"file": ("photo.png", PNG_BYTES, "image/png")},
        )
        assert failed.status_code == 409, failed.text
        assert not products_dir.exists() or list(products_dir.iterdir()) == []
        await db.rollback()
