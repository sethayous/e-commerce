"""Payments & Webhooks API."""

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.session import get_db
from app.services.payment_service import PaymentService

router = APIRouter(prefix="/payments", tags=["Payments"])


@router.post("/webhooks/stripe", summary="Stripe webhook receiver")
async def stripe_webhook(
    request: Request,
    stripe_signature: str = Header(alias="stripe-signature"),
    db: AsyncSession = Depends(get_db),
):
    payload = await request.body()
    service = PaymentService(db)
    return await service.handle_webhook("stripe", payload, stripe_signature)


@router.post("/webhooks/paypal", summary="PayPal IPN / webhook receiver")
async def paypal_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    payload = await request.body()
    service = PaymentService(db)
    return await service.handle_webhook("paypal", payload, "")
