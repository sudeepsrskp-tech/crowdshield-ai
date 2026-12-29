"""SQLAlchemy repository for stateful Investigation cases and audit logs."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import AuditLog, Campaign, Investigation


class InvestigationRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_campaign(self, campaign_id: int) -> Campaign | None:
        return self.db.get(Campaign, campaign_id)

    def get_investigation(self, investigation_id: int) -> Investigation | None:
        return self.db.get(Investigation, investigation_id)

    def list_investigations(self, campaign_id: int | None = None) -> list[Investigation]:
        stmt = select(Investigation)
        if campaign_id is not None:
            stmt = stmt.where(Investigation.campaign_id == campaign_id)
        stmt = stmt.order_by(Investigation.created_at.desc(), Investigation.id.desc())
        return list(self.db.scalars(stmt))

    def create_investigation(
        self,
        *,
        campaign_id: int,
        requested_by: int,
        status: str,
        summary: str | None,
        evidence_items: list[dict[str, Any]],
        open_questions: list[str],
        uncertainty_notes: str | None,
    ) -> Investigation:
        inv = Investigation(
            campaign_id=campaign_id,
            requested_by=requested_by,
            status=status,
            summary=summary,
            evidence_items=evidence_items,
            open_questions=open_questions,
            uncertainty_notes=uncertainty_notes,
            human_decision="pending",
        )
        self.db.add(inv)
        self.db.flush()
        return inv

    def add_audit_log(
        self,
        *,
        actor_id: int | None,
        actor_role: str,
        action: str,
        entity_type: str,
        entity_id: int | None,
        details: dict[str, Any] | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            actor_id=actor_id,
            actor_role=actor_role,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details_json=details,
        )
        self.db.add(entry)
        self.db.flush()
        return entry

    def commit(self) -> None:
        self.db.commit()

    def refresh(self, obj: Any) -> None:
        self.db.refresh(obj)

    def delete_investigation(self, inv: Investigation) -> None:
        self.db.delete(inv)
