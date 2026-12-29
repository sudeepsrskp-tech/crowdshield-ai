# blockchain.py - Ethereum Sepolia integration via Web3.py.
#
# This talks to the DonationStorage smart contract (contracts/DonationStorage.sol).
# If BLOCKCHAIN_ENABLED=False (or config is incomplete) the app still works
# perfectly - donations are just saved to MySQL without an on-chain tx_hash.

import re
from urllib.parse import urlsplit

from config import Config

try:
    from web3 import Web3
    from web3.exceptions import ContractLogicError
    from eth_account import Account
    _WEB3_AVAILABLE = True
except ImportError:
    _WEB3_AVAILABLE = False

_SEPOLIA_CHAIN_ID = 11155111
_RPC_PLACEHOLDERS = (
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


def _is_valid_http_url(url: str | None) -> bool:
    cleaned = (url or "").strip()
    if not cleaned:
        return False
    parsed = urlsplit(cleaned)
    return parsed.scheme in ("http", "https") and bool(parsed.hostname)


def _sanitize_error(err: object, rpc_url: str | None = None, private_key: str | None = None) -> str:
    """Strip RPC URLs, API tokens, and private keys from error text before storing or returning."""
    msg = str(err or "").strip()
    if rpc_url and rpc_url.strip():
        msg = msg.replace(rpc_url.strip(), "[redacted-rpc-url]")
    if private_key and private_key.strip():
        msg = msg.replace(private_key.strip(), "[redacted-private-key]")
    msg = re.sub(
        r"(https?://)([^/\s'\"]+)([^\s'\"]*)",
        lambda m: f"{m.group(1)}{m.group(2).split('@')[-1]}/[redacted]",
        msg,
    )
    return msg or "Unknown blockchain error."


class BlockchainManager:
    def __init__(self):
        self.w3 = None
        self.contract = None
        self.connected = False
        self.last_error = None
        self.wallet_address = Config.WALLET_ADDRESS
        if Config.BLOCKCHAIN_ENABLED and _WEB3_AVAILABLE:
            self._initialize()
        elif Config.BLOCKCHAIN_ENABLED and not _WEB3_AVAILABLE:
            self.last_error = "web3 is not installed"
            print("WARNING: BLOCKCHAIN_ENABLED=True but web3 is not installed.")
        else:
            self.last_error = "Blockchain disabled (BLOCKCHAIN_ENABLED=False)"

    def _is_placeholder(self, val, markers=_RPC_PLACEHOLDERS):
        if not val or not str(val).strip():
            return True
        upper = str(val).strip().upper()
        return any(m in upper for m in markers)

    def _initialize(self):
        try:
            rpc_url = (Config.ETHEREUM_RPC_URL or "").strip()
            if self._is_placeholder(rpc_url, _RPC_PLACEHOLDERS) or not _is_valid_http_url(rpc_url):
                self.last_error = "ETHEREUM_RPC_URL is not configured with a valid HTTP/HTTPS URL in .env"
                print(f"Blockchain: {self.last_error}")
                return
            if self._is_placeholder(Config.CONTRACT_ADDRESS, _RPC_PLACEHOLDERS) or \
               self._is_placeholder(Config.WALLET_PRIVATE_KEY, _RPC_PLACEHOLDERS):
                self.last_error = "CONTRACT_ADDRESS or WALLET_PRIVATE_KEY not configured in .env"
                print(f"Blockchain: {self.last_error}")
                return

            w3 = Web3(Web3.HTTPProvider(rpc_url, request_kwargs={"timeout": 10}))
            if not w3.is_connected():
                self.last_error = "Could not connect to Ethereum Sepolia RPC node"
                print(f"Blockchain: {self.last_error}.")
                return

            observed_chain_id = int(w3.eth.chain_id)
            if observed_chain_id != _SEPOLIA_CHAIN_ID:
                self.last_error = (
                    f"Network mismatch: connected RPC reported chain_id {observed_chain_id}, "
                    f"expected Sepolia ({_SEPOLIA_CHAIN_ID})."
                )
                print(f"Blockchain: {self.last_error}")
                return

            self.w3 = w3
            if self._is_placeholder(self.wallet_address, _RPC_PLACEHOLDERS):
                self.wallet_address = Account.from_key(Config.WALLET_PRIVATE_KEY).address

            checksum_address = Web3.to_checksum_address(Config.CONTRACT_ADDRESS)
            self.contract = self.w3.eth.contract(address=checksum_address, abi=Config.CONTRACT_ABI)
            self.connected = True
            self.last_error = None
            print(f"Blockchain: connected to Sepolia (chain {_SEPOLIA_CHAIN_ID}), contract at {Config.CONTRACT_ADDRESS}")
        except Exception as e:
            self.last_error = _sanitize_error(e, Config.ETHEREUM_RPC_URL, Config.WALLET_PRIVATE_KEY)
            print(f"Blockchain initialization error: {self.last_error}")
            self.connected = False

    def store_donation(self, donation_id, campaign_title, amount, anomaly_score, is_suspicious):
        if not self.connected:
            return {"success": False, "tx_hash": None, "error": self.last_error or "Blockchain not connected"}
        try:
            account = Account.from_key(Config.WALLET_PRIVATE_KEY)
            sender = Web3.to_checksum_address(account.address)

            # Platform wallet acts as the blockchain recorder.
            donor_address = sender

            amount_subunits = int(round(amount * 100))
            fraud_score_int = int(round(anomaly_score * 10000))
            nonce = self.w3.eth.get_transaction_count(sender, "pending")
            gas_price = self.w3.eth.gas_price
            chain_id = int(self.w3.eth.chain_id)
            if chain_id != _SEPOLIA_CHAIN_ID:
                return {
                    "success": False,
                    "tx_hash": None,
                    "error": f"Network mismatch: RPC reported chain_id {chain_id}, expected Sepolia ({_SEPOLIA_CHAIN_ID}).",
                }

            fn = self.contract.functions.storeDonation(
                donation_id, donor_address, campaign_title,
                amount_subunits, fraud_score_int, bool(is_suspicious),
            )
            try:
                estimated_gas = fn.estimate_gas({"from": sender})
                gas_limit = min(max(estimated_gas + 30000, 180000), 500000)
            except Exception:
                gas_limit = 250000

            txn = fn.build_transaction({
                "from": sender, "nonce": nonce, "gas": gas_limit,
                "gasPrice": gas_price, "chainId": chain_id,
            })

            signed_txn = self.w3.eth.account.sign_transaction(txn, private_key=Config.WALLET_PRIVATE_KEY)
            tx_hash = self.w3.eth.send_raw_transaction(signed_txn.raw_transaction)
            tx_hash_hex = self.w3.to_hex(tx_hash)

            # Wait for Sepolia to confirm the transaction.
            try:
                receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
            except Exception as e:
                return {
                    "success": False,
                    "tx_hash": tx_hash_hex,
                    "error": f"Transaction submitted, but confirmation could not be retrieved: {_sanitize_error(e, Config.ETHEREUM_RPC_URL, Config.WALLET_PRIVATE_KEY)}"
                }

            if receipt.status != 1:
                return {
                    "success": False,
                    "tx_hash": tx_hash_hex,
                    "error": "Blockchain transaction reverted on Sepolia."
                }

            return {"success": True, "tx_hash": tx_hash_hex, "error": None}

        except ContractLogicError as e:
            return {"success": False, "tx_hash": None, "error": f"Smart contract error: {_sanitize_error(e, Config.ETHEREUM_RPC_URL, Config.WALLET_PRIVATE_KEY)}"}
        except Exception as e:
            return {"success": False, "tx_hash": None, "error": f"Blockchain transaction failed: {_sanitize_error(e, Config.ETHEREUM_RPC_URL, Config.WALLET_PRIVATE_KEY)}"}

    def get_all_donations_from_chain(self):
        if not self.connected:
            return []
        try:
            raw = self.contract.functions.getAllDonations().call()
            return [{
                "transactionId": d[0], "donor": d[1], "campaign": d[2],
                "amount": d[3] / 100.0,
                "amount_dollars": d[3] / 100.0,
                "currency": Config.DEFAULT_CURRENCY,
                "fraudScore": d[4] / 10000.0,
                "isSuspicious": d[5], "timestamp": d[6],
            } for d in raw]
        except Exception:
            return []

    def get_health(self):
        """Read-only Sepolia RPC connection and chain-ID health check (never leaks RPC secrets)."""
        rpc_url = (Config.ETHEREUM_RPC_URL or "").strip()
        rpc_configured = (not self._is_placeholder(rpc_url, _RPC_PLACEHOLDERS)) and _is_valid_http_url(rpc_url)
        if not _WEB3_AVAILABLE:
            return {
                "rpc_configured": rpc_configured,
                "connected": False,
                "expected_chain_id": _SEPOLIA_CHAIN_ID,
                "chain_id": None,
                "network_match": None,
                "block_number": None,
                "status": "unreachable",
                "error": "web3 package is not installed",
            }
        if not rpc_configured:
            return {
                "rpc_configured": False,
                "connected": False,
                "expected_chain_id": _SEPOLIA_CHAIN_ID,
                "chain_id": None,
                "network_match": None,
                "block_number": None,
                "status": "not_configured",
                "error": "ETHEREUM_RPC_URL is missing or uses a placeholder value",
            }
        try:
            client = self.w3 or Web3(Web3.HTTPProvider(rpc_url, request_kwargs={"timeout": 10}))
            if not client.is_connected():
                return {
                    "rpc_configured": True,
                    "connected": False,
                    "expected_chain_id": _SEPOLIA_CHAIN_ID,
                    "chain_id": None,
                    "network_match": None,
                    "block_number": None,
                    "status": "unreachable",
                    "error": "Ethereum Sepolia RPC node is unreachable",
                }
            chain_id = int(client.eth.chain_id)
            block_num = int(client.eth.block_number)
            network_match = chain_id == _SEPOLIA_CHAIN_ID
            return {
                "rpc_configured": True,
                "connected": True,
                "expected_chain_id": _SEPOLIA_CHAIN_ID,
                "chain_id": chain_id,
                "network_match": network_match,
                "block_number": block_num,
                "status": "healthy" if network_match else "network_mismatch",
                "error": None if network_match else f"Network mismatch: observed chain_id {chain_id}, expected {_SEPOLIA_CHAIN_ID}",
            }
        except Exception as e:
            return {
                "rpc_configured": True,
                "connected": False,
                "expected_chain_id": _SEPOLIA_CHAIN_ID,
                "chain_id": None,
                "network_match": None,
                "block_number": None,
                "status": "unreachable",
                "error": _sanitize_error(e, rpc_url, Config.WALLET_PRIVATE_KEY),
            }

    def get_chain_stats(self):
        if not self.connected:
            return {"total": 0, "suspicious": 0, "connected": False, "error": self.last_error}
        try:
            chain_id = int(self.w3.eth.chain_id)
            if chain_id != _SEPOLIA_CHAIN_ID:
                return {
                    "total": 0,
                    "suspicious": 0,
                    "connected": False,
                    "chain_id": chain_id,
                    "error": f"Network mismatch: expected Sepolia ({_SEPOLIA_CHAIN_ID}), got {chain_id}",
                }
            total = self.contract.functions.getTotalDonations().call()
            suspicious = self.contract.functions.getSuspiciousCount().call()
            balance = self.w3.eth.get_balance(Web3.to_checksum_address(self.wallet_address))
            return {
                "total": total, "suspicious": suspicious, "connected": True,
                "chain_id": chain_id, "block": self.w3.eth.block_number,
                "wallet_eth": float(round(self.w3.from_wei(balance, "ether"), 4)),
                "network": "Sepolia Testnet",
                "error": None,
            }
        except Exception as e:
            return {
                "total": 0,
                "suspicious": 0,
                "connected": False,
                "error": _sanitize_error(e, Config.ETHEREUM_RPC_URL, Config.WALLET_PRIVATE_KEY),
            }

    def get_wallet_balance(self):
        if not self.connected or not self.wallet_address:
            return None
        try:
            balance = self.w3.eth.get_balance(Web3.to_checksum_address(self.wallet_address))
            return float(round(self.w3.from_wei(balance, "ether"), 6))
        except Exception:
            return None


blockchain = BlockchainManager()
