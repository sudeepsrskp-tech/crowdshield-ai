"""Pydantic schemas for Sepolia blockchain status, record audit trail & tx verification."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class BlockchainStatusResponse(BaseModel):
    """Non-sensitive Sepolia configuration metadata (never leaks private keys or RPC URLs)."""

    enabled: bool
    rpc_configured: bool
    contract_configured: bool
    web3_available: bool
    chain_id: int
    network: str
    contract_address: str | None = None
    etherscan_tx_base: str
    abi_functions: list[str]
    abi_events: list[str]
    disclaimer: str = (
        "An on-chain Ethereum Sepolia record proves event immutability from submission time onward; "
        "it does not verify real-world authenticity of campaign documents or off-chain claims."
    )


class BlockchainRecordCreateRequest(BaseModel):
    """Register a submitted Sepolia transaction hash cleanly for ongoing verification."""

    campaign_id: int = Field(..., ge=1)
    donation_id: int | None = Field(default=None, ge=1)
    contract_address: str | None = Field(default=None, max_length=64)
    tx_hash: str = Field(..., min_length=66, max_length=66)
    event_name: str = Field(default="DonationStored", min_length=3, max_length=64)

    @field_validator("tx_hash")
    @classmethod
    def validate_tx_hash(cls, v: str) -> str:
        cleaned = (v or "").strip().lower()
        if not (cleaned.startswith("0x") and len(cleaned) == 66):
            raise ValueError("tx_hash must be a 66-character 0x-prefixed hex hash.")
        try:
            int(cleaned[2:], 16)
        except ValueError as exc:
            raise ValueError("tx_hash contains non-hexadecimal characters.") from exc
        return cleaned


class BlockchainVerifyRequest(BaseModel):
    """Verify either an existing record_id or a raw 0x transaction hash via read-only RPC lookup."""

    record_id: int | None = Field(default=None, ge=1)
    tx_hash: str | None = Field(default=None)
    expected_campaign_id: int | None = Field(default=None, ge=1)
    expected_donation_id: int | None = Field(default=None, ge=1)

    @field_validator("tx_hash")
    @classmethod
    def validate_optional_tx_hash(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip().lower()
        if not cleaned:
            return None
        if not (cleaned.startswith("0x") and len(cleaned) == 66):
            raise ValueError("tx_hash must be a 66-character 0x-prefixed hex hash.")
        try:
            int(cleaned[2:], 16)
        except ValueError as exc:
            raise ValueError("tx_hash contains non-hexadecimal characters.") from exc
        return cleaned


class BlockchainHealthResponse(BaseModel):
    """Live non-sensitive Sepolia RPC connection and chain-ID health check."""

    enabled: bool
    rpc_configured: bool
    reachable: bool
    expected_chain_id: int = 11155111
    chain_id_observed: int | None = None
    network_match: bool | None = None
    network: str = "Sepolia Testnet"
    block_number: int | None = None
    latency_ms: float | None = None
    contract_configured: bool
    status: Literal["healthy", "not_configured", "unreachable", "network_mismatch"]
    message: str


class DecodedDonationEvent(BaseModel):
    transaction_id: int
    donor_address: str
    campaign_title: str
    amount_subunits: int
    amount_major_units: float
    is_suspicious: bool
    block_timestamp: int | None = None


class BlockchainRecordRead(BaseModel):
    id: int
    donation_id: int | None
    campaign_id: int
    chain_id: int
    contract_address: str
    tx_hash: str
    block_number: int | None
    event_name: str
    verification_status: Literal["pending", "verified", "mismatch", "failed"]
    verified_at: datetime | None = None
    created_at: datetime | None = None
    etherscan_url: str


class StoredDonationTxRead(BaseModel):
    """Donation table tx_hash surfaced read-only when not yet tracked in blockchain_records."""

    donation_id: int
    campaign_id: int
    amount: float
    currency: str
    tx_hash: str
    valid_tx_hash: bool
    etherscan_url: str | None = None


class BlockchainRecordListResponse(BaseModel):
    campaign_id: int | None = None
    count: int
    items: list[BlockchainRecordRead]
    stored_donation_hashes: list[StoredDonationTxRead] = Field(default_factory=list)
    disclaimer: str = (
        "On-chain confirmation verifies transaction inclusion and event arguments only; "
        "it does not validate off-chain claims or documents."
    )


class BlockchainVerifyResponse(BaseModel):
    record: BlockchainRecordRead | None = None
    tx_hash: str | None = None
    block_number: int | None = None
    rpc_checked: bool
    receipt_status: int | None = None
    chain_id_observed: int | None = None
    contract_matched: bool | None = None
    decoded_event: DecodedDonationEvent | None = None
    mismatch_reasons: list[str] = Field(default_factory=list)
    verification_status: Literal["pending", "verified", "mismatch", "failed"]
    message: str
    disclaimer: str = (
        "On-chain confirmation verifies transaction inclusion and DonationStored event parameters only; "
        "off-chain proof still requires admin review."
    )
