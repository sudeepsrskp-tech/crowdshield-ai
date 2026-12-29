"""SQLAlchemy ORM repository for campaigns, creator queries, and admin review status changes."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from config import Config
import fraud_risk as fr
import transparency as tp_helper

from ..db.models import (
    AuditLog,
    BlockchainRecord,
    Campaign,
    Document,
    DocumentChunk,
    DocumentFinding,
    Donation,
    FraudRiskEvent,
    Investigation,
    Notification,
    PaymentTransaction,
    User,
)


def _campaign_to_dict(
    c: Campaign,
    creator_username: str | None,
    donation_count: int,
    protected_counts: dict[str, int] | None = None,
) -> dict[str, Any]:
    meta = protected_counts or {}
    total_don = int(meta.get("donation_count", donation_count or 0))
    pay_cnt = int(meta.get("payment_count", 0))
    ref_cnt = int(meta.get("refund_count", 0))
    disp_cnt = int(meta.get("dispute_count", 0))
    doc_cnt = int(meta.get("document_count", 0))
    verified_doc_cnt = int(meta.get("verified_document_count", 0))
    chain_cnt = int(meta.get("blockchain_count", 0))
    has_history = bool(
        total_don > 0 or pay_cnt > 0 or ref_cnt > 0 or disp_cnt > 0 or verified_doc_cnt > 0 or chain_cnt > 0
    )
    is_active = bool(c.is_active)
    is_anonymized = c.anonymized_at is not None
    return {
        "id": c.id,
        "creator_id": c.creator_id,
        "creator_username": "Creator anonymized" if is_anonymized else creator_username,
        "title": c.title,
        "description": c.description,
        "goal_amount": float(c.goal_amount),
        "current_amount": float(c.current_amount),
        "currency": c.currency,
        "status": c.status,
        "is_active": is_active,
        "is_archived": not is_active,
        "archived_at": c.archived_at,
        "anonymized_at": c.anonymized_at,
        "risk_flagged": bool(c.risk_flagged),
        "donation_count": int(donation_count or 0),
        "refund_count": ref_cnt,
        "dispute_count": disp_cnt,
        "document_count": doc_cnt,
        "verified_document_count": verified_doc_cnt,
        "payment_count": pay_cnt,
        "blockchain_count": chain_cnt,
        "has_financial_history": has_history,
        "can_permanent_delete": (not is_active) and (not has_history),
        "can_anonymize": (not is_active) and has_history and (not is_anonymized),
        "transparency_plan": tp_helper.parse_transparency_plan(c.transparency_plan_json),
        "updated_at": c.updated_at or c.created_at,
    }


class CampaignOrmRepository:
    """SQLAlchemy repository supporting full campaign lifecycle inside ACID transactions."""

    def __init__(self, db: Session):
        self.db = db

    def _donation_counts_map(self, campaign_ids: list[int]) -> dict[int, int]:
        if not campaign_ids:
            return {}
        rows = self.db.execute(
            select(Donation.campaign_id, func.count(Donation.id))
            .where(Donation.campaign_id.in_(campaign_ids), Donation.payment_status != "refunded")
            .group_by(Donation.campaign_id)
        ).all()
        return {int(cid): int(cnt) for cid, cnt in rows}

    def list_public_campaigns(
        self,
        search: str = "",
        filter_by: str = "all",
        sort_by: str = "newest",
    ) -> list[dict[str, Any]]:
        stmt = (
            select(Campaign, User.username)
            .join(User, User.id == Campaign.creator_id)
            .where(Campaign.status == "approved", Campaign.is_active.is_(True))
        )
        cleaned = (search or "").strip()
        if cleaned:
            like = f"%{cleaned}%"
            stmt = stmt.where(
                or_(
                    Campaign.title.ilike(like),
                    Campaign.description.ilike(like),
                    User.username.ilike(like),
                )
            )
        if filter_by == "active":
            stmt = stmt.where(Campaign.current_amount < Campaign.goal_amount)
        elif filter_by == "funded":
            stmt = stmt.where(Campaign.current_amount >= Campaign.goal_amount)

        if sort_by == "funded":
            stmt = stmt.order_by(Campaign.current_amount.desc(), Campaign.id.desc())
        elif sort_by == "goal":
            stmt = stmt.order_by(Campaign.goal_amount.desc(), Campaign.id.desc())
        else:
            stmt = stmt.order_by(Campaign.id.desc())

        pairs = self.db.execute(stmt).all()
        counts = self._donation_counts_map([c.id for c, _ in pairs])
        return [_campaign_to_dict(c, uname, counts.get(c.id, 0)) for c, uname in pairs]

    def list_by_creator(self, creator_id: int) -> list[dict[str, Any]]:
        stmt = (
            select(Campaign, User.username)
            .join(User, User.id == Campaign.creator_id)
            .where(Campaign.creator_id == creator_id)
            .order_by(Campaign.id.desc())
        )
        pairs = self.db.execute(stmt).all()
        counts = self._donation_counts_map([c.id for c, _ in pairs])
        return [_campaign_to_dict(c, uname, counts.get(c.id, 0)) for c, uname in pairs]

    def list_all_campaigns(self) -> list[dict[str, Any]]:
        stmt = (
            select(Campaign, User.username)
            .join(User, User.id == Campaign.creator_id)
            .order_by(Campaign.id.desc())
        )
        pairs = self.db.execute(stmt).all()
        ids = [c.id for c, _ in pairs]
        counts = self._donation_counts_map(ids)
        meta_map = {cid: self.count_protected_records(cid) for cid in ids}
        return [_campaign_to_dict(c, uname, counts.get(c.id, 0), meta_map.get(c.id)) for c, uname in pairs]

    def list_archived_campaigns(self) -> list[dict[str, Any]]:
        stmt = (
            select(Campaign, User.username)
            .join(User, User.id == Campaign.creator_id)
            .where(Campaign.is_active.is_(False))
            .order_by(Campaign.archived_at.desc(), Campaign.id.desc())
        )
        pairs = self.db.execute(stmt).all()
        ids = [c.id for c, _ in pairs]
        counts = self._donation_counts_map(ids)
        meta_map = {cid: self.count_protected_records(cid) for cid in ids}
        return [_campaign_to_dict(c, uname, counts.get(c.id, 0), meta_map.get(c.id)) for c, uname in pairs]

    def get_campaign_by_id(self, campaign_id: int) -> dict[str, Any] | None:
        row = self.db.execute(
            select(Campaign, User.username)
            .join(User, User.id == Campaign.creator_id)
            .where(Campaign.id == campaign_id)
        ).first()
        if not row:
            return None
        camp, uname = row
        count = int(
            self.db.scalar(
                select(func.count(Donation.id)).where(
                    Donation.campaign_id == camp.id,
                    Donation.payment_status != "refunded",
                )
            )
            or 0
        )
        return _campaign_to_dict(camp, uname, count, self.count_protected_records(camp.id))

    def get_campaign_model(self, campaign_id: int, *, for_update: bool = False) -> Campaign | None:
        stmt = select(Campaign).where(Campaign.id == campaign_id)
        if for_update:
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def count_all_donations(self, campaign_id: int) -> int:
        return int(self.db.scalar(select(func.count(Donation.id)).where(Donation.campaign_id == campaign_id)) or 0)

    def count_financial_references(self, campaign_id: int) -> tuple[int, int, int]:
        """Return (donation_count, payment_tx_count, blockchain_ref_count) for campaign deletion guards."""
        donations = self.count_all_donations(campaign_id)
        payments = int(
            self.db.scalar(
                select(func.count(PaymentTransaction.id)).where(PaymentTransaction.campaign_id == campaign_id)
            )
            or 0
        )
        tx_hashes = int(
            self.db.scalar(
                select(func.count(Donation.id)).where(
                    Donation.campaign_id == campaign_id,
                    Donation.tx_hash.is_not(None),
                    func.trim(Donation.tx_hash) != "",
                )
            )
            or 0
        )
        chain_rows = int(
            self.db.scalar(
                select(func.count(BlockchainRecord.id)).where(BlockchainRecord.campaign_id == campaign_id)
            )
            or 0
        )
        return donations, payments, tx_hashes + chain_rows

    def count_protected_records(self, campaign_id: int) -> dict[str, int]:
        """Count protected financial, refund, dispute, and blockchain references for a campaign."""
        donations, payments, chain_refs = self.count_financial_references(campaign_id)
        don_refunds = int(
            self.db.scalar(
                select(func.count(Donation.id)).where(
                    Donation.campaign_id == campaign_id,
                    Donation.payment_status == "refunded",
                )
            )
            or 0
        )
        pay_refunds = int(
            self.db.scalar(
                select(func.count(PaymentTransaction.id)).where(
                    PaymentTransaction.campaign_id == campaign_id,
                    PaymentTransaction.status == "refunded",
                )
            )
            or 0
        )
        refunds = max(don_refunds, pay_refunds)

        don_id_subq = select(Donation.id).where(Donation.campaign_id == campaign_id)
        pay_id_subq = select(PaymentTransaction.id).where(PaymentTransaction.campaign_id == campaign_id)
        disputes = int(
            self.db.scalar(
                select(func.count(FraudRiskEvent.id)).where(
                    FraudRiskEvent.event_type == "payment_dispute",
                    or_(
                        (FraudRiskEvent.entity_type == "campaign") & (FraudRiskEvent.entity_id == campaign_id),
                        (FraudRiskEvent.entity_type == "donation") & (FraudRiskEvent.entity_id.in_(don_id_subq)),
                        (FraudRiskEvent.entity_type == "payment") & (FraudRiskEvent.entity_id.in_(pay_id_subq)),
                    ),
                )
            )
            or 0
        )
        documents = int(
            self.db.scalar(select(func.count(Document.id)).where(Document.campaign_id == campaign_id)) or 0
        )
        verified_documents = int(
            self.db.scalar(
                select(func.count(DocumentFinding.id)).where(
                    DocumentFinding.campaign_id == campaign_id,
                    DocumentFinding.review_status.in_(["confirmed_match", "confirmed_mismatch"]),
                )
            )
            or 0
        )
        return {
            "donation_count": donations,
            "payment_count": payments,
            "refund_count": refunds,
            "dispute_count": disputes,
            "document_count": documents,
            "verified_document_count": verified_documents,
            "blockchain_count": chain_refs,
        }

    def archive_campaign(self, campaign: Campaign) -> Campaign:
        campaign.is_active = False
        if campaign.archived_at is None:
            campaign.archived_at = datetime.now(timezone.utc)
        self.db.flush()
        return campaign

    def collect_and_delete_campaign_subtree(self, campaign: Campaign) -> tuple[list[str], dict[str, int]]:
        """Delete eligible non-financial subtree for an archived campaign; return (storage_keys, deleted_counts)."""
        cid = int(campaign.id)
        docs = list(self.db.scalars(select(Document).where(Document.campaign_id == cid)).all())
        storage_keys = [d.storage_key for d in docs if d.storage_key]
        doc_ids = [d.id for d in docs]

        chunks_deleted = int(
            self.db.query(DocumentChunk).filter(DocumentChunk.campaign_id == cid).delete(synchronize_session=False) or 0
        )
        findings_deleted = 0
        if doc_ids:
            findings_deleted = int(
                self.db.query(DocumentFinding).filter(DocumentFinding.document_id.in_(doc_ids)).delete(synchronize_session=False)
                or 0
            )
        docs_deleted = int(
            self.db.query(Document).filter(Document.campaign_id == cid).delete(synchronize_session=False) or 0
        )
        invs_deleted = int(
            self.db.query(Investigation).filter(Investigation.campaign_id == cid).delete(synchronize_session=False) or 0
        )
        events_deleted = int(
            self.db.query(FraudRiskEvent)
            .filter(
                FraudRiskEvent.entity_type == "campaign",
                FraudRiskEvent.entity_id == cid,
                FraudRiskEvent.event_type != "payment_dispute",
            )
            .delete(synchronize_session=False)
            or 0
        )
        self.db.delete(campaign)
        self.db.flush()
        return storage_keys, {
            "campaigns": 1,
            "documents": docs_deleted,
            "document_findings": findings_deleted,
            "document_chunks": chunks_deleted,
            "investigations": invs_deleted,
            "non_financial_events": events_deleted,
        }

    def anonymize_campaign(self, campaign: Campaign) -> Campaign:
        """Remove personal narrative/issuer metadata while preserving all financial, dispute, and chain records."""
        cid = int(campaign.id)
        now = datetime.now(timezone.utc)
        campaign.title = f"Archived Campaign #{cid} (Anonymized)"
        campaign.description = (
            "Personal campaign narrative and creator identifiers removed under administrative retention policy. "
            "Required financial, dispute, and blockchain records remain preserved."
        )
        campaign.transparency_plan_json = None
        campaign.anonymized_at = now

        doc_ids = list(self.db.scalars(select(Document.id).where(Document.campaign_id == cid)).all())
        if doc_ids:
            self.db.query(DocumentFinding).filter(
                DocumentFinding.document_id.in_(doc_ids),
                DocumentFinding.issuer_name.is_not(None),
            ).update({DocumentFinding.issuer_name: "Anonymized"}, synchronize_session=False)
        self.db.flush()
        return campaign

    def create_campaign(
        self,
        creator_id: int,
        title: str,
        description: str,
        goal_amount: float,
        currency: str = "INR",
        transparency_plan_json: str | None = None,
    ) -> int:
        camp = Campaign(
            creator_id=creator_id,
            title=title,
            description=description,
            goal_amount=Decimal(f"{float(goal_amount):.2f}"),
            current_amount=Decimal("0.00"),
            currency=currency,
            transparency_plan_json=transparency_plan_json,
            status="pending",
            is_active=True,
        )
        self.db.add(camp)
        self.db.flush()
        return int(camp.id)

    def update_campaign(
        self,
        campaign: Campaign,
        *,
        title: str,
        description: str,
        goal_amount: float,
        transparency_plan_json: str | None = None,
    ) -> Campaign:
        campaign.title = title
        campaign.description = description
        campaign.goal_amount = Decimal(f"{float(goal_amount):.2f}")
        campaign.transparency_plan_json = transparency_plan_json
        campaign.status = "pending"
        campaign.reviewed_at = None
        self.db.flush()
        return campaign

    def delete_campaign(self, campaign: Campaign) -> None:
        self.db.delete(campaign)
        self.db.flush()

    def record_campaign_change_signal(self, user_id: int, campaign: Campaign, change_kind: str) -> bool:
        self.db.add(
            FraudRiskEvent(
                entity_type="campaign",
                entity_id=campaign.id,
                user_id=user_id,
                event_type="campaign_change",
                risk_level="Low",
                reason_codes=fr.serialize_reason_codes([change_kind]),
                review_status="info",
            )
        )
        self.db.flush()
        one_hour_ago = datetime.now(timezone.utc) - timedelta(hours=1)
        count = int(
            self.db.scalar(
                select(func.count(FraudRiskEvent.id)).where(
                    FraudRiskEvent.user_id == user_id,
                    FraudRiskEvent.event_type == "campaign_change",
                    FraudRiskEvent.created_at >= one_hour_ago,
                )
            )
            or 0
        )
        if count >= Config.FRAUD_RAPID_CHANGES_THRESHOLD:
            reasons = fr.serialize_reason_codes(["RAPID_CAMPAIGN_CHANGES"])
            campaign.risk_flagged = True
            campaign.risk_reasons = reasons
            self.db.add(
                FraudRiskEvent(
                    entity_type="campaign",
                    entity_id=campaign.id,
                    user_id=user_id,
                    event_type="rapid_campaign_change",
                    risk_level="Medium",
                    reason_codes=reasons,
                    review_status="pending_review",
                )
            )
            admins = list(self.db.scalars(select(User).where(User.is_admin.is_(True))))
            for adm in admins:
                self.db.add(
                    Notification(
                        user_id=adm.id,
                        title="Risk Alert: Rapid campaign modifications",
                        message=(
                            f"Campaign #{campaign.id} by User #{user_id} had {count} campaign changes "
                            f"within 1 hour (reason: RAPID_CAMPAIGN_CHANGES). Flagged for review."
                        ),
                        type="warning",
                    )
                )
            self.db.flush()
            return True
        return False

    def review_campaign(
        self,
        campaign: Campaign,
        *,
        new_status: str,
        admin_user: User,
        reason: str = "",
    ) -> Campaign:
        campaign.status = new_status
        campaign.reviewed_at = datetime.now(timezone.utc)
        if new_status == "approved":
            title = "Campaign approved!"
            msg = f"Your campaign \"{campaign.title}\" has been approved and is now live for INR donations."
            ntype = "success"
        else:
            suffix = f" Reason: {reason}" if reason else ""
            title = "Campaign requires revision"
            msg = f"Your campaign \"{campaign.title}\" was rejected during review.{suffix}"
            ntype = "warning"

        self.db.add(Notification(user_id=campaign.creator_id, title=title, message=msg, type=ntype))
        self.db.add(
            AuditLog(
                actor_id=admin_user.id,
                actor_role="admin",
                action=f"CAMPAIGN_{new_status.upper()}",
                entity_type="campaign",
                entity_id=campaign.id,
                details_json={"reason": reason} if reason else None,
            )
        )
        self.db.flush()
        return campaign

    def add_audit_log(
        self,
        *,
        actor_id: int | None,
        actor_role: str,
        action: str,
        entity_type: str,
        entity_id: int | None,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.db.add(
            AuditLog(
                actor_id=actor_id,
                actor_role=actor_role,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                details_json=details,
            )
        )

    def commit(self) -> None:
        self.db.commit()
