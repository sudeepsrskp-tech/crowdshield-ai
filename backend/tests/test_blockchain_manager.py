
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import blockchain


class TestBlockchainManagerStoreDonation(unittest.TestCase):

    def setUp(self):
        self.manager = blockchain.BlockchainManager.__new__(
            blockchain.BlockchainManager
        )
        self.manager.connected = True
        self.manager.last_error = None

        self.wallet = "0x8436b538af3DF6bBaE2e51CE5553472055D61c4d"
        self.tx_hash = b"\x12" * 32

        self.account = MagicMock()
        self.account.address = self.wallet
        self.account.sign_transaction.return_value = SimpleNamespace(
            raw_transaction=b"signed-transaction"
        )

        self.function = MagicMock()
        self.function.estimate_gas.return_value = 100000
        self.function.build_transaction.return_value = {"test": "transaction"}

        self.contract = MagicMock()
        self.contract.functions.storeDonation.return_value = self.function

        self.manager.contract = self.contract

        self.web3 = MagicMock()
        self.web3.eth.chain_id = 11155111
        self.web3.eth.gas_price = 100
        self.web3.eth.get_transaction_count.return_value = 5
        self.web3.eth.account = MagicMock()
        self.web3.eth.account.sign_transaction.return_value = (
            self.account.sign_transaction.return_value
        )
        self.web3.eth.send_raw_transaction.return_value = self.tx_hash
        self.web3.to_hex.return_value = "0x" + self.tx_hash.hex()

        self.manager.w3 = self.web3

    @patch.object(blockchain.Account, "from_key")
    def test_successful_confirmation(self, mock_from_key):
        mock_from_key.return_value = self.account
        self.web3.eth.wait_for_transaction_receipt.return_value = (
            SimpleNamespace(status=1)
        )

        result = self.manager.store_donation(
            1, "Test Campaign", 100, 0.25, False
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["tx_hash"], "0x" + self.tx_hash.hex())
        self.assertIsNone(result["error"])

    @patch.object(blockchain.Account, "from_key")
    def test_reverted_transaction(self, mock_from_key):
        mock_from_key.return_value = self.account
        self.web3.eth.wait_for_transaction_receipt.return_value = (
            SimpleNamespace(status=0)
        )

        result = self.manager.store_donation(
            2, "Test Campaign", 100, 0.25, True
        )

        self.assertFalse(result["success"])
        self.assertEqual(result["tx_hash"], "0x" + self.tx_hash.hex())
        self.assertIn("reverted", result["error"].lower())

    @patch.object(blockchain.Account, "from_key")
    def test_receipt_timeout_preserves_transaction_hash(self, mock_from_key):
        mock_from_key.return_value = self.account
        self.web3.eth.wait_for_transaction_receipt.side_effect = TimeoutError(
            "Receipt confirmation timed out"
        )

        result = self.manager.store_donation(
            3, "Test Campaign", 100, 0.25, False
        )

        self.assertFalse(result["success"])
        self.assertEqual(result["tx_hash"], "0x" + self.tx_hash.hex())
        self.assertIn("confirmation could not be retrieved", result["error"])

    def test_disconnected_manager_does_not_send_transaction(self):
        self.manager.connected = False
        self.manager.last_error = "Test disconnection"

        result = self.manager.store_donation(
            4, "Test Campaign", 100, 0.25, False
        )

        self.assertFalse(result["success"])
        self.assertIsNone(result["tx_hash"])
        self.assertEqual(result["error"], "Test disconnection")


if __name__ == "__main__":
    unittest.main()
