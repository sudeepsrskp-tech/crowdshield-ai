"""Campaign HTTP routes: public browse, creator CRUD, and admin approval/rejection."""

from datetime import datetime, timezone
from typing import Literal
from fastapi import APIRouter, Body, Depends, Path, Query, status

from ..core.dependencies import (
    CurrentActor,
    get_campaign_orm_service,
    get_campaign_service,
    get_optional_actor,
    require_complete_profile_actor,
    require_live_admin,
    require_live_user,
)
from ..core.errors import BlockedAccountError, ForbiddenError, UnauthorizedError
from ..db.models import User
from ..repositories.auth_repo import AuthRepository, as_utc
from ..services.auth_service import AuthService
from ..schemas.campaign import (
    CampaignAnonymizeRequest,
    CampaignAnonymizeResponse,
    CampaignArchiveResponse,
    CampaignCreate,
    CampaignCreateResponse,
    CampaignDeleteResponse,
    CampaignFilter,
    CampaignListResponse,
    CampaignPermanentDeleteRequest,
    CampaignPermanentDeleteResponse,
    CampaignRead,
    CampaignRejectRequest,
    CampaignSort,
    CampaignUpdate,
)
from ..services.campaign_service import CampaignService

router = APIRouter(prefix="/campaigns", tags=["Campaigns (v2)"])
admin_router = APIRouter(prefix="/admin/campaigns", tags=["Admin Campaigns (v2)"])


@router.get("", response_model=CampaignListResponse, summary="List public approved campaigns")
def list_campaigns(
    q: str = Query(default="", max_length=120, description="Optional search text"),
    filter_by: CampaignFilter = Query(default="all", alias="filter"),
    sort_by: CampaignSort = Query(default="newest", alias="sort"),
    service: CampaignService = Depends(get_campaign_service),
) -> CampaignListResponse:
    """List approved, active crowdfunding campaigns with INR totals."""
    return service.list_public_campaigns(search=q, filter_by=filter_by, sort_by=sort_by)


# NOTE: Declared BEFORE /{campaign_id} so FastAPI never tries parsing "mine" as an integer ID.
@router.get("/mine", response_model=CampaignListResponse, summary="List caller's own campaigns")
def list_my_campaigns(
    user: User = Depends(require_live_user),
    service: CampaignService = Depends(get_campaign_orm_service),
) -> CampaignListResponse:
    """Return every campaign created by the authenticated caller (pending, approved, rejected)."""
    return service.list_my_campaigns(user)


def _resolve_live_actor_when_orm(
    actor: CurrentActor | None,
    service: CampaignService,
) -> CurrentActor | None:
    """When ORM session is attached, verify actor against live User (revocation, block, demotion)."""
    if actor is None:
        return None
    db = getattr(service.repo, "db", None)
    if db is None:
        return actor
    auth_repo = AuthRepository(db=db)
    user = auth_repo.get_user_by_id(actor.user_id)
    if not user or int(user.token_version or 1) != int(actor.token_version):
        raise UnauthorizedError("Invalid or revoked authentication token.")
    active_block = AuthService(repo=auth_repo).resolve_active_block(user)
    if active_block is not None:
        blocked_until = as_utc(active_block.blocked_until)
        remaining = int(max(0, (blocked_until - datetime.now(timezone.utc)).total_seconds())) if blocked_until else 0
        raise BlockedAccountError(
            blocked_until_iso=blocked_until.isoformat() if blocked_until else None,
            remaining_seconds=remaining,
        )
    return CurrentActor(
        user_id=user.id,
        username=user.username,
        is_admin=bool(user.is_admin),
        profile_complete=bool(user.profile_complete),
        token_version=int(user.token_version or 1),
    )


@router.get("/{campaign_id}", response_model=CampaignRead, summary="Get campaign details")
def get_campaign_detail(
    campaign_id: int = Path(..., ge=1, description="Numeric campaign ID"),
    actor: CurrentActor | None = Depends(get_optional_actor),
    service: CampaignService = Depends(get_campaign_service),
) -> CampaignRead:
    """Return one approved campaign, or allow owners/admins to view their pending/rejected item."""
    live_actor = _resolve_live_actor_when_orm(actor, service)
    return service.get_campaign(campaign_id=campaign_id, actor=live_actor)


@router.post(
    "",
    response_model=CampaignCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new crowdfunding campaign",
)
def create_campaign(
    payload: CampaignCreate,
    actor: CurrentActor = Depends(require_complete_profile_actor),
    service: CampaignService = Depends(get_campaign_service),
) -> CampaignCreateResponse:
    """Create a pending campaign for an authenticated user with a completed profile."""
    live_actor = _resolve_live_actor_when_orm(actor, service)
    assert live_actor is not None
    if not live_actor.profile_complete and not live_actor.is_admin:
        raise ForbiddenError("Please complete and verify your profile before creating a campaign.")
    return service.create_campaign(payload=payload, actor=live_actor)


