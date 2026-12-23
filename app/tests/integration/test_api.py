"""
Integration tests for the REST API.
-----------------------------------------------------------------
These tests spin up the full FastAPI app wired to an in-memory
SQLite database.  No Docker, Stripe, Redis, or Elasticsearch
needed — external service calls are patched at the module level.

Run with:
    pytest app/tests/integration/test_api.py -v

Marks:
    @pytest.mark.integration  — all tests in this file
"""

import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config.settings import settings
from app.core.database.session import Base, get_db
from app.core.security.tokens import hash_password
from app.main import create_app
from app.models import Category, Inventory, Product, RefreshToken, User, UserRole

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"
pytestmark = pytest.mark.integration


# ── Database setup ────────────────────────────────────────────────────────────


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


# ── HTTP test client ──────────────────────────────────────────────────────────


@pytest_asyncio.fixture
async def client(db: AsyncSession) -> AsyncClient:
    """
    AsyncClient that talks to the real FastAPI app but uses the test DB.
    We override the get_db dependency to inject the test session.
    """
    app = create_app()

    async def _override_db():
        yield db

    app.dependency_overrides[get_db] = _override_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


# ── Seed helpers ──────────────────────────────────────────────────────────────


async def _seed_user(db, email, password="Pass1234", role=UserRole.CUSTOMER) -> User:
    u = User(
        email=email,
        username=email.split("@")[0] + uuid.uuid4().hex[:4],
        hashed_password=hash_password(password),
        full_name="Test",
        role=role,
        is_active=True,
        is_email_verified=True,
    )
    db.add(u)
    await db.flush()
    return u


async def _seed_product(db, vendor_id, price="19.99", stock=50) -> Product:
    cat = Category(name=f"Cat_{uuid.uuid4().hex[:4]}", slug=uuid.uuid4().hex[:8])
    db.add(cat)
    await db.flush()
    p = Product(
        vendor_id=vendor_id,
        category_id=cat.id,
        name=f"Prod_{uuid.uuid4().hex[:6]}",
        slug=uuid.uuid4().hex[:12],
        sku=uuid.uuid4().hex[:8],
        base_price=price,
        is_active=True,
    )
    db.add(p)
    await db.flush()
    db.add(Inventory(product_id=p.id, quantity_available=stock))
    await db.flush()
    return p


async def _login(client, email, password="Pass1234") -> dict:
    r = await client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    return r.json()


# ═════════════════════════════════════════════════════════════════════════════
# Auth endpoint tests
# ═════════════════════════════════════════════════════════════════════════════


class TestAuthEndpoints:
    @pytest.mark.asyncio
    async def test_register_endpoint(self, client):
        email = f"new_{uuid.uuid4().hex[:6]}@test.com"
        r = await client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "username": uuid.uuid4().hex[:10],
                "password": "SecurePass1",
                "full_name": "New User",
            },
        )
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["email"] == email
        assert "id" in body
        assert "hashed_password" not in body

    @pytest.mark.asyncio
    async def test_login_endpoint(self, client, db):
        email = f"login_{uuid.uuid4().hex[:6]}@test.com"
        await _seed_user(db, email, "Pass1234")
        r = await client.post(
            "/api/v1/auth/login", json={"email": email, "password": "Pass1234"}
        )
        assert r.status_code == 200, r.text
        assert "access_token" in r.json()

    @pytest.mark.asyncio
    async def test_login_wrong_password(self, client, db):
        email = f"wp_{uuid.uuid4().hex[:6]}@test.com"
        await _seed_user(db, email)
        r = await client.post(
            "/api/v1/auth/login", json={"email": email, "password": "WrongPass9"}
        )
        assert r.status_code == 401

    @pytest.mark.asyncio
    async def test_me_returns_current_user(self, client, db):
        email = f"me_{uuid.uuid4().hex[:6]}@test.com"
        await _seed_user(db, email)
        tokens = await _login(client, email)
        r = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )
        assert r.status_code == 200
        assert r.json()["email"] == email

    @pytest.mark.asyncio
    async def test_me_without_token_returns_401(self, client):
        r = await client.get("/api/v1/auth/me")
        assert r.status_code == 401


# ═════════════════════════════════════════════════════════════════════════════
# Products endpoint tests
# ═════════════════════════════════════════════════════════════════════════════


