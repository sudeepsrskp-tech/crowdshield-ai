"""Best-effort synchronization bridge from Flask (MySQL) into FastAPI v2 (DATABASE_URL).

Keeps SQLite/PostgreSQL local dev environments aligned when campaigns are created, updated,
reviewed, archived, or deleted through Flask while keeping TESTING=True completely isolated.
"""

from decimal import Decimal
import logging
import os
from typing import Any

from flask import current_app
from sqlalchemy import select

from config import Config
from db import query_db

logger = logging.getLogger("crowdshield.v2_sync")
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _is_testing() -> bool:
    try:
        return bool(current_app.config.get("TESTING"))
    except RuntimeError:
        return False


def _resolved_v2_db_url() -> str:
    raw = (os.getenv("DATABASE_URL") or Config.DATABASE_URL or "").strip()
    if not raw:
        return ""
    if raw.startswith("sqlite:///./"):
        rel = raw[len("sqlite:///./") :]
        abs_path = os.path.abspath(os.path.join(_PROJECT_ROOT, rel)).replace("\\", "/")
        return f"sqlite:///{abs_path}"
    return raw


def _ensure_v2_creator(db: Any, creator_row: dict[str, Any]) -> int:
    from fastapi_app.db.models import User

    email = str(creator_row.get("email") or "").strip().lower()
    username = str(creator_row.get("username") or "").strip()
    mysql_uid = int(creator_row["id"])

    if email:
        existing_email = db.scalar(select(User).where(User.email == email))
        if existing_email is not None:
            return int(existing_email.id)
    if username:
        existing_uname = db.scalar(select(User).where(User.username == username))
        if existing_uname is not None:
            return int(existing_uname.id)

    can_use_same_id = db.get(User, mysql_uid) is None
    user_kwargs: dict[str, Any] = {
        "username": username or f"creator_{mysql_uid}",
        "email": email or f"creator_{mysql_uid}@local.invalid",
        "password_hash": str(creator_row.get("password_hash") or "!synced-from-mysql"),
        "is_admin": bool(creator_row.get("is_admin")),
        "full_name": creator_row.get("full_name"),
        "profile_complete": bool(creator_row.get("profile_complete", True)),
        "token_version": int(creator_row.get("token_version") or 1),
    }
    if can_use_same_id:
        user_kwargs["id"] = mysql_uid

    v2_user = User(**user_kwargs)
    db.add(v2_user)
    db.flush()
    return int(v2_user.id)


def sync_campaign_row_to_v2(campaign_row: dict[str, Any], creator_row: dict[str, Any]) -> bool:
    """Upsert a single campaign + owner row into FastAPI v2's database cleanly."""
    url = _resolved_v2_db_url()
    if not url:
        return False

    from fastapi_app.db.models import Campaign
    from fastapi_app.db.session import create_engine_for_url, create_session_factory

    engine = create_engine_for_url(url)
    try:
        SessionLocal = create_session_factory(url)
        SessionLocal.configure(bind=engine)
        with SessionLocal() as db:
            cid = int(campaign_row["id"])
            v2_creator_id = _ensure_v2_creator(db, creator_row)
            existing = db.get(Campaign, cid)
            goal_val = Decimal(f"{float(campaign_row.get('goal_amount') or 0):.2f}")
            curr_val = Decimal(f"{float(campaign_row.get('current_amount') or 0):.2f}")
            cur_code = str(campaign_row.get("currency") or "INR")[:3]
            status_val = str(campaign_row.get("status") or "pending")
            active_val = bool(campaign_row.get("is_active", True))
            risk_val = bool(campaign_row.get("risk_flagged", False))
            tp_json = campaign_row.get("transparency_plan_json")
            archived_at = campaign_row.get("archived_at")
            anonymized_at = campaign_row.get("anonymized_at")

            if existing is None:
                db.add(
                    Campaign(
                        id=cid,
                        title=str(campaign_row["title"])[:150],
                        description=str(campaign_row["description"]),
                        goal_amount=goal_val,
                        current_amount=curr_val,
                        currency=cur_code,
                        creator_id=v2_creator_id,
                        status=status_val,
                        is_active=active_val,
                        risk_flagged=risk_val,
                        risk_reasons=campaign_row.get("risk_reasons"),
                        transparency_plan_json=tp_json,
                        archived_at=archived_at,
                        anonymized_at=anonymized_at,
                    )
                )
            else:
                existing.title = str(campaign_row["title"])[:150]
                existing.description = str(campaign_row["description"])
                existing.goal_amount = goal_val
                existing.current_amount = curr_val
                existing.currency = cur_code
                existing.status = status_val
                existing.is_active = active_val
                existing.risk_flagged = risk_val
                existing.transparency_plan_json = tp_json
                existing.archived_at = archived_at
                existing.anonymized_at = anonymized_at

            db.commit()
            return True
    finally:
        engine.dispose()


def sync_campaign_to_v2(campaign_id: int) -> bool:
    """Fetch a MySQL campaign + owner row and mirror it safely into FastAPI v2 DB."""
    if _is_testing():
        return False
    url = _resolved_v2_db_url()
    if not url:
        return False
    try:
        camp = query_db("SELECT * FROM campaigns WHERE id=%s", (int(campaign_id),), one=True)
        if not camp:
            return False
        creator = query_db("SELECT * FROM users WHERE id=%s", (int(camp["creator_id"]),), one=True)
        if not creator:
            return False
        return sync_campaign_row_to_v2(camp, creator)
    except Exception as exc:
        logger.warning("Skipped Flask->v2 campaign sync for campaign_id=%s (%s)", campaign_id, type(exc).__name__)
        return False


