"""
Customer Support Chatbot API.

REST endpoints:
  POST /api/v1/chatbot/message       – send a message, receive a reply
  GET  /api/v1/chatbot/history       – retrieve conversation history
  POST /api/v1/chatbot/rate          – rate a conversation

WebSocket:
  WS  /api/v1/chatbot/ws/{session_id} – real-time chat channel

Architecture:
  - Conversations are persisted in the chatbot_conversations table
  - Each message is appended to the JSONB messages array
  - The AI backend is pluggable (currently FAQ rules + optional LLM API call)
  - WebSocket handler streams tokens for a typewriter effect
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.session import get_db
from app.models.analytics.chatbot_conversation import ChatbotConversation

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chatbot", tags=["Chatbot"])


# ── Simple FAQ knowledge base ─────────────────────────────────────────────────

FAQ: dict[str, str] = {
    "return": "You can return any item within 30 days of delivery for a full refund. Visit My Orders → Return Item to start the process.",
    "shipping": "Standard shipping takes 3-5 business days. Express (1-2 days) is available at checkout.",
    "track": "Track your order at My Orders → View Tracking. You'll also receive email updates at each stage.",
    "payment": "We accept Visa, Mastercard, PayPal, ABA Pay, and KHQR for Cambodian customers.",
    "cancel": "Orders can be cancelled within 1 hour of placement. Go to My Orders → Cancel Order.",
    "discount": "Use code WELCOME10 for 10% off your first order. Check the Offers page for current promotions.",
    "contact": "Our support team is available Monday–Friday 8AM–6PM (ICT). Email: support@ecommerce.com",
}


def _generate_reply(message: str) -> str:
    """
    Rule-based reply engine for common queries.
    In production: call an LLM API (OpenAI, Anthropic Claude) with product context.
    """
    msg_lower = message.lower()
    for keyword, reply in FAQ.items():
        if keyword in msg_lower:
            return reply

    return (
        "Thanks for reaching out! I'll connect you with a support agent shortly. "
        "For immediate help, email support@ecommerce.com or call +855-23-000-000."
    )


# ── REST endpoints ────────────────────────────────────────────────────────────


@router.post("/message", summary="Send a message and receive a chatbot reply")
async def send_message(
    message: str,
    session_id: Optional[str] = Query(
        default=None, description="Omit to start a new conversation"
    ),
    current_user=Depends(lambda: None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Stateless endpoint. Creates a new conversation if session_id is not provided.
    Persists the full conversation in the DB.
    """
    if not session_id:
        session_id = str(uuid.uuid4())

    user_id = getattr(current_user, "id", None)

    # Load or create conversation
    result = await db.execute(
        select(ChatbotConversation).where(ChatbotConversation.session_id == session_id)
    )
    conversation = result.scalar_one_or_none()

    if not conversation:
        conversation = ChatbotConversation(
            session_id=session_id,
            user_id=user_id,
            messages=[],
        )
        db.add(conversation)

    # Append user message
    now = datetime.now(UTC).isoformat()
    conversation.messages = [
        *conversation.messages,
        {"role": "user", "content": message, "ts": now},
    ]

    # Generate reply
    reply = _generate_reply(message)
    conversation.messages = [
        *conversation.messages,
        {"role": "assistant", "content": reply, "ts": datetime.now(UTC).isoformat()},
    ]

    db.add(conversation)
    await db.flush()

    return {
        "session_id": session_id,
        "reply": reply,
        "conversation_id": str(conversation.id),
    }


@router.get("/history", summary="Get conversation history by session ID")
async def get_history(
    session_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    result = await db.execute(
        select(ChatbotConversation).where(ChatbotConversation.session_id == session_id)
    )
    conv = result.scalar_one_or_none()
    if not conv:
        return {"session_id": session_id, "messages": []}

    return {
        "session_id": session_id,
        "conversation_id": str(conv.id),
        "messages": conv.messages,
        "is_resolved": conv.is_resolved,
    }


@router.post("/rate", summary="Rate a chatbot conversation (1–5 stars)")
async def rate_conversation(
    session_id: str,
    rating: int,
    db: AsyncSession = Depends(get_db),
) -> dict:
    from app.core.exceptions.http import NotFoundException, ValidationException

    if not 1 <= rating <= 5:
        raise ValidationException("Rating must be between 1 and 5")

    result = await db.execute(
        select(ChatbotConversation).where(ChatbotConversation.session_id == session_id)
    )
    conv = result.scalar_one_or_none()
    if not conv:
        raise NotFoundException("Conversation", session_id)

    conv.satisfaction_rating = rating
    conv.is_resolved = True
    db.add(conv)
    await db.flush()

    return {
        "session_id": session_id,
        "rating": rating,
        "message": "Thank you for your feedback!",
    }


# ── WebSocket handler ─────────────────────────────────────────────────────────


class ConnectionManager:
    """Manages active WebSocket connections (single-server; use Redis pub/sub for multi-node)."""

    def __init__(self) -> None:
        self._active: dict[str, WebSocket] = {}

    async def connect(self, session_id: str, ws: WebSocket) -> None:
        await ws.accept()
        self._active[session_id] = ws
        logger.info("WebSocket connected: %s", session_id)

    def disconnect(self, session_id: str) -> None:
        self._active.pop(session_id, None)
        logger.info("WebSocket disconnected: %s", session_id)

    async def send(self, session_id: str, data: dict) -> None:
        ws = self._active.get(session_id)
        if ws:
            await ws.send_json(data)


manager = ConnectionManager()


@router.websocket("/ws/{session_id}")
async def chatbot_ws(
    session_id: str,
    websocket: WebSocket,
    db: AsyncSession = Depends(get_db),
) -> None:
    """
    Real-time chat via WebSocket.

    Protocol (JSON frames):
      Client → Server: {"type": "message", "content": "..."}
      Server → Client: {"type": "typing"}
                       {"type": "reply", "content": "..."}
                       {"type": "error", "message": "..."}
    """
    await manager.connect(session_id, websocket)
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                frame = json.loads(raw)
            except json.JSONDecodeError:
                await manager.send(
                    session_id, {"type": "error", "message": "Invalid JSON"}
                )
                continue

            if frame.get("type") != "message":
                continue

            user_message = frame.get("content", "").strip()
            if not user_message:
                continue

            # Signal typing indicator
            await manager.send(session_id, {"type": "typing"})

            # Generate and send reply
            reply = _generate_reply(user_message)
            await manager.send(session_id, {"type": "reply", "content": reply})

            # TODO: Persist messages to DB asynchronously

    except WebSocketDisconnect:
        manager.disconnect(session_id)