class TestProductsEndpoints:
    @pytest.mark.asyncio
    async def test_list_products_returns_200(self, client):
        r = await client.get("/api/v1/products")
        assert r.status_code == 200
        assert "items" in r.json()

    @pytest.mark.asyncio
    async def test_list_products_pagination(self, client):
        r = await client.get("/api/v1/products?page=1&page_size=5")
        body = r.json()
        assert r.status_code == 200
        assert "page" in body and "page_size" in body

    @pytest.mark.asyncio
    async def test_get_product_not_found(self, client):
        r = await client.get("/api/v1/products/slug/nonexistent-slug-xyz")
        assert r.status_code == 404

    @pytest.mark.asyncio
    async def test_create_product_requires_auth(self, client):
        r = await client.post("/api/v1/products", json={})
        assert r.status_code == 401

    @pytest.mark.asyncio
    async def test_create_product_as_vendor(self, client, db):
        vendor = await _seed_user(
            db, f"v_{uuid.uuid4().hex[:6]}@test.com", role=UserRole.VENDOR
        )
        cat = Category(name=f"Cat_{uuid.uuid4().hex[:4]}", slug=uuid.uuid4().hex[:8])
        db.add(cat)
        await db.flush()

        tokens = await _login(client, vendor.email)
        r = await client.post(
            "/api/v1/products",
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
            json={
                "category_id": str(cat.id),
                "name": "Test Widget",
                "sku": uuid.uuid4().hex[:8],
                "base_price": "29.99",
            },
        )
        assert r.status_code == 201, r.text
        assert r.json()["name"] == "Test Widget"


# ═════════════════════════════════════════════════════════════════════════════
# Health check test
# ═════════════════════════════════════════════════════════════════════════════


