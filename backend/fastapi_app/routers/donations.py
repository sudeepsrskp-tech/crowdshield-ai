"""FastAPI v2 donation completion (signature-gated) and donor history/analytics endpoints."""

from fastapi import APIRouter, Depends, Path
from fastapi.responses import JSONResponse

from ..core.dependencies import (
    get_payment_service,
    reject_sensitive_payment_body,
    require_live_user,
)
from ..core.errors import BusinessValidationError
from ..db.models import User
from ..schemas.donation import DonationHistoryItem, DonationRequestStub, DonationStatPoint
from ..services.payment_service import PaymentService

router = APIRouter(tags=["Donations (v2)"])


@router.post(
    "/campaigns/{campaign_id}/donate",
    dependencies=[Depends(reject_sensitive_payment_body)],
    summary="Complete a verified donation only after server order signature confirmation",
)
def donate_to_campaign(
    payload: DonationRequestStub,
    campaign_id: int = Path(..., ge=1),
    user: User = Depends(require_live_user),
    service: PaymentService = Depends(get_payment_service),
):
    order_id = str(payload.razorpay_order_id or payload.order_id or "").strip()
    payment_id = str(payload.razorpay_payment_id or payload.payment_id or "").strip()
    signature = str(payload.razorpay_signature or payload.signature or "").strip()

    if not order_id or not payment_id or not signature:
        raise BusinessValidationError(
            "Payment gateway verification is required before recording a donation. "
            "Create a server order via /api/v2/payments/create-order and complete verified checkout.",
            code="payment_verification_required",
            status_code=400,
        )

    code, body = service.verify_and_finalize_order(
        order_id=order_id,
        payment_id=payment_id,
        signature=signature,
        expected_user_id=user.id,
        expected_campaign_id=campaign_id,
        payment_method=payload.payment_method,
    )
    return JSONResponse(status_code=code, content=body)


@router.get("/donations/mine", response_model=list[DonationHistoryItem], summary="List donor's donations")
def my_donations(
    user: User = Depends(require_live_user),
    service: PaymentService = Depends(get_payment_service),
) -> list[DonationHistoryItem]:
    return service.list_my_donations(user)


@router.get("/donations/stats", response_model=list[DonationStatPoint], summary="Donor paid donation timeline")
def my_donation_stats(
    user: User = Depends(require_live_user),
    service: PaymentService = Depends(get_payment_service),
) -> list[DonationStatPoint]:
    return service.get_my_stats(user)