@router.put("/{campaign_id}", response_model=CampaignCreateResponse, summary="Update non-approved campaign")
def update_campaign(
    payload: CampaignUpdate,
    campaign_id: int = Path(..., ge=1),
    user: User = Depends(require_live_user),
    service: CampaignService = Depends(get_campaign_orm_service),
) -> CampaignCreateResponse:
    """Edit a pending/rejected campaign (resets review state and tracks edit velocity)."""
    return service.update_campaign(campaign_id=campaign_id, payload=payload, user=user)


@router.delete("/{campaign_id}", response_model=CampaignDeleteResponse, summary="Delete empty campaign or archive funded campaign")
def delete_campaign(
    campaign_id: int = Path(..., ge=1),
    mode: Literal["delete", "archive"] = Query(default="delete"),
    user: User = Depends(require_live_user),
    service: CampaignService = Depends(get_campaign_orm_service),
) -> CampaignDeleteResponse:
    return service.delete_campaign(campaign_id=campaign_id, user=user, mode=mode)


@admin_router.get(
    "",
    response_model=CampaignListResponse,
    summary="Admin-only list all campaigns in FastAPI v2 DB",
)
def list_admin_campaigns(
    _admin: User = Depends(require_live_admin),
    service: CampaignService = Depends(get_campaign_orm_service),
) -> CampaignListResponse:
    return service.list_all_campaigns()


@admin_router.get(
    "/archived",
    response_model=CampaignListResponse,
    summary="Admin-only list archived campaigns in FastAPI v2 DB",
)
def list_archived_campaigns(
    _admin: User = Depends(require_live_admin),
    service: CampaignService = Depends(get_campaign_orm_service),
) -> CampaignListResponse:
    return service.list_archived_campaigns()


@admin_router.post(
    "/{campaign_id}/approve",
    response_model=CampaignCreateResponse,
    summary="Admin-only approve pending campaign",
)
def approve_campaign(
    campaign_id: int = Path(..., ge=1),
    admin_user: User = Depends(require_live_admin),
    service: CampaignService = Depends(get_campaign_orm_service),
) -> CampaignCreateResponse:
    return service.admin_review_campaign(campaign_id, new_status="approved", admin_user=admin_user)


@admin_router.post(
    "/{campaign_id}/reject",
    response_model=CampaignCreateResponse,
    summary="Admin-only reject campaign with optional reason",
)
def reject_campaign(
    payload: CampaignRejectRequest = CampaignRejectRequest(),
    campaign_id: int = Path(..., ge=1),
    admin_user: User = Depends(require_live_admin),
    service: CampaignService = Depends(get_campaign_orm_service),
) -> CampaignCreateResponse:
    return service.admin_review_campaign(
        campaign_id,
        new_status="rejected",
        admin_user=admin_user,
        reason=payload.reason,
    )


@admin_router.post(
    "/{campaign_id}/archive",
    response_model=CampaignArchiveResponse,
    summary="Admin-only archive campaign while preserving history and blocking donations",
)
def archive_campaign_admin(
    campaign_id: int = Path(..., ge=1),
    admin_user: User = Depends(require_live_admin),
    service: CampaignService = Depends(get_campaign_orm_service),
) -> CampaignArchiveResponse:
    return service.admin_archive_campaign(campaign_id, admin_user=admin_user)


@admin_router.delete(
    "/{campaign_id}/permanent-delete",
    response_model=CampaignPermanentDeleteResponse,
    summary="Admin-only permanently delete an eligible archived campaign with exact title confirmation",
)
def permanent_delete_archived_campaign(
    campaign_id: int = Path(..., ge=1),
    payload: CampaignPermanentDeleteRequest = Body(...),
    admin_user: User = Depends(require_live_admin),
    service: CampaignService = Depends(get_campaign_orm_service),
) -> CampaignPermanentDeleteResponse:
    return service.admin_permanent_delete_campaign(
        campaign_id,
        payload=payload,
        admin_user=admin_user,
    )


@admin_router.post(
    "/{campaign_id}/anonymize",
    response_model=CampaignAnonymizeResponse,
    summary="Admin-only safely anonymize personal data on a protected archived campaign",
)
def anonymize_archived_campaign(
    campaign_id: int = Path(..., ge=1),
    payload: CampaignAnonymizeRequest = Body(...),
    admin_user: User = Depends(require_live_admin),
    service: CampaignService = Depends(get_campaign_orm_service),
) -> CampaignAnonymizeResponse:
    return service.admin_anonymize_campaign(
        campaign_id,
        payload=payload,
        admin_user=admin_user,
    )
