"""Persistent chatbot-conversation state endpoints."""

from __future__ import annotations

import hashlib
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.common import paginated_payload
from app.api.contracts import ChatMessageRequest, ResolveConversationRequest
from app.core.config.settings import settings
from app.core.database.session import get_db
from app.core.security.client_ip import resolve_client_ip
from app.core.security.dependencies import (
    AdminUser,
    CurrentUser,
    OptionalCurrentUser,
)
from app.core.security.route_rate_limit import enforce_route_rate_limit
from app.schemas.chatbot import (
    ChatbotConversationCreateRequest,
    ChatbotConversationResponse,
    ChatbotConversationUpdateRequest,
)
from app.schemas.common import PaginatedResponse
from app.services.chatbot_service import ChatbotService

router = APIRouter(prefix="/chatbot", tags=["Chatbot"])

GuestTokenHeader = Annotated[
    str | None, Header(alias="X-Chatbot-Token", max_length=512)
]

_CREATE_LIMIT = (30, 600)
_CREATE_IP_LIMIT = (60, 600)
_READ_LIMIT = (120, 60)
_READ_IP_LIMIT = (300, 60)
_MESSAGE_LIMIT = (30, 60)
_MESSAGE_IP_LIMIT = (120, 60)


def _request_ip(request: Request) -> str:
    return resolve_client_ip(request, settings.TRUSTED_PROXIES)


def _actor_key(
    request: Request,
    *,
    user_id: UUID | None,
    guest_token: str | None,
) -> str:
    if user_id is not None:
        return f"user:{user_id}"
    if guest_token:
        digest = hashlib.sha256(guest_token.encode("utf-8")).hexdigest()[:24]
        return f"guest:{digest}"
    return f"ip:{_request_ip(request)}"


def _conversation_response(
    conversation,
    *,
    guest_token: str | None = None,
) -> ChatbotConversationResponse:
    response = ChatbotConversationResponse.model_validate(conversation)
    if guest_token:
        response = response.model_copy(update={"guest_token": guest_token})
    return response


async def _enforce_actor_limit(
    request: Request,
    key: str,
    limit: tuple[int, int],
    *,
    ip_limit: tuple[int, int] | None = None,
) -> None:
    await enforce_route_rate_limit(f"chatbot:{key}", limit[0], limit[1])
    if ip_limit is not None:
        await enforce_route_rate_limit(
            f"chatbot:ip:{_request_ip(request)}",
            ip_limit[0],
            ip_limit[1],
        )


@router.post(
    "/conversations",
    response_model=ChatbotConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def get_or_create_conversation(
    payload: ChatbotConversationCreateRequest,
    request: Request,
    current_user: OptionalCurrentUser,
    x_chatbot_token: GuestTokenHeader = None,
    db: AsyncSession = Depends(get_db),
):
    user_id = current_user.id if current_user is not None else None
    await _enforce_actor_limit(
        request,
        f"create:{_actor_key(request, user_id=user_id, guest_token=x_chatbot_token)}",
        _CREATE_LIMIT,
        ip_limit=_CREATE_IP_LIMIT,
    )
    conversation, issued_token = await ChatbotService(db).get_or_create(
        payload,
        user_id=user_id,
        guest_token=x_chatbot_token,
    )
    return _conversation_response(conversation, guest_token=issued_token)


@router.get("/sessions/{session_id}", response_model=ChatbotConversationResponse)
async def get_conversation(
    session_id: str,
    request: Request,
    current_user: OptionalCurrentUser,
    x_chatbot_token: GuestTokenHeader = None,
    db: AsyncSession = Depends(get_db),
):
    user_id = current_user.id if current_user is not None else None
    await _enforce_actor_limit(
        request,
        f"read:{_actor_key(request, user_id=user_id, guest_token=x_chatbot_token)}",
        _READ_LIMIT,
        ip_limit=_READ_IP_LIMIT,
    )
    conversation = await ChatbotService(db).get_by_session(
        session_id,
        user_id=user_id,
        guest_token=x_chatbot_token,
    )
    return _conversation_response(conversation)


@router.post(
    "/sessions/{session_id}/messages", response_model=ChatbotConversationResponse
)
async def append_message(
    session_id: str,
    payload: ChatMessageRequest,
    request: Request,
    current_user: OptionalCurrentUser,
    x_chatbot_token: GuestTokenHeader = None,
    db: AsyncSession = Depends(get_db),
):
    user_id = current_user.id if current_user is not None else None
    await _enforce_actor_limit(
        request,
        f"message:{_actor_key(request, user_id=user_id, guest_token=x_chatbot_token)}",
        _MESSAGE_LIMIT,
        ip_limit=_MESSAGE_IP_LIMIT,
    )
    conversation = await ChatbotService(db).append_message(
        session_id,
        role=payload.role,
        content=payload.content,
        metadata=payload.metadata,
        user_id=user_id,
        guest_token=x_chatbot_token,
    )
    return _conversation_response(conversation)


@router.patch(
    "/conversations/{conversation_id}", response_model=ChatbotConversationResponse
)
async def update_conversation(
    conversation_id: UUID,
    payload: ChatbotConversationUpdateRequest,
    request: Request,
    current_user: AdminUser,
    db: AsyncSession = Depends(get_db),
):
    await _enforce_actor_limit(
        request, f"admin:update:{current_user.id}", _MESSAGE_LIMIT
    )
    return await ChatbotService(db).update(conversation_id, payload)


@router.post(
    "/conversations/{conversation_id}/resolve",
    response_model=ChatbotConversationResponse,
)
async def resolve_conversation(
    conversation_id: UUID,
    payload: ResolveConversationRequest,
    request: Request,
    current_user: AdminUser,
    db: AsyncSession = Depends(get_db),
):
    await _enforce_actor_limit(
        request, f"admin:resolve:{current_user.id}", _MESSAGE_LIMIT
    )
    return await ChatbotService(db).resolve(
        conversation_id,
        satisfaction_rating=payload.satisfaction_rating,
    )


@router.get(
    "/me/conversations", response_model=PaginatedResponse[ChatbotConversationResponse]
)
async def my_conversations(
    current_user: CurrentUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    result = await ChatbotService(db).list_for_user(
        current_user.id, page=page, page_size=page_size
    )
    return paginated_payload(result, ChatbotConversationResponse)


@router.get(
    "/unresolved", response_model=PaginatedResponse[ChatbotConversationResponse]
)
async def unresolved_conversations(
    current_user: AdminUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    result = await ChatbotService(db).list_unresolved(page=page, page_size=page_size)
    return paginated_payload(result, ChatbotConversationResponse)
