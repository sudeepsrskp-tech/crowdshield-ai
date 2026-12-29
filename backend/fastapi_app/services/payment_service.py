"""Transactional INR payment, donation, webhook, ML risk, and refund orchestration."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import secrets
import time
from typing import Any

from blockchain import blockchain
from config import Config
import currency as cur_helper
import fraud_risk as fr
from ml_model import detector
import payment_gateway as pg

from ..core.errors import (
    AppError,
    BusinessValidationError,
    ConflictError,
    ForbiddenError,
    GatewayError,
    NotFoundError,
)
from ..core.gateway_adapter import PaymentGatewayAdapter
from ..db.models import (
    Donation,
    FraudRiskEvent,
    Notification,
    RiskAssessment,
    User,
)
from ..repositories.payment_repo import PaymentRepository
from ..schemas.donation import (
    DonationHistoryItem,
    DonationStatPoint,
)
from ..schemas.payment import (
    CancelPaymentRequest,
    CreateOrderRequest,
    CreateOrderResponse,
    FailurePaymentRequest,
    OrderPrefill,
    PaymentConfigResponse,
    PaymentTransactionRead,
    RefundResponse,
    SandboxSimulateRequest,
)


def _as_int(val: Any) -> int | None:
    if val is None or val == "":
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def extract_safe_webhook_fields(payload: dict) -> dict[str, Any]:
    """Allowlist only non-sensitive IDs, statuses, and INR/USD metadata from webhook bodies."""
    if not isinstance(payload, dict):
        return {}

    raw_event = str(payload.get("event") or payload.get("event_type") or payload.get("type") or "").strip().lower()
    nested = payload.get("payload") if isinstance(payload.get("payload"), dict) else {}
    pay_entity = ((nested.get("payment") or {}).get("entity") or {}) if isinstance(nested.get("payment"), dict) else {}
    order_entity = ((nested.get("order") or {}).get("entity") or {}) if isinstance(nested.get("order"), dict) else {}
    refund_entity = ((nested.get("refund") or {}).get("entity") or {}) if isinstance(nested.get("refund"), dict) else {}
    dispute_entity = ((nested.get("dispute") or {}).get("entity") or {}) if isinstance(nested.get("dispute"), dict) else {}

    notes = pay_entity.get("notes") or order_entity.get("notes") or refund_entity.get("notes") or {}
    if not isinstance(notes, dict):
        notes = {}

    raw_cur = (
        pay_entity.get("currency")
        or order_entity.get("currency")
        or refund_entity.get("currency")
        or payload.get("currency")
    )
    provider_order_id = str(
        pay_entity.get("order_id") or order_entity.get("id") or payload.get("razorpay_order_id") or payload.get("order_id") or ""
    ).strip()[:100]
    provider_payment_id = str(
        pay_entity.get("id")
        or refund_entity.get("payment_id")
        or dispute_entity.get("payment_id")
        or payload.get("razorpay_payment_id")
        or payload.get("payment_id")
        or ""
    ).strip()[:100]
    provider_refund_id = str(refund_entity.get("id") or payload.get("refund_id") or "").strip()[:100]

    raw_event_id = payload.get("event_id") or payload.get("id")
    if not raw_event_id and raw_event:
        ref_id = provider_refund_id or provider_payment_id or provider_order_id
        if ref_id:
            raw_event_id = f"rzp_{raw_event}_{ref_id}"

    return {
        "event_id": str(raw_event_id or "").strip()[:120],
        "event_type": raw_event,
        "user_id": payload.get("user_id") or notes.get("user_id"),
        "donation_id": payload.get("donation_id") or notes.get("donation_id"),
        "campaign_id": payload.get("campaign_id") or notes.get("campaign_id"),
        "provider_order_id": provider_order_id or None,
        "provider_payment_id": provider_payment_id or None,
        "provider_refund_id": provider_refund_id or None,
        "payment_method": pay_entity.get("method") or notes.get("payment_method") or payload.get("payment_method"),
        "amount_paise": pay_entity.get("amount") or order_entity.get("amount") or refund_entity.get("amount"),
        "currency": str(raw_cur).strip().upper() if raw_cur is not None and str(raw_cur).strip() else None,
        "failure_reason": pg.sanitize_failure_reason(
            pay_entity.get("error_description") or pay_entity.get("error_reason") or payload.get("error_description")
        ),
        "outcome": str(payload.get("outcome") or "").strip().lower(),
    }


class PaymentService:
    """Coordinates payment orders, signature verification, FOR UPDATE crediting, refunds & webhooks."""

    def __init__(self, repo: PaymentRepository, gateway: PaymentGatewayAdapter):
        self.repo = repo
        self.gateway = gateway

    def get_public_config(self) -> PaymentConfigResponse:
        gw = self.gateway.get_status()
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

    def create_order(self, user: User, payload: CreateOrderRequest) -> CreateOrderResponse:
        donation_currency = cur_helper.normalize_currency(Config.PAYMENT_CURRENCY, "INR")
        if payload.currency is not None and cur_helper.normalize_currency(payload.currency) != donation_currency:
            raise BusinessValidationError(f"Payments only accept {donation_currency} (Indian Rupees).")

        if payload.payment_method not in pg.SUPPORTED_METHOD_IDS:
            raise BusinessValidationError(
                f"Unsupported payment method '{payload.payment_method}'. Choose from: {', '.join(sorted(pg.SUPPORTED_METHOD_IDS))}."
            )

        gw = self.gateway.get_status()
        if not gw["configured"]:
            raise GatewayError(
                gw["configuration_message"],
                status_code=503,
                code="gateway_not_configured",
                extra={"missing_credentials": gw["missing_credentials"]},
            )

        if not bool(user.profile_complete) and not bool(user.is_admin):
            raise ForbiddenError(
                "Please complete your profile details in the Dashboard before making a donation.",
                code="profile_incomplete",
            )

        campaign = self.repo.get_campaign(payload.campaign_id)
        if not campaign:
            raise NotFoundError("Campaign not found.")
        if campaign.status != "approved" or not bool(campaign.is_active):
            raise BusinessValidationError("This campaign is not currently accepting donations.")
        if float(campaign.current_amount) >= float(campaign.goal_amount):
            raise BusinessValidationError("This campaign has already reached its funding goal.")

        amount = round(float(payload.amount), 2)
        receipt = f"cfp_{campaign.id}_{user.id}_{int(time.time() * 1000)}_{secrets.token_hex(2)}"[:40]
        try:
            provider_order = self.gateway.create_order(
                amount_inr=amount,
                currency=donation_currency,
                receipt=receipt,
                notes={
                    "campaign_id": str(campaign.id),
                    "user_id": str(user.id),
                    "payment_method": payload.payment_method,
                },
            )
        except pg.PaymentGatewayError as exc:
            raise GatewayError(exc.message, status_code=exc.status_code, code=exc.code) from exc

        provider_order_id = str(provider_order.get("id") or "").strip()
        expected_paise = int(round(amount * 100))
        provider_paise = _as_int(provider_order.get("amount")) or expected_paise
        provider_currency = cur_helper.normalize_currency(provider_order.get("currency"), donation_currency)
        if not provider_order_id or provider_paise != expected_paise or provider_currency != donation_currency:
            raise GatewayError("Payment gateway returned inconsistent order details.", status_code=502)

        ptx = self.repo.create_payment_transaction(
            user_id=user.id,
            campaign_id=campaign.id,
            provider=gw["provider"],
            payment_method=payload.payment_method,
            amount=Decimal(f"{amount:.2f}"),
            amount_paise=expected_paise,
            currency=donation_currency,
            receipt=receipt,
            provider_order_id=provider_order_id,
        )
        self.repo.add_audit_log(
            actor_id=user.id,
            actor_role="admin" if user.is_admin else "donor",
            action="PAYMENT_ORDER_CREATED",
            entity_type="payment_transaction",
            entity_id=ptx.id,
            details={"campaign_id": campaign.id, "amount_paise": expected_paise, "currency": donation_currency},
        )
        self.repo.commit()

        return CreateOrderResponse(
            payment_id=ptx.id,
            order_id=provider_order_id,
            amount=amount,
            amount_paise=expected_paise,
            currency=donation_currency,
            payment_method=payload.payment_method,
            status="pending",
            provider=gw["provider"],
            sandbox=bool(gw["sandbox"]),
            key_id=gw["key_id"],
            campaign_id=campaign.id,
            campaign_title=campaign.title,
            receipt=receipt,
            prefill=OrderPrefill(name=user.full_name or user.username or "", email=user.email or ""),
        )

    def simulate_sandbox(self, user: User, payload: SandboxSimulateRequest) -> dict[str, Any]:
        if not self.gateway.is_sandbox():
            raise ForbiddenError("Sandbox payment simulator is disabled.")

        order_id = payload.resolved_order_id
        if not order_id:
            raise BusinessValidationError("order_id is required.")

        ptx = self.repo.lock_payment_by_order(order_id)
        if not ptx:
            raise NotFoundError("Payment order not found.")
        if int(ptx.user_id) != int(user.id) and not bool(user.is_admin):
            raise ForbiddenError("You are not authorized to simulate this payment order.")
        if ptx.status in ("paid", "refunded", "cancelled"):
            raise ConflictError(f"Cannot simulate outcome for a {ptx.status} payment order.")

        method = pg.normalize_payment_method(payload.payment_method or ptx.payment_method)
        try:
            result = self.gateway.simulate_sandbox(
                order_id=order_id,
                payment_method=method,
                amount_paise=int(ptx.amount_paise),
                currency=ptx.currency,
                outcome=payload.outcome,
                reason=payload.reason or payload.description,
            )
        except pg.PaymentGatewayError as exc:
            raise GatewayError(exc.message, status_code=exc.status_code, code=exc.code) from exc

        self.repo.commit()
        return result

    def _record_failure_signal(
        self,
        *,
        user_id: int | None,
        entity_id: int,
        provider_event_id: str | None = None,
    ) -> tuple[int, bool]:
        if not user_id:
            return 0, False

        self.repo.add(
            FraudRiskEvent(
                entity_type="payment",
                entity_id=entity_id or user_id,
                user_id=user_id,
                event_type="payment_failure",
                risk_level="Low",
                reason_codes=fr.serialize_reason_codes(["PAYMENT_ATTEMPT_FAILED"]),
                review_status="info",
                provider_event_id=provider_event_id,
            )
        )
        self.repo.flush()

        one_hour_ago = datetime.now(timezone.utc) - timedelta(hours=1)
        failure_count = self.repo.count_recent_payment_failures(user_id, one_hour_ago)
        flagged = failure_count >= Config.FRAUD_PAYMENT_FAILURES_THRESHOLD
        if flagged:
            self.repo.add(
                FraudRiskEvent(
                    entity_type="account",
                    entity_id=user_id,
                    user_id=user_id,
                    event_type="repeated_payment_failures",
                    risk_level="Medium",
                    reason_codes=fr.serialize_reason_codes(["REPEATED_PAYMENT_FAILURES"]),
                    review_status="pending_review",
                )
            )
            for adm in self.repo.list_admins():
                self.repo.add(
                    Notification(
                        user_id=adm.id,
                        title="Risk Alert: Repeated payment failures",
                        message=(
                            f"Account #{user_id} recorded {failure_count} verified payment failures within 1 hour "
                            f"(reason: REPEATED_PAYMENT_FAILURES). Flagged for review without locking account."
                        ),
                        type="warning",
                    )
                )
            self.repo.add(
                Notification(
                    user_id=user_id,
                    title="Payment check notice",
                    message=(
                        "We noticed repeated failed payment attempts on your account. "
                        "Please verify your payment method with your provider or contact support."
                    ),
                    type="info",
                )
            )
        return failure_count, flagged

    def _mark_order_failed(
        self,
        *,
        order_id: str,
        user_id: int | None = None,
        provider_payment_id: str | None = None,
        reason: str | None = None,
        provider_event_id: str | None = None,
    ) -> tuple[int, dict[str, Any]]:
        clean_reason = pg.sanitize_failure_reason(reason) or "Payment failed with provider."
        ptx = self.repo.lock_payment_by_order(order_id)
        if not ptx:
            self.repo.rollback()
            raise NotFoundError("Payment order not found.")
        if user_id is not None and int(ptx.user_id) != int(user_id):
            self.repo.rollback()
            raise ForbiddenError("You are not authorized to update this payment order.")
        if ptx.status in ("paid", "refunded"):
            self.repo.rollback()
            raise ConflictError(f"Cannot mark a {ptx.status} payment as failed.")

        ptx.status = "failed"
        if provider_payment_id:
            ptx.provider_payment_id = provider_payment_id
        ptx.failure_reason = clean_reason
        self.repo.flush()

        failure_count, flagged = self._record_failure_signal(
            user_id=ptx.user_id,
            entity_id=ptx.id,
            provider_event_id=provider_event_id,
        )
        self.repo.commit()
        return 200, {
            "order_id": order_id,
            "status": "failed",
            "failure_reason": clean_reason,
            "failure_count_1h": failure_count,
            "flagged_for_review": flagged,
        }

    def finalize_verified_payment(
        self,
        *,
        order_id: str,
        provider_payment_id: str,
        payment_method: str | None = None,
        verified_amount_paise: int | None = None,
        verified_currency: str | None = None,
        expected_user_id: int | None = None,
        expected_campaign_id: int | None = None,
    ) -> tuple[int, dict[str, Any]]:
        now = datetime.now(timezone.utc)
        ptx = self.repo.lock_payment_by_order(order_id)
        if not ptx:
            self.repo.rollback()
            raise NotFoundError("Payment order not found.")

        if expected_user_id is not None and int(ptx.user_id) != int(expected_user_id):
            self.repo.rollback()
            raise ForbiddenError("You are not authorized to verify this payment order.")
        if expected_campaign_id is not None and int(ptx.campaign_id) != int(expected_campaign_id):
            self.repo.rollback()
            raise BusinessValidationError("Payment order does not belong to this campaign.")
        if ptx.status == "refunded":
            self.repo.rollback()
            raise ConflictError("This payment has already been refunded.")
        if ptx.status == "cancelled":
            self.repo.rollback()
            raise ConflictError("This payment order was cancelled and cannot be settled.")

        # Idempotent return when checkout callback AND webhook both arrive
        if ptx.status == "paid" and ptx.donation_id:
            existing_don = self.repo.get_donation(ptx.donation_id)
            camp_row = self.repo.get_campaign(ptx.campaign_id)
            self.repo.commit()
            tx_hash = (existing_don.tx_hash if existing_don else "") or ""
            camp_cur = cur_helper.normalize_currency(
                camp_row.currency if camp_row else None, Config.DEFAULT_CURRENCY
            )
            don_cur = cur_helper.normalize_currency(ptx.currency, Config.DEFAULT_CURRENCY)
            amt = float(ptx.amount)
            reasons = fr.parse_reason_codes(existing_don.risk_reasons if existing_don else None)
            is_sus = bool(existing_don.is_suspicious) if existing_don else False
            camp_curr_amt = float(camp_row.current_amount) if camp_row else 0.0
            camp_goal_amt = float(camp_row.goal_amount) if camp_row else 0.0
            return 200, {
                "already_verified": True,
                "message": (
                    "Your donation has been received and queued for standard verification review."
                    if is_sus
                    else "Donation accepted."
                ),
                "payment_id": ptx.id,
                "order_id": order_id,
                "provider_payment_id": ptx.provider_payment_id or provider_payment_id,
                "payment_method": ptx.payment_method or payment_method or "upi",
                "payment_status": "paid",
                "donation_id": ptx.donation_id,
                "amount": amt,
                "currency": don_cur,
                "amount_inr": cur_helper.to_inr(amt, don_cur),
                "is_suspicious": is_sus,
                "anomaly_score": float(existing_don.anomaly_score or 0.0) if existing_don else 0.0,
                "risk_level": (existing_don.risk_level if existing_don else "Low") or "Low",
                "reason_codes": reasons,
                "review_status": (existing_don.review_status if existing_don else "none") or "none",
                "blockchain": {
                    "success": bool(tx_hash),
                    "tx_hash": tx_hash,
                    "error": None if tx_hash else "Recorded previously",
                    "etherscan_url": f"{Config.ETHERSCAN_BASE_URL}{tx_hash}" if tx_hash else None,
                },
                "campaign_currency": camp_cur,
                "campaign_current_amount": camp_curr_amt,
                "campaign_current_amount_inr": cur_helper.to_inr(camp_curr_amt, camp_cur),
                "goal_reached": camp_goal_amt > 0 and camp_curr_amt >= camp_goal_amt,
            }

        donation_currency = cur_helper.normalize_currency(ptx.currency, Config.PAYMENT_CURRENCY)
        if verified_currency is not None and cur_helper.normalize_currency(verified_currency) != donation_currency:
            self.repo.rollback()
            raise BusinessValidationError(f"Payment currency mismatch; expected {donation_currency}.")
        if verified_amount_paise is not None and int(verified_amount_paise) != int(ptx.amount_paise):
            self.repo.rollback()
            raise BusinessValidationError("Payment amount mismatch against server order.")

        user_id = int(ptx.user_id)
        campaign_id = int(ptx.campaign_id)
        amount = float(ptx.amount)
        method = pg.normalize_payment_method(payment_method or ptx.payment_method)
        if method not in pg.SUPPORTED_METHOD_IDS:
            method = pg.normalize_payment_method(ptx.payment_method)

        donor = self.repo.get_user(user_id)
        if not donor:
            self.repo.rollback()
            raise NotFoundError("Donor account not found.")

        campaign = self.repo.get_campaign(campaign_id, for_update=True)
        if not campaign:
            self.repo.rollback()
            raise NotFoundError("Campaign not found.")
        if campaign.status != "approved" or not bool(campaign.is_active):
            self.repo.rollback()
            raise BusinessValidationError("This campaign is not currently accepting donations.")
        if float(campaign.current_amount) >= float(campaign.goal_amount):
            self.repo.rollback()
            raise BusinessValidationError("This campaign has already reached its funding goal.")

        campaign_title = campaign.title
        campaign_currency = cur_helper.normalize_currency(campaign.currency, Config.DEFAULT_CURRENCY)
        credit_amount = Decimal(f"{cur_helper.convert_amount(amount, donation_currency, campaign_currency):.2f}")

        signals = self.repo.collect_donation_signals(user_id, campaign_id, now)
        ml_amount_usd = cur_helper.to_usd(amount, donation_currency)
        ml_suspicious, anomaly_score = detector.predict(ml_amount_usd, signals["frequency_1h"], now.hour)
        risk = fr.assess_donation_risk(
            amount=amount,
            currency=donation_currency,
            frequency_1h=signals["frequency_1h"],
            ml_is_suspicious=ml_suspicious,
            ml_score=anomaly_score,
            payment_failures_1h=signals["payment_failures_1h"],
            account_changes_30m=signals["account_changes_30m"],
            campaign_changes_1h=signals["campaign_changes_1h"],
            verified_dispute_count=signals["verified_dispute_count"],
            campaign_avg_amount=signals["campaign_avg_amount"],
            campaign_avg_currency="INR",
            campaign_donation_count=signals["campaign_donation_count"],
            now=now,
        )
        is_suspicious = bool(risk["is_suspicious"])
        risk_level = risk["risk_level"]
        reason_codes = list(risk["reason_codes"])
        reasons_json = fr.serialize_reason_codes(reason_codes)

        donation = Donation(
            amount=Decimal(f"{amount:.2f}"),
            currency=donation_currency,
            campaign_id=campaign_id,
            donor_id=user_id,
            payment_method=method,
            payment_status="paid",
            provider_order_id=order_id,
            provider_payment_id=provider_payment_id,
            is_suspicious=is_suspicious,
            anomaly_score=float(anomaly_score),
            risk_level=risk_level,
            risk_reasons=reasons_json,
            review_status=risk["review_status"],
            tx_hash="",
        )
        self.repo.add(donation)
        self.repo.flush()

        ptx.status = "paid"
        ptx.donation_id = donation.id
        ptx.provider_payment_id = provider_payment_id
        ptx.payment_method = method
        ptx.failure_reason = None
        ptx.verified_at = now

        # Persist versioned, uncalibrated RiskAssessment entry beside optional alert event
        self.repo.add(
            RiskAssessment(
                entity_type="donation",
                entity_id=donation.id,
                model_version="isolation-forest-v1",
                raw_anomaly_score=float(anomaly_score),
                risk_band=risk_level,
                is_calibrated=False,
                reason_codes=reason_codes,
                graph_metrics={"frequency_1h": signals["frequency_1h"]},
            )
        )
        if is_suspicious:
            self.repo.add(
                FraudRiskEvent(
                    entity_type="donation",
                    entity_id=donation.id,
                    user_id=user_id,
                    event_type="donation_risk",
                    risk_score=float(anomaly_score),
                    risk_level=risk_level,
                    reason_codes=reasons_json,
                    review_status="pending_review",
                )
            )

        campaign.current_amount = Decimal(str(campaign.current_amount)) + credit_amount
        goal_reached = float(campaign.current_amount) >= float(campaign.goal_amount)

        formatted_amount = cur_helper.format_inr(amount)
        goal_inr_formatted = cur_helper.format_inr(
            cur_helper.to_inr(float(campaign.goal_amount), campaign_currency)
        )

        self.repo.add(
            Notification(
                user_id=user_id,
                title="Donation confirmed" if not is_suspicious else "Donation received — under review",
                message=(
                    f"Your {formatted_amount} ({method.upper()}) donation to \"{campaign_title}\" was verified"
                    + (
                        " and queued for routine verification review. No action is needed from you."
                        if is_suspicious
                        else "."
                    )
                ),
                type="info" if is_suspicious else "success",
            )
        )
        if int(campaign.creator_id) != user_id:
            self.repo.add(
                Notification(
                    user_id=campaign.creator_id,
                    title="New donation received" if not is_suspicious else "Donation queued for routine review",
                    message=(
                        f"Your campaign \"{campaign_title}\" received a verified {formatted_amount} ({method.upper()}) donation"
                        + (" (queued for standard admin review)." if is_suspicious else ".")
                    ),
                    type="warning" if is_suspicious else "info",
                )
            )
        if goal_reached:
            self.repo.add(
                Notification(
                    user_id=campaign.creator_id,
                    title="Funding goal reached!",
                    message=(
                        f"Congratulations! Your campaign \"{campaign_title}\" has reached its "
                        f"{goal_inr_formatted} goal and automatically closed to new donations."
                    ),
                    type="success",
                )
            )
        if is_suspicious:
            reasons_summary = ", ".join(reason_codes)
            for adm in self.repo.list_admins():
                if int(adm.id) == user_id and user_id == int(campaign.creator_id):
                    continue
                self.repo.add(
                    Notification(
                        user_id=adm.id,
                        title=f"Fraud Alert ({risk_level} Risk): Donation review needed",
                        message=(
                            f"Donation #{donation.id} ({formatted_amount} via {method.upper()}) by "
                            f"{donor.username} to \"{campaign_title}\" "
                            f"was flagged for review at {risk['flagged_at']} "
                            f"(reasons: {reasons_summary}; score: {anomaly_score:.3f})."
                        ),
                        type="warning",
                    )
                )

        self.repo.add_audit_log(
            actor_id=user_id,
            actor_role="admin" if donor.is_admin else "donor",
            action="PAYMENT_VERIFIED_AND_CREDITED",
            entity_type="donation",
            entity_id=donation.id,
            details={"campaign_id": campaign_id, "amount_inr": cur_helper.to_inr(amount, donation_currency), "risk_level": risk_level},
        )
        self.repo.commit()

        # Submit non-blocking blockchain hash record cleanly after core financial commit
        try:
            bc_result = blockchain.store_donation(
                donation_id=donation.id,
                campaign_title=campaign_title,
                amount=amount,
                anomaly_score=anomaly_score,
                is_suspicious=is_suspicious,
            )
        except Exception:
            bc_result = {"success": False, "tx_hash": None, "error": "Blockchain RPC unavailable"}

        tx_hash = ""
        if isinstance(bc_result, dict) and bc_result.get("success") and bc_result.get("tx_hash"):
            tx_hash = str(bc_result["tx_hash"])
            donation.tx_hash = tx_hash
            self.repo.record_blockchain_submission(
                donation_id=donation.id,
                campaign_id=campaign_id,
                contract_address=Config.CONTRACT_ADDRESS,
                tx_hash=tx_hash,
            )
            self.repo.commit()

        curr_camp_amt = float(campaign.current_amount)
        return 201, {
            "already_verified": False,
            "message": (
                "Your donation has been received and queued for standard verification review."
                if is_suspicious
                else "Donation verified and accepted."
            ),
            "payment_id": ptx.id,
            "order_id": order_id,
            "provider_payment_id": provider_payment_id,
            "payment_method": method,
            "payment_status": "paid",
            "donation_id": donation.id,
            "amount": amount,
            "currency": donation_currency,
            "amount_inr": cur_helper.to_inr(amount, donation_currency),
            "is_suspicious": is_suspicious,
            "anomaly_score": float(anomaly_score),
            "risk_level": risk_level,
            "reason_codes": reason_codes,
            "review_status": risk["review_status"],
            "flagged_at": risk["flagged_at"],
            "false_positive_mitigated": bool(risk["false_positive_mitigated"]),
            "blockchain": {
                "success": bool(bc_result.get("success", False)) if isinstance(bc_result, dict) else False,
                "tx_hash": tx_hash,
                "error": bc_result.get("error") if isinstance(bc_result, dict) else None,
                "etherscan_url": f"{Config.ETHERSCAN_BASE_URL}{tx_hash}" if tx_hash else None,
            },
            "campaign_currency": campaign_currency,
            "campaign_current_amount": curr_camp_amt,
            "campaign_current_amount_inr": cur_helper.to_inr(curr_camp_amt, campaign_currency),
            "goal_reached": goal_reached,
        }

    def verify_and_finalize_order(
        self,
        *,
        order_id: str,
        payment_id: str,
        signature: str,
        expected_user_id: int | None = None,
        expected_campaign_id: int | None = None,
        payment_method: str | None = None,
    ) -> tuple[int, dict[str, Any]]:
        if not self.gateway.is_sandbox() and (
            str(order_id or "").startswith("sbx_") or str(payment_id or "").startswith("sbx_")
        ):
            raise BusinessValidationError(
                "Sandbox payment identifiers cannot be verified outside sandbox mode.",
                code="sandbox_id_rejected_in_live_mode",
                extra={"verified": False},
            )
        ok, err_msg, code = self.gateway.verify_checkout_signature(order_id, payment_id, signature)
        if not ok:
            raise AppError(
                err_msg or "Invalid payment signature.",
                status_code=code,
                code="invalid_signature",
                extra={"verified": False},
            )

        verified_method = payment_method
        verified_amount_paise = None
        verified_currency = None

        if self.gateway.is_sandbox() or Config.RAZORPAY_VERIFY_PROVIDER_API:
            try:
                provider_payment = self.gateway.fetch_payment(payment_id)
            except pg.PaymentGatewayError as exc:
                raise GatewayError(exc.message, status_code=exc.status_code, code=exc.code) from exc

            p_order_id = str(provider_payment.get("order_id") or "").strip()
            if p_order_id and p_order_id != order_id:
                raise BusinessValidationError("Provider payment does not match order ID.", extra={"verified": False})

            p_status = str(provider_payment.get("status") or "").strip().lower()
            p_currency = cur_helper.normalize_currency(provider_payment.get("currency"), Config.PAYMENT_CURRENCY)
            p_amount = _as_int(provider_payment.get("amount"))

            if p_currency != Config.PAYMENT_CURRENCY:
                raise BusinessValidationError(
                    f"Unsupported payment currency '{p_currency}'. Expected {Config.PAYMENT_CURRENCY}."
                )

            if p_status == "failed":
                _, fail_body = self._mark_order_failed(
                    order_id=order_id,
                    user_id=expected_user_id,
                    provider_payment_id=payment_id,
                    reason=provider_payment.get("error_description") or provider_payment.get("error_reason"),
                )
                return 402, {
                    "error": fail_body.get("failure_reason") or "Payment failed with provider.",
                    "status": "failed",
                    "verified": False,
                }

            if p_status in ("created", "pending"):
                return 202, {
                    "verified": False,
                    "status": "pending",
                    "order_id": order_id,
                    "message": (
                        "Payment is still pending confirmation from your bank or UPI app. "
                        "It will be credited automatically once settled."
                    ),
                }

            if p_status == "authorized":
                if p_amount is None:
                    raise BusinessValidationError("Authorized payment amount missing.")
                try:
                    captured = self.gateway.capture_payment(payment_id, p_amount, p_currency)
                    p_status = str(captured.get("status") or "captured").strip().lower()
                except pg.PaymentGatewayError as exc:
                    raise GatewayError(exc.message, status_code=exc.status_code, code=exc.code) from exc

            if p_status != "captured":
                raise BusinessValidationError(f"Payment status '{p_status}' cannot be completed.")

            verified_method = provider_payment.get("method") or verified_method
            verified_amount_paise = p_amount
            verified_currency = p_currency

        return self.finalize_verified_payment(
            order_id=order_id,
            provider_payment_id=payment_id,
            payment_method=verified_method,
            verified_amount_paise=verified_amount_paise,
            verified_currency=verified_currency,
            expected_user_id=expected_user_id,
            expected_campaign_id=expected_campaign_id,
        )

    def cancel_payment(self, user: User, payload: CancelPaymentRequest) -> dict[str, Any]:
        order_id = payload.resolved_order_id
        if not order_id:
            raise BusinessValidationError("order_id is required.")

        ptx = self.repo.lock_payment_by_order(order_id)
        if not ptx:
            self.repo.rollback()
            raise NotFoundError("Payment order not found.")
        if int(ptx.user_id) != int(user.id):
            self.repo.rollback()
            raise ForbiddenError("You are not authorized to cancel this payment order.")
        if ptx.status in ("paid", "refunded"):
            self.repo.rollback()
            raise ConflictError(f"Cannot cancel a {ptx.status} payment.")
        if ptx.status == "cancelled":
            self.repo.commit()
            return {
                "order_id": order_id,
                "status": "cancelled",
                "message": "Payment was already cancelled. No amount was charged.",
            }

        ptx.status = "cancelled"
        ptx.failure_reason = "Checkout cancelled by user"
        self.repo.commit()
        return {
            "order_id": order_id,
            "status": "cancelled",
            "message": "Payment cancelled before completion. No amount was charged.",
        }

    def report_failure(self, user: User, payload: FailurePaymentRequest) -> tuple[int, dict[str, Any]]:
        order_id = payload.resolved_order_id
        if not order_id:
            raise BusinessValidationError("order_id is required.")
        return self._mark_order_failed(
            order_id=order_id,
            user_id=user.id,
            provider_payment_id=payload.resolved_payment_id,
            reason=payload.resolved_reason,
        )

    def sync_pending_payment(self, user: User, payment_id: int) -> tuple[int, dict[str, Any]]:
        ptx = self.repo.lock_payment_by_id(payment_id)
        if not ptx:
            raise NotFoundError("Payment record not found.")
        if int(ptx.user_id) != int(user.id) and not bool(user.is_admin):
            raise ForbiddenError("Not authorized.")
        if ptx.status != "pending":
            return 200, {"payment_id": payment_id, "order_id": ptx.provider_order_id, "status": ptx.status}

        try:
            items_resp = self.gateway.fetch_order_payments(ptx.provider_order_id)
        except pg.PaymentGatewayError as exc:
            raise GatewayError(exc.message, status_code=exc.status_code, code=exc.code) from exc

        items = items_resp.get("items") or []
        captured = next((p for p in items if str(p.get("status") or "").lower() in ("captured", "authorized")), None)
        if captured:
            pid = str(captured.get("id") or "").strip()
            p_status = str(captured.get("status") or "").lower()
            p_amt = _as_int(captured.get("amount")) or int(ptx.amount_paise)
            p_cur = cur_helper.normalize_currency(captured.get("currency"), Config.PAYMENT_CURRENCY)
            if p_status == "authorized":
                self.gateway.capture_payment(pid, p_amt, p_cur)
            return self.finalize_verified_payment(
                order_id=ptx.provider_order_id,
                provider_payment_id=pid,
                payment_method=captured.get("method"),
                verified_amount_paise=p_amt,
                verified_currency=p_cur,
            )

        failed = next((p for p in items if str(p.get("status") or "").lower() == "failed"), None)
        if failed:
            return self._mark_order_failed(
                order_id=ptx.provider_order_id,
                provider_payment_id=failed.get("id"),
                reason=failed.get("error_description") or failed.get("error_reason"),
            )

        return 202, {
            "payment_id": payment_id,
            "order_id": ptx.provider_order_id,
            "status": "pending",
            "message": "Payment is still awaiting confirmation from the provider.",
        }

    def process_payment_refund(
        self,
        *,
        provider_payment_id: str | None = None,
        payment_tx_id: int | None = None,
        refund_id: str | None = None,
        refund_reason: str | None = None,
        actor_id: int | None = None,
    ) -> tuple[int, dict[str, Any]]:
        clean_reason = pg.sanitize_failure_reason(refund_reason) or "Refunded via payment provider"
        if payment_tx_id is not None:
            ptx = self.repo.lock_payment_by_id(payment_tx_id)
        else:
            ptx = self.repo.lock_payment_by_provider_payment_id(provider_payment_id or "")
        if not ptx:
            self.repo.rollback()
            raise NotFoundError("Referenced payment transaction not found.")

        if ptx.status == "refunded":
            self.repo.commit()
            return 200, {
                "refunded": True,
                "duplicate": True,
                "payment_id": ptx.id,
                "donation_id": ptx.donation_id,
                "refund_id": ptx.provider_refund_id or refund_id,
                "status": "refunded",
                "deducted_amount": 0.0,
            }
        if ptx.status != "paid":
            self.repo.rollback()
            raise ConflictError(f"Only paid transactions can be refunded (current status: {ptx.status}).")

        campaign = self.repo.get_campaign(ptx.campaign_id, for_update=True)
        donation_id = ptx.donation_id
        credit_to_deduct = 0.0
        don_currency = cur_helper.normalize_currency(ptx.currency, Config.DEFAULT_CURRENCY)
        don_amount = float(ptx.amount)

        if donation_id:
            don = self.repo.lock_donation(donation_id)
            if don:
                don_currency = cur_helper.normalize_currency(don.currency, don_currency)
                don_amount = float(don.amount)
                don.payment_status = "refunded"

        if campaign:
            camp_currency = cur_helper.normalize_currency(campaign.currency, Config.DEFAULT_CURRENCY)
            credit_to_deduct = cur_helper.convert_amount(don_amount, don_currency, camp_currency)
            new_balance = max(Decimal("0.00"), Decimal(str(campaign.current_amount)) - Decimal(f"{credit_to_deduct:.2f}"))
            campaign.current_amount = new_balance

        ptx.status = "refunded"
        if refund_id:
            ptx.provider_refund_id = refund_id
        ptx.failure_reason = clean_reason

        amt_formatted = cur_helper.format_inr(cur_helper.to_inr(don_amount, don_currency))
        camp_title = campaign.title if campaign else "Campaign"
        self.repo.add(
            Notification(
                user_id=ptx.user_id,
                title="Donation refunded",
                message=(
                    f"Your {amt_formatted} donation to \"{camp_title}\" "
                    "has been refunded and removed from campaign totals."
                ),
                type="info",
            )
        )
        if campaign and int(campaign.creator_id) != int(ptx.user_id):
            self.repo.add(
                Notification(
                    user_id=campaign.creator_id,
                    title="Donation refunded",
                    message=(
                        f"A {amt_formatted} donation to \"{campaign.title}\" was refunded "
                        "and deducted from the campaign balance."
                    ),
                    type="warning",
                )
            )
        self.repo.add_audit_log(
            actor_id=actor_id,
            actor_role="admin" if actor_id else "webhook",
            action="ADMIN_REFUND_PROCESSED" if actor_id else "WEBHOOK_REFUND_PROCESSED",
            entity_type="payment_transaction",
            entity_id=ptx.id,
            details={"donation_id": donation_id, "deducted_amount": credit_to_deduct, "refund_id": refund_id},
        )
        self.repo.commit()
        return 200, {
            "refunded": True,
            "duplicate": False,
            "payment_id": ptx.id,
            "donation_id": donation_id,
            "refund_id": refund_id,
            "status": "refunded",
            "deducted_amount": credit_to_deduct,
        }

    def admin_refund_payment(self, admin_user: User, payment_id: int, reason: str) -> RefundResponse:
        ptx = self.repo.lock_payment_by_id(payment_id)
        if not ptx:
            raise NotFoundError("Payment transaction not found.")
        if ptx.status == "refunded":
            return RefundResponse(
                refunded=True,
                duplicate=True,
                payment_id=ptx.id,
                donation_id=ptx.donation_id,
                refund_id=ptx.provider_refund_id,
                status="refunded",
                deducted_amount=0.0,
            )
        if ptx.status != "paid":
            raise ConflictError(f"Only paid transactions can be refunded (current status: {ptx.status}).")

        provider_resp = None
        refund_id = None
        if ptx.provider_payment_id:
            try:
                provider_resp = self.gateway.refund_payment(
                    ptx.provider_payment_id,
                    int(ptx.amount_paise),
                    notes={"reason": reason[:200], "admin_id": str(admin_user.id)},
                )
                refund_id = provider_resp.get("id")
            except pg.PaymentGatewayError as exc:
                raise GatewayError(exc.message, status_code=exc.status_code, code=exc.code) from exc

        _, body = self.process_payment_refund(
            payment_tx_id=payment_id,
            refund_id=refund_id,
            refund_reason=reason,
            actor_id=admin_user.id,
        )
        return RefundResponse(**body, provider_response=provider_resp)

    def handle_webhook(
        self,
        *,
        raw_body: bytes,
        razorpay_signature: str | None,
        custom_signature: str | None,
    ) -> tuple[int, dict[str, Any]]:
        if razorpay_signature is not None:
            ok, err_msg, code = pg.verify_razorpay_webhook_signature(raw_body, razorpay_signature)
        elif custom_signature is not None:
            ok, err_msg, code = fr.verify_webhook_signature(raw_body, custom_signature)
        else:
            raise AppError("Missing payment-provider signature.", status_code=401, code="unauthorized")

        if not ok:
            raise AppError(err_msg or "Invalid webhook signature.", status_code=code, code="invalid_signature")

        try:
            raw_json = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise BusinessValidationError("Invalid JSON webhook payload.") from exc

        evt = extract_safe_webhook_fields(raw_json)
        event_id = evt.get("event_id")
        event_type = evt.get("event_type")
        if not event_id or not event_type:
            raise BusinessValidationError("Webhook event_id and event_type are required.")

        evt_currency = evt.get("currency") or Config.PAYMENT_CURRENCY
        if evt_currency not in cur_helper.SUPPORTED_CURRENCIES:
            raise BusinessValidationError(
                f"Unsupported payment currency '{evt_currency}'. Expected {Config.PAYMENT_CURRENCY}."
            )

        if self.repo.has_webhook_event(event_id):
            return 200, {"received": True, "duplicate": True, "event_id": event_id}

        user_id = _as_int(evt.get("user_id"))
        donation_id = _as_int(evt.get("donation_id"))
        provider_order_id = evt.get("provider_order_id")
        provider_payment_id = evt.get("provider_payment_id")

        if event_type in ("payment.captured", "payment.authorized", "order.paid"):
            if not provider_order_id or not provider_payment_id:
                raise BusinessValidationError("order_id and payment_id are required for capture events.")
            if event_type == "payment.authorized" and evt.get("amount_paise") is not None:
                try:
                    self.gateway.capture_payment(provider_payment_id, int(evt["amount_paise"]), evt_currency)
                except pg.PaymentGatewayError as exc:
                    raise GatewayError(exc.message, status_code=exc.status_code, code=exc.code) from exc

            code, body = self.finalize_verified_payment(
                order_id=provider_order_id,
                provider_payment_id=provider_payment_id,
                payment_method=evt.get("payment_method"),
                verified_amount_paise=evt.get("amount_paise"),
                verified_currency=evt_currency,
            )
            self.repo.add(
                FraudRiskEvent(
                    entity_type="payment",
                    entity_id=body.get("payment_id") or 0,
                    user_id=user_id,
                    event_type="payment_verified",
                    risk_level="Low",
                    reason_codes=fr.serialize_reason_codes([event_type.upper().replace(".", "_")]),
                    review_status="info",
                    provider_event_id=event_id,
                )
            )
            self.repo.commit()
            return (200 if code in (200, 201) else code), {
                "received": True,
                "verified": True,
                "event_type": event_type,
                "currency": evt_currency,
                "payment_currency": Config.PAYMENT_CURRENCY,
                "payment_result": body,
            }

        if event_type == "payment.failed":
            if provider_order_id:
                try:
                    _, fail_res = self._mark_order_failed(
                        order_id=provider_order_id,
                        provider_payment_id=provider_payment_id,
                        reason=evt.get("failure_reason"),
                        provider_event_id=event_id,
                    )
                    return 200, {
                        "received": True,
                        "verified": True,
                        "event_type": event_type,
                        "currency": evt_currency,
                        "payment_currency": Config.PAYMENT_CURRENCY,
                        "order_id": provider_order_id,
                        "status": "failed",
                        "failure_count_1h": fail_res["failure_count_1h"],
                        "flagged_for_review": fail_res["flagged_for_review"],
                        "reason_codes": (
                            ["REPEATED_PAYMENT_FAILURES"] if fail_res["flagged_for_review"] else ["PAYMENT_ATTEMPT_FAILED"]
                        ),
                    }
                except NotFoundError:
                    pass

            if not user_id:
                raise BusinessValidationError("user_id is required for payment.failed events.")
            failure_count, flagged = self._record_failure_signal(
                user_id=user_id,
                entity_id=donation_id or user_id,
                provider_event_id=event_id,
            )
            self.repo.commit()
            return 200, {
                "received": True,
                "verified": True,
                "event_type": event_type,
                "currency": evt_currency,
                "payment_currency": Config.PAYMENT_CURRENCY,
                "failure_count_1h": failure_count,
                "flagged_for_review": flagged,
                "reason_codes": ["REPEATED_PAYMENT_FAILURES"] if flagged else ["PAYMENT_ATTEMPT_FAILED"],
            }

        if event_type in ("refund.created", "refund.processed"):
            if not provider_payment_id:
                raise BusinessValidationError("payment_id is required for refund events.")
            _, ref_res = self.process_payment_refund(
                provider_payment_id=provider_payment_id,
                refund_id=evt.get("provider_refund_id"),
                refund_reason=evt.get("failure_reason") or "Refunded via Razorpay webhook",
            )
            self.repo.add(
                FraudRiskEvent(
                    entity_type="payment",
                    entity_id=ref_res.get("payment_id") or 0,
                    user_id=user_id,
                    event_type="refund_processed",
                    risk_level="Low",
                    reason_codes=fr.serialize_reason_codes(["PAYMENT_REFUNDED"]),
                    review_status="info",
                    provider_event_id=event_id,
                )
            )
            self.repo.commit()
            return 200, {
                "received": True,
                "verified": True,
                "event_type": event_type,
                "currency": evt_currency,
                "payment_currency": Config.PAYMENT_CURRENCY,
                **ref_res,
            }

        if event_type in ("charge.dispute.created", "payment.dispute.created"):
            if not donation_id and provider_payment_id:
                don_match = self.repo.find_donation_by_provider_payment_id(provider_payment_id)
                if don_match:
                    donation_id = don_match.id
            if not donation_id:
                raise BusinessValidationError("donation_id is required for verified dispute events.")

            donation = self.repo.lock_donation(donation_id)
            if not donation:
                raise NotFoundError("Referenced donation not found.")

            donor_id = user_id or donation.donor_id
            reasons = fr.parse_reason_codes(donation.risk_reasons)
            if "VERIFIED_PAYMENT_DISPUTE" not in reasons:
                reasons.append("VERIFIED_PAYMENT_DISPUTE")
            reasons_json = fr.serialize_reason_codes(reasons)

            donation.is_suspicious = True
            donation.risk_level = "High"
            donation.risk_reasons = reasons_json
            donation.review_status = "pending_review"

            self.repo.add(
                FraudRiskEvent(
                    entity_type="donation",
                    entity_id=donation_id,
                    user_id=donor_id,
                    event_type="payment_dispute",
                    risk_level="High",
                    reason_codes=fr.serialize_reason_codes(["VERIFIED_PAYMENT_DISPUTE"]),
                    review_status="pending_review",
                    provider_event_id=event_id,
                )
            )
            for adm in self.repo.list_admins():
                self.repo.add(
                    Notification(
                        user_id=adm.id,
                        title="Fraud Alert (High Risk): Verified payment dispute",
                        message=(
                            f"Verified payment-provider dispute on Donation #{donation_id} "
                            "(reason: VERIFIED_PAYMENT_DISPUTE). Queued for administrator review."
                        ),
                        type="warning",
                    )
                )
            self.repo.add(
                Notification(
                    user_id=donor_id,
                    title="Donation under review",
                    message=(
                        f"A verified payment dispute was reported for Donation #{donation_id}. "
                        "Our team is reviewing it; contact support if this was unexpected."
                    ),
                    type="warning",
                )
            )
            self.repo.commit()
            donation_currency = cur_helper.normalize_currency(donation.currency, evt_currency)
            return 200, {
                "received": True,
                "verified": True,
                "event_type": event_type,
                "donation_id": donation_id,
                "currency": donation_currency,
                "payment_currency": Config.PAYMENT_CURRENCY,
                "flagged_for_review": True,
                "reason_codes": reasons,
            }

        if event_type in ("charge.dispute.closed", "payment.dispute.closed"):
            outcome = (evt.get("outcome") or "RESOLVED").upper()
            self.repo.add(
                FraudRiskEvent(
                    entity_type="donation" if donation_id else "payment",
                    entity_id=donation_id or (user_id or 0),
                    user_id=user_id,
                    event_type="dispute_closed",
                    risk_level="Low",
                    reason_codes=fr.serialize_reason_codes([f"DISPUTE_CLOSED_{outcome}"]),
                    review_status="info",
                    provider_event_id=event_id,
                )
            )
            self.repo.commit()
            return 200, {"received": True, "verified": True, "event_type": event_type}

        return 200, {"received": True, "verified": True, "ignored_event_type": event_type}

    def list_my_payments(self, user: User) -> list[PaymentTransactionRead]:
        rows = self.repo.list_payments_by_user(user.id)
        out: list[PaymentTransactionRead] = []
        for ptx, camp_title in rows:
            cur = cur_helper.normalize_currency(ptx.currency, Config.PAYMENT_CURRENCY)
            amt = float(ptx.amount or 0)
            out.append(
                PaymentTransactionRead(
                    id=ptx.id,
                    user_id=ptx.user_id,
                    campaign_id=ptx.campaign_id,
                    campaign_title=camp_title,
                    donation_id=ptx.donation_id,
                    provider=ptx.provider,
                    payment_method=ptx.payment_method,
                    amount=amt,
                    amount_inr=cur_helper.to_inr(amt, cur),
                    amount_paise=int(ptx.amount_paise),
                    currency=cur,
                    receipt=ptx.receipt,
                    provider_order_id=ptx.provider_order_id,
                    provider_payment_id=ptx.provider_payment_id,
                    provider_refund_id=ptx.provider_refund_id,
                    status=ptx.status,
                    failure_reason=ptx.failure_reason,
                    created_at=ptx.created_at,
                    verified_at=ptx.verified_at,
                )
            )
        return out

    def list_my_donations(self, user: User) -> list[DonationHistoryItem]:
        rows = self.repo.list_donations_by_user(user.id)
        out: list[DonationHistoryItem] = []
        for don, camp_title in rows:
            cur = cur_helper.normalize_currency(don.currency, Config.DEFAULT_CURRENCY)
            amt = float(don.amount or 0)
            out.append(
                DonationHistoryItem(
                    id=don.id,
                    campaign_id=don.campaign_id,
                    campaign_title=camp_title,
                    amount=amt,
                    currency=cur,
                    amount_inr=cur_helper.to_inr(amt, cur),
                    payment_method=don.payment_method or "legacy",
                    payment_status=don.payment_status or "paid",
                    is_suspicious=bool(don.is_suspicious),
                    anomaly_score=don.anomaly_score,
                    risk_level=don.risk_level or "Low",
                    reason_codes=fr.parse_reason_codes(don.risk_reasons),
                    review_status=don.review_status or "none",
                    tx_hash=don.tx_hash or "",
                    donated_at=don.donated_at,
                )
            )
        return out

    def get_my_stats(self, user: User) -> list[DonationStatPoint]:
        donations = self.repo.list_paid_donations_for_stats(user.id)
        out: list[DonationStatPoint] = []
        for don in donations:
            cur = cur_helper.normalize_currency(don.currency, Config.DEFAULT_CURRENCY)
            amt = float(don.amount or 0)
            date_str = don.donated_at.strftime("%Y-%m-%d") if don.donated_at else ""
            out.append(
                DonationStatPoint(
                    amount=cur_helper.to_inr(amt, cur),
                    original_amount=amt,
                    currency=cur,
                    date=date_str,
                    suspicious=bool(don.is_suspicious),
                    tx_hash=don.tx_hash or "",
                )
            )
        return out
