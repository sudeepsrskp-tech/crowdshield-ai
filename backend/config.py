# config.py - Central app configuration.
# All secrets come from environment variables (.env file) - nothing is
# hardcoded here. Copy .env.example to .env and fill in your own values.

import os
from dotenv import load_dotenv

_ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
load_dotenv(_ENV_PATH, override=True)


def _bool(name, default="False"):
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


class Config:
    # Flask & Shared JWT Auth
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-insecure-key")
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "").strip()
    JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256").strip() or "HS256"
    JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "60"))
    DEBUG = _bool("FLASK_DEBUG", "True")
    FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")
    TRUST_PROXY_HEADERS = _bool("TRUST_PROXY_HEADERS", "False")

    # MySQL
    MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
    MYSQL_USER = os.getenv("MYSQL_USER", "root")
    MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
    MYSQL_DB = os.getenv("MYSQL_DB", "crowdfunding_db")
    MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))

    # PostgreSQL / SQLAlchemy (CrowdShield AI ORM + Alembic)
    DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
    VECTOR_EMBEDDING_DIM = int(os.getenv("VECTOR_EMBEDDING_DIM", "384"))

    # Blockchain
    BLOCKCHAIN_ENABLED = _bool("BLOCKCHAIN_ENABLED", "False")
    ETHEREUM_RPC_URL = os.getenv("ETHEREUM_RPC_URL", "")
    WALLET_PRIVATE_KEY = os.getenv("WALLET_PRIVATE_KEY", "")
    WALLET_ADDRESS = os.getenv("WALLET_ADDRESS", "")
    CONTRACT_ADDRESS = os.getenv("CONTRACT_ADDRESS", "")
    ETHERSCAN_BASE_URL = "https://sepolia.etherscan.io/tx/"
    ML_MODEL_PATH = os.path.join(os.path.dirname(__file__), "ml_model.pkl")

    # Keystroke biometrics
    KEYSTROKE_UNCERTAINTY_THRESHOLD = float(os.getenv("KEYSTROKE_UNCERTAINTY_THRESHOLD", "1.5"))
    KEYSTROKE_SUSPICION_THRESHOLD = float(os.getenv("KEYSTROKE_SUSPICION_THRESHOLD", "2.5"))
    KEYSTROKE_ENCRYPTION_KEY = os.getenv("KEYSTROKE_ENCRYPTION_KEY", "")
    KEYSTROKE_FALLBACK_TOKEN_TTL = int(os.getenv("KEYSTROKE_FALLBACK_TOKEN_TTL", "300"))
    LOGIN_BLOCK_HOURS = int(os.getenv("LOGIN_BLOCK_HOURS", "6"))
    MAX_FAILED_LOGIN_ATTEMPTS = int(os.getenv("MAX_FAILED_LOGIN_ATTEMPTS", "3"))
    POW_DIFFICULTY = int(os.getenv("POW_DIFFICULTY", "4"))

    # Currency & payment-provider defaults
    DEFAULT_CURRENCY = os.getenv("DEFAULT_CURRENCY", "INR").strip().upper() or "INR"
    PAYMENT_CURRENCY = os.getenv("PAYMENT_CURRENCY", "INR").strip().upper() or "INR"
    USD_TO_INR_RATE = float(os.getenv("USD_TO_INR_RATE", "85.0"))

    # Payment gateway (Razorpay INR or local zero-money sandbox) & webhook verification
    PAYMENT_GATEWAY_MODE = os.getenv("PAYMENT_GATEWAY_MODE", "razorpay").strip().lower() or "razorpay"
    ALLOW_SANDBOX_IN_PRODUCTION = _bool("ALLOW_SANDBOX_IN_PRODUCTION", "False")
    SANDBOX_PAYMENT_SECRET = os.getenv("SANDBOX_PAYMENT_SECRET", "").strip()
    PAYMENT_PROVIDER = os.getenv("PAYMENT_PROVIDER", "razorpay").strip().lower() or "razorpay"
    RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "").strip()
    RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "").strip()
    RAZORPAY_WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET", "").strip()
    RAZORPAY_VERIFY_PROVIDER_API = _bool("RAZORPAY_VERIFY_PROVIDER_API", "True")
    PAYMENT_WEBHOOK_SECRET = os.getenv("PAYMENT_WEBHOOK_SECRET", "")
    PAYMENT_WEBHOOK_TOLERANCE_SECONDS = int(os.getenv("PAYMENT_WEBHOOK_TOLERANCE_SECONDS", "300"))
    FRAUD_HIGH_AMOUNT_THRESHOLD = float(os.getenv("FRAUD_HIGH_AMOUNT_THRESHOLD", "250000"))
    FRAUD_FREQUENCY_THRESHOLD = int(os.getenv("FRAUD_FREQUENCY_THRESHOLD", "4"))
    FRAUD_PAYMENT_FAILURES_THRESHOLD = int(os.getenv("FRAUD_PAYMENT_FAILURES_THRESHOLD", "3"))
    FRAUD_RAPID_CHANGES_THRESHOLD = int(os.getenv("FRAUD_RAPID_CHANGES_THRESHOLD", "3"))

    # Private document uploads, Celery/Redis async worker, and OCR
    PRIVATE_UPLOAD_DIR = os.getenv(
        "PRIVATE_UPLOAD_DIR",
        os.path.join(os.path.dirname(__file__), "private_uploads"),
    ).strip()
    MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(5 * 1024 * 1024)))
    REDIS_URL = os.getenv("REDIS_URL", "").strip()
    CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "").strip()
    CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", "").strip()
    CELERY_TASK_ALWAYS_EAGER = _bool("CELERY_TASK_ALWAYS_EAGER", "False")
    TESSERACT_CMD = os.getenv("TESSERACT_CMD", "").strip()

    # Bounded LLM & Embeddings (Phase 10 - keep real API keys in .env only)
    LLM_PROVIDER = os.getenv("LLM_PROVIDER", "openai").strip().lower() or "openai"
    LLM_API_KEY = os.getenv("LLM_API_KEY", "").strip()
    LLM_BASE_URL = os.getenv("LLM_BASE_URL", "").strip()
    _DEFAULT_CHAT_MODELS = {
        "openai": "gpt-4o-mini",
        "gemini": "gemini-2.5-flash",
        "ollama": "llama3.2",
    }
    _DEFAULT_EMB_MODELS = {
        "openai": "text-embedding-3-small",
        "gemini": "gemini-embedding-001",
        "ollama": "nomic-embed-text",
    }
    LLM_MODEL = os.getenv("LLM_MODEL", "").strip() or _DEFAULT_CHAT_MODELS.get(LLM_PROVIDER, "gpt-4o-mini")
    LLM_EMBEDDING_MODEL = (
        os.getenv("LLM_EMBEDDING_MODEL", "").strip()
        or _DEFAULT_EMB_MODELS.get(LLM_PROVIDER, "text-embedding-3-small")
    )
    LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.1"))
    LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", "20.0"))
    LLM_MAX_INPUT_TOKENS = int(os.getenv("LLM_MAX_INPUT_TOKENS", "3000"))
    LLM_MAX_OUTPUT_TOKENS = int(os.getenv("LLM_MAX_OUTPUT_TOKENS", "700"))

    CONTRACT_ABI = [
        {"inputs": [], "stateMutability": "nonpayable", "type": "constructor"},
        {
            "anonymous": False,
            "inputs": [
                {"indexed": True, "internalType": "uint256", "name": "transactionId", "type": "uint256"},
                {"indexed": True, "internalType": "address", "name": "donor", "type": "address"},
                {"indexed": False, "internalType": "string", "name": "campaign", "type": "string"},
                {"indexed": False, "internalType": "uint256", "name": "amount", "type": "uint256"},
                {"indexed": False, "internalType": "bool", "name": "isSuspicious", "type": "bool"},
                {"indexed": False, "internalType": "uint256", "name": "timestamp", "type": "uint256"},
            ],
            "name": "DonationStored",
            "type": "event",
        },
        {
            "inputs": [
                {"internalType": "uint256", "name": "_transactionId", "type": "uint256"},
                {"internalType": "address", "name": "_donor", "type": "address"},
                {"internalType": "string", "name": "_campaign", "type": "string"},
                {"internalType": "uint256", "name": "_amount", "type": "uint256"},
                {"internalType": "int256", "name": "_fraudScore", "type": "int256"},
                {"internalType": "bool", "name": "_isSuspicious", "type": "bool"},
            ],
            "name": "storeDonation",
            "outputs": [],
            "stateMutability": "nonpayable",
            "type": "function",
        },
        {
            "inputs": [],
            "name": "getAllDonations",
            "outputs": [
                {
                    "components": [
                        {"internalType": "uint256", "name": "transactionId", "type": "uint256"},
                        {"internalType": "address", "name": "donor", "type": "address"},
                        {"internalType": "string", "name": "campaign", "type": "string"},
                        {"internalType": "uint256", "name": "amount", "type": "uint256"},
                        {"internalType": "int256", "name": "fraudScore", "type": "int256"},
                        {"internalType": "bool", "name": "isSuspicious", "type": "bool"},
                        {"internalType": "uint256", "name": "timestamp", "type": "uint256"},
                    ],
                    "internalType": "struct DonationStorage.Donation[]",
                    "name": "",
                    "type": "tuple[]",
                }
            ],
            "stateMutability": "view",
            "type": "function",
        },
        {
            "inputs": [],
            "name": "getTotalDonations",
            "outputs": [{"internalType": "uint256", "name": "", "type": "uint256"}],
            "stateMutability": "view",
            "type": "function",
        },
        {
            "inputs": [],
            "name": "getSuspiciousCount",
            "outputs": [{"internalType": "uint256", "name": "", "type": "uint256"}],
            "stateMutability": "view",
            "type": "function",
        },
    ]
