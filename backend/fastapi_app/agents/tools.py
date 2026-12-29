"""Allow-listed read-only investigation tools for the CrowdShield AI LangGraph agent.

Every tool strictly performs read queries and excludes sensitive secrets, credentials,
donor emails, raw keystrokes, or database write operations.
"""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

import currency as cur_helper
import fraud_risk as fr

from ..core.errors import ForbiddenError, NotFoundError
from ..db.models import AuditLog, Campaign, Document, DocumentFinding, Donation, FraudRiskEvent, User
from ..llm.prompts import sanitize_untrusted_text
from ..services.rag_service import RagService
from ..services.risk_service import RiskService
from ..schemas.rag import RagSearchRequest

ALLOWED_READONLY_TOOLS: frozenset[str] = frozenset(
    {
        "get_campaign_overview",
        "get_donation_activity",
        "get_ml_and_graph_summary",
        "get_document_and_rag_evidence",
    }
)


def get_campaign_overview(db: Session, campaign_id: int) -> dict[str, Any]:
    """Read campaign details normalized to INR with prompt-injection escaping on owner text."""
    row = db.execute(
        select(Campaign, User.username)
        .join(User, User.id == Campaign.creator_id)
        .where(Campaign.id == campaign_id)
    ).first()
    if not row:
        raise NotFoundError("Campaign not found.")
    campaign, creator_username = row

    safe_title, title_inj = sanitize_untrusted_text(campaign.title)
    safe_desc, desc_inj = sanitize_untrusted_text(campaign.description)
    edit_events = int(
        db.scalar(
            select(func.count(AuditLog.id)).where(
                AuditLog.entity_type == "campaign",
                AuditLog.entity_id == campaign.id,
                AuditLog.action.in_(["CAMPAIGN_UPDATED", "CAMPAIGN_CREATED"]),
            )
        )
        or 0
    )

    return {
        "campaign_id": int(campaign.id),
        "title": safe_title,
        "description_excerpt": safe_desc[:600],
        "creator_id": int(campaign.creator_id),
        "creator_username": creator_username,
        "goal_inr": round(float(cur_helper.to_inr(float(campaign.goal_amount), campaign.currency)), 2),
        "raised_inr": round(float(cur_helper.to_inr(float(campaign.current_amount), campaign.currency)), 2),
        "original_currency": campaign.currency,
        "status": campaign.status,
        "is_active": bool(campaign.is_active),
        "risk_flagged": bool(campaign.risk_flagged),
        "recorded_edit_events": edit_events,
        "untrusted_directive_detected": bool(title_inj or desc_inj),
    }


def get_donation_activity(db: Session, campaign_id: int) -> dict[str, Any]:
    """Aggregate payment outcomes, suspicious flags, and reason codes without donor PII."""
    donations = list(
        db.scalars(
            select(Donation)
            .where(Donation.campaign_id == campaign_id)
            .order_by(Donation.donated_at.desc(), Donation.id.desc())
        )
    )
    risk_events = list(
        db.scalars(
            select(FraudRiskEvent)
            .where(FraudRiskEvent.entity_type == "campaign", FraudRiskEvent.entity_id == campaign_id)
            .order_by(FraudRiskEvent.created_at.desc())
            .limit(10)
        )
    )

    paid_count = 0
    failed_or_cancelled = 0
    refunded_count = 0
    suspicious_count = 0
    reason_codes_seen: set[str] = set()
    recent_flagged_samples: list[dict[str, Any]] = []
    unique_donors: set[int] = set()

    for don in donations:
        status = (don.payment_status or "paid").lower()
        if status == "paid":
            paid_count += 1
        elif status in ("failed", "cancelled"):
            failed_or_cancelled += 1
        elif status == "refunded":
            refunded_count += 1

        if don.donor_id is not None:
            unique_donors.add(int(don.donor_id))

        reasons = fr.parse_reason_codes(don.risk_reasons)
        reason_codes_seen.update(reasons)
        if don.is_suspicious or (don.risk_level in ("Medium", "High")):
            suspicious_count += 1
            if len(recent_flagged_samples) < 5:
                recent_flagged_samples.append(
                    {
                        "donation_id": int(don.id),
                        "amount_inr": round(float(cur_helper.to_inr(float(don.amount), don.currency)), 2),
                        "risk_level": don.risk_level or "Low",
                        "review_status": don.review_status or "none",
                        "reason_codes": reasons,
                    }
                )

    for evt in risk_events:
        reason_codes_seen.update(fr.parse_reason_codes(evt.reason_codes))

    return {
        "total_donations": len(donations),
        "paid_donations": paid_count,
        "failed_or_cancelled_donations": failed_or_cancelled,
        "refunded_donations": refunded_count,
        "unique_donors": len(unique_donors),
        "suspicious_or_elevated_donations": suspicious_count,
        "campaign_risk_events_count": len(risk_events),
        "reason_codes": sorted(reason_codes_seen),
        "recent_flagged_samples": recent_flagged_samples,
    }


