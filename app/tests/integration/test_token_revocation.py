"""Integration tests for access-token version revocation and session hygiene."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from jose import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config.settings import settings
from app.core.database.session import Base, get_db
from app.core.security.tokens import create_access_token, decode_token, TokenType
from app.main import create_app
from app.models import RefreshToken, UserRole
from app.services.admin_service import AdminService
from app.services.user_service import UserService
from app.tests.factories import seed_user

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"
pytestmark = pytest.mark.integration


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


async def _login(client: AsyncClient, email: str, password: str = "Pass1234"):
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    return response


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _sign_claims(user_id: uuid.UUID, claims: dict) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "type": "access",
        "role": "customer",
        "iat": now,
        "exp": now + timedelta(minutes=5),
        "jti": str(uuid.uuid4()),
        **claims,
    }
    return jwt.encode(
        payload,
        settings.SECRET_KEY.get_secret_value(),
        algorithm=settings.JWT_ALGORITHM,
    )


class TestAccessTokenVersionClaims:
    @pytest.mark.asyncio
    async def test_issued_access_token_carries_matching_version(
        self, client: AsyncClient, db: AsyncSession
    ):
        user = await seed_user(db)
        login = await _login(client, user.email)
        payload = decode_token(login.json()["access_token"], TokenType.ACCESS)
        assert payload.extra["ver"] == user.token_version == 0

        me = await client.get(
            "/api/v1/users/me", headers=_bearer(login.json()["access_token"])
        )
        assert me.status_code == 200, me.text

    @pytest.mark.asyncio
    async def test_missing_mismatched_or_non_integer_version_is_rejected(
        self, client: AsyncClient, db: AsyncSession
    ):
        user = await seed_user(db)
        legacy_without_version = _sign_claims(user.id, {})
        wrong_version = _sign_claims(user.id, {"ver": 3})
        string_version = _sign_claims(user.id, {"ver": "0"})
        bool_version = _sign_claims(user.id, {"ver": False})
        float_version = _sign_claims(user.id, {"ver": 0.0})

        for token in (
            legacy_without_version,
            wrong_version,
            string_version,
            bool_version,
            float_version,
        ):
            response = await client.get("/api/v1/users/me", headers=_bearer(token))
            assert response.status_code == 401, response.text
            assert response.json()["error"]["code"] == "UNAUTHORIZED"

    @pytest.mark.asyncio
    async def test_bool_version_is_not_treated_as_one(self, client: AsyncClient, db):
        user = await seed_user(db)
        user.token_version = 1
        db.add(user)
        await db.flush()

        token = _sign_claims(user.id, {"ver": True})
        response = await client.get("/api/v1/users/me", headers=_bearer(token))
        assert response.status_code == 401, response.text

    @pytest.mark.asyncio
    async def test_inactive_user_token_is_rejected_even_with_matching_version(
        self, client: AsyncClient, db: AsyncSession
    ):
        user = await seed_user(db)
        login = await _login(client, user.email)
        token = login.json()["access_token"]

        user.is_active = False
        db.add(user)
        await db.flush()

        response = await client.get("/api/v1/users/me", headers=_bearer(token))
        assert response.status_code == 401, response.text

    def test_access_token_factory_embeds_version_claim(self):
        token = create_access_token(uuid.uuid4(), role="customer", token_version=7)
        payload = decode_token(token, expected_type=TokenType.ACCESS)
        assert payload.extra["ver"] == 7


class TestSessionAndPasswordRevocation:
    @pytest.mark.asyncio
    async def test_change_password_bumps_version_and_revokes_refresh_sessions(
        self, client: AsyncClient, db: AsyncSession
    ):
        user = await seed_user(db)
        login = await _login(client, user.email)
        access_token = login.json()["access_token"]
        refresh_token = login.cookies.get("refresh_token")
        assert refresh_token

        changed = await client.post(
            "/api/v1/users/me/change-password",
            headers=_bearer(access_token),
            json={
                "current_password": "Pass1234",
                "new_password": "NewSecure9",
            },
        )
        assert changed.status_code == 204, changed.text
        await db.refresh(user)
        assert user.token_version == 1

        old_access = await client.get(
            "/api/v1/users/me", headers=_bearer(access_token)
        )
        assert old_access.status_code == 401, old_access.text

        sessions = (
            await db.execute(
                select(RefreshToken).where(RefreshToken.user_id == user.id)
            )
        ).scalars().all()
        assert sessions and all(row.revoked for row in sessions)

        relogin = await _login(client, user.email, "NewSecure9")
        new_token = relogin.json()["access_token"]
        new_payload = decode_token(new_token, TokenType.ACCESS)
        assert new_payload.extra["ver"] == 1
        assert (
            await client.get("/api/v1/users/me", headers=_bearer(new_token))
        ).status_code == 200

        # Replaying the pre-change refresh token is reuse and bumps the version again.
        replay = await client.post(
            "/api/v1/auth/refresh",
            headers={"Cookie": f"refresh_token={refresh_token}"},
        )
        assert replay.status_code == 401, replay.text
        await db.refresh(user)
        assert user.token_version == 2

    @pytest.mark.asyncio
    async def test_logout_all_bumps_version_and_revokes_every_refresh_token(
        self, client: AsyncClient, db: AsyncSession
    ):
        user = await seed_user(db)
        first = await _login(client, user.email)
        second_refresh = (await _login(client, user.email)).cookies.get(
            "refresh_token"
        )
        access_token = first.json()["access_token"]

        response = await client.post(
            "/api/v1/auth/logout-all", headers=_bearer(access_token)
        )
        assert response.status_code == 204, response.text
        await db.refresh(user)
        assert user.token_version == 1

        revoked = await client.get(
            "/api/v1/users/me", headers=_bearer(access_token)
        )
        assert revoked.status_code == 401, revoked.text

        replay = await client.post(
            "/api/v1/auth/refresh",
            headers={"Cookie": f"refresh_token={second_refresh}"},
        )
        assert replay.status_code == 401, replay.text

    @pytest.mark.asyncio
    async def test_single_session_logout_revokes_access_and_other_session_recovers(
        self, client: AsyncClient, db: AsyncSession
    ):
        user = await seed_user(db)
        first = await _login(client, user.email)
        first_access = first.json()["access_token"]
        first_refresh = first.cookies.get("refresh_token")

        second = await _login(client, user.email)
        second_refresh = second.cookies.get("refresh_token")
        assert first_refresh and second_refresh and first_refresh != second_refresh

        logout = await client.post(
            "/api/v1/auth/logout",
            headers={"Cookie": f"refresh_token={first_refresh}"},
        )
        assert logout.status_code == 204, logout.text
        await db.refresh(user)
        assert user.token_version == 1

        denied = await client.get("/api/v1/users/me", headers=_bearer(first_access))
        assert denied.status_code == 401, denied.text

        # The other session's refresh token is still valid and mints a token
        # carrying the new version, so other devices recover seamlessly.
        refreshed = await client.post(
            "/api/v1/auth/refresh",
            headers={"Cookie": f"refresh_token={second_refresh}"},
        )
        assert refreshed.status_code == 200, refreshed.text
        recovered = refreshed.json()["access_token"]
        assert decode_token(recovered, TokenType.ACCESS).extra["ver"] == 1
        assert (
            await client.get("/api/v1/users/me", headers=_bearer(recovered))
        ).status_code == 200

    @pytest.mark.asyncio
    async def test_revoke_session_endpoint_invalidates_target_access_token(
        self, client: AsyncClient, db: AsyncSession
    ):
        user = await seed_user(db)
        login = await _login(client, user.email)
        access_token = login.json()["access_token"]

        listed = await client.get(
            "/api/v1/auth/sessions", headers=_bearer(access_token)
        )
        assert listed.status_code == 200, listed.text
        sessions = listed.json()
        assert len(sessions) == 1
        session_id = sessions[0]["id"]

        revoked = await client.delete(
            f"/api/v1/auth/sessions/{session_id}", headers=_bearer(access_token)
        )
        assert revoked.status_code == 204, revoked.text

        denied = await client.get("/api/v1/users/me", headers=_bearer(access_token))
        assert denied.status_code == 401, denied.text
        replay = await client.post(
            "/api/v1/auth/refresh",
            headers={
                "Cookie": f"refresh_token={login.cookies.get('refresh_token')}"
            },
        )
        assert replay.status_code == 401, replay.text

    @pytest.mark.asyncio
    async def test_refresh_token_reuse_bumps_version_and_invalidates_access_tokens(
        self, client: AsyncClient, db: AsyncSession
    ):
        user = await seed_user(db)
        login = await _login(client, user.email)
        old_refresh = login.cookies.get("refresh_token")
        assert old_refresh

        rotated = await client.post(
            "/api/v1/auth/refresh",
            headers={"Cookie": f"refresh_token={old_refresh}"},
        )
        assert rotated.status_code == 200, rotated.text
        rotated_access = rotated.json()["access_token"]
        new_refresh = rotated.cookies.get("refresh_token")

        reused = await client.post(
            "/api/v1/auth/refresh",
            headers={"Cookie": f"refresh_token={old_refresh}"},
        )
        assert reused.status_code == 401, reused.text
        await db.refresh(user)
        assert user.token_version == 1

        denied = await client.get(
            "/api/v1/users/me", headers=_bearer(rotated_access)
        )
        assert denied.status_code == 401, denied.text

        assert (
            await client.post(
                "/api/v1/auth/refresh",
                headers={"Cookie": f"refresh_token={new_refresh}"},
            )
        ).status_code == 401


class TestAccountLifecycleRevocation:
    @pytest.mark.asyncio
    async def test_deactivation_bumps_version_and_revokes_sessions(
        self, client: AsyncClient, db: AsyncSession
    ):
        user = await seed_user(db)
        login = await _login(client, user.email)
        access_token = login.json()["access_token"]

        updated = await UserService(db).set_active(user.id, False)
        assert updated.is_active is False
        assert updated.token_version == 1
        rows = (
            await db.execute(
                select(RefreshToken).where(RefreshToken.user_id == user.id)
            )
        ).scalars().all()
        assert rows and all(row.revoked for row in rows)

        denied = await client.get("/api/v1/users/me", headers=_bearer(access_token))
        assert denied.status_code == 401, denied.text

        reactivated = await UserService(db).set_active(user.id, True)
        assert reactivated.is_active is True
        assert reactivated.token_version == 1
        still_denied = await client.get(
            "/api/v1/users/me", headers=_bearer(access_token)
        )
        assert still_denied.status_code == 401, still_denied.text

        relogin = await _login(client, user.email)
        assert (
            await client.get(
                "/api/v1/users/me",
                headers=_bearer(relogin.json()["access_token"]),
            )
        ).status_code == 200

    @pytest.mark.asyncio
    async def test_role_change_bumps_version_only_when_role_differs(
        self, client: AsyncClient, db: AsyncSession
    ):
        user = await seed_user(db)
        login = await _login(client, user.email)
        old_token = login.json()["access_token"]

        unchanged = await UserService(db).set_role(user.id, UserRole.CUSTOMER)
        assert unchanged.token_version == 0
        assert (
            await client.get("/api/v1/users/me", headers=_bearer(old_token))
        ).status_code == 200

        changed = await UserService(db).set_role(user.id, UserRole.VENDOR)
        assert changed.token_version == 1
        assert (
            await client.get("/api/v1/users/me", headers=_bearer(old_token))
        ).status_code == 401

        rows = (
            await db.execute(
                select(RefreshToken).where(RefreshToken.user_id == user.id)
            )
        ).scalars().all()
        assert rows and all(row.revoked for row in rows)

        relogin = await _login(client, user.email)
        token = relogin.json()["access_token"]
        payload = decode_token(token, TokenType.ACCESS)
        assert payload.extra["ver"] == 1
        assert payload.role == UserRole.VENDOR.value

    @pytest.mark.asyncio
    async def test_admin_vendor_and_customer_deactivation_revokes_tokens(
        self, client: AsyncClient, db: AsyncSession
    ):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        vendor_login = await _login(client, vendor.email)
        customer_login = await _login(client, customer.email)

        admin = AdminService(db)
        disabled_vendor = await admin.set_vendor_active(vendor.id, False)
        assert disabled_vendor.token_version == 1
        disabled_customer = await admin.set_customer_active(customer.id, False)
        assert disabled_customer.token_version == 1

        for token in (
            vendor_login.json()["access_token"],
            customer_login.json()["access_token"],
        ):
            denied = await client.get("/api/v1/users/me", headers=_bearer(token))
            assert denied.status_code == 401, denied.text

        # Re-activating does not lower the version or revive old tokens.
        reactivated = await admin.set_customer_active(customer.id, True)
        assert reactivated.is_active is True
        assert reactivated.token_version == 1
