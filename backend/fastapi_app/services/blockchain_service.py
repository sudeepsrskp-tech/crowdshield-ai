"""Service managing read-only Sepolia verification & blockchain_records audit trail."""

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from config import Config

from ..blockchain.verifier import SEPOLIA_CHAIN_ID, SepoliaVerifier, _is_valid_tx_hash
from ..core.errors import BusinessValidationError, ConflictError, ForbiddenError, NotFoundError
from ..db.models import BlockchainRecord, User
from ..repositories.blockchain_repo import BlockchainRepository
from ..schemas.blockchain import (
    BlockchainHealthResponse,
    BlockchainRecordCreateRequest,
    BlockchainRecordListResponse,
    BlockchainRecordRead,
    BlockchainStatusResponse,
    BlockchainVerifyRequest,
    BlockchainVerifyResponse,
    StoredDonationTxRead,
)


def _to_record_dto(rec: BlockchainRecord) -> BlockchainRecordRead:
    return BlockchainRecordRead(
        id=rec.id,
        donation_id=rec.donation_id,
        campaign_id=rec.campaign_id,
        chain_id=rec.chain_id,
        contract_address=rec.contract_address,
        tx_hash=rec.tx_hash,
        block_number=rec.block_number,
        event_name=rec.event_name,
        verification_status=rec.verification_status,  # type: ignore[arg-type]
        verified_at=rec.verified_at,
        created_at=rec.created_at,
        etherscan_url=f"{Config.ETHERSCAN_BASE_URL}{rec.tx_hash}",
    )


