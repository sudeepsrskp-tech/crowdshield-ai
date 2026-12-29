"""Phase 13 tests: Sepolia Web3 receipt verification, ABI log decoding, mismatch checks & RBAC."""

from decimal import Decimal
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from alembic import command
from alembic.config import Config as AlembicConfig
from eth_abi import encode as abi_encode
from fastapi.testclient import TestClient
from hexbytes import HexBytes
from web3 import Web3
from web3.exceptions import TransactionNotFound

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from config import Config
from fastapi_app.blockchain.verifier import SEPOLIA_CHAIN_ID, SepoliaVerifier
from fastapi_app.core.dependencies import CurrentActor, create_actor_token, get_blockchain_verifier
from fastapi_app.core.security import hash_password
from fastapi_app.db import (
    AuditLog,
    BlockchainRecord,
    Campaign,
    Donation,
    User,
    create_engine_for_url,
    create_session_factory,
    get_db,
)
from fastapi_app.main import create_fastapi_app


def _build_donation_stored_log(
    *,
    contract_address: str,
    tx_hash: str,
    transaction_id: int,
    donor_address: str,
    campaign_title: str,
    amount_subunits: int,
    is_suspicious: bool,
    timestamp: int = 1766670000,
) -> dict:
    """Encode a real Ethereum DonationStored event log matching DonationStorage.sol ABI."""
    sig_hash = Web3.keccak(text="DonationStored(uint256,address,string,uint256,bool,uint256)")
    topic_tx_id = HexBytes(transaction_id.to_bytes(32, "big"))
    donor_bytes = bytes.fromhex(Web3.to_checksum_address(donor_address)[2:]).rjust(32, b"\x00")
    data_bytes = abi_encode(
        ["string", "uint256", "bool", "uint256"],
        [campaign_title, amount_subunits, is_suspicious, timestamp],
    )
    return {
        "address": Web3.to_checksum_address(contract_address),
        "topics": [sig_hash, topic_tx_id, HexBytes(donor_bytes)],
        "data": HexBytes(data_bytes),
        "blockNumber": 7123456,
        "transactionHash": HexBytes(tx_hash),
        "transactionIndex": 0,
        "blockHash": HexBytes("0x" + "1" * 64),
        "logIndex": 0,
        "removed": False,
    }


class _FakeEth:
    def __init__(
        self,
        *,
        chain_id: int,
        receipt: dict | None = None,
        raise_not_found: bool = False,
        block_number: int = 7123456,
        receipt_exc: Exception | None = None,
    ):
        self.chain_id = chain_id
        self.block_number = block_number
        self._receipt = receipt
        self._raise_not_found = raise_not_found
        self._receipt_exc = receipt_exc

    def get_transaction_receipt(self, _tx_hash: str):
        if self._receipt_exc is not None:
            raise self._receipt_exc
        if self._raise_not_found:
            raise TransactionNotFound("not mined yet")
        return self._receipt


class _FakeWeb3:
    def __init__(
        self,
        *,
        chain_id: int,
        receipt: dict | None = None,
        raise_not_found: bool = False,
        connected: bool = True,
        block_number: int = 7123456,
        receipt_exc: Exception | None = None,
    ):
        self._connected = connected
        self.eth = _FakeEth(
            chain_id=chain_id,
            receipt=receipt,
            raise_not_found=raise_not_found,
            block_number=block_number,
            receipt_exc=receipt_exc,
        )

    def is_connected(self) -> bool:
        return self._connected


