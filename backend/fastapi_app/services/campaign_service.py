"""Campaign business logic: currency enrichment, visibility rules, CRUD, and admin review."""

from typing import TYPE_CHECKING, Any

from currency import enrich_campaign_amounts
import transparency as tp_helper

from ..core.errors import BusinessValidationError, ForbiddenError, NotFoundError
from ..db.models import User
from ..documents.storage import PrivateStorage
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
    CampaignSort,
    CampaignUpdate,
)

if TYPE_CHECKING:
    from ..core.dependencies import CurrentActor


class CampaignService:
    """Encapsulates campaign rules independently of HTTP framework and SQL driver."""

    def __init__(self, repo: Any):
        self.repo = repo

    @staticmethod
    def _to_campaign_read(row: dict[str, Any]) -> CampaignRead:
        enriched = enrich_campaign_amounts(dict(row))
        goal_amount = float(enriched.get("goal_amount") or 0)
        current_amount = float(enriched.get("current_amount") or 0)
        goal_inr = float(enriched.get("goal_amount_inr") or 0)
        current_inr = float(enriched.get("current_amount_inr") or 0)

        progress_percent = round(min(100.0, (current_inr / goal_inr) * 100.0), 1) if goal_inr > 0 else 0.0
        is_funded = goal_amount > 0 and current_amount >= goal_amount

        return CampaignRead(
            id=int(enriched["id"]),
            creator_id=int(enriched["creator_id"]),
            creator_username=enriched.get("creator_username"),
            title=str(enriched["title"]),
            description=str(enriched["description"]),
            goal_amount=goal_amount,
            current_amount=current_amount,
            currency=str(enriched.get("currency") or "INR"),
            goal_amount_inr=goal_inr,
            current_amount_inr=current_inr,
            display_currency=str(enriched.get("display_currency") or "INR"),
            exchange_rate=enriched.get("exchange_rate"),
            progress_percent=progress_percent,
            is_funded=is_funded,
            status=str(enriched.get("status") or "pending"),
            is_active=bool(enriched.get("is_active", True)),
            is_archived=bool(enriched.get("is_archived", not bool(enriched.get("is_active", True)))),
            archived_at=enriched.get("archived_at"),
            anonymized_at=enriched.get("anonymized_at"),
            risk_flagged=bool(enriched.get("risk_flagged", False)),
            donation_count=int(enriched.get("donation_count") or 0),
            refund_count=int(enriched.get("refund_count") or 0),
            dispute_count=int(enriched.get("dispute_count") or 0),
            document_count=int(enriched.get("document_count") or 0),
            verified_document_count=int(enriched.get("verified_document_count") or 0),
            blockchain_count=int(enriched.get("blockchain_count") or 0),
            payment_count=int(enriched.get("payment_count") or 0),
            has_financial_history=bool(enriched.get("has_financial_history", False)),
            can_permanent_delete=bool(enriched.get("can_permanent_delete", False)),
            can_anonymize=bool(enriched.get("can_anonymize", False)),
            transparency_plan=enriched.get("transparency_plan")
            or tp_helper.parse_transparency_plan(enriched.get("transparency_plan_json")),
            updated_at=enriched.get("updated_at"),
        )

    def list_public_campaigns(
        self,
        search: str = "",
        filter_by: CampaignFilter = "all",
        sort_by: CampaignSort = "newest",
    ) -> CampaignListResponse:
        rows = self.repo.list_public_campaigns(search=search, filter_by=filter_by, sort_by=sort_by)
        items = [self._to_campaign_read(row) for row in rows]
        return CampaignListResponse(items=items, count=len(items), display_currency="INR")

    def list_my_campaigns(self, user: User) -> CampaignListResponse:
        rows = self.repo.list_by_creator(user.id)
        items = [self._to_campaign_read(row) for row in rows]
        return CampaignListResponse(items=items, count=len(items), display_currency="INR")

    def list_all_campaigns(self) -> CampaignListResponse:
        rows = self.repo.list_all_campaigns()
        items = [self._to_campaign_read(row) for row in rows]
        return CampaignListResponse(items=items, count=len(items), display_currency="INR")

    def list_archived_campaigns(self) -> CampaignListResponse:
        rows = self.repo.list_archived_campaigns()
        items = [self._to_campaign_read(row) for row in rows]
        return CampaignListResponse(items=items, count=len(items), display_currency="INR")

    def get_campaign(
        self,
        campaign_id: int,
        actor: "CurrentActor | None" = None,
    ) -> CampaignRead:
        row = self.repo.get_campaign_by_id(campaign_id)
        if not row:
            raise NotFoundError("Campaign not found.")

        is_public = row.get("status") == "approved" and bool(row.get("is_active", True))
        is_owner = actor is not None and int(actor.user_id) == int(row["creator_id"])
        is_admin = actor is not None and actor.is_admin

        if not (is_public or is_owner or is_admin):
            raise NotFoundError("Campaign not found.")

        return self._to_campaign_read(row)

    def create_campaign(
        self,
        payload: CampaignCreate,
        actor: "CurrentActor",
    ) -> CampaignCreateResponse:
        plan_dict, plan_json, plan_err = tp_helper.validate_transparency_plan(
            payload.transparency_plan,
            payload.goal_amount,
        )
        if plan_err:
            raise BusinessValidationError(plan_err)

        kwargs: dict[str, Any] = {
            "creator_id": actor.user_id,
            "title": payload.title,
            "description": payload.description,
            "goal_amount": payload.goal_amount,
            "currency": payload.currency,
        }
        if plan_json is not None and hasattr(self.repo, "get_campaign_model"):
            kwargs["transparency_plan_json"] = plan_json

        new_id = self.repo.create_campaign(**kwargs)
        risk_flagged = False
        if hasattr(self.repo, "get_campaign_model") and hasattr(self.repo, "record_campaign_change_signal"):
            camp_model = self.repo.get_campaign_model(new_id)
            if camp_model is not None:
                risk_flagged = bool(
                    self.repo.record_campaign_change_signal(actor.user_id, camp_model, "CAMPAIGN_CREATED")
                )
        if hasattr(self.repo, "commit"):
            self.repo.commit()

        created_row = self.repo.get_campaign_by_id(new_id) or {
            "id": new_id,
            "creator_id": actor.user_id,
            "creator_username": actor.username,
            "title": payload.title,
            "description": payload.description,
            "goal_amount": payload.goal_amount,
            "current_amount": 0.0,
            "currency": payload.currency,
            "status": "pending",
            "is_active": True,
            "risk_flagged": risk_flagged,
            "donation_count": 0,
            "transparency_plan": plan_dict,
        }
        return CampaignCreateResponse(
            message="Campaign submitted for admin approval.",
            campaign=self._to_campaign_read(created_row),
            risk_flagged=bool(created_row.get("risk_flagged", risk_flagged)),
        )

    def update_campaign(
        self,
        campaign_id: int,
        payload: CampaignUpdate,
        user: User,
    ) -> CampaignCreateResponse:
        if not bool(user.profile_complete) and not bool(user.is_admin):
            raise ForbiddenError(
                "Please complete your profile details in the Dashboard before editing campaigns.",
                code="profile_incomplete",
            )
        camp = self.repo.get_campaign_model(campaign_id)
        if not camp:
            raise NotFoundError("Campaign not found.")
        if int(camp.creator_id) != int(user.id) and not bool(user.is_admin):
            raise ForbiddenError("You can only edit your own campaigns.")
        if camp.status == "approved":
            raise BusinessValidationError("Approved campaigns cannot be edited after going live.")

        _, plan_json, plan_err = tp_helper.validate_transparency_plan(
            payload.transparency_plan,
            payload.goal_amount,
        )
        if plan_err:
            raise BusinessValidationError(plan_err)

        self.repo.update_campaign(
            camp,
            title=payload.title,
            description=payload.description,
            goal_amount=payload.goal_amount,
            transparency_plan_json=plan_json,
        )
        risk_flagged = bool(
            self.repo.record_campaign_change_signal(user.id, camp, "CAMPAIGN_UPDATED")
        )
        self.repo.commit()
        updated_row = self.repo.get_campaign_by_id(campaign_id)
        return CampaignCreateResponse(
            message="Campaign updated and resubmitted for admin review.",
            campaign=self._to_campaign_read(updated_row),
            risk_flagged=risk_flagged,
        )

    def delete_campaign(self, campaign_id: int, user: User, *, mode: str = "delete") -> CampaignDeleteResponse:
        camp = self.repo.get_campaign_model(campaign_id, for_update=True)
        if not camp:
            raise NotFoundError("Campaign not found.")
        is_owner = int(camp.creator_id) == int(user.id)
        is_admin = bool(user.is_admin)
        if not is_owner and not is_admin:
            raise ForbiddenError("You can only delete your own campaigns.")

        donations, payments, chain_refs = self.repo.count_financial_references(campaign_id)
        has_history = bool(donations > 0 or payments > 0 or chain_refs > 0)
        actor_role = "admin" if is_admin else "owner"

        if mode == "archive":
            self.repo.archive_campaign(camp)
            self.repo.add_audit_log(
                actor_id=user.id,
                actor_role=actor_role,
                action="CAMPAIGN_ARCHIVED",
                entity_type="campaign",
                entity_id=campaign_id,
                details={
                    "preserved_donations": donations,
                    "preserved_payments": payments,
                    "preserved_blockchain_records": chain_refs,
                },
            )
            self.repo.commit()
            return CampaignDeleteResponse(
                message="Campaign archived cleanly.",
                campaign_id=campaign_id,
                action="archived",
                is_active=False,
                preserved_donations=donations,
                preserved_payments=payments,
                preserved_blockchain_records=chain_refs,
            )

        if has_history:
            raise BusinessValidationError(
                "Campaigns with existing donations, payment transactions, or blockchain records cannot be deleted.",
                code="campaign_has_financial_history",
            )

        self.repo.delete_campaign(camp)
        self.repo.add_audit_log(
            actor_id=user.id,
            actor_role=actor_role,
            action="CAMPAIGN_DELETED",
            entity_type="campaign",
            entity_id=campaign_id,
        )
        self.repo.commit()
        return CampaignDeleteResponse(message="Campaign deleted.", campaign_id=campaign_id, action="deleted")

    def admin_review_campaign(
        self,
        campaign_id: int,
        *,
        new_status: str,
        admin_user: User,
        reason: str = "",
    ) -> CampaignCreateResponse:
        camp = self.repo.get_campaign_model(campaign_id)
        if not camp:
            raise NotFoundError("Campaign not found.")
        self.repo.review_campaign(camp, new_status=new_status, admin_user=admin_user, reason=reason)
        self.repo.commit()
        updated_row = self.repo.get_campaign_by_id(campaign_id)
        return CampaignCreateResponse(
            message=f"Campaign {new_status}.",
            campaign=self._to_campaign_read(updated_row),
            risk_flagged=bool(updated_row.get("risk_flagged", False)),
        )

    def admin_archive_campaign(self, campaign_id: int, *, admin_user: User) -> CampaignArchiveResponse:
        camp = self.repo.get_campaign_model(campaign_id, for_update=True)
        if not camp:
            raise NotFoundError("Campaign not found.")
        counts = self.repo.count_protected_records(campaign_id)
        already_archived = not bool(camp.is_active)
        if not already_archived:
            self.repo.archive_campaign(camp)
            self.repo.add_audit_log(
                actor_id=admin_user.id,
                actor_role="admin",
                action="CAMPAIGN_ARCHIVED",
                entity_type="campaign",
                entity_id=campaign_id,
                details={
                    "title": camp.title,
                    "previous_status": camp.status,
                    "preserved_donations": counts["donation_count"],
                    "preserved_payments": counts["payment_count"],
                    "preserved_refunds": counts["refund_count"],
                    "preserved_disputes": counts["dispute_count"],
                    "preserved_blockchain_records": counts["blockchain_count"],
                },
            )
            self.repo.commit()
        else:
            if camp.archived_at is None:
                self.repo.archive_campaign(camp)
                self.repo.commit()
        return CampaignArchiveResponse(
            message=(
                "Campaign is already archived."
                if already_archived
                else "Campaign archived. Donations, payment records, documents, investigations, and blockchain references remain preserved."
            ),
            action="archived",
            campaign_id=campaign_id,
            is_active=False,
            archived_at=camp.archived_at,
            preserved_donations=counts["donation_count"],
            preserved_payments=counts["payment_count"],
            preserved_refunds=counts["refund_count"],
            preserved_disputes=counts["dispute_count"],
            preserved_blockchain_records=counts["blockchain_count"],
        )

    def admin_permanent_delete_campaign(
        self,
        campaign_id: int,
        *,
        payload: CampaignPermanentDeleteRequest,
        admin_user: User,
    ) -> CampaignPermanentDeleteResponse:
        camp = self.repo.get_campaign_model(campaign_id, for_update=True)
        if not camp:
            raise NotFoundError("Campaign not found.")

        if bool(camp.is_active):
            raise BusinessValidationError(
                "Active campaigns cannot be permanently deleted. Archive the campaign first before attempting permanent deletion.",
                code="active_campaign_cannot_be_deleted",
                status_code=409,
            )

        if not payload.confirm_title or payload.confirm_title != camp.title:
            raise BusinessValidationError(
                "Confirmation failed. Type the exact campaign title to confirm permanent deletion.",
                code="title_confirmation_mismatch",
                status_code=400,
            )

        counts = self.repo.count_protected_records(campaign_id)
        blocking_parts = []
        if counts["donation_count"] > 0:
            blocking_parts.append(f"{counts['donation_count']} donation(s)")
        if counts["payment_count"] > 0:
            blocking_parts.append(f"{counts['payment_count']} payment transaction(s)")
        if counts["refund_count"] > 0:
            blocking_parts.append(f"{counts['refund_count']} refund record(s)")
        if counts["dispute_count"] > 0:
            blocking_parts.append(f"{counts['dispute_count']} dispute record(s)")
        if counts["verified_document_count"] > 0:
            blocking_parts.append(f"{counts['verified_document_count']} verified supporting document finding(s)")
        if counts["blockchain_count"] > 0:
            blocking_parts.append(f"{counts['blockchain_count']} blockchain reference(s)")

        if blocking_parts:
            reasons_summary = ", ".join(blocking_parts)
            raise BusinessValidationError(
                f"Permanent deletion is blocked because required financial or legal records exist ({reasons_summary}). Use Anonymize Personal Data instead to remove personal identifiers while preserving audit records.",
                code="protected_records_exist",
                status_code=409,
                extra={
                    "campaign_id": campaign_id,
                    "can_permanent_delete": False,
                    "can_anonymize": camp.anonymized_at is None,
                    "preserved_donations": counts["donation_count"],
                    "preserved_payments": counts["payment_count"],
                    "preserved_refunds": counts["refund_count"],
                    "preserved_disputes": counts["dispute_count"],
                    "preserved_documents": counts["document_count"],
                    "preserved_verified_documents": counts["verified_document_count"],
                    "preserved_blockchain_records": counts["blockchain_count"],
                    "retained_scope": [
                        "Donations",
                        "Payment and refund transactions",
                        "Dispute records",
                        "Verified supporting documents",
                        "Blockchain transaction references",
                        "Audit logs",
                    ],
                },
            )

        archived_at_iso = camp.archived_at.isoformat() if camp.archived_at else None
        prev_status = camp.status
        storage_keys, deleted_counts = self.repo.collect_and_delete_campaign_subtree(camp)
        self.repo.add_audit_log(
            actor_id=admin_user.id,
            actor_role="admin",
            action="CAMPAIGN_PERMANENTLY_DELETED",
            entity_type="campaign",
            entity_id=campaign_id,
            details={
                "previous_status": prev_status,
                "archived_at": archived_at_iso,
                "deleted_counts": deleted_counts,
            },
        )
        self.repo.commit()

        if storage_keys:
            storage = PrivateStorage()
            for key in storage_keys:
                try:
                    storage.delete(key)
                except Exception:
                    pass

        return CampaignPermanentDeleteResponse(
            message=f"Archived campaign #{campaign_id} and eligible associated records were permanently deleted.",
            action="deleted",
            campaign_id=campaign_id,
            deleted_records=deleted_counts,
            retained_records=["Audit logs"],
        )

    def admin_anonymize_campaign(
        self,
        campaign_id: int,
        *,
        payload: CampaignAnonymizeRequest,
        admin_user: User,
    ) -> CampaignAnonymizeResponse:
        camp = self.repo.get_campaign_model(campaign_id, for_update=True)
        if not camp:
            raise NotFoundError("Campaign not found.")
        if bool(camp.is_active):
            raise BusinessValidationError(
                "Only archived campaigns can be anonymized.",
                code="active_campaign_cannot_be_anonymized",
                status_code=409,
            )
        if camp.anonymized_at is not None:
            raise BusinessValidationError(
                "Campaign personal data has already been anonymized.",
                code="already_anonymized",
                status_code=409,
            )
        if not payload.confirm_title or payload.confirm_title != camp.title:
            raise BusinessValidationError(
                "Confirmation failed. Type the exact campaign title to confirm anonymization.",
                code="title_confirmation_mismatch",
                status_code=400,
            )

        counts = self.repo.count_protected_records(campaign_id)
        self.repo.anonymize_campaign(camp)
        self.repo.add_audit_log(
            actor_id=admin_user.id,
            actor_role="admin",
            action="CAMPAIGN_ANONYMIZED",
            entity_type="campaign",
            entity_id=campaign_id,
            details={
                "preserved_donations": counts["donation_count"],
                "preserved_payments": counts["payment_count"],
                "preserved_refunds": counts["refund_count"],
                "preserved_disputes": counts["dispute_count"],
                "preserved_blockchain_records": counts["blockchain_count"],
            },
        )
        self.repo.commit()
        return CampaignAnonymizeResponse(
            message="Personal campaign and creator details were anonymized while preserving all required financial, dispute, and blockchain records.",
            action="anonymized",
            campaign_id=campaign_id,
            anonymized_at=camp.anonymized_at,
            preserved_donations=counts["donation_count"],
            preserved_payments=counts["payment_count"],
            preserved_refunds=counts["refund_count"],
            preserved_disputes=counts["dispute_count"],
            preserved_blockchain_records=counts["blockchain_count"],
        )
