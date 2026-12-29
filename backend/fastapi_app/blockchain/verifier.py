"""Read-only Ethereum Sepolia RPC & DonationStorage ABI event verification client.

No private wallet keys (`WALLET_PRIVATE_KEY`) are read, used, or returned here.
"""

import re
import time
from typing import Any
from urllib.parse import urlsplit

from web3 import Web3
from web3.exceptions import TransactionNotFound
from web3.logs import DISCARD

from config import Config

from ..core.errors import BusinessValidationError, GatewayError
from ..schemas.blockchain import BlockchainHealthResponse, BlockchainStatusResponse, DecodedDonationEvent

SEPOLIA_CHAIN_ID = 11155111
_ZERO_ADDRESS = "0x0000000000000000000000000000000000000000"
_PLACEHOLDERS = (
    "YOUR_ALCHEMY_KEY",
    "YOUR-SEPOLIA-RPC-URL",
    "YOUR_SEPOLIA_RPC_URL",
    "YOUR_RPC_URL",
    "YOUR_INFURA_KEY",
    "YOUR_DEPLOYED_CONTRACT",
    "YOUR_WALLET_ADDRESS",
    "YOUR_PRIVATE_KEY",
    "CHANGE_ME",
    "EXAMPLE",
)


def _is_placeholder(val: str | None) -> bool:
    cleaned = (val or "").strip()
    if not cleaned:
        return True
    upper = cleaned.upper()
    return any(marker in upper for marker in _PLACEHOLDERS)


def _is_valid_http_url(val: str | None) -> bool:
    cleaned = (val or "").strip()
    if not cleaned:
        return False
    parsed = urlsplit(cleaned)
    return parsed.scheme in ("http", "https") and bool(parsed.hostname)


def _is_valid_tx_hash(val: str | None) -> bool:
    cleaned = (val or "").strip().lower()
    if not (cleaned.startswith("0x") and len(cleaned) == 66):
        return False
    try:
        int(cleaned[2:], 16)
        return True
    except ValueError:
        return False


def _sanitize_rpc_error(exc_or_msg: Any, rpc_url: str = "") -> str:
    """Redact RPC credentials/URL paths and private keys from diagnostic text."""
    msg = str(exc_or_msg or "").strip()
    if rpc_url and rpc_url.strip():
        msg = msg.replace(rpc_url.strip(), "[redacted-rpc-url]")
    priv = (Config.WALLET_PRIVATE_KEY or "").strip()
    if priv:
        msg = msg.replace(priv, "[redacted-private-key]")
    msg = re.sub(
        r"(https?://)([^/\s'\"]+)([^\s'\"]*)",
        lambda m: f"{m.group(1)}{m.group(2).split('@')[-1]}/[redacted]",
        msg,
    )
    return msg or "RPC communication failure."


