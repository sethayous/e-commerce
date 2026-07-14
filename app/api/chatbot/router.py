"""Persistent chatbot-conversation state endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.common import paginated_payload
from app.api.contracts import ChatMessageRequest, ResolveConversationRequest
from app.core.database.session import get_db
from app.core.security.dependencies import AdminUser, CurrentUser
from app.schemas.chatbot import (
    ChatbotConversationCreateRequest,
    ChatbotConversationResponse,
    ChatbotConversationUpdateRequest,
)
from app.schemas.common import PaginatedResponse
from app.services.chatbot_service import ChatbotService

router = APIRouter(prefix="/chatbot", tags=["Chatbot"])


@router.post(
    "/conversations",
    response_model=ChatbotConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def get_or_create_conversation(
    payload: ChatbotConversationCreateRequest, db: AsyncSession = Depends(get_db)
):
    return await ChatbotService(db).get_or_create(payload)


@router.get("/sessions/{session_id}", response_model=ChatbotConversationResponse)
async def get_conversation(session_id: str, db: AsyncSession = Depends(get_db)):
    return await ChatbotService(db).get_by_session(session_id)


@router.post(
    "/sessions/{session_id}/messages", response_model=ChatbotConversationResponse
)
async def append_message(
    session_id: str, payload: ChatMessageRequest, db: AsyncSession = Depends(get_db)
):
    return await ChatbotService(db).append_message(
        session_id,
        role=payload.role,
        content=payload.content,
        metadata=payload.metadata,
    )


@router.patch(
    "/conversations/{conversation_id}", response_model=ChatbotConversationResponse
)
async def update_conversation(
    conversation_id: UUID,
    payload: ChatbotConversationUpdateRequest,
    current_user: AdminUser,
    db: AsyncSession = Depends(get_db),
):
    return await ChatbotService(db).update(conversation_id, payload)


@router.post(
    "/conversations/{conversation_id}/resolve",
    response_model=ChatbotConversationResponse,
)
async def resolve_conversation(
    conversation_id: UUID,
    payload: ResolveConversationRequest,
    current_user: AdminUser,
    db: AsyncSession = Depends(get_db),
):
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
