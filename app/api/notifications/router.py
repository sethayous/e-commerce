"""Authenticated mobile push-device registration endpoints."""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.session import get_db
from app.core.security.dependencies import CurrentUser
from app.schemas.push_notification import (
    PushDeviceDeleteRequest,
    PushDeviceRegisterRequest,
    PushDeviceResponse,
)
from app.services.push_notification_service import PushNotificationService

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.post(
    "/devices",
    response_model=PushDeviceResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register_push_device(
    payload: PushDeviceRegisterRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    return await PushNotificationService(db).register_device(current_user.id, payload)


@router.delete("/devices", status_code=status.HTTP_204_NO_CONTENT)
async def unregister_push_device(
    payload: PushDeviceDeleteRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> Response:
    await PushNotificationService(db).unregister_device(current_user.id, payload.token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