def sync_campaign_removed_in_v2(campaign_id: int, *, archived: bool = False) -> bool:
    """Mirror campaign deletion or archival into FastAPI v2's database safely."""
    if _is_testing():
        return False
    url = _resolved_v2_db_url()
    if not url:
        return False
    try:
        from datetime import datetime, timezone
        from fastapi_app.db.models import (
            Campaign,
            Document,
            DocumentChunk,
            DocumentFinding,
            FraudRiskEvent,
            Investigation,
        )
        from fastapi_app.db.session import create_engine_for_url, create_session_factory
        from fastapi_app.documents.storage import PrivateStorage

        engine = create_engine_for_url(url)
        storage_keys: list[str] = []
        try:
            SessionLocal = create_session_factory(url)
            SessionLocal.configure(bind=engine)
            with SessionLocal() as db:
                camp = db.get(Campaign, int(campaign_id))
                if camp is None:
                    return False
                if archived:
                    camp.is_active = False
                    if camp.archived_at is None:
                        camp.archived_at = datetime.now(timezone.utc)
                else:
                    docs = db.query(Document).filter(Document.campaign_id == int(campaign_id)).all()
                    storage_keys = [d.storage_key for d in docs if getattr(d, "storage_key", None)]
                    db.query(DocumentChunk).filter(DocumentChunk.campaign_id == int(campaign_id)).delete(synchronize_session=False)
                    doc_ids = [d.id for d in docs]
                    if doc_ids:
                        db.query(DocumentFinding).filter(DocumentFinding.document_id.in_(doc_ids)).delete(synchronize_session=False)
                    db.query(Document).filter(Document.campaign_id == int(campaign_id)).delete(synchronize_session=False)
                    db.query(Investigation).filter(Investigation.campaign_id == int(campaign_id)).delete(synchronize_session=False)
                    db.query(FraudRiskEvent).filter(
                        FraudRiskEvent.entity_type == "campaign",
                        FraudRiskEvent.entity_id == int(campaign_id),
                        FraudRiskEvent.event_type != "payment_dispute",
                    ).delete(synchronize_session=False)
                    db.delete(camp)
                db.commit()
            if not archived and storage_keys:
                storage = PrivateStorage()
                for key in storage_keys:
                    try:
                        storage.delete(key)
                    except Exception:
                        pass
            return True
        finally:
            engine.dispose()
    except Exception as exc:
        logger.warning("Skipped Flask->v2 removal sync for campaign_id=%s (%s)", campaign_id, type(exc).__name__)
        return False


def count_v2_protected_references(campaign_id: int) -> dict[str, int]:
    """Read protected financial/dispute/blockchain counts from v2 DB when active (non-testing)."""
    empty = {
        "donation_count": 0,
        "payment_count": 0,
        "refund_count": 0,
        "dispute_count": 0,
        "document_count": 0,
        "verified_document_count": 0,
        "blockchain_count": 0,
    }
    if _is_testing():
        return empty
    url = _resolved_v2_db_url()
    if not url:
        return empty
    try:
        from fastapi_app.db.session import create_engine_for_url, create_session_factory
        from fastapi_app.repositories.campaign_orm_repo import CampaignOrmRepository

        engine = create_engine_for_url(url)
        try:
            SessionLocal = create_session_factory(url)
            SessionLocal.configure(bind=engine)
            with SessionLocal() as db:
                return CampaignOrmRepository(db).count_protected_records(int(campaign_id))
        finally:
            engine.dispose()
    except Exception:
        return empty


def anonymize_campaign_in_v2(
    campaign_id: int,
    *,
    title: str,
    description: str,
    anonymized_at: object,
) -> bool:
    """Mirror campaign personal-data anonymization cleanly in FastAPI v2 DB."""
    if _is_testing():
        return False
    url = _resolved_v2_db_url()
    if not url:
        return False
    try:
        from datetime import datetime, timezone
        from fastapi_app.db.models import Campaign, Document, DocumentFinding
        from fastapi_app.db.session import create_engine_for_url, create_session_factory

        engine = create_engine_for_url(url)
        try:
            SessionLocal = create_session_factory(url)
            SessionLocal.configure(bind=engine)
            with SessionLocal() as db:
                camp = db.get(Campaign, int(campaign_id))
                if camp is None:
                    return False
                camp.title = str(title)[:150]
                camp.description = str(description)
                camp.transparency_plan_json = None
                camp.anonymized_at = anonymized_at or datetime.now(timezone.utc)
                doc_ids = [
                    d.id for d in db.query(Document).filter(Document.campaign_id == int(campaign_id)).all()
                ]
                if doc_ids:
                    db.query(DocumentFinding).filter(
                        DocumentFinding.document_id.in_(doc_ids),
                        DocumentFinding.issuer_name.is_not(None),
                    ).update({DocumentFinding.issuer_name: "Anonymized"}, synchronize_session=False)
                db.commit()
                return True
        finally:
            engine.dispose()
    except Exception as exc:
        logger.warning("Skipped Flask->v2 anonymize sync for campaign_id=%s (%s)", campaign_id, type(exc).__name__)
        return False


def sync_all_mysql_campaigns_to_v2() -> int:
    """Backfill all existing MySQL campaigns and creators into DATABASE_URL cleanly."""
    rows = query_db("SELECT * FROM campaigns ORDER BY id ASC") or []
    synced = 0
    for camp in rows:
        creator = query_db("SELECT * FROM users WHERE id=%s", (int(camp["creator_id"]),), one=True)
        if creator and sync_campaign_row_to_v2(camp, creator):
            synced += 1
    return synced


if __name__ == "__main__":
    count = sync_all_mysql_campaigns_to_v2()
    print(f"Synced {count} campaign(s) from MySQL into FastAPI v2 DATABASE_URL.")