class SepoliaVerifier:
    """Performs read-only receipt lookups and DonationStored event decoding via Web3."""

    def __init__(
        self,
        *,
        rpc_url: str | None = None,
        contract_address: str | None = None,
        expected_chain_id: int = SEPOLIA_CHAIN_ID,
        w3: Any | None = None,
    ):
        self.rpc_url = (rpc_url if rpc_url is not None else Config.ETHEREUM_RPC_URL).strip()
        self.contract_address = (contract_address if contract_address is not None else Config.CONTRACT_ADDRESS).strip()
        self.expected_chain_id = int(expected_chain_id)
        self._w3 = w3

    def is_rpc_configured(self) -> bool:
        if self._w3 is not None:
            return True
        return (not _is_placeholder(self.rpc_url)) and _is_valid_http_url(self.rpc_url)

    def is_contract_configured(self) -> bool:
        if _is_placeholder(self.contract_address):
            return False
        return Web3.is_address(self.contract_address)

    def get_status(self) -> BlockchainStatusResponse:
        abi_fns = sorted(
            item["name"]
            for item in Config.CONTRACT_ABI
            if item.get("type") == "function" and item.get("name")
        )
        abi_events = sorted(
            item["name"]
            for item in Config.CONTRACT_ABI
            if item.get("type") == "event" and item.get("name")
        )
        safe_contract = (
            Web3.to_checksum_address(self.contract_address)
            if self.is_contract_configured()
            else None
        )
        return BlockchainStatusResponse(
            enabled=bool(Config.BLOCKCHAIN_ENABLED),
            rpc_configured=self.is_rpc_configured(),
            contract_configured=self.is_contract_configured(),
            web3_available=True,
            chain_id=self.expected_chain_id,
            network="Sepolia Testnet",
            contract_address=safe_contract,
            etherscan_tx_base=Config.ETHERSCAN_BASE_URL,
            abi_functions=abi_fns,
            abi_events=abi_events,
        )

    def check_health(self) -> BlockchainHealthResponse:
        """Probe Sepolia RPC connectivity, expected chain_id (11155111), and latest block."""
        rpc_configured = self.is_rpc_configured()
        contract_configured = self.is_contract_configured()
        if not rpc_configured:
            return BlockchainHealthResponse(
                enabled=bool(Config.BLOCKCHAIN_ENABLED),
                rpc_configured=False,
                reachable=False,
                expected_chain_id=self.expected_chain_id,
                contract_configured=contract_configured,
                status="not_configured",
                message="ETHEREUM_RPC_URL is missing, malformed, or still set to a placeholder in backend/.env.",
            )

        started = time.perf_counter()
        try:
            w3 = self._get_web3()
            if hasattr(w3, "is_connected") and callable(w3.is_connected) and not w3.is_connected():
                latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
                return BlockchainHealthResponse(
                    enabled=bool(Config.BLOCKCHAIN_ENABLED),
                    rpc_configured=True,
                    reachable=False,
                    expected_chain_id=self.expected_chain_id,
                    contract_configured=contract_configured,
                    latency_ms=latency_ms,
                    status="unreachable",
                    message="Sepolia RPC endpoint did not respond to connection handshake.",
                )

            chain_id_observed = int(w3.eth.chain_id)
            raw_block = getattr(w3.eth, "block_number", None)
            block_number = int(raw_block) if raw_block is not None else None
            latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            network_match = chain_id_observed == self.expected_chain_id
            if not network_match:
                return BlockchainHealthResponse(
                    enabled=bool(Config.BLOCKCHAIN_ENABLED),
                    rpc_configured=True,
                    reachable=True,
                    expected_chain_id=self.expected_chain_id,
                    chain_id_observed=chain_id_observed,
                    network_match=False,
                    block_number=block_number,
                    latency_ms=latency_ms,
                    contract_configured=contract_configured,
                    status="network_mismatch",
                    message=(
                        f"Connected RPC reported chain_id {chain_id_observed}, "
                        f"expected Ethereum Sepolia ({self.expected_chain_id})."
                    ),
                )

            return BlockchainHealthResponse(
                enabled=bool(Config.BLOCKCHAIN_ENABLED),
                rpc_configured=True,
                reachable=True,
                expected_chain_id=self.expected_chain_id,
                chain_id_observed=chain_id_observed,
                network_match=True,
                block_number=block_number,
                latency_ms=latency_ms,
                contract_configured=contract_configured,
                status="healthy",
                message=(
                    f"Connected to Ethereum Sepolia (chain ID {chain_id_observed})"
                    + (f" at block #{block_number}." if block_number is not None else ".")
                ),
            )
        except Exception as exc:
            latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            safe_detail = _sanitize_rpc_error(exc, self.rpc_url)
            return BlockchainHealthResponse(
                enabled=bool(Config.BLOCKCHAIN_ENABLED),
                rpc_configured=True,
                reachable=False,
                expected_chain_id=self.expected_chain_id,
                contract_configured=contract_configured,
                latency_ms=latency_ms,
                status="unreachable",
                message=f"Unable to reach Ethereum Sepolia RPC node ({safe_detail}).",
            )

    def _get_web3(self) -> Any:
        if self._w3 is not None:
            return self._w3
        if not self.is_rpc_configured():
            raise GatewayError(
                "Ethereum RPC URL is not configured yet for live Sepolia transaction verification.",
                status_code=503,
                code="blockchain_rpc_not_configured",
            )
        return Web3(Web3.HTTPProvider(self.rpc_url, request_kwargs={"timeout": 10}))

    def verify_transaction(
        self,
        *,
        tx_hash: str,
        expected_contract_address: str | None = None,
        expected_donation_id: int | None = None,
        expected_amount_subunits: int | None = None,
    ) -> dict[str, Any]:
        """Inspect transaction receipt & decode DonationStored log without mutating on-chain state."""
        cleaned_hash = (tx_hash or "").strip().lower()
        if not _is_valid_tx_hash(cleaned_hash):
            raise BusinessValidationError("tx_hash must be a valid 66-character 0x hex string.")

        w3 = self._get_web3()
        try:
            if hasattr(w3, "is_connected") and callable(w3.is_connected) and not w3.is_connected():
                raise GatewayError(
                    "Ethereum Sepolia RPC node is unreachable right now.",
                    status_code=502,
                    code="blockchain_rpc_error",
                )
            chain_id_observed = int(w3.eth.chain_id)
        except GatewayError:
            raise
        except Exception as exc:
            safe_detail = _sanitize_rpc_error(exc, self.rpc_url)
            raise GatewayError(
                f"Unable to reach Ethereum Sepolia RPC node right now ({safe_detail}).",
                status_code=502,
                code="blockchain_rpc_error",
            ) from exc

        if chain_id_observed != self.expected_chain_id:
            mismatch_msg = (
                f"Network mismatch: connected RPC reported chain_id {chain_id_observed}, "
                f"expected Sepolia ({self.expected_chain_id})."
            )
            return {
                "tx_hash": cleaned_hash,
                "rpc_checked": True,
                "receipt_status": None,
                "chain_id_observed": chain_id_observed,
                "contract_matched": None,
                "block_number": None,
                "decoded_event": None,
                "mismatch_reasons": [mismatch_msg],
                "verification_status": "mismatch",
                "message": mismatch_msg,
            }

        try:
            receipt = w3.eth.get_transaction_receipt(cleaned_hash)
        except TransactionNotFound:
            get_tx = getattr(w3.eth, "get_transaction", None)
            if callable(get_tx):
                try:
                    tx_obj = get_tx(cleaned_hash)
                except TransactionNotFound:
                    tx_obj = None
                if not tx_obj:
                    return {
                        "tx_hash": cleaned_hash,
                        "rpc_checked": True,
                        "receipt_status": None,
                        "chain_id_observed": chain_id_observed,
                        "contract_matched": None,
                        "block_number": None,
                        "decoded_event": None,
                        "mismatch_reasons": [
                            "Transaction hash was not found on Sepolia (not mined and not in mempool)."
                        ],
                        "verification_status": "failed",
                        "message": "Transaction hash was not found on Sepolia (not mined and not in mempool).",
                    }
            return {
                "tx_hash": cleaned_hash,
                "rpc_checked": True,
                "receipt_status": None,
                "chain_id_observed": chain_id_observed,
                "contract_matched": None,
                "block_number": None,
                "decoded_event": None,
                "mismatch_reasons": [],
                "verification_status": "pending",
                "message": "Transaction is not mined or indexed on Sepolia yet.",
            }
        except Exception as exc:
            safe_detail = _sanitize_rpc_error(exc, self.rpc_url)
            raise GatewayError(
                f"Failed to fetch transaction receipt from Ethereum RPC ({safe_detail}).",
                status_code=502,
                code="blockchain_rpc_error",
            ) from exc

        if receipt is None:
            return {
                "tx_hash": cleaned_hash,
                "rpc_checked": True,
                "receipt_status": None,
                "chain_id_observed": chain_id_observed,
                "contract_matched": None,
                "block_number": None,
                "decoded_event": None,
                "mismatch_reasons": [],
                "verification_status": "pending",
                "message": "Transaction receipt not available yet (still pending).",
            }

        receipt_status = receipt.get("status")
        block_number = receipt.get("blockNumber")

        if int(receipt_status or 0) != 1:
            return {
                "tx_hash": cleaned_hash,
                "rpc_checked": True,
                "receipt_status": int(receipt_status or 0),
                "chain_id_observed": chain_id_observed,
                "contract_matched": None,
                "block_number": int(block_number) if block_number is not None else None,
                "decoded_event": None,
                "mismatch_reasons": ["Transaction reverted on-chain (receipt status = 0)."],
                "verification_status": "failed",
                "message": "On-chain transaction reverted (status=0).",
            }

        mismatch_reasons: list[str] = []

        target_contract = (expected_contract_address or self.contract_address or "").strip()
        use_contract = (
            Web3.to_checksum_address(target_contract)
            if Web3.is_address(target_contract) and target_contract.lower() != _ZERO_ADDRESS
            else None
        )

        contract_matched: bool | None = None
        if use_contract is not None:
            receipt_to = (receipt.get("to") or "").strip().lower()
            log_addresses = {
                str(lg.get("address") or "").strip().lower()
                for lg in (receipt.get("logs") or [])
            }
            if receipt_to:
                contract_matched = receipt_to == use_contract.lower()
            elif log_addresses:
                contract_matched = use_contract.lower() in log_addresses
            else:
                contract_matched = False

            if not contract_matched:
                mismatch_reasons.append(
                    f"Contract address mismatch: expected {use_contract}, receipt targeted '{receipt.get('to') or 'none'}'."
                )

        # Decode DonationStored event logs via official Web3 ABI parser
        helper_w3 = Web3()
        decoder_addr = use_contract or Web3.to_checksum_address("0x1111111111111111111111111111111111111111")
        contract_helper = helper_w3.eth.contract(address=decoder_addr, abi=Config.CONTRACT_ABI)
        decoded_logs = list(contract_helper.events.DonationStored().process_receipt(receipt, errors=DISCARD))

        if use_contract is not None:
            decoded_logs = [
                ev
                for ev in decoded_logs
                if str(ev.get("address") or "").lower() == use_contract.lower()
            ]

        decoded_event: DecodedDonationEvent | None = None
        if not decoded_logs:
            mismatch_reasons.append("No matching DonationStored event found inside transaction logs.")
        else:
            args = decoded_logs[0]["args"]
            tx_id = int(args["transactionId"])
            amt_sub = int(args["amount"])
            decoded_event = DecodedDonationEvent(
                transaction_id=tx_id,
                donor_address=str(args["donor"]),
                campaign_title=str(args["campaign"]),
                amount_subunits=amt_sub,
                amount_major_units=round(amt_sub / 100.0, 2),
                is_suspicious=bool(args["isSuspicious"]),
                block_timestamp=int(args["timestamp"]) if args.get("timestamp") is not None else None,
            )
            if expected_donation_id is not None and tx_id != int(expected_donation_id):
                mismatch_reasons.append(
                    f"Decoded DonationStored transactionId={tx_id} mismatches DB donation_id={expected_donation_id}."
                )
            if expected_amount_subunits is not None and amt_sub != int(expected_amount_subunits):
                mismatch_reasons.append(
                    f"Decoded DonationStored amount={amt_sub} subunits mismatches DB amount={expected_amount_subunits} subunits."
                )

        if mismatch_reasons:
            return {
                "tx_hash": cleaned_hash,
                "rpc_checked": True,
                "receipt_status": 1,
                "chain_id_observed": chain_id_observed,
                "contract_matched": contract_matched,
                "block_number": int(block_number) if block_number is not None else None,
                "decoded_event": decoded_event,
                "mismatch_reasons": mismatch_reasons,
                "verification_status": "mismatch",
                "message": "Transaction mined, but contract or DonationStored event arguments mismatched DB record.",
            }

        return {
            "tx_hash": cleaned_hash,
            "rpc_checked": True,
            "receipt_status": 1,
            "chain_id_observed": chain_id_observed,
            "contract_matched": contract_matched if contract_matched is not None else True,
            "block_number": int(block_number) if block_number is not None else None,
            "decoded_event": decoded_event,
            "mismatch_reasons": [],
            "verification_status": "verified",
            "message": "Sepolia receipt and DonationStored event match the CrowdShield AI database record.",
        }
