"""SQLAlchemy ORM repository for payment orders, row locking, risk signals, and donations."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from config import Config

from ..db.models import (
    AuditLog,
    BlockchainRecord,
    Campaign,
    Donation,
    FraudRiskEvent,
    Notification,
    PaymentTransaction,
    RiskAssessment,
    User,
)


class PaymentRepository:
    """Transactional data access for orders, donations, fraud signals, and refunds."""

    def __init__(self, db: Session):
        self.db = db

    def get_user(self, user_id: int) -> User | None:
        return self.db.get(User, user_id)

    def list_admins(self) -> list[User]:
        return list(self.db.scalars(select(User).where(User.is_admin.is_(True))))

    def get_campaign(self, campaign_id: int, *, for_update: bool = False) -> Campaign | None:
        stmt = select(Campaign).where(Campaign.id == campaign_id)
        if for_update:
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def lock_payment_by_order(self, order_id: str) -> PaymentTransaction | None:
        return self.db.scalar(
            select(PaymentTransaction)
            .where(PaymentTransaction.provider_order_id == order_id)
            .with_for_update()
        )

    def lock_payment_by_id(self, payment_tx_id: int) -> PaymentTransaction | None:
        return self.db.scalar(
            select(PaymentTransaction)
            .where(PaymentTransaction.id == payment_tx_id)
            .with_for_update()
        )

    def lock_payment_by_provider_payment_id(self, provider_payment_id: str) -> PaymentTransaction | None:
        return self.db.scalar(
            select(PaymentTransaction)
            .where(PaymentTransaction.provider_payment_id == provider_payment_id)
            .with_for_update()
        )

    def lock_donation(self, donation_id: int) -> Donation | None:
        return self.db.scalar(select(Donation).where(Donation.id == donation_id).with_for_update())

    def get_donation(self, donation_id: int) -> Donation | None:
        return self.db.get(Donation, donation_id)

    def find_donation_by_provider_payment_id(self, provider_payment_id: str) -> Donation | None:
        return self.db.scalar(select(Donation).where(Donation.provider_payment_id == provider_payment_id))

    def has_webhook_event(self, provider_event_id: str) -> bool:
        return (
            self.db.scalar(
                select(FraudRiskEvent.id).where(FraudRiskEvent.provider_event_id == provider_event_id)
            )
            is not None
        )

    def count_recent_payment_failures(self, user_id: int, since: datetime) -> int:
        return int(
            self.db.scalar(
                select(func.count(FraudRiskEvent.id)).where(
                    FraudRiskEvent.user_id == user_id,
                    FraudRiskEvent.event_type == "payment_failure",
                    FraudRiskEvent.created_at >= since,
                )
            )
            or 0
        )

    def collect_donation_signals(self, user_id: int, campaign_id: int, now: datetime) -> dict[str, Any]:
        """Collect non-PII behavioral velocity and campaign baseline stats using SQLAlchemy ORM."""
        now_utc = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
        one_hour_ago = now_utc - timedelta(hours=1)
        thirty_min_ago = now_utc - timedelta(minutes=30)

        freq_1h = int(
            self.db.scalar(
                select(func.count(Donation.id)).where(
                    Donation.donor_id == user_id,
                    Donation.payment_status == "paid",
                    Donation.donated_at >= one_hour_ago,
                )
            )
            or 0
        )
        failures_1h = self.count_recent_payment_failures(user_id, one_hour_ago)
        account_changes_30m = int(
            self.db.scalar(
                select(func.count(FraudRiskEvent.id)).where(
                    FraudRiskEvent.user_id == user_id,
                    FraudRiskEvent.event_type == "account_change",
                    FraudRiskEvent.created_at >= thirty_min_ago,
                )
            )
            or 0
        )
        campaign_changes_1h = int(
            self.db.scalar(
                select(func.count(FraudRiskEvent.id)).where(
                    FraudRiskEvent.entity_type == "campaign",
                    FraudRiskEvent.entity_id == campaign_id,
                    FraudRiskEvent.event_type == "campaign_change",
                    FraudRiskEvent.created_at >= one_hour_ago,
                )
            )
            or 0
        )
        verified_disputes = int(
            self.db.scalar(
                select(func.count(FraudRiskEvent.id)).where(
                    or_(
                        FraudRiskEvent.user_id == user_id,
                        (FraudRiskEvent.entity_type == "campaign")
                        & (FraudRiskEvent.entity_id == campaign_id),
                    ),
                    FraudRiskEvent.event_type == "payment_dispute",
                    FraudRiskEvent.review_status != "cleared",
                )
            )
            or 0
        )
        camp_count = int(
            self.db.scalar(
                select(func.count(Donation.id)).where(
                    Donation.campaign_id == campaign_id,
                    Donation.payment_status == "paid",
                )
            )
            or 0
        )
        rate = Decimal(str(Config.USD_TO_INR_RATE or 85.0))
        inr_expr = case(
            (Donation.currency == "USD", Donation.amount * rate),
            else_=Donation.amount,
        )
        camp_avg = float(
            self.db.scalar(
                select(func.coalesce(func.avg(inr_expr), 0)).where(
                    Donation.campaign_id == campaign_id,
                    Donation.payment_status == "paid",
                )
            )
            or 0.0
        )
        return {
            "frequency_1h": freq_1h,
            "payment_failures_1h": failures_1h,
            "account_changes_30m": account_changes_30m,
            "campaign_changes_1h": campaign_changes_1h,
            "verified_dispute_count": verified_disputes,
            "campaign_donation_count": camp_count,
            "campaign_avg_amount": camp_avg,
        }

    def list_payments_by_user(self, user_id: int) -> list[tuple[PaymentTransaction, str]]:
        stmt = (
            select(PaymentTransaction, Campaign.title)
            .join(Campaign, Campaign.id == PaymentTransaction.campaign_id)
            .where(PaymentTransaction.user_id == user_id)
            .order_by(PaymentTransaction.created_at.desc(), PaymentTransaction.id.desc())
        )
        return list(self.db.execute(stmt).all())

    def list_donations_by_user(self, donor_id: int) -> list[tuple[Donation, str]]:
        stmt = (
            select(Donation, Campaign.title)
            .join(Campaign, Campaign.id == Donation.campaign_id)
            .where(Donation.donor_id == donor_id)
            .order_by(Donation.donated_at.desc(), Donation.id.desc())
        )
        return list(self.db.execute(stmt).all())

    def list_paid_donations_for_stats(self, donor_id: int) -> list[Donation]:
        stmt = (
            select(Donation)
            .where(Donation.donor_id == donor_id, Donation.payment_status == "paid")
            .order_by(Donation.donated_at.asc(), Donation.id.asc())
        )
        return list(self.db.scalars(stmt))

    def create_payment_transaction(
        self,
        *,
        user_id: int,
        campaign_id: int,
        provider: str,
        payment_method: str,
        amount: Decimal,
        amount_paise: int,
        currency: str,
        receipt: str,
        provider_order_id: str,
    ) -> PaymentTransaction:
        ptx = PaymentTransaction(
            user_id=user_id,
            campaign_id=campaign_id,
            provider=provider,
            payment_method=payment_method,
            amount=amount,
            amount_paise=amount_paise,
            currency=currency,
            receipt=receipt,
            provider_order_id=provider_order_id,
            status="pending",
        )
        self.db.add(ptx)
        self.db.flush()
        return ptx

    def add(self, model_instance: Any) -> None:
        self.db.add(model_instance)

    def flush(self) -> None:
        self.db.flush()

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()

    def add_audit_log(
        self,
        *,
        actor_id: int | None,
        actor_role: str,
        action: str,
        entity_type: str,
        entity_id: int | None,
        details: dict[str, Any] | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            actor_id=actor_id,
            actor_role=actor_role,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details_json=details,
        )
        self.db.add(entry)
        self.db.flush()
        return entry

    
    def record_blockchain_submission(
        self,
        *,
        donation_id: int,
        campaign_id: int,
        contract_address: str,
        tx_hash: str,
    ) -> BlockchainRecord:
        existing = self.db.scalar(
            select(BlockchainRecord).where(
                BlockchainRecord.donation_id == donation_id
            )
        )

        if existing:
            if existing.tx_hash != tx_hash:
                raise ValueError(
                    "A different blockchain transaction is already recorded for this donation."
                )
            return existing

        rec = BlockchainRecord(
            donation_id=donation_id,
            campaign_id=campaign_id,
            contract_address=contract_address or "0x0000000000000000000000000000000000000000",
            tx_hash=tx_hash,
            verification_status="pending",
        )
        self.db.add(rec)
        self.db.flush()
        return rec
