"""Admin ML scoring, NetworkX relationship analysis, and human-in-the-loop risk review service."""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

import fraud_risk as fr

from ..core.errors import NotFoundError
from ..db.models import AuditLog, Campaign, Donation, FraudRiskEvent, RiskAssessment, User
from ..ml.detector_v2 import AnomalyDetectorV2, detector_v2
from ..ml.features import AnomalyFeatureInput
from ..ml.graph_analyzer import analyze_campaign_network
from ..schemas.risk import (
    CampaignGraphRiskResponse,
    MLModelStatusResponse,
    RiskEventReviewRequest,
    RiskEventReviewResponse,
    RiskScoreResponse,
    StoredAssessmentSummary,
)


class RiskService:
    """Coordinates ML v2 anomaly scoring, NetworkX graphs, and final human admin decisions."""

    def __init__(self, db: Session, detector: AnomalyDetectorV2 | None = None):
        self.db = db
        self.detector = detector or detector_v2

    def get_ml_status(self) -> MLModelStatusResponse:
        return MLModelStatusResponse(**self.detector.get_status())

    def score_features(self, payload: AnomalyFeatureInput) -> RiskScoreResponse:
        result = self.detector.score_transaction(payload)
        return RiskScoreResponse(**result)

    def get_campaign_graph_risk(self, campaign_id: int) -> CampaignGraphRiskResponse:
        campaign = self.db.get(Campaign, campaign_id)
        if not campaign:
            raise NotFoundError("Campaign not found.")

        paid_rows = self.db.execute(
            select(
                Donation.id,
                Donation.campaign_id,
                Donation.donor_id,
                Donation.amount,
                Donation.currency,
            ).where(Donation.payment_status == "paid")
        ).all()

        donation_dicts = [
            {
                "id": r.id,
                "campaign_id": r.campaign_id,
                "donor_id": r.donor_id,
                "amount": float(r.amount),
                "currency": r.currency,
            }
            for r in paid_rows
        ]
        target_donation_ids = [r.id for r in paid_rows if int(r.campaign_id) == int(campaign_id)]

        network = analyze_campaign_network(
            target_campaign_id=campaign.id,
            target_creator_id=campaign.creator_id,
            donations=donation_dicts,
        )

        recent_assessments: list[StoredAssessmentSummary] = []
        if target_donation_ids:
            assessment_rows = list(
                self.db.scalars(
                    select(RiskAssessment)
                    .where(
                        RiskAssessment.entity_type == "donation",
                        RiskAssessment.entity_id.in_(target_donation_ids),
                    )
                    .order_by(RiskAssessment.assessed_at.desc(), RiskAssessment.id.desc())
                    .limit(20)
                )
            )
            recent_assessments = [
                StoredAssessmentSummary(
                    id=a.id,
                    entity_type=a.entity_type,
                    entity_id=a.entity_id,
                    model_version=a.model_version,
                    raw_anomaly_score=a.raw_anomaly_score,
                    risk_band=a.risk_band,
                    is_calibrated=bool(a.is_calibrated),
                    reason_codes=list(a.reason_codes or []),
                    assessed_at=a.assessed_at,
                )
                for a in assessment_rows
            ]

        return CampaignGraphRiskResponse(
            campaign_title=campaign.title,
            recent_assessments=recent_assessments,
            **network,
        )

    def review_risk_event(
        self,
        *,
        event_id: int,
        payload: RiskEventReviewRequest,
        admin_user: User,
    ) -> RiskEventReviewResponse:
        evt = self.db.get(FraudRiskEvent, event_id)
        if not evt:
            raise NotFoundError("Risk event not found.")

        now = datetime.now(timezone.utc)
        evt.review_status = payload.decision
        evt.reviewed_by = admin_user.id
        evt.reviewed_at = now

        if evt.entity_type == "donation":
            don = self.db.get(Donation, evt.entity_id)
            if don:
                don.reviewed_by = admin_user.id
                don.reviewed_at = now
                if payload.decision == "cleared":
                    don.is_suspicious = False
                    don.risk_level = "Low"
                    don.review_status = "false_positive_cleared"
                else:
                    don.is_suspicious = True
                    don.review_status = "confirmed_suspicious"
                    reasons = fr.parse_reason_codes(don.risk_reasons)
                    if "ADMIN_REVIEW_FLAGGED" not in reasons:
                        reasons.append("ADMIN_REVIEW_FLAGGED")
                    don.risk_reasons = fr.serialize_reason_codes(reasons)

        elif evt.entity_type == "campaign":
            camp = self.db.get(Campaign, evt.entity_id)
            if camp:
                camp.risk_flagged = payload.decision == "confirmed"

        self.db.add(
            AuditLog(
                actor_id=admin_user.id,
                actor_role="admin",
                action="ADMIN_RISK_EVENT_REVIEWED",
                entity_type=evt.entity_type,
                entity_id=evt.entity_id,
                details_json={
                    "risk_event_id": evt.id,
                    "decision": payload.decision,
                    "notes": payload.notes,
                },
            )
        )
        self.db.commit()
        return RiskEventReviewResponse(
            event_id=evt.id,
            review_status=evt.review_status,
            entity_type=evt.entity_type,
            entity_id=evt.entity_id,
            reviewed_by=admin_user.id,
            notes=payload.notes,
            message=f"Risk event #{evt.id} marked as {payload.decision} by administrator.",
        )