class BlockchainPhase13Tests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "phase13_blockchain.db"
        self.db_url = f"sqlite:///{self.db_path.as_posix()}"

        self._env_patch = patch.dict(
            os.environ,
            {
                "JWT_SECRET_KEY": "synthetic-phase13-jwt-test-secret-32bytes!",
                "SECRET_KEY": "synthetic-phase13-app-secret-key-32bytes!!",
                "DATABASE_URL": self.db_url,
            },
            clear=False,
        )
        self._env_patch.start()

        self._orig_cfg = {
            "BLOCKCHAIN_ENABLED": Config.BLOCKCHAIN_ENABLED,
            "ETHEREUM_RPC_URL": Config.ETHEREUM_RPC_URL,
            "WALLET_PRIVATE_KEY": Config.WALLET_PRIVATE_KEY,
            "CONTRACT_ADDRESS": Config.CONTRACT_ADDRESS,
        }
        self.contract_addr = "0x1234567890abcdef1234567890abcdef12345678"
        Config.BLOCKCHAIN_ENABLED = False
        Config.ETHEREUM_RPC_URL = ""
        Config.WALLET_PRIVATE_KEY = "0x" + "9" * 64
        Config.CONTRACT_ADDRESS = self.contract_addr

        alembic_cfg = AlembicConfig(os.path.join(BACKEND_DIR, "alembic.ini"))
        alembic_cfg.set_main_option("sqlalchemy.url", self.db_url)
        command.upgrade(alembic_cfg, "head")

        self.engine = create_engine_for_url(self.db_url)
        self.SessionLocal = create_session_factory(self.db_url)
        self.SessionLocal.configure(bind=self.engine)

        self.app = create_fastapi_app()

        def _override_get_db():
            db = self.SessionLocal()
            try:
                yield db
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()

        self.app.dependency_overrides[get_db] = _override_get_db
        self.client = TestClient(self.app)

        with self.SessionLocal() as db:
            admin = User(
                username="admin_p13",
                email="admin_p13@example.com",
                password_hash=hash_password("Admin@123"),
                is_admin=True,
                profile_complete=True,
                token_version=1,
            )
            donor = User(
                username="donor_p13",
                email="donor_p13@example.com",
                password_hash=hash_password("Donor@123"),
                is_admin=False,
                profile_complete=True,
                token_version=1,
            )
            db.add_all([admin, donor])
            db.flush()

            camp_pub = Campaign(
                title="Synthetic Hospital Oxygen",
                description="Oxygen concentrator bank.",
                goal_amount=Decimal("50000.00"),
                current_amount=Decimal("1500.00"),
                currency="INR",
                creator_id=donor.id,
                status="approved",
                is_active=True,
            )
            camp_priv = Campaign(
                title="Synthetic Pending Shelter",
                description="Pending approval shelter campaign.",
                goal_amount=Decimal("25000.00"),
                current_amount=Decimal("0.00"),
                currency="INR",
                creator_id=donor.id,
                status="pending",
                is_active=True,
            )
            db.add_all([camp_pub, camp_priv])
            db.flush()

            don = Donation(
                amount=Decimal("1500.00"),
                currency="INR",
                campaign_id=camp_pub.id,
                donor_id=donor.id,
                payment_method="upi",
                payment_status="paid",
                tx_hash="0x" + "a" * 64,
            )
            db.add(don)
            db.flush()

            db.commit()
            self.admin_id = admin.id
            self.donor_id = donor.id
            self.camp_pub_id = camp_pub.id
            self.camp_priv_id = camp_priv.id
            self.donation_id = don.id

        self.admin_headers = {
            "Authorization": f"Bearer {create_actor_token(CurrentActor(user_id=self.admin_id, username='admin_p13', is_admin=True, profile_complete=True))}"
        }
        self.donor_headers = {
            "Authorization": f"Bearer {create_actor_token(CurrentActor(user_id=self.donor_id, username='donor_p13', is_admin=False, profile_complete=True))}"
        }

    def tearDown(self):
        for k, v in self._orig_cfg.items():
            setattr(Config, k, v)
        self.app.dependency_overrides.clear()
        self.engine.dispose()
        self._tmpdir.cleanup()
        self._env_patch.stop()

    def test_public_status_never_exposes_private_keys_and_lists_abi_events(self):
        Config.ETHEREUM_RPC_URL = "https://eth-sepolia.g.alchemy.com/v2/secret-rpc-token-xyz"
        res = self.client.get("/api/v2/blockchain/status")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        raw_text = json.dumps(body)

        self.assertEqual(body["chain_id"], 11155111)
        self.assertEqual(body["network"], "Sepolia Testnet")
        self.assertIn("DonationStored", body["abi_events"])
        self.assertIn("storeDonation", body["abi_functions"])
        self.assertTrue(body["web3_available"])
        self.assertNotIn("9" * 64, raw_text)
        self.assertNotIn("secret-rpc-token-xyz", raw_text)
        self.assertIn("does not verify real-world authenticity", body["disclaimer"])

    def test_real_web3_abi_receipt_decoding_verifies_matching_event_and_audits(self):
        tx_hash = "0x" + "a" * 64
        reg = self.client.post(
            "/api/v2/admin/blockchain/records",
            json={
                "campaign_id": self.camp_pub_id,
                "donation_id": self.donation_id,
                "contract_address": self.contract_addr,
                "tx_hash": tx_hash,
            },
            headers=self.admin_headers,
        )
        self.assertEqual(reg.status_code, 201)
        rec_id = reg.json()["id"]
        self.assertEqual(reg.json()["verification_status"], "pending")

        log_entry = _build_donation_stored_log(
            contract_address=self.contract_addr,
            tx_hash=tx_hash,
            transaction_id=self.donation_id,
            donor_address="0x8436b538af3DF6bBaE2e51CE5553472055D61c4d",
            campaign_title="Synthetic Hospital Oxygen",
            amount_subunits=150000,  # 1500.00 INR in paise
            is_suspicious=False,
        )
        fake_receipt = {
            "status": 1,
            "blockNumber": 7123456,
            "to": Web3.to_checksum_address(self.contract_addr),
            "logs": [log_entry],
        }
        self.app.dependency_overrides[get_blockchain_verifier] = lambda: SepoliaVerifier(
            contract_address=self.contract_addr,
            w3=_FakeWeb3(chain_id=SEPOLIA_CHAIN_ID, receipt=fake_receipt),
        )

        ver = self.client.post(
            "/api/v2/admin/blockchain/verify",
            json={"record_id": rec_id},
            headers=self.admin_headers,
        )
        self.assertEqual(ver.status_code, 200)
        body = ver.json()
        self.assertEqual(body["verification_status"], "verified")
        self.assertTrue(body["rpc_checked"])
        self.assertEqual(body["receipt_status"], 1)
        self.assertEqual(body["chain_id_observed"], 11155111)
        self.assertTrue(body["contract_matched"])
        self.assertEqual(body["decoded_event"]["transaction_id"], self.donation_id)
        self.assertEqual(body["decoded_event"]["amount_subunits"], 150000)
        self.assertEqual(body["record"]["block_number"], 7123456)
        self.assertEqual(body["record"]["verification_status"], "verified")

        with self.SessionLocal() as db:
            db_rec = db.get(BlockchainRecord, rec_id)
            self.assertEqual(db_rec.verification_status, "verified")
            self.assertGreaterEqual(
                db.query(AuditLog).filter(AuditLog.action == "ADMIN_BLOCKCHAIN_TX_VERIFIED").count(),
                1,
            )

    def test_detects_mismatch_reverted_pending_and_missing_rpc_honestly(self):
        tx_hash = "0x" + "b" * 64
        reg = self.client.post(
            "/api/v2/admin/blockchain/records",
            json={
                "campaign_id": self.camp_pub_id,
                "donation_id": self.donation_id,
                "contract_address": self.contract_addr,
                "tx_hash": tx_hash,
            },
            headers=self.admin_headers,
        )
        rec_id = reg.json()["id"]

        # Unconfigured RPC fails closed with 503
        self.assertEqual(
            self.client.post(
                "/api/v2/admin/blockchain/verify",
                json={"record_id": rec_id},
                headers=self.admin_headers,
            ).status_code,
            503,
        )

        # Pending receipt (TransactionNotFound) remains pending cleanly
        self.app.dependency_overrides[get_blockchain_verifier] = lambda: SepoliaVerifier(
            contract_address=self.contract_addr,
            w3=_FakeWeb3(chain_id=SEPOLIA_CHAIN_ID, raise_not_found=True),
        )
        pend = self.client.post(
            "/api/v2/admin/blockchain/verify",
            json={"record_id": rec_id},
            headers=self.admin_headers,
        )
        self.assertEqual(pend.status_code, 200)
        self.assertEqual(pend.json()["verification_status"], "pending")

        # On-chain amount mismatch (50000 subunits != DB 150000 subunits) -> mismatch!
        wrong_amt_log = _build_donation_stored_log(
            contract_address=self.contract_addr,
            tx_hash=tx_hash,
            transaction_id=self.donation_id,
            donor_address="0x8436b538af3DF6bBaE2e51CE5553472055D61c4d",
            campaign_title="Synthetic Hospital Oxygen",
            amount_subunits=50000,
            is_suspicious=False,
        )
        self.app.dependency_overrides[get_blockchain_verifier] = lambda: SepoliaVerifier(
            contract_address=self.contract_addr,
            w3=_FakeWeb3(
                chain_id=SEPOLIA_CHAIN_ID,
                receipt={
                    "status": 1,
                    "blockNumber": 7123500,
                    "to": Web3.to_checksum_address(self.contract_addr),
                    "logs": [wrong_amt_log],
                },
            ),
        )
        mis = self.client.post(
            "/api/v2/admin/blockchain/verify",
            json={"record_id": rec_id},
            headers=self.admin_headers,
        )
        self.assertEqual(mis.status_code, 200)
        self.assertEqual(mis.json()["verification_status"], "mismatch")
        self.assertTrue(any("amount" in r.lower() for r in mis.json()["mismatch_reasons"]))

        # Reverted receipt (status=0) -> failed!
        self.app.dependency_overrides[get_blockchain_verifier] = lambda: SepoliaVerifier(
            contract_address=self.contract_addr,
            w3=_FakeWeb3(
                chain_id=SEPOLIA_CHAIN_ID,
                receipt={"status": 0, "blockNumber": 7123600, "to": Web3.to_checksum_address(self.contract_addr), "logs": []},
            ),
        )
        rev = self.client.post(
            "/api/v2/admin/blockchain/verify",
            json={"record_id": rec_id},
            headers=self.admin_headers,
        )
        self.assertEqual(rev.status_code, 200)
        self.assertEqual(rev.json()["verification_status"], "failed")

    def test_rbac_hides_pending_campaign_records_and_enforces_validation(self):
        tx_hash = "0x" + "c" * 64
        # Malformed hash -> 422
        self.assertEqual(
            self.client.post(
                "/api/v2/admin/blockchain/records",
                json={"campaign_id": self.camp_pub_id, "tx_hash": "not-a-hash"},
                headers=self.admin_headers,
            ).status_code,
            422,
        )
        # Non-admin blocked from admin endpoints (403)
        self.assertEqual(
            self.client.get("/api/v2/admin/blockchain/records", headers=self.donor_headers).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/v2/admin/blockchain/verify",
                json={"tx_hash": tx_hash},
                headers=self.donor_headers,
            ).status_code,
            403,
        )

        # Register record on pending campaign + check visibility rules
        reg = self.client.post(
            "/api/v2/admin/blockchain/records",
            json={"campaign_id": self.camp_priv_id, "tx_hash": tx_hash},
            headers=self.admin_headers,
        )
        self.assertEqual(reg.status_code, 201)

        # Duplicate tx_hash rejected cleanly (409)
        dup = self.client.post(
            "/api/v2/admin/blockchain/records",
            json={"campaign_id": self.camp_priv_id, "tx_hash": tx_hash},
            headers=self.admin_headers,
        )
        self.assertEqual(dup.status_code, 409)

        # Public anonymous visitor cannot view pending campaign blockchain records (404), but owner/admin can
        self.assertEqual(self.client.get(f"/api/v2/campaigns/{self.camp_priv_id}/blockchain").status_code, 404)
        self.assertEqual(
            self.client.get(f"/api/v2/campaigns/{self.camp_priv_id}/blockchain", headers=self.donor_headers).status_code,
            200,
        )
        self.assertEqual(self.client.get(f"/api/v2/campaigns/{self.camp_pub_id}/blockchain").status_code, 200)

    def test_placeholder_detection_health_endpoint_network_mismatch_and_sanitization(self):
        # 1. Placeholder URL variants (including https://your-sepolia-rpc-url) must report unconfigured
        for bad_rpc in (
            "",
            "https://your-sepolia-rpc-url",
            "https://eth-sepolia.g.alchemy.com/v2/YOUR_ALCHEMY_KEY",
            "not-a-valid-url",
        ):
            verifier = SepoliaVerifier(rpc_url=bad_rpc, contract_address=self.contract_addr)
            self.assertFalse(verifier.is_rpc_configured(), f"Expected unconfigured for {bad_rpc!r}")
            health = verifier.check_health()
            self.assertEqual(health.status, "not_configured")
            self.assertFalse(health.reachable)

        # 2. Health endpoint: healthy Sepolia vs network mismatch vs unreachable (never leaking RPC token)
        Config.ETHEREUM_RPC_URL = "https://your-sepolia-rpc-url"
        h_unconf = self.client.get("/api/v2/blockchain/health")
        self.assertEqual(h_unconf.status_code, 200)
        self.assertEqual(h_unconf.json()["status"], "not_configured")

        self.app.dependency_overrides[get_blockchain_verifier] = lambda: SepoliaVerifier(
            contract_address=self.contract_addr,
            w3=_FakeWeb3(chain_id=SEPOLIA_CHAIN_ID, connected=True, block_number=7123999),
        )
        h_ok = self.client.get("/api/v2/blockchain/health")
        self.assertEqual(h_ok.status_code, 200)
        self.assertEqual(h_ok.json()["status"], "healthy")
        self.assertTrue(h_ok.json()["network_match"])
        self.assertEqual(h_ok.json()["chain_id_observed"], 11155111)
        self.assertEqual(h_ok.json()["block_number"], 7123999)

        self.app.dependency_overrides[get_blockchain_verifier] = lambda: SepoliaVerifier(
            contract_address=self.contract_addr,
            w3=_FakeWeb3(chain_id=1, connected=True, block_number=21000000),
        )
        h_mis = self.client.get("/api/v2/blockchain/health")
        self.assertEqual(h_mis.status_code, 200)
        self.assertEqual(h_mis.json()["status"], "network_mismatch")
        self.assertFalse(h_mis.json()["network_match"])

        secret_rpc = "https://eth-sepolia.g.alchemy.com/v2/secret-rpc-token-999"
        self.app.dependency_overrides[get_blockchain_verifier] = lambda: SepoliaVerifier(
            rpc_url=secret_rpc,
            contract_address=self.contract_addr,
            w3=_FakeWeb3(
                chain_id=SEPOLIA_CHAIN_ID,
                connected=True,
                receipt_exc=RuntimeError(f"504 upstream error calling {secret_rpc}/ext"),
            ),
        )
        # RPC failure on verify must sanitize RPC URL token out of error response
        err_ver = self.client.post(
            "/api/v2/admin/blockchain/verify",
            json={"tx_hash": "0x" + "a" * 64},
            headers=self.admin_headers,
        )
        self.assertEqual(err_ver.status_code, 502)
        self.assertNotIn("secret-rpc-token-999", err_ver.text)

        # Wrong network verify must fail as mismatch immediately instead of misleadingly returning "pending"
        self.app.dependency_overrides[get_blockchain_verifier] = lambda: SepoliaVerifier(
            contract_address=self.contract_addr,
            w3=_FakeWeb3(chain_id=1, connected=True, raise_not_found=True),
        )
        wrong_net = self.client.post(
            "/api/v2/admin/blockchain/verify",
            json={"tx_hash": "0x" + "a" * 64},
            headers=self.admin_headers,
        )
        self.assertEqual(wrong_net.status_code, 200)
        self.assertEqual(wrong_net.json()["verification_status"], "mismatch")
        self.assertEqual(wrong_net.json()["chain_id_observed"], 1)

        # Invalid hex characters rejected cleanly (422)
        bad_hex = self.client.post(
            "/api/v2/admin/blockchain/verify",
            json={"tx_hash": "0x" + "g" * 64},
            headers=self.admin_headers,
        )
        self.assertEqual(bad_hex.status_code, 422)

    def test_reads_stored_donation_tx_hashes_and_verifies_raw_hash_with_db_amount(self):
        # Admin records endpoint exposes unregistered Donation.tx_hash rows read-only
        listed = self.client.get(
            f"/api/v2/admin/blockchain/records?campaign_id={self.camp_pub_id}",
            headers=self.admin_headers,
        )
        self.assertEqual(listed.status_code, 200)
        body = listed.json()
        self.assertEqual(body["count"], 0)
        self.assertEqual(len(body["stored_donation_hashes"]), 1)
        stored = body["stored_donation_hashes"][0]
        self.assertEqual(stored["donation_id"], self.donation_id)
        self.assertEqual(stored["tx_hash"], "0x" + "a" * 64)
        self.assertTrue(stored["valid_tx_hash"])

        # Verifying raw tx_hash directly matches Donation.id + Donation.amount against DonationStored event
        log_entry = _build_donation_stored_log(
            contract_address=self.contract_addr,
            tx_hash="0x" + "a" * 64,
            transaction_id=self.donation_id,
            donor_address="0x8436b538af3DF6bBaE2e51CE5553472055D61c4d",
            campaign_title="Synthetic Hospital Oxygen",
            amount_subunits=150000,
            is_suspicious=False,
        )
        self.app.dependency_overrides[get_blockchain_verifier] = lambda: SepoliaVerifier(
            contract_address=self.contract_addr,
            w3=_FakeWeb3(
                chain_id=SEPOLIA_CHAIN_ID,
                receipt={
                    "status": 1,
                    "blockNumber": 7123777,
                    "to": Web3.to_checksum_address(self.contract_addr),
                    "logs": [log_entry],
                },
            ),
        )
        ver = self.client.post(
            "/api/v2/admin/blockchain/verify",
            json={"tx_hash": "0x" + "a" * 64, "expected_campaign_id": self.camp_pub_id},
            headers=self.admin_headers,
        )
        self.assertEqual(ver.status_code, 200)
        res_json = ver.json()
        self.assertEqual(res_json["verification_status"], "verified")
        self.assertEqual(res_json["tx_hash"], "0x" + "a" * 64)
        self.assertEqual(res_json["block_number"], 7123777)
        self.assertEqual(res_json["receipt_status"], 1)

    def test_flask_blockchain_manager_placeholder_and_error_sanitization(self):
        from blockchain import BlockchainManager

        Config.ETHEREUM_RPC_URL = "https://your-sepolia-rpc-url"
        mgr = BlockchainManager()
        health = mgr.get_health()
        self.assertFalse(health["rpc_configured"])
        self.assertEqual(health["status"], "not_configured")

        Config.ETHEREUM_RPC_URL = "https://eth-sepolia.g.alchemy.com/v2/secret-flask-token-123"
        with patch("blockchain.Web3", side_effect=RuntimeError("conn error https://eth-sepolia.g.alchemy.com/v2/secret-flask-token-123")):
            err_health = mgr.get_health()
        self.assertEqual(err_health["status"], "unreachable")
        self.assertNotIn("secret-flask-token-123", str(err_health["error"]))


if __name__ == "__main__":
    unittest.main()

