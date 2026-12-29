"""SQLAlchemy repository encapsulating authentication, keystroke, lockout, and audit queries."""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..db.models import (
    AuditLog,
    KeystrokeLog,
    KeystrokeProfile,
    LoginBlock,
    Notification,
    User,
)


def as_utc(dt: datetime | None) -> datetime | None:
    """Normalize naive or aware datetimes safely to UTC for dialect-independent comparison."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class AuthRepository:
    """Data-access layer for users, keystroke baselines, login blocks, notifications, and audit logs."""

    def __init__(self, db: Session):
        self.db = db

    def get_user_by_id(self, user_id: int) -> User | None:
        return self.db.get(User, user_id)

    def get_user_by_email(self, email: str) -> User | None:
        return self.db.scalar(select(User).where(User.email == email))

    def get_user_by_username_or_email(self, username: str, email: str) -> User | None:
        return self.db.scalar(select(User).where((User.username == username) | (User.email == email)))

    def list_admin_users(self) -> list[User]:
        return list(self.db.scalars(select(User).where(User.is_admin.is_(True))))

    def create_user(self, username: str, email: str, password_hash: str) -> User:
        user = User(
            username=username,
            email=email,
            password_hash=password_hash,
            is_admin=False,
            profile_complete=False,
            failed_login_attempts=0,
            token_version=1,
        )
        self.db.add(user)
        self.db.flush()
        return user

    def get_keystroke_profile(self, user_id: int) -> KeystrokeProfile | None:
        return self.db.scalar(select(KeystrokeProfile).where(KeystrokeProfile.user_id == user_id))

    def upsert_keystroke_profile(self, user_id: int, protected_blob: str, sample_count: int) -> KeystrokeProfile:
        existing = self.get_keystroke_profile(user_id)
        if existing:
            existing.avg_dwell_ms = 0.0
            existing.avg_flight_ms = 0.0
            existing.avg_total_ms = 0.0
            existing.protected_profile = protected_blob
            existing.sample_count = max(int(sample_count), 1)
            self.db.flush()
            return existing

        profile = KeystrokeProfile(
            user_id=user_id,
            avg_dwell_ms=0.0,
            avg_flight_ms=0.0,
            avg_total_ms=0.0,
            protected_profile=protected_blob,
            sample_count=max(int(sample_count), 1),
        )
        self.db.add(profile)
        self.db.flush()
        return profile

    def delete_keystroke_profile(self, user_id: int) -> None:
        existing = self.get_keystroke_profile(user_id)
        if existing:
            self.db.delete(existing)
            self.db.flush()

    def log_keystroke_attempt(
        self,
        *,
        user_id: int | None,
        masked_email: str,
        event_type: str,
        sample: dict[str, Any],
        distance: float | None,
        suspicious: bool,
        pow_hash: str,
        pow_nonce: int,
        match_status: str,
    ) -> KeystrokeLog:
        entry = KeystrokeLog(
            user_id=user_id,
            email_attempt=masked_email,
            event_type=event_type,
            page=event_type,
            key_count=int(sample["key_count"]),
            avg_dwell_ms=float(sample["avg_dwell_ms"]),
            avg_flight_ms=float(sample["avg_flight_ms"]),
            pause_count=int(sample.get("pause_count", 0)),
            backspace_count=int(sample.get("backspace_count", 0)),
            long_press_count=int(sample.get("long_press_count", 0)),
            distance_score=distance,
            match_status=match_status,
            is_suspicious=bool(suspicious),
            pow_hash=pow_hash,
            pow_nonce=int(pow_nonce),
        )
        self.db.add(entry)
        self.db.flush()
        return entry

    def get_latest_active_block(self, user_id: int) -> LoginBlock | None:
        stmt = (
            select(LoginBlock)
            .where(LoginBlock.user_id == user_id, LoginBlock.unblocked_early.is_(False))
            .order_by(LoginBlock.blocked_until.desc(), LoginBlock.id.desc())
            .limit(1)
        )
        return self.db.scalar(stmt)

    def clear_active_blocks(self, user_id: int) -> int:
        result = self.db.execute(
            update(LoginBlock)
            .where(LoginBlock.user_id == user_id, LoginBlock.unblocked_early.is_(False))
            .values(unblocked_early=True)
        )
        self.db.flush()
        return int(result.rowcount or 0)

    def create_login_block(self, user_id: int, reason: str, blocked_until: datetime) -> LoginBlock:
        block = LoginBlock(
            user_id=user_id,
            reason=reason,
            blocked_until=as_utc(blocked_until),
            unblocked_early=False,
        )
        self.db.add(block)
        self.db.flush()
        return block

    def create_notification(self, user_id: int, title: str, message: str, notif_type: str = "info") -> Notification:
        notif = Notification(
            user_id=user_id,
            title=title,
            message=message,
            type=notif_type,
            is_read=False,
        )
        self.db.add(notif)
        self.db.flush()
        return notif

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
