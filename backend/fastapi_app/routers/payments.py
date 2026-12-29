"""FastAPI v2 INR payment endpoints, Razorpay/sandbox verification, webhooks & refunds."""

from fastapi import APIRouter, Depends, Path, Request, status
from fastapi.responses import JSONResponse

from config import Config
import currency as cur_helper
import payment_gateway as pg

from ..core.dependencies import (
    get_payment_service,
    reject_sensitive_payment_body,
    require_live_admin,
    require_live_user,
)
from ..db.models import User
from ..schemas.payment import (
    CancelPaymentRequest,
    CreateOrderRequest,
    CreateOrderResponse,
    FailurePaymentRequest,
    PaymentConfigResponse,
    PaymentTransactionRead,
    RefundRequest,
    RefundResponse,
    SandboxSimulateRequest,
    VerifyPaymentRequest,
)
from ..services.payment_service import PaymentService

router = APIRouter(prefix="/payments", tags=["INR Payments (v2)"])
admin_router = APIRouter(prefix="/admin/payments", tags=["Admin Payments (v2)"])


@router.get("/config", response_model=PaymentConfigResponse, summary="Get public INR payment config")
def payment_config() -> PaymentConfigResponse:
    """Return active gateway capabilities and INR methods without exposing secrets or requiring DB."""
    gw = pg.get_gateway_status()
    return PaymentConfigResponse(
        provider=gw["provider"],
        sandbox=gw["sandbox"],
        configured=gw["configured"],
        webhook_configured=gw["webhook_configured"],
        key_id=gw["key_id"],
        missing_credentials=gw["missing_credentials"],
        configuration_message=gw["configuration_message"],
        supported_methods=gw["supported_methods"],
        currency=Config.PAYMENT_CURRENCY,
        default_currency=Config.DEFAULT_CURRENCY,
        supported_payment_currencies=list(cur_helper.ACTIVE_PAYMENT_CURRENCIES),
        historical_currencies=["USD"],
        usd_to_inr_rate=float(Config.USD_TO_INR_RATE),
        webhook_signature_required=True,
    )


@router.post(
    "/create-order",
    response_model=CreateOrderResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(reject_sensitive_payment_body)],
    summary="Create server-side INR payment order",
)
def create_order(
    payload: CreateOrderRequest,
    user: User = Depends(require_live_user),
    service: PaymentService = Depends(get_payment_service),
) -> CreateOrderResponse:
    return service.create_order(user, payload)


@router.post(
    "/verify",
    dependencies=[Depends(reject_sensitive_payment_body)],
    summary="Verify HMAC checkout signature and settle INR donation atomically",
)
def verify_payment(
    payload: VerifyPaymentRequest,
    user: User = Depends(require_live_user),
    service: PaymentService = Depends(get_payment_service),
):
    code, body = service.verify_and_finalize_order(
        order_id=payload.resolved_order_id,
        payment_id=payload.resolved_payment_id,
        signature=payload.resolved_signature,
        expected_user_id=user.id,
        payment_method=payload.payment_method,
    )
    return JSONResponse(status_code=code, content=body)


@router.post(
    "/sandbox/simulate",
    dependencies=[Depends(reject_sensitive_payment_body)],
    summary="Simulate zero-money INR outcome in local sandbox mode",
)
def simulate_sandbox(
    payload: SandboxSimulateRequest,
    user: User = Depends(require_live_user),
    service: PaymentService = Depends(get_payment_service),
):
    return service.simulate_sandbox(user, payload)


@router.post("/cancel", summary="Cancel a pending checkout order cleanly")
def cancel_payment(
    payload: CancelPaymentRequest,
    user: User = Depends(require_live_user),
    service: PaymentService = Depends(get_payment_service),
):
    return service.cancel_payment(user, payload)


@router.post(
    "/failure",
    dependencies=[Depends(reject_sensitive_payment_body)],
    summary="Record failed checkout outcome cleanly with redacted messages",
)
def report_payment_failure(
    payload: FailurePaymentRequest,
    user: User = Depends(require_live_user),
    service: PaymentService = Depends(get_payment_service),
):
    code, body = service.report_failure(user, payload)
    return JSONResponse(status_code=code, content=body)


@router.get("/mine", response_model=list[PaymentTransactionRead], summary="List user's payment attempts")
def my_payments(
    user: User = Depends(require_live_user),
    service: PaymentService = Depends(get_payment_service),
) -> list[PaymentTransactionRead]:
    return service.list_my_payments(user)


@router.post("/{payment_id}/sync", summary="Reconcile pending bank/UPI payment with provider")
def sync_pending_payment(
    payment_id: int = Path(..., ge=1),
    user: User = Depends(require_live_user),
    service: PaymentService = Depends(get_payment_service),
):
    code, body = service.sync_pending_payment(user, payment_id)
    return JSONResponse(status_code=code, content=body)


@router.post("/webhook", summary="Handle verified Razorpay or custom HMAC provider webhooks")
async def payment_webhook(
    request: Request,
    service: PaymentService = Depends(get_payment_service),
):
    raw_body = await request.body()
    rzp_sig = request.headers.get("X-Razorpay-Signature")
    custom_sig = request.headers.get("X-Payment-Signature")
    code, body = service.handle_webhook(
        raw_body=raw_body,
        razorpay_signature=rzp_sig,
        custom_signature=custom_sig,
    )
    return JSONResponse(status_code=code, content=body)


@admin_router.post(
    "/{payment_id}/refund",
    response_model=RefundResponse,
    summary="Admin-only refund deducting converted campaign balance idempotently",
)
def admin_refund_payment(
    payload: RefundRequest = RefundRequest(),
    payment_id: int = Path(..., ge=1),
    admin_user: User = Depends(require_live_admin),
    service: PaymentService = Depends(get_payment_service),
) -> RefundResponse:
    return service.admin_refund_payment(admin_user, payment_id, payload.reason)
