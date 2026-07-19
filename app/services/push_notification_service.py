"""Device registration and Firebase Cloud Messaging delivery."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
from datetime import UTC, datetime
from threading import Lock
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.settings import settings
from app.models.notifications.push_device import PushNotificationDevice
from app.repositories.push_notification_repository import PushNotificationRepository
from app.schemas.push_notification import PushDeviceRegisterRequest

logger = logging.getLogger(__name__)
_firebase_lock = Lock()


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()


class PushNotificationService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._devices = PushNotificationRepository(db)

    async def register_device(
        self, user_id: UUID, payload: PushDeviceRegisterRequest
    ) -> PushNotificationDevice:
        token = payload.token.strip()
        digest = _token_hash(token)
        now = datetime.now(UTC)
        existing = await self._devices.get_by_token_hash(digest, for_update=True)
        values = {
            "user_id": user_id,
            "token": token,
            "token_hash": digest,
            "platform": payload.platform,
            "device_id": payload.device_id,
            "app_version": payload.app_version,
            "is_active": True,
            "last_seen_at": now,
        }
        if existing is None:
            device = PushNotificationDevice(**values)
            self._db.add(device)
        else:
            device = existing
            for field, value in values.items():
                setattr(device, field, value)
            self._db.add(device)
        await self._db.flush()
        return device

    async def unregister_device(self, user_id: UUID, token: str) -> bool:
        return await self._devices.deactivate(user_id, _token_hash(token))


def _firebase_app():
    """Initialize Firebase lazily so API startup never depends on FCM credentials."""
    if not settings.FCM_ENABLED:
        return None

    import firebase_admin
    from firebase_admin import credentials

    try:
        return firebase_admin.get_app()
    except ValueError:
        pass

    with _firebase_lock:
        try:
            return firebase_admin.get_app()
        except ValueError:
            credential = None
            encoded = settings.FIREBASE_CREDENTIALS_BASE64.get_secret_value().strip()
            if encoded:
                try:
                    raw = base64.b64decode(encoded).decode("utf-8")
                    credential = credentials.Certificate(json.loads(raw))
                except Exception as exc:  # pragma: no cover - configuration boundary
                    raise RuntimeError(
                        "FIREBASE_CREDENTIALS_BASE64 is not valid base64 service-account JSON"
                    ) from exc

            options: dict[str, str] | None = None
            if settings.FIREBASE_PROJECT_ID:
                options = {"projectId": settings.FIREBASE_PROJECT_ID}
            return firebase_admin.initialize_app(credential, options)


def send_fcm_notification(
    *,
    tokens: list[str],
    title: str,
    body: str,
    data: dict[str, Any],
) -> dict[str, Any]:
    """Send one status update to at most 500 registered devices."""
    app = _firebase_app()
    if app is None:
        return {"status": "skipped", "reason": "fcm_disabled"}
    if not tokens:
        return {"status": "skipped", "reason": "no_registered_devices"}

    from firebase_admin import messaging

    normalized_data = {
        key: str(value) for key, value in data.items() if value is not None
    }
    message = messaging.MulticastMessage(
        tokens=tokens[:500],
        notification=messaging.Notification(title=title, body=body),
        data=normalized_data,
        android=messaging.AndroidConfig(
            priority="high",
            notification=messaging.AndroidNotification(sound="default"),
        ),
        apns=messaging.APNSConfig(
            payload=messaging.APNSPayload(
                aps=messaging.Aps(sound="default", content_available=True)
            )
        ),
    )
    response = messaging.send_each_for_multicast(message, app=app)
    failures = [
        str(item.exception)
        for item in response.responses
        if not item.success and item.exception is not None
    ]
    if failures:
        logger.warning("FCM delivery had %s failures: %s", len(failures), failures[:5])
    return {
        "status": "sent",
        "success_count": response.success_count,
        "failure_count": response.failure_count,
    }