class BlockchainService:
    """Coordinates Sepolia status, authorization, RPC receipt verification & audit logging."""

    def __init__(self, db: Session, verifier: SepoliaVerifier | None = None):
        self.db = db
        self.repo = BlockchainRepository(db)
        self.verifier = verifier or SepoliaVerifier()

    def get_status(self) -> BlockchainStatusResponse:
        return self.verifier.get_status()

    def get_health(self) -> BlockchainHealthResponse:
        return self.verifier.check_health()

    def _collect_unregistered_donation_hashes(
        self,
        *,
        campaign_id: int | None,
        tracked_records: list[BlockchainRecord],
    ) -> list[StoredDonationTxRead]:
        tracked = {rec.tx_hash.strip().lower() for rec in tracked_records if rec.tx_hash}
        donations = self.repo.list_donations_with_tx_hash(campaign_id=campaign_id)
        out: list[StoredDonationTxRead] = []
        for don in donations:
            cleaned = (don.tx_hash or "").strip()
            if not cleaned or cleaned.lower() in tracked:
                continue
            valid = _is_valid_tx_hash(cleaned)
            out.append(
                StoredDonationTxRead(
                    donation_id=don.id,
                    campaign_id=don.campaign_id,
                    amount=float(don.amount),
                    currency=str(don.currency or Config.DEFAULT_CURRENCY),
                    tx_hash=cleaned,
                    valid_tx_hash=valid,
                    etherscan_url=f"{Config.ETHERSCAN_BASE_URL}{cleaned.lower()}" if valid else None,
                )
            )
        return out

    def list_campaign_records(
        self,
        *,
        campaign_id: int,
        actor: User | None = None,
    ) -> BlockchainRecordListResponse:
        campaign = self.repo.get_campaign(campaign_id)
        if not campaign:
            raise NotFoundError("Campaign not found.")
        if campaign.status != "approved":
            is_owner = actor is not None and int(campaign.creator_id) == int(actor.id)
            is_admin = actor is not None and bool(actor.is_admin)
            if not (is_owner or is_admin):
                raise NotFoundError("Campaign not found.")

        rows = self.repo.list_records(campaign_id=campaign.id)
        stored_untracked = self._collect_unregistered_donation_hashes(
            campaign_id=campaign.id,
            tracked_records=rows,
        )
        return BlockchainRecordListResponse(
            campaign_id=campaign.id,
            count=len(rows),
            items=[_to_record_dto(r) for r in rows],
            stored_donation_hashes=stored_untracked,
        )

    def list_admin_records(
        self,
        *,
        campaign_id: int | None = None,
        verification_status: str | None = None,
    ) -> BlockchainRecordListResponse:
        rows = self.repo.list_records(
            campaign_id=campaign_id,
            verification_status=verification_status,
        )
        all_campaign_records = (
            rows
            if not verification_status
            else self.repo.list_records(campaign_id=campaign_id)
        )
        stored_untracked = (
            []
            if verification_status and verification_status != "pending"
            else self._collect_unregistered_donation_hashes(
                campaign_id=campaign_id,
                tracked_records=all_campaign_records,
            )
        )
        return BlockchainRecordListResponse(
            campaign_id=campaign_id,
            count=len(rows),
            items=[_to_record_dto(r) for r in rows],
            stored_donation_hashes=stored_untracked,
        )

    def register_record(
        self,
        *,
        payload: BlockchainRecordCreateRequest,
        admin_user: User,
    ) -> BlockchainRecordRead:
        campaign = self.repo.get_campaign(payload.campaign_id)
        if not campaign:
            raise NotFoundError("Campaign not found.")
        if payload.donation_id is not None:
            don = self.repo.get_donation(payload.donation_id)
            if not don or int(don.campaign_id) != int(campaign.id):
                raise BusinessValidationError(
                    "Donation ID does not belong to the specified campaign.",
                    code="donation_campaign_mismatch",
                )

            if self.repo.get_record_by_donation_id(payload.donation_id):
                raise ConflictError(
                    "A blockchain record for this donation already exists."
                )
        if self.repo.get_record_by_tx_hash(payload.tx_hash):
            raise ConflictError("A blockchain record with this transaction hash already exists.")

        contract = (
            (payload.contract_address or "").strip()
            or (self.verifier.contract_address if self.verifier.is_contract_configured() else "")
            or "0x0000000000000000000000000000000000000000"
        )
        rec = self.repo.create_record(
            donation_id=payload.donation_id,
            campaign_id=campaign.id,
            chain_id=SEPOLIA_CHAIN_ID,
            contract_address=contract,
            tx_hash=payload.tx_hash,
            event_name=payload.event_name,
            verification_status="pending",
        )
        self.repo.add_audit_log(
            actor_id=admin_user.id,
            actor_role="admin",
            action="ADMIN_BLOCKCHAIN_RECORD_REGISTERED",
            entity_type="blockchain_record",
            entity_id=rec.id,
            details={"campaign_id": campaign.id, "donation_id": payload.donation_id, "tx_hash": rec.tx_hash},
        )
        self.repo.commit()
        self.repo.refresh(rec)
        return _to_record_dto(rec)

    def verify_record_or_hash(
        self,
        *,
        payload: BlockchainVerifyRequest,
        admin_user: User,
    ) -> BlockchainVerifyResponse:
        if payload.record_id is None and not payload.tx_hash:
            raise BusinessValidationError("Provide either record_id or tx_hash to verify.")

        rec: BlockchainRecord | None = None
        if payload.record_id is not None:
            rec = self.repo.get_record(payload.record_id)
            if not rec:
                raise NotFoundError("Blockchain record not found.")
            tx_hash = rec.tx_hash
        else:
            tx_hash = (payload.tx_hash or "").strip().lower()
            if not _is_valid_tx_hash(tx_hash):
                raise BusinessValidationError("tx_hash must be a valid 66-character 0x hex string.")
            rec = self.repo.get_record_by_tx_hash(tx_hash)

        matched_don = (
            self.repo.get_donation(payload.expected_donation_id)
            if payload.expected_donation_id is not None
            else (
                self.repo.get_donation(rec.donation_id)
                if rec is not None and rec.donation_id is not None
                else self.repo.get_donation_by_tx_hash(tx_hash)
            )
        )
        if payload.expected_donation_id is not None and not matched_don:
            raise NotFoundError("Linked donation not found.")
        if rec is not None and rec.donation_id is not None and not matched_don:
            raise NotFoundError("Linked donation not found.")

        donation_id = matched_don.id if matched_don is not None else None
        expected_amount_subunits = (
            int(round(float(matched_don.amount) * 100))
            if matched_don is not None
            else None
        )

        expected_contract = rec.contract_address if rec else None
        outcome = self.verifier.verify_transaction(
            tx_hash=tx_hash,
            expected_contract_address=expected_contract,
            expected_donation_id=donation_id,
            expected_amount_subunits=expected_amount_subunits,
        )

        if rec is not None:
            self.repo.mark_verification_result(
                rec,
                verification_status=outcome["verification_status"],
                block_number=outcome["block_number"],
                verified_at=datetime.now(timezone.utc),
            )
            self.repo.add_audit_log(
                actor_id=admin_user.id,
                actor_role="admin",
                action="ADMIN_BLOCKCHAIN_TX_VERIFIED",
                entity_type="blockchain_record",
                entity_id=rec.id,
                details={
                    "tx_hash": tx_hash,
                    "verification_status": outcome["verification_status"],
                    "block_number": outcome["block_number"],
                    "mismatch_reasons": outcome["mismatch_reasons"],
                },
            )
            self.repo.commit()
            self.repo.refresh(rec)
        else:
            self.repo.add_audit_log(
                actor_id=admin_user.id,
                actor_role="admin",
                action="ADMIN_BLOCKCHAIN_TX_INSPECTED",
                entity_type="blockchain",
                entity_id=payload.expected_campaign_id or donation_id,
                details={
                    "tx_hash": tx_hash,
                    "verification_status": outcome["verification_status"],
                    "block_number": outcome["block_number"],
                    "mismatch_reasons": outcome["mismatch_reasons"],
                },
            )
            self.repo.commit()

        return BlockchainVerifyResponse(
            record=_to_record_dto(rec) if rec is not None else None,
            tx_hash=str(outcome.get("tx_hash") or tx_hash),
            block_number=outcome.get("block_number"),
            rpc_checked=bool(outcome["rpc_checked"]),
            receipt_status=outcome["receipt_status"],
            chain_id_observed=outcome["chain_id_observed"],
            contract_matched=outcome["contract_matched"],
            decoded_event=outcome["decoded_event"],
            mismatch_reasons=list(outcome["mismatch_reasons"]),
            verification_status=outcome["verification_status"],
            message=str(outcome["message"]),
        )
