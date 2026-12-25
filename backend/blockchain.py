# blockchain.py - Ethereum Sepolia integration via Web3.py.
#
# This talks to the DonationStorage smart contract (contracts/DonationStorage.sol).
# If BLOCKCHAIN_ENABLED=False (or config is incomplete) the app still works
# perfectly - donations are just saved to MySQL without an on-chain tx_hash.

from config import Config

try:
    from web3 import Web3
    from web3.exceptions import ContractLogicError
    from eth_account import Account
    _WEB3_AVAILABLE = True
except ImportError:
    _WEB3_AVAILABLE = False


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

    def _is_placeholder(self, val, markers):
        if not val:
            return True
        upper = val.upper()
        return any(m in upper for m in markers)

    def _initialize(self):
        try:
            if self._is_placeholder(Config.ETHEREUM_RPC_URL, ("YOUR_ALCHEMY_KEY",)):
                self.last_error = "ETHEREUM_RPC_URL is not configured in .env"
                print(f"Blockchain: {self.last_error}")
                return
            if self._is_placeholder(Config.CONTRACT_ADDRESS, ("YOUR_DEPLOYED_CONTRACT",)) or \
               self._is_placeholder(Config.WALLET_PRIVATE_KEY, ("YOUR_PRIVATE_KEY",)):
                self.last_error = "CONTRACT_ADDRESS or WALLET_PRIVATE_KEY not configured in .env"
                print(f"Blockchain: {self.last_error}")
                return

            self.w3 = Web3(Web3.HTTPProvider(Config.ETHEREUM_RPC_URL, request_kwargs={"timeout": 10}))
            if not self.w3.is_connected():
                self.last_error = "Could not connect to Ethereum RPC node"
                print(f"Blockchain: {self.last_error}. Check ETHEREUM_RPC_URL.")
                return

            if self._is_placeholder(self.wallet_address, ("YOUR_WALLET_ADDRESS",)):
                self.wallet_address = Account.from_key(Config.WALLET_PRIVATE_KEY).address

            checksum_address = Web3.to_checksum_address(Config.CONTRACT_ADDRESS)
            self.contract = self.w3.eth.contract(address=checksum_address, abi=Config.CONTRACT_ABI)
            self.connected = True
            self.last_error = None
            print(f"Blockchain: connected to Sepolia, contract at {Config.CONTRACT_ADDRESS}")
        except Exception as e:
            self.last_error = str(e)
            print(f"Blockchain initialization error: {e}")
            self.connected = False

    def store_donation(self, donation_id, campaign_title, amount, anomaly_score, is_suspicious):
        if not self.connected:
            return {"success": False, "tx_hash": None, "error": self.last_error or "Blockchain not connected"}
        try:
            donor_address = Web3.to_checksum_address("0x0000000000000000000000000000000000000000")
            amount_subunits = int(round(amount * 100))
            fraud_score_int = int(round(anomaly_score * 10000))

            account = Account.from_key(Config.WALLET_PRIVATE_KEY)
            sender = Web3.to_checksum_address(account.address)
            nonce = self.w3.eth.get_transaction_count(sender, "pending")
            gas_price = self.w3.eth.gas_price
            chain_id = self.w3.eth.chain_id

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
            return {"success": True, "tx_hash": tx_hash_hex, "error": None}

        except ContractLogicError as e:
            return {"success": False, "tx_hash": None, "error": f"Smart contract error: {e}"}
        except Exception as e:
            return {"success": False, "tx_hash": None, "error": f"Blockchain transaction failed: {e}"}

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

    def get_chain_stats(self):
        if not self.connected:
            return {"total": 0, "suspicious": 0, "connected": False, "error": self.last_error}
        try:
            total = self.contract.functions.getTotalDonations().call()
            suspicious = self.contract.functions.getSuspiciousCount().call()
            balance = self.w3.eth.get_balance(Web3.to_checksum_address(self.wallet_address))
            return {
                "total": total, "suspicious": suspicious, "connected": True,
                "chain_id": self.w3.eth.chain_id, "block": self.w3.eth.block_number,
                "wallet_eth": float(round(self.w3.from_wei(balance, "ether"), 4)),
                "network": "Sepolia Testnet",
                "error": None,
            }
        except Exception as e:
            return {"total": 0, "suspicious": 0, "connected": False, "error": str(e)}

    def get_wallet_balance(self):
        if not self.connected or not self.wallet_address:
            return None
        try:
            balance = self.w3.eth.get_balance(Web3.to_checksum_address(self.wallet_address))
            return float(round(self.w3.from_wei(balance, "ether"), 6))
        except Exception:
            return None


blockchain = BlockchainManager()
