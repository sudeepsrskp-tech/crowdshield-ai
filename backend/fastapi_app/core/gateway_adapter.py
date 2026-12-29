"""Payment gateway adapter isolating external Razorpay HTTP and local ORM sandbox state."""

import hashlib
import hmac
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from config import Config
import payment_gateway as pg

from ..db.models import SandboxPayment


class PaymentGatewayAdapter:
    """Bridges Razorpay REST or local zero-money SQLAlchemy SandboxPayment records."""

    def __init__(self, db: Session):
        self.db = db

    def is_sandbox(self) -> bool:
        return pg.is_sandbox_mode()

    def get_status(self) -> dict:
        return pg.get_gateway_status()

    def get_signing_secret(self) -> str:
        return pg.get_signing_secret()

    def verify_checkout_signature(self, order_id: str, payment_id: str, signature: str) -> tuple[bool, str | None, int]:
        return pg.verify_checkout_signature(order_id, payment_id, signature)

    def create_order(self, *, amount_inr: float, currency: str, receipt: str, notes: dict) -> dict:
        amount_paise = int(round(float(amount_inr) * 100))
        if self.is_sandbox():
            status = self.get_status()
            if not status["configured"]:
                raise pg.PaymentGatewayError(
                    status["configuration_message"],
                    status_code=503,
                    code="gateway_not_configured",
                )
            order_id = f"sbx_order_{secrets.token_hex(8)}"
            method = pg.normalize_payment_method((notes or {}).get("payment_method"))
            row = SandboxPayment(
                provider_order_id=order_id,
                payment_method=method,
                amount_paise=amount_paise,
                currency=currency,
                status="created",
            )
            self.db.add(row)
            self.db.flush()
            return {
                "id": order_id,
                "amount": amount_paise,
                "currency": currency,
                "status": "created",
            }

        return pg.razorpay_request(
            "POST",
            "/orders",
            {
                "amount": amount_paise,
                "currency": currency,
                "receipt": receipt[:40],
                "notes": {str(k): str(v)[:200] for k, v in (notes or {}).items()},
            },
        )

    def simulate_sandbox(
        self,
        *,
        order_id: str,
        payment_method: str,
        amount_paise: int,
        currency: str,
        outcome: str,
        reason: str | None = None,
    ) -> dict:
        if not self.is_sandbox():
            raise pg.PaymentGatewayError("Sandbox simulator is disabled.", status_code=403, code="sandbox_disabled")

        sep_err = pg.get_secret_separation_error()
        if sep_err:
            raise pg.PaymentGatewayError(sep_err, status_code=503, code="secret_separation_violation")

        secret = self.get_signing_secret()
        if pg.is_placeholder_secret(secret):
            raise pg.PaymentGatewayError(
                "SANDBOX_PAYMENT_SECRET is not configured.",
                status_code=503,
                code="gateway_not_configured",
            )

        norm_outcome = str(outcome or "captured").strip().lower()
        clean_reason = pg.sanitize_failure_reason(reason) if norm_outcome == "failed" else None
        if norm_outcome == "failed" and not clean_reason:
            clean_reason = "Simulated payment declined in demo sandbox"

        row = self.db.scalar(select(SandboxPayment).where(SandboxPayment.provider_order_id == order_id))
        payment_id = (row.provider_payment_id if row and row.provider_payment_id else None) or f"sbx_pay_{secrets.token_hex(8)}"
        method = pg.normalize_payment_method(payment_method)

        if row:
            row.provider_payment_id = payment_id
            row.payment_method = method
            row.status = norm_outcome
            row.failure_reason = clean_reason
        else:
            row = SandboxPayment(
                provider_order_id=order_id,
                provider_payment_id=payment_id,
                payment_method=method,
                amount_paise=int(amount_paise),
                currency=currency,
                status=norm_outcome,
                failure_reason=clean_reason,
            )
            self.db.add(row)
        self.db.flush()

        if norm_outcome == "failed":
            return {
                "status": "failed",
                "razorpay_order_id": order_id,
                "razorpay_payment_id": payment_id,
                "error_description": clean_reason,
            }

        msg = f"{order_id}|{payment_id}".encode("utf-8")
        sig = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
        return {
            "status": norm_outcome,
            "razorpay_order_id": order_id,
            "razorpay_payment_id": payment_id,
            "razorpay_signature": sig,
        }

    def fetch_payment(self, payment_id: str) -> dict:
        if self.is_sandbox():
            row = self.db.scalar(select(SandboxPayment).where(SandboxPayment.provider_payment_id == payment_id))
            if not row:
                raise pg.PaymentGatewayError("Simulated payment record not found.", status_code=404, code="gateway_rejected")
            return {
                "id": row.provider_payment_id,
                "order_id": row.provider_order_id,
                "status": row.status,
                "amount": int(row.amount_paise),
                "currency": row.currency,
                "method": row.payment_method,
                "error_description": row.failure_reason,
            }
        return pg.razorpay_request("GET", f"/payments/{payment_id}")

    def fetch_order_payments(self, order_id: str) -> dict:
        if self.is_sandbox():
            rows = list(
                self.db.scalars(
                    select(SandboxPayment).where(
                        SandboxPayment.provider_order_id == order_id,
                        SandboxPayment.provider_payment_id.is_not(None),
                    )
                )
            )
            return {
                "items": [
                    {
                        "id": r.provider_payment_id,
                        "order_id": r.provider_order_id,
                        "status": r.status,
                        "amount": int(r.amount_paise),
                        "currency": r.currency,
                        "method": r.payment_method,
                        "error_description": r.failure_reason,
                    }
                    for r in rows
                ]
            }
        return pg.razorpay_request("GET", f"/orders/{order_id}/payments")

    def capture_payment(self, payment_id: str, amount_paise: int, currency: str = "INR") -> dict:
        if self.is_sandbox():
            row = self.db.scalar(select(SandboxPayment).where(SandboxPayment.provider_payment_id == payment_id))
            if row:
                row.status = "captured"
                self.db.flush()
            return {"id": payment_id, "status": "captured", "amount": int(amount_paise), "currency": currency}
        return pg.razorpay_request(
            "POST",
            f"/payments/{payment_id}/capture",
            {"amount": int(amount_paise), "currency": currency},
        )

    def refund_payment(self, payment_id: str, amount_paise: int | None = None, notes: dict | None = None) -> dict:
        if self.is_sandbox():
            refund_id = f"sbx_rfnd_{secrets.token_hex(6)}"
            row = self.db.scalar(select(SandboxPayment).where(SandboxPayment.provider_payment_id == payment_id))
            if row:
                row.status = "refunded"
                row.provider_refund_id = refund_id
                self.db.flush()
            return {"id": refund_id, "payment_id": payment_id, "status": "processed"}

        body = {}
        if amount_paise is not None:
            body["amount"] = int(amount_paise)
        if notes:
            body["notes"] = {str(k): str(v)[:200] for k, v in notes.items()}
        return pg.razorpay_request("POST", f"/payments/{payment_id}/refund", body)
