"""Service orchestrating LangGraph read-only investigations & human admin decisions."""

from datetime import datetime, timezone
import uuid

from sqlalchemy.orm import Session

from ..agents.investigation_graph import run_investigation_workflow
from ..core.errors import BusinessValidationError, NotFoundError
from ..db.models import Investigation, User
from ..llm.client import BoundedLLMClient
from ..repositories.investigation_repo import InvestigationRepository
from ..schemas.investigation import (
    EvidenceItemSchema,
    InvestigationClearResponse,
    InvestigationDecisionRequest,
    InvestigationListResponse,
    InvestigationRead,
    InvestigationRunRequest,
)


def _to_read_dto(
    inv: Investigation,
    *,
    step_trace: list[str] | None = None,
    route_branch: str | None = None,
    untrusted_directive_detected: bool = False,
    used_llm_synthesis: bool = False,
) -> InvestigationRead:
    raw_items = list(inv.evidence_items or [])
    items = [EvidenceItemSchema(**item) for item in raw_items]
    return InvestigationRead(
        id=inv.id,
        campaign_id=inv.campaign_id,
        requested_by=inv.requested_by,
        status=inv.status,
        summary=inv.summary,
        evidence_items=items,
        open_questions=list(inv.open_questions or []),
        uncertainty_notes=inv.uncertainty_notes,
        human_decision=inv.human_decision,
        decision_notes=inv.decision_notes,
        decided_by=inv.decided_by,
        created_at=inv.created_at,
        decided_at=inv.decided_at,
        step_trace=list(step_trace or []),
        route_branch=route_branch,
        untrusted_directive_detected=untrusted_directive_detected,
        used_llm_synthesis=used_llm_synthesis,
    )


class InvestigationService:
    """Runs bounded read-only LangGraph workflows and enforces human-in-the-loop sign-off."""

    def __init__(self, db: Session, llm_client: BoundedLLMClient | None = None):
        self.db = db
        self.repo = InvestigationRepository(db)
        self.llm_client = llm_client or BoundedLLMClient()

    def run_investigation(
        self,
        *,
        payload: InvestigationRunRequest,
        admin_user: User,
    ) -> InvestigationRead:
        campaign = self.repo.get_campaign(payload.campaign_id)
        if not campaign:
            raise NotFoundError("Campaign not found.")

        thread_id = f"campaign-{campaign.id}-{uuid.uuid4().hex[:12]}"
        final_state = run_investigation_workflow(
            db=self.db,
            campaign_id=campaign.id,
            question=payload.question,
            use_llm_synthesis=payload.use_llm_synthesis,
            llm_client=self.llm_client,
            thread_id=thread_id,
        )

        uncertainty_joined = " | ".join(final_state.get("uncertainty_notes") or [])
        inv = self.repo.create_investigation(
            campaign_id=campaign.id,
            requested_by=admin_user.id,
            status="draft_ready",
            summary=final_state.get("draft_summary"),
            evidence_items=list(final_state.get("evidence_items") or []),
            open_questions=list(final_state.get("open_questions") or []),
            uncertainty_notes=uncertainty_joined or None,
        )
        self.repo.add_audit_log(
            actor_id=admin_user.id,
            actor_role="admin",
            action="ADMIN_INVESTIGATION_DRAFT_CREATED",
            entity_type="investigation",
            entity_id=inv.id,
            details={
                "campaign_id": campaign.id,
                "route_branch": final_state.get("route_branch"),
                "step_trace": final_state.get("step_trace"),
                "untrusted_directive_detected": bool(final_state.get("untrusted_directive_detected")),
                "used_llm_synthesis": bool(final_state.get("used_llm_synthesis")),
                "thread_id": thread_id,
            },
        )
        self.repo.commit()
        self.repo.refresh(inv)

        return _to_read_dto(
            inv,
            step_trace=list(final_state.get("step_trace") or []),
            route_branch=str(final_state.get("route_branch") or ""),
            untrusted_directive_detected=bool(final_state.get("untrusted_directive_detected")),
            used_llm_synthesis=bool(final_state.get("used_llm_synthesis")),
        )

    def list_investigations(self, campaign_id: int | None = None) -> InvestigationListResponse:
        rows = self.repo.list_investigations(campaign_id=campaign_id)
        return InvestigationListResponse(
            count=len(rows),
            items=[_to_read_dto(r) for r in rows],
        )

    def get_investigation(self, investigation_id: int) -> InvestigationRead:
        inv = self.repo.get_investigation(investigation_id)
        if not inv:
            raise NotFoundError("Investigation case not found.")
        return _to_read_dto(inv)

    def decide_investigation(
        self,
        *,
        investigation_id: int,
        payload: InvestigationDecisionRequest,
        admin_user: User,
    ) -> InvestigationRead:
        inv = self.repo.get_investigation(investigation_id)
        if not inv:
            raise NotFoundError("Investigation case not found.")

        now = datetime.now(timezone.utc)
        inv.human_decision = payload.decision
        inv.decision_notes = payload.decision_notes
        inv.decided_by = admin_user.id
        inv.decided_at = now
        inv.status = "completed"

        self.repo.add_audit_log(
            actor_id=admin_user.id,
            actor_role="admin",
            action="ADMIN_INVESTIGATION_DECIDED",
            entity_type="investigation",
            entity_id=inv.id,
            details={
                "campaign_id": inv.campaign_id,
                "human_decision": payload.decision,
                "decision_notes": payload.decision_notes,
            },
        )
        self.repo.commit()
        self.repo.refresh(inv)
        return _to_read_dto(inv)

    def clear_investigation(
        self,
        *,
        investigation_id: int,
        admin: User,
    ) -> InvestigationClearResponse:
        """Permanently delete a completed or reviewed investigation draft without touching campaign/financial data."""
        inv = self.repo.get_investigation(investigation_id)
        if not inv:
            raise NotFoundError("Investigation case not found.")

        is_final = (
            inv.status == "failed"
            or inv.status == "completed"
            or inv.human_decision in {"approved", "rejected", "needs_info"}
        )
        if not is_final:
            raise BusinessValidationError(
                "Only completed or reviewed investigation cases can be cleared.",
                code="investigation_not_completed",
                status_code=409,
            )

        campaign_id = int(inv.campaign_id)
        prev_status = inv.status
        prev_decision = inv.human_decision

        self.repo.delete_investigation(inv)
        self.repo.add_audit_log(
            actor_id=admin.id,
            actor_role="admin",
            action="ADMIN_INVESTIGATION_CLEARED",
            entity_type="investigation",
            entity_id=investigation_id,
            details={
                "campaign_id": campaign_id,
                "previous_status": prev_status,
                "previous_decision": prev_decision,
            },
        )
        self.repo.commit()
        return InvestigationClearResponse(
            message=f"Investigation #{investigation_id} and its generated results were permanently cleared.",
            investigation_id=investigation_id,
            campaign_id=campaign_id,
        )
