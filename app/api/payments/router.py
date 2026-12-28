"""Payment initialization, completion, refunds, and provider webhooks."""

from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.contracts import (
    AbaPaymentSubmissionResponse,
    PaymentCompletionRequest,
    PaymentProcessRequest,
    RefundPaymentRequest,
)
from app.core.database.session import get_db
from app.core.exceptions.http import NotFoundException
from app.core.security.dependencies import AdminUser, CurrentUser
from app.schemas.payment import (
    PaymentActionResponse,
    PaymentInitiationResponse,
    PaymentResponse,
)
from app.services.order_service import OrderService
from app.services.payment_service import PaymentService

router = APIRouter(prefix="/payments", tags=["Payments"])


@router.post("/process", response_model=PaymentInitiationResponse)
async def process_payment(
    payload: PaymentProcessRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    order = await OrderService(db).get_order(payload.order_id, user_id=current_user.id)
    payment, action = await PaymentService(db).process_payment(
        order,
        payload.provider,
        payload.payment_method_token,
        customer_email=current_user.email,
        provider_customer_id=current_user.stripe_customer_id,
    )
    return PaymentInitiationResponse(
        payment=PaymentResponse.model_validate(payment),
        action=PaymentActionResponse(
            type=action.type,
            url=action.url,
            method=action.method,
            fields=action.fields,
            client_secret=action.client_secret,
            client_token=action.client_token,
            client_id=action.client_id,
            vendor_qr_payments=action.vendor_qr_payments,
        ),
    )


@router.post("/complete", response_model=PaymentResponse)
async def complete_payment(
    payload: PaymentCompletionRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    order = await OrderService(db).get_order(payload.order_id, user_id=current_user.id)
    return await PaymentService(db).complete_payment(
        order,
        payload.provider,
        payload.provider_payment_id,
    )


@router.post(
    "/orders/{order_id}/aba-submitted",
    response_model=AbaPaymentSubmissionResponse,
)
async def mark_aba_payment_submitted(
    order_id: UUID,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    order = await OrderService(db).mark_aba_payments_submitted(
        order_id, current_user.id
    )
    submitted_times = [
        fulfillment.payment_submitted_at
        for fulfillment in order.fulfillments
        if fulfillment.payment_submitted_at is not None
    ]
    return {
        "order_id": order.id,
        "submitted_at": max(submitted_times),
        "fulfillment_count": len(submitted_times),
    }


@router.get("/orders/{order_id}", response_model=PaymentResponse)
async def get_order_payment(
    order_id: UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
):
    order = await OrderService(db).get_order(order_id, user_id=current_user.id)
    if order.payment is None:
        raise NotFoundException("Payment", order_id)
    return order.payment


@router.post("/orders/{order_id}/refund", response_model=PaymentResponse)
async def refund_payment(
    order_id: UUID,
    payload: RefundPaymentRequest,
    current_user: AdminUser,
    db: AsyncSession = Depends(get_db),
):
    order = await OrderService(db).get_order(order_id)
    if order.payment is None:
        raise NotFoundException("Payment", order_id)
    return await PaymentService(db).refund_payment(
        order.payment,
        payload.amount,
        currency=payload.currency,
        idempotency_key=payload.idempotency_key,
        performed_by=current_user.id,
    )


@router.post("/webhooks/stripe")
async def stripe_webhook(
    request: Request,
    stripe_signature: str = Header(alias="stripe-signature"),
    db: AsyncSession = Depends(get_db),
):
    return await PaymentService(db).handle_webhook(
        "stripe",
        await request.body(),
        stripe_signature,
    )


@router.post("/webhooks/aba-payway")
async def aba_payway_webhook(
    request: Request,
    payway_signature: str = Header(default="", alias="x-payway-hmac-sha512"),
    db: AsyncSession = Depends(get_db),
):
    return await PaymentService(db).handle_webhook(
        "aba_payway",
        await request.body(),
        payway_signature,
    )
