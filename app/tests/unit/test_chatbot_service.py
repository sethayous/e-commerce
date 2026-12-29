"""Unit tests for chatbot conversation ownership, tokens, and bounds."""

from __future__ import annotations

import uuid

import pytest
import pytest_asyncio
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database.session import Base
from app.core.exceptions.http import (
    ConflictException,
    ForbiddenException,
    NotFoundException,
    ValidationException,
)
from app.schemas.chatbot import (
    MAX_CHATBOT_MESSAGE_LENGTH,
    MAX_CHATBOT_MESSAGES,
    ChatbotConversationCreateRequest,
    ChatbotConversationUpdateRequest,
)
from app.services.chatbot_service import ChatbotService
from app.tests.factories import seed_user

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"


@pytest_asyncio.fixture(scope="module")
async def engine():
    eng = create_async_engine(TEST_DB_URL, echo=False)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def db(engine):
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
        await session.rollback()


def _session_id() -> str:
    return f"session-{uuid.uuid4().hex}"


class TestChatbotGuestAccess:
    @pytest.mark.asyncio
    async def test_guest_creation_issues_capability_token_and_hashes_it(self, db):
        service = ChatbotService(db)
        session_id = _session_id()
        conversation, raw_token = await service.get_or_create(
            ChatbotConversationCreateRequest(session_id=session_id)
        )

        assert raw_token
        assert conversation.guest_token_hash
        assert conversation.guest_token_hash != raw_token
        assert len(conversation.guest_token_hash) == 64

        loaded = await service.get_by_session(session_id, guest_token=raw_token)
        assert loaded.id == conversation.id

        with pytest.raises(ForbiddenException):
            await service.get_by_session(session_id)
        with pytest.raises(ForbiddenException):
            await service.get_by_session(session_id, guest_token="wrong-token")

    @pytest.mark.asyncio
    async def test_guest_recreation_with_same_token_is_idempotent(self, db):
        service = ChatbotService(db)
        session_id = _session_id()
        first, raw_token = await service.get_or_create(
            ChatbotConversationCreateRequest(session_id=session_id)
        )

        again, issued = await service.get_or_create(
            ChatbotConversationCreateRequest(session_id=session_id),
            guest_token=raw_token,
        )
        assert again.id == first.id
        assert issued is None

        with pytest.raises(ConflictException):
            await service.get_or_create(
                ChatbotConversationCreateRequest(session_id=session_id),
                guest_token="not-the-token",
            )

    @pytest.mark.asyncio
    async def test_guest_append_requires_matching_token(self, db):
        service = ChatbotService(db)
        session_id = _session_id()
        conversation, raw_token = await service.get_or_create(
            ChatbotConversationCreateRequest(session_id=session_id)
        )

        with pytest.raises(ForbiddenException):
            await service.append_message(session_id, role="user", content="hello")
        with pytest.raises(ForbiddenException):
            await service.append_message(
                session_id, role="user", content="hello", guest_token="bad"
            )

        updated = await service.append_message(
            session_id,
            role="user",
            content="  hello  ",
            metadata={"source": "widget"},
            guest_token=raw_token,
        )
        assert updated.id == conversation.id
        assert updated.messages == [
            {"role": "user", "content": "hello", "metadata": {"source": "widget"}}
        ]

    @pytest.mark.asyncio
    async def test_guest_cannot_append_to_missing_session(self, db):
        with pytest.raises(NotFoundException):
            await ChatbotService(db).append_message(
                _session_id(), role="user", content="hello"
            )


class TestChatbotAuthenticatedOwnership:
    @pytest.mark.asyncio
    async def test_signed_in_conversations_are_bound_to_user(self, db):
        owner = await seed_user(db)
        other = await seed_user(db)
        service = ChatbotService(db)
        session_id = _session_id()

        conversation, token = await service.get_or_create(
            ChatbotConversationCreateRequest(
                session_id=session_id,
                messages=[{"role": "user", "content": "first"}],
            ),
            user_id=owner.id,
        )
        assert token is None
        assert conversation.user_id == owner.id
        assert conversation.guest_token_hash is None

        loaded = await service.get_by_session(session_id, user_id=owner.id)
        assert loaded.id == conversation.id

        with pytest.raises(ConflictException):
            await service.get_or_create(
                ChatbotConversationCreateRequest(session_id=session_id),
                user_id=other.id,
            )
        with pytest.raises(NotFoundException):
            await service.get_by_session(session_id, user_id=other.id)
        with pytest.raises(ForbiddenException):
            await service.get_by_session(session_id)
        with pytest.raises(ForbiddenException):
            await service.get_by_session(session_id, guest_token="any-token")

    @pytest.mark.asyncio
    async def test_signed_in_user_cannot_claim_guest_conversation(self, db):
        user = await seed_user(db)
        service = ChatbotService(db)
        session_id = _session_id()
        conversation, raw_token = await service.get_or_create(
            ChatbotConversationCreateRequest(session_id=session_id)
        )

        with pytest.raises(ConflictException):
            await service.get_or_create(
                ChatbotConversationCreateRequest(session_id=session_id),
                user_id=user.id,
            )
        with pytest.raises(ConflictException):
            await service.get_or_create(
                ChatbotConversationCreateRequest(session_id=session_id),
                user_id=user.id,
                guest_token=raw_token,
            )

    @pytest.mark.asyncio
    async def test_signed_in_first_message_creates_owned_conversation(self, db):
        user = await seed_user(db)
        service = ChatbotService(db)
        session_id = _session_id()

        conversation = await service.append_message(
            session_id,
            role="user",
            content="hello",
            user_id=user.id,
        )
        assert conversation.user_id == user.id
        assert conversation.messages == [{"role": "user", "content": "hello"}]


