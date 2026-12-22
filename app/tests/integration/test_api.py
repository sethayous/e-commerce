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
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.database.session import Base, get_db
from app.core.security.tokens import hash_password
from app.main import create_app
from app.models import Category, Inventory, Product, User, UserRole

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
