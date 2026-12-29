"""Public & Admin endpoints for Ethereum Sepolia verification and blockchain audit logs."""

from fastapi import APIRouter, Depends, Path, Query, status

from ..core.dependencies import (
    get_blockchain_service,
    get_optional_live_user,
    require_live_admin,
)
from ..db.models import User
from ..schemas.blockchain import (
    BlockchainHealthResponse,
    BlockchainRecordCreateRequest,
    BlockchainRecordListResponse,
    BlockchainRecordRead,
    BlockchainStatusResponse,
    BlockchainVerifyRequest,
    BlockchainVerifyResponse,
)
from ..services.blockchain_service import BlockchainService

router = APIRouter(tags=["Blockchain Verification (v2)"])


@router.get("/blockchain/status", response_model=BlockchainStatusResponse, summary="Get public Sepolia & ABI status")
def get_blockchain_status(
    service: BlockchainService = Depends(get_blockchain_service),
) -> BlockchainStatusResponse:
    """Return Sepolia status and DonationStorage ABI metadata without private keys or RPC URLs."""
    return service.get_status()


@router.get("/blockchain/health", response_model=BlockchainHealthResponse, summary="Check Sepolia RPC connection & chain ID")
def get_blockchain_health(
    service: BlockchainService = Depends(get_blockchain_service),
) -> BlockchainHealthResponse:
    """Perform read-only RPC ping, verify chain_id == 11155111, and report latest block without secrets."""
    return service.get_health()


@router.get(
    "/campaigns/{campaign_id}/blockchain",
    response_model=BlockchainRecordListResponse,
    summary="List Sepolia verification records for a campaign",
)
def get_campaign_blockchain_records(
    campaign_id: int = Path(..., ge=1),
    actor: User | None = Depends(get_optional_live_user),
    service: BlockchainService = Depends(get_blockchain_service),
) -> BlockchainRecordListResponse:
    return service.list_campaign_records(campaign_id=campaign_id, actor=actor)


@router.get(
    "/admin/blockchain/records",
    response_model=BlockchainRecordListResponse,
    summary="Admin-only list of Sepolia blockchain audit records",
)
def list_admin_blockchain_records(
    campaign_id: int | None = Query(default=None, ge=1),
    verification_status: str | None = Query(default=None),
    _admin: User = Depends(require_live_admin),
    service: BlockchainService = Depends(get_blockchain_service),
) -> BlockchainRecordListResponse:
    return service.list_admin_records(
        campaign_id=campaign_id,
        verification_status=verification_status,
    )


@router.post(
    "/admin/blockchain/records",
    response_model=BlockchainRecordRead,
    status_code=status.HTTP_201_CREATED,
    summary="Admin-only register a Sepolia tx_hash record cleanly",
)
def register_blockchain_record(
    payload: BlockchainRecordCreateRequest,
    admin_user: User = Depends(require_live_admin),
    service: BlockchainService = Depends(get_blockchain_service),
) -> BlockchainRecordRead:
    return service.register_record(payload=payload, admin_user=admin_user)


@router.post(
    "/admin/blockchain/verify",
    response_model=BlockchainVerifyResponse,
    summary="Admin-only read-only RPC receipt lookup & DonationStored event verification",
)
def verify_blockchain_transaction(
    payload: BlockchainVerifyRequest,
    admin_user: User = Depends(require_live_admin),
    service: BlockchainService = Depends(get_blockchain_service),
) -> BlockchainVerifyResponse:
    return service.verify_record_or_hash(payload=payload, admin_user=admin_user)