class TestChatbotMessageBounds:
    @pytest.mark.asyncio
    async def test_only_user_messages_can_be_appended(self, db):
        service = ChatbotService(db)
        session_id = _session_id()
        _conversation, token = await service.get_or_create(
            ChatbotConversationCreateRequest(session_id=session_id)
        )
        for role in ("assistant", "system", "tool", "", "ADMIN"):
            with pytest.raises(ValidationException):
                await service.append_message(
                    session_id,
                    role=role,
                    content="hello",
                    guest_token=token,
                )

    @pytest.mark.asyncio
    async def test_content_and_metadata_are_strictly_bounded(self, db):
        with pytest.raises(ValidationError):
            ChatbotConversationCreateRequest(
                session_id="../etc/passwd",
            )
        with pytest.raises(ValidationError):
            ChatbotConversationCreateRequest(
                session_id="s1",
                messages=[{"role": "assistant", "content": "spoofed"}],
            )
        with pytest.raises(ValidationError):
            ChatbotConversationCreateRequest(
                session_id="s1",
                messages=[
                    {
                        "role": "user",
                        "content": "x" * (MAX_CHATBOT_MESSAGE_LENGTH + 1),
                    }
                ],
            )
        with pytest.raises(ValidationError):
            ChatbotConversationCreateRequest(
                session_id="s1",
                messages=[
                    {
                        "role": "user",
                        "content": "hi",
                        "metadata": {f"k{i}": i for i in range(21)},
                    }
                ],
            )
        with pytest.raises(ValidationError):
            ChatbotConversationCreateRequest(
                session_id="s1",
                messages=[
                    {
                        "role": "user",
                        "content": "hi",
                        "metadata": {"a": {"b": {"c": {"d": 1}}}},
                    }
                ],
            )
        with pytest.raises(ValidationError):
            ChatbotConversationCreateRequest(
                session_id="s1",
                messages=[
                    {
                        "role": "user",
                        "content": "hi",
                        "metadata": {"body": "x" * 501},
                    }
                ],
            )
        with pytest.raises(ValidationError):
            ChatbotConversationCreateRequest(
                session_id="s1",
                messages=[
                    {
                        "role": "user",
                        "content": "hi",
                        "metadata": {
                            f"k{i}": "x" * 400 for i in range(10)
                        },
                    }
                ],
            )

    @pytest.mark.asyncio
    async def test_admin_update_schema_rejects_empty_or_null_messages(self):
        with pytest.raises(ValidationError):
            ChatbotConversationUpdateRequest()
        with pytest.raises(ValidationError):
            ChatbotConversationUpdateRequest(messages=None)
        with pytest.raises(ValidationError):
            ChatbotConversationUpdateRequest(
                messages=[
                    {"role": "user", "content": "x"}
                    for _ in range(MAX_CHATBOT_MESSAGES + 1)
                ]
            )

        update = ChatbotConversationUpdateRequest(
            messages=[{"role": "assistant", "content": "reply"}],
            is_resolved=True,
            satisfaction_rating=5,
        )
        assert update.messages is not None
        assert update.messages[0].role == "assistant"

    @pytest.mark.asyncio
    async def test_message_cap_is_enforced(self, db):
        service = ChatbotService(db)
        session_id = _session_id()
        conversation, token = await service.get_or_create(
            ChatbotConversationCreateRequest(session_id=session_id)
        )
        conversation.messages = [
            {"role": "user", "content": f"m{i}"} for i in range(MAX_CHATBOT_MESSAGES)
        ]
        db.add(conversation)
        await db.flush()

        with pytest.raises(ValidationException, match="cannot exceed"):
            await service.append_message(
                session_id, role="user", content="overflow", guest_token=token
            )