def get_ml_and_graph_summary(db: Session, campaign_id: int) -> dict[str, Any]:
    """Reuse Phase 8 RiskService to inspect NetworkX links & uncalibrated ML assessments."""
    graph_report = RiskService(db).get_campaign_graph_risk(campaign_id)
    assessments_summary = [
        {
            "assessment_id": a.id,
            "entity_id": a.entity_id,
            "model_version": a.model_version,
            "raw_anomaly_score": a.raw_anomaly_score,
            "risk_band": a.risk_band,
            "is_calibrated": bool(a.is_calibrated),
            "reason_codes": list(a.reason_codes or []),
        }
        for a in graph_report.recent_assessments[:5]
    ]
    signals = list(graph_report.graph_signals)
    if graph_report.self_donation_count > 0 or len(signals) >= 2:
        graph_level = "High"
    elif len(signals) == 1:
        graph_level = "Medium"
    else:
        graph_level = "Low"

    return {
        "graph_risk_level": graph_level,
        "graph_reason_codes": signals,
        "paid_donations_in_graph": int(graph_report.donation_count),
        "unique_donors_in_graph": int(graph_report.unique_donors),
        "self_donation_count": int(graph_report.self_donation_count),
        "top_donor_share": float(graph_report.donor_concentration_ratio),
        "shared_donor_campaigns": [s.model_dump() for s in graph_report.shared_donor_campaigns],
        "uncalibrated_assessments": assessments_summary,
        "calibration_disclaimer": "ML anomaly scores and graph links are investigative leads only, not fraud probability.",
    }


def get_document_and_rag_evidence(
    db: Session,
    campaign_id: int,
    question: str,
) -> dict[str, Any]:
    """Inspect OCR document findings and indexed RAG citations with injection defense."""
    docs = list(
        db.scalars(
            select(Document)
            .where(Document.campaign_id == campaign_id)
            .order_by(Document.id.asc())
        )
    )
    findings_list: list[dict[str, Any]] = []
    unready_docs = 0
    uncertain_docs = 0
    mismatch_docs = 0
    any_injection = False

    for doc in docs:
        latest = db.scalar(
            select(DocumentFinding)
            .where(DocumentFinding.document_id == doc.id)
            .order_by(DocumentFinding.id.desc())
            .limit(1)
        )
        if doc.ocr_status != "completed" or not latest:
            unready_docs += 1
            findings_list.append(
                {
                    "document_id": int(doc.id),
                    "filename": doc.original_filename,
                    "ocr_status": doc.ocr_status,
                    "review_status": "pending_ocr",
                    "mismatch_flagged": False,
                    "confidence_score": None,
                    "extracted_amount_display": None,
                    "untrusted_directive_detected": False,
                }
            )
            continue

        safe_text, has_inj = sanitize_untrusted_text(latest.extracted_text)
        any_injection = any_injection or has_inj
        if latest.review_status in ("uncertain", "confirmed_mismatch"):
            uncertain_docs += 1
        if latest.mismatch_flagged:
            mismatch_docs += 1

        amt_str = (
            f"{float(latest.extracted_amount):.2f} {latest.extracted_currency or ''}".strip()
            if latest.extracted_amount is not None
            else None
        )
        findings_list.append(
            {
                "document_id": int(doc.id),
                "filename": doc.original_filename,
                "ocr_status": doc.ocr_status,
                "review_status": latest.review_status,
                "mismatch_flagged": bool(latest.mismatch_flagged),
                "confidence_score": latest.confidence_score,
                "extracted_amount_display": amt_str,
                "issuer_name": latest.issuer_name,
                "text_excerpt": safe_text[:280],
                "untrusted_directive_detected": has_inj,
            }
        )

    rag_search = RagService(db).search_campaign_evidence(
        RagSearchRequest(
            campaign_id=campaign_id,
            query=question,
            top_k=3,
            min_similarity=0.1,
            embedding_mode="local",
        )
    )
    rag_citations = []
    for c in rag_search.citations:
        if c.contains_untrusted_directive:
            any_injection = True
        rag_citations.append(
            {
                "chunk_id": c.chunk_id,
                "document_id": c.document_id,
                "filename": c.original_filename,
                "chunk_index": c.chunk_index,
                "similarity": c.similarity,
                "finding_review_status": c.finding_review_status,
                "excerpt": c.chunk_text[:240],
            }
        )

    return {
        "total_documents": len(docs),
        "completed_documents": len(docs) - unready_docs,
        "unready_documents": unready_docs,
        "uncertain_or_mismatched_findings": uncertain_docs + mismatch_docs,
        "mismatch_flagged_count": mismatch_docs,
        "findings": findings_list,
        "rag_total_chunks_searched": rag_search.total_chunks_searched,
        "rag_citations": rag_citations,
        "untrusted_directive_detected": any_injection,
    }


def execute_readonly_tool(
    tool_name: str,
    *,
    db: Session,
    campaign_id: int,
    question: str = "",
) -> dict[str, Any]:
    """Strict dispatcher permitting only allow-listed read-only investigation tools."""
    if tool_name not in ALLOWED_READONLY_TOOLS:
        raise ForbiddenError(
            f"Tool '{tool_name}' is not in the allow-listed read-only investigation tool registry.",
            code="tool_not_allowed",
        )
    if tool_name == "get_campaign_overview":
        return get_campaign_overview(db, campaign_id)
    if tool_name == "get_donation_activity":
        return get_donation_activity(db, campaign_id)
    if tool_name == "get_ml_and_graph_summary":
        return get_ml_and_graph_summary(db, campaign_id)
    return get_document_and_rag_evidence(db, campaign_id, question)
