"""SQLAlchemy ORM repository for persistent Ethereum Sepolia `blockchain_records`."""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import AuditLog, BlockchainRecord, Campaign, Donation


class BlockchainRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_campaign(self, campaign_id: int) -> Campaign | None:
        return self.db.get(Campaign, campaign_id)

    def get_donation(self, donation_id: int) -> Donation | None:
        return self.db.get(Donation, donation_id)

    def get_donation_by_tx_hash(self, tx_hash: str) -> Donation | None:
        cleaned = (tx_hash or "").strip().lower()
        if not cleaned:
            return None
        return self.db.scalar(
            select(Donation).where(Donation.tx_hash.ilike(cleaned))
        )

    def list_donations_with_tx_hash(self, *, campaign_id: int | None = None) -> list[Donation]:
        stmt = select(Donation).where(Donation.tx_hash.is_not(None), Donation.tx_hash != "")
        if campaign_id is not None:
            stmt = stmt.where(Donation.campaign_id == campaign_id)
        stmt = stmt.order_by(Donation.donated_at.desc(), Donation.id.desc())
        return list(self.db.scalars(stmt))

    def get_record(self, record_id: int) -> BlockchainRecord | None:
        return self.db.get(BlockchainRecord, record_id)

    def get_record_by_tx_hash(self, tx_hash: str) -> BlockchainRecord | None:
        return self.db.scalar(
            select(BlockchainRecord).where(BlockchainRecord.tx_hash == tx_hash.lower())
        )

    
    def get_record_by_donation_id(
        self, donation_id: int
    ) -> BlockchainRecord | None:
        return self.db.scalar(
            select(BlockchainRecord).where(
                BlockchainRecord.donation_id == donation_id
            )
        )

    def list_records(
        self,
        *,
        campaign_id: int | None = None,
        verification_status: str | None = None,
    ) -> list[BlockchainRecord]:
        stmt = select(BlockchainRecord)
        if campaign_id is not None:
            stmt = stmt.where(BlockchainRecord.campaign_id == campaign_id)
        if verification_status:
            stmt = stmt.where(BlockchainRecord.verification_status == verification_status)
        stmt = stmt.order_by(BlockchainRecord.created_at.desc(), BlockchainRecord.id.desc())
        return list(self.db.scalars(stmt))

    def create_record(
        self,
        *,
        donation_id: int | None,
        campaign_id: int,
        chain_id: int,
        contract_address: str,
        tx_hash: str,
        event_name: str = "DonationStored",
        verification_status: str = "pending",
        block_number: int | None = None,
        verified_at: datetime | None = None,
    ) -> BlockchainRecord:
        rec = BlockchainRecord(
            donation_id=donation_id,
            campaign_id=campaign_id,
            chain_id=chain_id,
            contract_address=contract_address,
            tx_hash=tx_hash.lower(),
            event_name=event_name,
            verification_status=verification_status,
            block_number=block_number,
            verified_at=verified_at,
        )
        self.db.add(rec)
        self.db.flush()
        return rec

    def mark_verification_result(
        self,
        rec: BlockchainRecord,
        *,
        verification_status: str,
        block_number: int | None = None,
        verified_at: datetime | None = None,
    ) -> BlockchainRecord:
        rec.verification_status = verification_status
        if block_number is not None:
            rec.block_number = int(block_number)
        if verification_status in ("verified", "mismatch", "failed"):
            rec.verified_at = verified_at or datetime.now(timezone.utc)
        self.db.flush()
        return rec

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

    def commit(self) -> None:
        self.db.commit()

    def refresh(self, obj: Any) -> None:
        self.db.refresh(obj)
