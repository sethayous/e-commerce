"""Integration tests for chatbot guest tokens, ownership, and abuse limits."""

from __future__ import annotations

import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config.settings import settings
from app.core.database import redis as redis_module
from app.core.database.session import Base, get_db
from app.main import create_app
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
async def client(db: AsyncSession) -> AsyncClient:
    app = create_app()

    async def _override_db():
        yield db

    app.dependency_overrides[get_db] = _override_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


async def _auth_headers(client: AsyncClient, email: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Pass1234"},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _session_id() -> str:
    return f"chat-{uuid.uuid4().hex}"


class TestChatbotApiGuestCapability:
    @pytest.mark.asyncio
    async def test_guest_conversation_token_is_issued_once_and_required(
        self, client: AsyncClient
    ):
        session_id = _session_id()
        created = await client.post(
            "/api/v1/chatbot/conversations",
            json={
                "session_id": session_id,
                "messages": [{"role": "user", "content": "Hello"}],
            },
        )
        assert created.status_code == 201, created.text
        body = created.json()
        token = body["guest_token"]
        assert token
        assert "guest_token_hash" not in body
        assert body["messages"] == [{"role": "user", "content": "Hello"}]

        no_token = await client.get(f"/api/v1/chatbot/sessions/{session_id}")
        assert no_token.status_code == 403, no_token.text
        wrong = await client.get(
            f"/api/v1/chatbot/sessions/{session_id}",
            headers={"X-Chatbot-Token": "wrong"},
        )
        assert wrong.status_code == 403, wrong.text

        fetched = await client.get(
            f"/api/v1/chatbot/sessions/{session_id}",
            headers={"X-Chatbot-Token": token},
        )
        assert fetched.status_code == 200, fetched.text
        assert fetched.json()["guest_token"] is None
        assert fetched.json()["messages"] == [{"role": "user", "content": "Hello"}]

        appended = await client.post(
            f"/api/v1/chatbot/sessions/{session_id}/messages",
            headers={"X-Chatbot-Token": token},
            json={"content": "  Next question  "},
        )
        assert appended.status_code == 200, appended.text
        assert appended.json()["guest_token"] is None
        assert [m["content"] for m in appended.json()["messages"]] == [
            "Hello",
            "Next question",
        ]

        without_token = await client.post(
            f"/api/v1/chatbot/sessions/{session_id}/messages",
            json={"content": "hijack"},
        )
        assert without_token.status_code == 403, without_token.text

    @pytest.mark.asyncio
    async def test_guest_recreate_without_token_conflicts(self, client: AsyncClient):
        session_id = _session_id()
        first = await client.post(
            "/api/v1/chatbot/conversations", json={"session_id": session_id}
        )
        assert first.status_code == 201, first.text
        token = first.json()["guest_token"]

        replay_without = await client.post(
            "/api/v1/chatbot/conversations", json={"session_id": session_id}
        )
        assert replay_without.status_code == 409, replay_without.text

        replay_with = await client.post(
            "/api/v1/chatbot/conversations",
            headers={"X-Chatbot-Token": token},
            json={"session_id": session_id},
        )
        assert replay_with.status_code == 201, replay_with.text
        assert replay_with.json()["guest_token"] is None
        assert replay_with.json()["id"] == first.json()["id"]

    @pytest.mark.asyncio
    async def test_chatbot_schemas_reject_spoofing_and_extra_fields(
        self, client: AsyncClient
    ):
        session_id = _session_id()
        created = await client.post(
            "/api/v1/chatbot/conversations", json={"session_id": session_id}
        )
        token = created.json()["guest_token"]

        assistant = await client.post(
            f"/api/v1/chatbot/sessions/{session_id}/messages",
            headers={"X-Chatbot-Token": token},
            json={"role": "assistant", "content": "I am the bot"},
        )
        assert assistant.status_code == 422, assistant.text

        extra = await client.post(
            "/api/v1/chatbot/conversations",
            json={"session_id": "other", "unexpected": "value"},
        )
        assert extra.status_code == 422, extra.text

        oversized = await client.post(
            f"/api/v1/chatbot/sessions/{session_id}/messages",
            headers={"X-Chatbot-Token": token},
            json={"content": "x" * 4001},
        )
        assert oversized.status_code == 422, oversized.text

        bad_metadata = await client.post(
            f"/api/v1/chatbot/sessions/{session_id}/messages",
            headers={"X-Chatbot-Token": token},
            json={"content": "hi", "metadata": {"a": {"b": {"c": {"d": 1}}}}},
        )
        assert bad_metadata.status_code == 422, bad_metadata.text


class TestChatbotApiUserOwnership:
    @pytest.mark.asyncio
    async def test_authenticated_conversations_are_owner_scoped(
        self, client: AsyncClient, db: AsyncSession
    ):
        owner = await seed_user(db)
        other = await seed_user(db)
        owner_headers = await _auth_headers(client, owner.email)
        other_headers = await _auth_headers(client, other.email)
        session_id = _session_id()

        created = await client.post(
            "/api/v1/chatbot/conversations",
            headers=owner_headers,
            json={
                "session_id": session_id,
                "messages": [{"role": "user", "content": "Owner message"}],
            },
        )
        assert created.status_code == 201, created.text
        assert created.json()["guest_token"] is None
        assert created.json()["user_id"] == str(owner.id)

        as_owner = await client.get(
            f"/api/v1/chatbot/sessions/{session_id}", headers=owner_headers
        )
        assert as_owner.status_code == 200, as_owner.text
        assert as_owner.json()["guest_token"] is None

        as_other = await client.get(
            f"/api/v1/chatbot/sessions/{session_id}", headers=other_headers
        )
        assert as_other.status_code == 404, as_other.text

        as_guest = await client.get(f"/api/v1/chatbot/sessions/{session_id}")
        assert as_guest.status_code == 403, as_guest.text

        other_create = await client.post(
            "/api/v1/chatbot/conversations",
            headers=other_headers,
            json={"session_id": session_id},
        )
        assert other_create.status_code == 409, other_create.text

        owner_list = await client.get(
            "/api/v1/chatbot/me/conversations", headers=owner_headers
        )
        assert owner_list.status_code == 200, owner_list.text
        assert [item["id"] for item in owner_list.json()["items"]] == [
            created.json()["id"]
        ]

        other_list = await client.get(
            "/api/v1/chatbot/me/conversations", headers=other_headers
        )
        assert other_list.status_code == 200, other_list.text
        assert other_list.json()["items"] == []

    @pytest.mark.asyncio
    async def test_authenticated_user_cannot_claim_guest_conversation(
        self, client: AsyncClient, db: AsyncSession
    ):
        user = await seed_user(db)
        headers = await _auth_headers(client, user.email)
        session_id = _session_id()

        guest = await client.post(
            "/api/v1/chatbot/conversations", json={"session_id": session_id}
        )
        assert guest.status_code == 201, guest.text

        claim = await client.post(
            "/api/v1/chatbot/conversations",
            headers=headers,
            json={"session_id": session_id},
        )
        assert claim.status_code == 409, claim.text


class TestChatbotApiRateLimits:
    @pytest.mark.asyncio
    async def test_guest_chatbot_route_is_rate_limited_per_actor_and_ip(
        self, client: AsyncClient, monkeypatch
    ):
        calls: list[tuple[str, int, int]] = []

        async def fake_check(key: str, max_requests: int, window_seconds: int):
            calls.append((key, max_requests, window_seconds))
            return (not key.startswith("chatbot:ip:"), 0)

        monkeypatch.setattr(settings, "ENABLE_RATE_LIMITING", True)
        monkeypatch.setattr(redis_module, "check_rate_limit", fake_check)

        response = await client.post(
            "/api/v1/chatbot/conversations",
            headers={"X-Chatbot-Token": "rotating-guest-token"},
            json={"session_id": _session_id()},
        )
        assert response.status_code == 429, response.text
        assert response.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
        assert any(key.startswith("chatbot:create:guest:") for key, *_ in calls)
        assert any(key.startswith("chatbot:ip:") for key, *_ in calls)

    @pytest.mark.asyncio
    async def test_chatbot_route_fails_open_when_redis_errors(
        self, client: AsyncClient, monkeypatch
    ):
        async def broken_check(*_args, **_kwargs):
            raise RuntimeError("redis unavailable")

        monkeypatch.setattr(settings, "ENABLE_RATE_LIMITING", True)
        monkeypatch.setattr(redis_module, "check_rate_limit", broken_check)

        response = await client.post(
            "/api/v1/chatbot/conversations",
            json={"session_id": _session_id()},
        )
        assert response.status_code == 201, response.text
