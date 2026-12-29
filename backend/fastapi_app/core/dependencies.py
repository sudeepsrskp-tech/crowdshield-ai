"""FastAPI dependency injection helpers for JWT actors, live DB users, and services."""

import json

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy.orm import Session

import payment_gateway as pg

from ..blockchain.verifier import SepoliaVerifier
from ..db.models import User
from ..db.session import get_db
from ..documents.storage import PrivateStorage
from ..llm.client import BoundedLLMClient
from ..repositories.auth_repo import AuthRepository
from ..repositories.campaign_orm_repo import CampaignOrmRepository
from ..repositories.campaign_repo import CampaignRepository
from ..repositories.document_repo import DocumentRepository
from ..repositories.payment_repo import PaymentRepository
from ..services.auth_service import AuthService
from ..services.blockchain_service import BlockchainService
from ..services.campaign_service import CampaignService
from ..services.document_service import DocumentService
from ..services.investigation_service import InvestigationService
from ..services.llm_service import LLMService
from ..services.payment_service import PaymentService
from ..services.rag_service import RagService
from ..services.risk_service import RiskService
from ..workers.celery_app import OcrTaskDispatcher
from .errors import BlockedAccountError, BusinessValidationError, ForbiddenError, UnauthorizedError
from .gateway_adapter import PaymentGatewayAdapter
from .security import create_access_token, decode_access_token

_bearer_scheme = HTTPBearer(auto_error=False)


class CurrentActor(BaseModel):
    """Represents the authenticated caller extracted from a verified Bearer JWT."""

    user_id: int
    username: str
    is_admin: bool = False
    profile_complete: bool = False
    token_version: int = 1


def create_actor_token(actor: CurrentActor, ttl_seconds: int = 3600) -> str:
    """Create a signed JWT for the given actor (shared across Phase 4+ tests and auth flows)."""
    token, _ = create_access_token(
        user_id=actor.user_id,
        username=actor.username,
        is_admin=actor.is_admin,
        profile_complete=actor.profile_complete,
        token_version=actor.token_version,
        ttl_seconds=ttl_seconds,
    )
    return token


def verify_actor_token(token: str) -> CurrentActor:
    """Verify a Bearer JWT and project it into CurrentActor."""
    claims = decode_access_token(token)
    return CurrentActor(**claims)