class TestAuthCookieHardening:
    @pytest.mark.asyncio
    async def test_login_sets_httponly_cookie_without_refresh_token_in_body(
        self, client, db
    ):
        email = f"cookie_{uuid.uuid4().hex[:6]}@test.com"
        await _seed_user(db, email)
        r = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "Pass1234"},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["access_token"]
        assert "refresh_token" not in body
        assert r.headers.get("cache-control") == "no-store"
        header = r.headers.get("set-cookie", "")
        assert "refresh_token=" in header
        assert "HttpOnly" in header
        assert "Path=/api" in header
        assert "SameSite=lax" in header
        assert "Max-Age=604800" in header
        assert r.cookies.get("refresh_token")

    @pytest.mark.asyncio
    async def test_refresh_rotates_cookie_and_replay_revokes_family(
        self, client, db
    ):
        email = f"rotate_{uuid.uuid4().hex[:6]}@test.com"
        await _seed_user(db, email)
        login = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "Pass1234"},
        )
        old_cookie = login.cookies.get("refresh_token")
        assert old_cookie

        refreshed = await client.post("/api/v1/auth/refresh")
        assert refreshed.status_code == 200, refreshed.text
        new_cookie = refreshed.cookies.get("refresh_token")
        assert new_cookie and new_cookie != old_cookie
        assert "refresh_token" not in refreshed.json()
        assert "HttpOnly" in refreshed.headers.get("set-cookie", "")
        assert refreshed.headers.get("cache-control") == "no-store"

        client.cookies.clear()
        client.cookies.set("refresh_token", old_cookie, domain="testserver", path="/api")
        replayed = await client.post("/api/v1/auth/refresh")
        assert replayed.status_code == 401, replayed.text
        assert replayed.json()["error"]["code"] == "UNAUTHORIZED"
        assert "Max-Age=0" in replayed.headers.get("set-cookie", "")

        client.cookies.clear()
        client.cookies.set("refresh_token", new_cookie, domain="testserver", path="/api")
        revoked = await client.post("/api/v1/auth/refresh")
        assert revoked.status_code == 401, revoked.text

    @pytest.mark.asyncio
    async def test_refresh_requires_cookie_and_clears_invalid_cookie(self, client):
        r = await client.post("/api/v1/auth/refresh")
        assert r.status_code == 401
        assert r.json()["error"]["code"] == "UNAUTHORIZED"
        assert "Max-Age=0" in r.headers.get("set-cookie", "")

        client.cookies.set(
            "refresh_token", "not-a-valid-jwt", domain="testserver", path="/api"
        )
        invalid = await client.post("/api/v1/auth/refresh")
        assert invalid.status_code == 401
        assert invalid.json()["error"]["code"] == "UNAUTHORIZED"
        assert "Max-Age=0" in invalid.headers.get("set-cookie", "")

    @pytest.mark.asyncio
    async def test_logout_revokes_family_and_clears_cookie(self, client, db):
        email = f"logout_{uuid.uuid4().hex[:6]}@test.com"
        await _seed_user(db, email)
        login = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "Pass1234"},
        )
        old_cookie = login.cookies.get("refresh_token")
        assert old_cookie

        r = await client.post("/api/v1/auth/logout")
        assert r.status_code == 204
        header = r.headers.get("set-cookie", "")
        assert "refresh_token=" in header
        assert "Max-Age=0" in header
        assert "Path=/api" in header

        client.cookies.clear()
        client.cookies.set("refresh_token", old_cookie, domain="testserver", path="/api")
        replay = await client.post("/api/v1/auth/refresh")
        assert replay.status_code == 401

    @pytest.mark.asyncio
    async def test_login_ignores_untrusted_forwarded_for_and_uses_peer_ip(
        self, client, db
    ):
        email = f"ip_peer_{uuid.uuid4().hex[:6]}@test.com"
        user = await _seed_user(db, email)

        r = await client.post(
            "/api/v1/auth/login",
            headers={"X-Forwarded-For": "203.0.113.99"},
            json={"email": email, "password": "Pass1234"},
        )
        assert r.status_code == 200, r.text

        tokens = (
            await db.execute(
                select(RefreshToken).where(RefreshToken.user_id == user.id)
            )
        ).scalars().all()
        assert len(tokens) == 1
        assert tokens[0].ip_address == "127.0.0.1"

    @pytest.mark.asyncio
    async def test_login_honors_forwarded_for_from_trusted_proxy(
        self, client, db, monkeypatch
    ):
        monkeypatch.setattr(settings, "TRUSTED_PROXIES", ["127.0.0.1"])
        email = f"ip_proxy_{uuid.uuid4().hex[:6]}@test.com"
        user = await _seed_user(db, email)

        r = await client.post(
            "/api/v1/auth/login",
            headers={"X-Forwarded-For": "198.51.100.77, 203.0.113.99"},
            json={"email": email, "password": "Pass1234"},
        )
        assert r.status_code == 200, r.text

        tokens = (
            await db.execute(
                select(RefreshToken).where(RefreshToken.user_id == user.id)
            )
        ).scalars().all()
        assert len(tokens) == 1
        assert tokens[0].ip_address == "203.0.113.99"

    @pytest.mark.asyncio
    async def test_logout_is_idempotent_without_cookie(self, client):
        r = await client.post("/api/v1/auth/logout")
        assert r.status_code == 204
        assert "Max-Age=0" in r.headers.get("set-cookie", "")

    @pytest.mark.asyncio
    async def test_logout_all_revokes_sessions_and_clears_cookie(self, client, db):
        email = f"logoutall_{uuid.uuid4().hex[:6]}@test.com"
        await _seed_user(db, email)
        login = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "Pass1234"},
        )
        access_token = login.json()["access_token"]
        old_cookie = login.cookies.get("refresh_token")
        assert old_cookie

        r = await client.post(
            "/api/v1/auth/logout-all",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        assert r.status_code == 204, r.text
        assert "Max-Age=0" in r.headers.get("set-cookie", "")

        client.cookies.clear()
        client.cookies.set("refresh_token", old_cookie, domain="testserver", path="/api")
        replay = await client.post("/api/v1/auth/refresh")
        assert replay.status_code == 401

    @pytest.mark.asyncio
    async def test_refresh_rejects_untrusted_origin_without_consuming_token(
        self, client, db
    ):
        email = f"origin_{uuid.uuid4().hex[:6]}@test.com"
        await _seed_user(db, email)
        login = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "Pass1234"},
        )
        assert login.status_code == 200, login.text

        blocked = await client.post(
            "/api/v1/auth/refresh",
            headers={"Origin": "https://evil.example"},
        )
        assert blocked.status_code == 403
        assert blocked.json()["error"]["code"] == "FORBIDDEN"

        allowed = await client.post(
            "/api/v1/auth/refresh",
            headers={"Origin": "http://localhost:3000"},
        )
        assert allowed.status_code == 200, allowed.text

    @pytest.mark.asyncio
    async def test_login_rejects_untrusted_origin(self, client, db):
        email = f"logorigin_{uuid.uuid4().hex[:6]}@test.com"
        await _seed_user(db, email)
        r = await client.post(
            "/api/v1/auth/login",
            headers={"Origin": "https://evil.example"},
            json={"email": email, "password": "Pass1234"},
        )
        assert r.status_code == 403
        assert "refresh_token" not in r.headers.get("set-cookie", "")

    @pytest.mark.asyncio
    async def test_logout_rejects_untrusted_origin_without_ending_session(
        self, client, db
    ):
        email = f"logoutorigin_{uuid.uuid4().hex[:6]}@test.com"
        await _seed_user(db, email)
        login = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "Pass1234"},
        )
        assert login.status_code == 200, login.text
        assert login.cookies.get("refresh_token")

        blocked = await client.post(
            "/api/v1/auth/logout",
            headers={"Origin": "https://evil.example"},
        )
        assert blocked.status_code == 403
        assert "Max-Age=0" not in blocked.headers.get("set-cookie", "")

        refreshed = await client.post(
            "/api/v1/auth/refresh",
            headers={"Origin": "http://localhost:3000"},
        )
        assert refreshed.status_code == 200, refreshed.text


class TestInfrastructure:
    @pytest.mark.asyncio
    async def test_root_returns_app_info(self, client):
        r = await client.get("/")
        assert r.status_code == 200
        assert "name" in r.json()

    @pytest.mark.asyncio
    async def test_health_endpoint(self, client):
        r = await client.get("/health")
        # In test mode DB might not be reachable → 200 or 503, either is fine
        assert r.status_code in (200, 503)

    @pytest.mark.asyncio
    async def test_docs_available(self, client):
        r = await client.get("/docs")
        assert r.status_code == 200