def get_optional_actor(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> CurrentActor | None:
    """Return the authenticated actor if a Bearer JWT was supplied, else None."""
    if credentials is None:
        return None
    if credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Unsupported authentication scheme")
    return verify_actor_token(credentials.credentials)


def require_authenticated_actor(
    actor: CurrentActor | None = Depends(get_optional_actor),
) -> CurrentActor:
    """Reject unauthenticated callers with HTTP 401."""
    if actor is None:
        raise UnauthorizedError("Authentication required")
    return actor


def require_complete_profile_actor(
    actor: CurrentActor = Depends(require_authenticated_actor),
) -> CurrentActor:
    """Enforce profile verification before protected creator actions (HTTP 403)."""
    if not actor.profile_complete:
        raise ForbiddenError("Please complete and verify your profile before creating a campaign.")
    return actor


def require_admin_actor(
    actor: CurrentActor = Depends(require_authenticated_actor),
) -> CurrentActor:
    """Restrict administrative endpoints to admin accounts (HTTP 403)."""
    if not actor.is_admin:
        raise ForbiddenError("Administrator privileges required")
    return actor


def get_auth_repository(db: Session = Depends(get_db)) -> AuthRepository:
    """Provide a SQLAlchemy-backed AuthRepository bound to the current request Session."""
    return AuthRepository(db=db)


def get_auth_service(repo: AuthRepository = Depends(get_auth_repository)) -> AuthService:
    """Provide an AuthService wired to its AuthRepository dependency."""
    return AuthService(repo=repo)


def require_live_user(
    actor: CurrentActor = Depends(require_authenticated_actor),
    service: AuthService = Depends(get_auth_service),
) -> User:
    """Verify JWT claims against the live database record (exists, token_version, active block)."""
    user = service.repo.get_user_by_id(actor.user_id)
    if not user:
        raise UnauthorizedError("User account no longer exists.")

    if int(user.token_version or 1) != int(actor.token_version):
        raise UnauthorizedError("Session has been revoked; please sign in again.")

    active_block = service.resolve_active_block(user)
    if active_block is not None:
        from datetime import datetime, timezone
        from ..repositories.auth_repo import as_utc

        blocked_until = as_utc(active_block.blocked_until)
        remaining = int(max(0, (blocked_until - datetime.now(timezone.utc)).total_seconds())) if blocked_until else 0
        raise BlockedAccountError(
            blocked_until_iso=blocked_until.isoformat() if blocked_until else None,
            remaining_seconds=remaining,
        )
    return user


def require_live_admin(user: User = Depends(require_live_user)) -> User:
    """Enforce administrator RBAC against the verified live User model."""
    if not bool(user.is_admin):
        raise ForbiddenError("Administrator privileges required")
    return user


def get_optional_live_user(
    actor: CurrentActor | None = Depends(get_optional_actor),
    service: AuthService = Depends(get_auth_service),
) -> User | None:
    """Resolve live User if an optional Bearer token was passed, else None."""
    if actor is None:
        return None
    user = service.repo.get_user_by_id(actor.user_id)
    if not user or int(user.token_version or 1) != int(actor.token_version):
        raise UnauthorizedError("Invalid or revoked authentication token.")
    active_block = service.resolve_active_block(user)
    if active_block is not None:
        from datetime import datetime, timezone
        from ..repositories.auth_repo import as_utc

        blocked_until = as_utc(active_block.blocked_until)
        remaining = int(max(0, (blocked_until - datetime.now(timezone.utc)).total_seconds())) if blocked_until else 0
        raise BlockedAccountError(
            blocked_until_iso=blocked_until.isoformat() if blocked_until else None,
            remaining_seconds=remaining,
        )
    return user


def get_campaign_repository() -> CampaignRepository:
    """Provide a CampaignRepository instance (easily overridable in tests)."""
    return CampaignRepository()


def get_campaign_service(
    repo: CampaignRepository = Depends(get_campaign_repository),
) -> CampaignService:
    """Provide a CampaignService wired to its repository dependency."""
    return CampaignService(repo=repo)


def get_campaign_orm_repository(db: Session = Depends(get_db)) -> CampaignOrmRepository:
    """Provide a SQLAlchemy-backed campaign repository for ACID CRUD operations."""
    return CampaignOrmRepository(db=db)


def get_campaign_orm_service(
    repo: CampaignOrmRepository = Depends(get_campaign_orm_repository),
) -> CampaignService:
    """Provide a CampaignService bound to SQLAlchemy Session transactions."""
    return CampaignService(repo=repo)


def get_payment_repository(db: Session = Depends(get_db)) -> PaymentRepository:
    """Provide a SQLAlchemy PaymentRepository bound to the current transaction."""
    return PaymentRepository(db=db)


def get_gateway_adapter(db: Session = Depends(get_db)) -> PaymentGatewayAdapter:
    """Provide the gateway adapter (Razorpay HTTP or local SQLAlchemy Sandbox)."""
    return PaymentGatewayAdapter(db=db)


def get_payment_service(
    repo: PaymentRepository = Depends(get_payment_repository),
    gateway: PaymentGatewayAdapter = Depends(get_gateway_adapter),
) -> PaymentService:
    """Provide a PaymentService wired to repository and gateway adapter dependencies."""
    return PaymentService(repo=repo, gateway=gateway)


def get_risk_service(db: Session = Depends(get_db)) -> RiskService:
    """Provide an admin RiskService bound to the active database session."""
    return RiskService(db=db)


def get_document_repository(db: Session = Depends(get_db)) -> DocumentRepository:
    """Provide a SQLAlchemy DocumentRepository bound to the request transaction."""
    return DocumentRepository(db=db)


def get_private_storage() -> PrivateStorage:
    """Provide PrivateStorage pointing at the non-public upload directory."""
    return PrivateStorage()


def get_document_service(
    repo: DocumentRepository = Depends(get_document_repository),
    storage: PrivateStorage = Depends(get_private_storage),
) -> DocumentService:
    """Provide DocumentService wired to DB repo and private non-public storage."""
    return DocumentService(repo=repo, storage=storage)


def get_ocr_dispatcher() -> OcrTaskDispatcher:
    """Provide resilient Celery/Redis OCR dispatcher (degrades gracefully if offline)."""
    return OcrTaskDispatcher()


def get_llm_client() -> BoundedLLMClient:
    """Provide configured bounded LLM & embedding client (overridable in tests)."""
    return BoundedLLMClient()


def get_llm_service(
    db: Session = Depends(get_db),
    client: BoundedLLMClient = Depends(get_llm_client),
) -> LLMService:
    """Provide admin LLMService wired to active DB session and bounded LLM client."""
    return LLMService(db=db, client=client)


def get_rag_service(
    db: Session = Depends(get_db),
    client: BoundedLLMClient = Depends(get_llm_client),
) -> RagService:
    """Provide admin RagService wired to active DB session and bounded LLM client."""
    return RagService(db=db, llm_client=client)


def get_investigation_service(
    db: Session = Depends(get_db),
    client: BoundedLLMClient = Depends(get_llm_client),
) -> InvestigationService:
    """Provide admin InvestigationService backed by read-only LangGraph tools and LLM client."""
    return InvestigationService(db=db, llm_client=client)


def get_blockchain_verifier() -> SepoliaVerifier:
    """Provide read-only Ethereum Sepolia verifier (overridable in tests)."""
    return SepoliaVerifier()


def get_blockchain_service(
    db: Session = Depends(get_db),
    verifier: SepoliaVerifier = Depends(get_blockchain_verifier),
) -> BlockchainService:
    """Provide BlockchainService backed by DB audit repo and read-only SepoliaVerifier."""
    return BlockchainService(db=db, verifier=verifier)


async def reject_sensitive_payment_body(request: Request) -> None:
    """Reject any request payload carrying raw card numbers, CVVs, PINs, or bank secrets."""
    raw = await request.body()
    if not raw:
        return
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return
    if pg.contains_sensitive_payment_fields(parsed):
        raise BusinessValidationError(
            "Raw card numbers, CVVs, PINs, and bank account details must never be sent to or stored by the server.",
            code="sensitive_payment_data_rejected",
            status_code=400,
        )
