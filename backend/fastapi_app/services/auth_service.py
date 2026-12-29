"""Authentication, keystroke biometric evaluation, PoW, lockout, and RBAC business logic."""

from datetime import datetime, timedelta, timezone
from typing import Any

from config import Config
import keystroke as ks

from ..core.errors import (
    BlockedAccountError,
    BusinessValidationError,
    ConflictError,
    NotFoundError,
    UnauthorizedError,
)
from ..core.security import create_access_token, hash_password, verify_password
from ..db.models import KeystrokeProfile, LoginBlock, User
from ..repositories.auth_repo import AuthRepository, as_utc
from ..schemas.auth import (
    AdminUnblockResponse,
    AuthConfigResponse,
    LoginRequest,
    LoginSuccessResponse,
    LoginUncertainResponse,
    PasswordChangeRequest,
    PasswordChangeResponse,
    ProfileUpdateRequest,
    ProfileUpdateResponse,
    RegisterRequest,
    RegisterResponse,
    UserPublic,
)


def _profile_row_to_dict(profile: KeystrokeProfile | None) -> dict[str, Any] | None:
    if profile is None:
        return None
    return {
        "user_id": profile.user_id,
        "avg_dwell_ms": profile.avg_dwell_ms,
        "avg_flight_ms": profile.avg_flight_ms,
        "avg_total_ms": profile.avg_total_ms,
        "protected_profile": profile.protected_profile,
        "sample_count": profile.sample_count,
    }


class AuthService:
    """Orchestrates registration, login, JWT lifecycle, lockouts, and user account updates."""

    def __init__(self, repo: AuthRepository):
        self.repo = repo

    @staticmethod
    def get_public_config() -> AuthConfigResponse:
        return AuthConfigResponse(
            pow_difficulty=int(Config.POW_DIFFICULTY),
            uncertainty_threshold=float(Config.KEYSTROKE_UNCERTAINTY_THRESHOLD),
            suspicion_threshold=float(Config.KEYSTROKE_SUSPICION_THRESHOLD),
            max_failed_login_attempts=int(Config.MAX_FAILED_LOGIN_ATTEMPTS),
            login_block_hours=int(Config.LOGIN_BLOCK_HOURS),
            jwt_expire_minutes=max(int(Config.JWT_EXPIRE_MINUTES), 1),
        )

    def resolve_active_block(self, user: User) -> LoginBlock | None:
        """Return active block if unexpired, else auto-expire stale blocks and reset failure counter."""
        block = self.repo.get_latest_active_block(user.id)
        if not block or block.unblocked_early:
            return None

        now = datetime.now(timezone.utc)
        blocked_until = as_utc(block.blocked_until)
        if blocked_until is not None and blocked_until > now:
            return block

        self.repo.clear_active_blocks(user.id)
        if int(user.failed_login_attempts or 0) > 0:
            user.failed_login_attempts = 0
        self.repo.commit()
        return None

    def _raise_if_blocked(self, block: LoginBlock) -> None:
        now = datetime.now(timezone.utc)
        blocked_until = as_utc(block.blocked_until)
        remaining_seconds = int(max(0, (blocked_until - now).total_seconds())) if blocked_until else 0
        raise BlockedAccountError(
            blocked_until_iso=blocked_until.isoformat() if blocked_until else None,
            remaining_seconds=remaining_seconds,
        )

    def _apply_login_block(
        self,
        *,
        user: User,
        reason: str,
        user_title: str,
        user_msg: str,
        admin_title: str,
        admin_msg: str,
        audit_action: str,
    ) -> LoginBlock:
        blocked_until = datetime.now(timezone.utc) + timedelta(hours=int(Config.LOGIN_BLOCK_HOURS))
        block = self.repo.create_login_block(user.id, reason, blocked_until)
        user.token_version = int(user.token_version or 1) + 1
        self.repo.create_notification(user.id, user_title, user_msg, notif_type="danger")
        for adm in self.repo.list_admin_users():
            if adm.id != user.id:
                self.repo.create_notification(adm.id, admin_title, admin_msg, notif_type="warning")
        self.repo.add_audit_log(
            actor_id=user.id,
            actor_role="user",
            action=audit_action,
            entity_type="user",
            entity_id=user.id,
            details={"reason": reason, "blocked_until": blocked_until.isoformat()},
        )
        self.repo.commit()
        return block

    def register(self, payload: RegisterRequest) -> RegisterResponse:
        sample = ks.features_from_payload(payload.keystroke)
        payload_str = ks.payload_for_pow(sample, payload.email)
        pow_valid, pow_hash = ks.verify_pow(payload_str, payload.pow_nonce)
        if not pow_valid:
            raise BusinessValidationError("Proof-of-work verification failed. Please try again.")

        existing = self.repo.get_user_by_username_or_email(payload.username, payload.email)
        if existing:
            raise ConflictError("Username or email already taken.")

        user = self.repo.create_user(
            username=payload.username,
            email=payload.email,
            password_hash=hash_password(payload.password),
        )

        enrolled = (
            sample["key_count"] >= 3
            and sample["long_press_count"] == 0
            and sample["backspace_count"] <= 1
        )
        if enrolled:
            profile = ks.build_profile_from_sample(sample)
            self.repo.upsert_keystroke_profile(
                user.id,
                ks.protect_profile(profile),
                int(profile.get("sample_count") or 1),
            )
            match_status = "enrolled"
        else:
            match_status = "fallback"

        self.repo.log_keystroke_attempt(
            user_id=user.id,
            masked_email=ks.mask_email(payload.email),
            event_type="register",
            sample=sample,
            distance=None,
            suspicious=False,
            pow_hash=pow_hash,
            pow_nonce=payload.pow_nonce,
            match_status=match_status,
        )
        self.repo.add_audit_log(
            actor_id=user.id,
            actor_role="user",
            action="USER_REGISTERED",
            entity_type="user",
            entity_id=user.id,
            details={"biometric_enrolled": enrolled},
        )
        self.repo.commit()

        return RegisterResponse(
            message="Account created successfully. Please log in.",
            biometric_enrolled=enrolled,
            user=UserPublic.model_validate(user),
        )

    def _issue_login_success(
        self,
        user: User,
        biometric_status: str,
        *,
        fallback_reason: str | None = None,
        long_press_detected: bool | None = None,
        typo_detected: bool | None = None,
    ) -> LoginSuccessResponse:
        if int(user.failed_login_attempts or 0) > 0:
            user.failed_login_attempts = 0
        self.repo.commit()

        token, expires_in = create_access_token(
            user_id=user.id,
            username=user.username,
            is_admin=bool(user.is_admin),
            profile_complete=bool(user.profile_complete),
            token_version=int(user.token_version or 1),
        )
        return LoginSuccessResponse(
            access_token=token,
            expires_in=expires_in,
            message=f"Welcome back, {user.username}!",
            biometric_status=biometric_status,
            user=UserPublic.model_validate(user),
            fallback_reason=fallback_reason,
            long_press_detected=long_press_detected,
            typo_detected=typo_detected,
        )

    def login(self, payload: LoginRequest) -> LoginSuccessResponse | LoginUncertainResponse:
        sample = ks.features_from_payload(payload.keystroke)
        payload_str = ks.payload_for_pow(sample, payload.email)
        pow_valid, pow_hash = ks.verify_pow(payload_str, payload.pow_nonce)
        if not pow_valid:
            raise BusinessValidationError("Proof-of-work verification failed. Please try again.")

        user = self.repo.get_user_by_email(payload.email)
        if user:
            active_block = self.resolve_active_block(user)
            if active_block is not None:
                self._raise_if_blocked(active_block)

        # Password check ALWAYS runs first; keystroke biometrics never bypass passwords.
        if not user or not verify_password(payload.password, user.password_hash):
            self.repo.log_keystroke_attempt(
                user_id=user.id if user else None,
                masked_email=ks.mask_email(payload.email),
                event_type="login",
                sample=sample,
                distance=None,
                suspicious=False,
                pow_hash=pow_hash,
                pow_nonce=payload.pow_nonce,
                match_status="auth_failed",
            )
            if not user:
                self.repo.commit()
                raise UnauthorizedError("Invalid email or password.")

            attempts = int(user.failed_login_attempts or 0) + 1
            max_attempts = max(int(Config.MAX_FAILED_LOGIN_ATTEMPTS), 1)
            user.failed_login_attempts = attempts

            if attempts >= max_attempts:
                masked = ks.mask_email(payload.email)
                block = self._apply_login_block(
                    user=user,
                    reason=f"Exceeded {max_attempts} consecutive incorrect password attempts",
                    user_title="URGENT: Account temporarily blocked",
                    user_msg=(
                        f"Your account was temporarily blocked for {Config.LOGIN_BLOCK_HOURS} hours after "
                        f"{max_attempts} incorrect password attempts. If this was not you, update your password."
                    ),
                    admin_title="Security Alert: Account blocked (failed passwords)",
                    admin_msg=(
                        f"Account {user.username} ({masked}) was automatically blocked for "
                        f"{Config.LOGIN_BLOCK_HOURS} hours after {max_attempts} incorrect password attempts."
                    ),
                    audit_action="ACCOUNT_LOCKED_FAILED_PASSWORDS",
                )
                self._raise_if_blocked(block)

            self.repo.commit()
            remaining = max_attempts - attempts
            word = "attempt" if remaining == 1 else "attempts"
            raise UnauthorizedError(
                f"Invalid email or password. {remaining} {word} remaining.",
                extra={"remaining_attempts": remaining},
            )

        if payload.use_fallback and payload.fallback_token is not None:
            if not ks.verify_fallback_token(payload.fallback_token, user.id, payload.email):
                raise UnauthorizedError("Fallback verification expired or invalid. Please sign in again.")
            self.repo.log_keystroke_attempt(
                user_id=user.id,
                masked_email=ks.mask_email(payload.email),
                event_type="login",
                sample=sample,
                distance=None,
                suspicious=False,
                pow_hash=pow_hash,
                pow_nonce=payload.pow_nonce,
                match_status="fallback",
            )
            return self._issue_login_success(
                user, "fallback", fallback_reason="user_confirmed_fallback"
            )

        profile_row = self.repo.get_keystroke_profile(user.id)
        profile = ks.unprotect_profile(_profile_row_to_dict(profile_row))
        eval_res = ks.evaluate_keystroke(sample, profile)
        status = eval_res["status"]
        distance = eval_res["distance"]
        suspicious = bool(eval_res["is_suspicious"])

        self.repo.log_keystroke_attempt(
            user_id=user.id,
            masked_email=ks.mask_email(payload.email),
            event_type="login",
            sample=sample,
            distance=distance,
            suspicious=suspicious,
            pow_hash=pow_hash,
            pow_nonce=payload.pow_nonce,
            match_status=status,
        )

        if status == "suspicious":
            masked = ks.mask_email(payload.email)
            block = self._apply_login_block(
                user=user,
                reason=f"Keystroke pattern distance {distance} exceeded threshold",
                user_title="URGENT: Please change your password",
                user_msg=(
                    "We detected suspicious keystroke activity during a login attempt on your account. "
                    "Someone may be trying to access your account. Your account has been temporarily blocked "
                    f"from logging in for {Config.LOGIN_BLOCK_HOURS} hours. Please change your password as soon "
                    "as possible."
                ),
                admin_title="Security Alert: Suspicious login blocked",
                admin_msg=(
                    f"Account {user.username} ({masked}) was automatically blocked for "
                    f"{Config.LOGIN_BLOCK_HOURS} hours due to suspicious keystroke behavior."
                ),
                audit_action="ACCOUNT_LOCKED_SUSPICIOUS_KEYSTROKE",
            )
            self._raise_if_blocked(block)

        if status == "uncertain":
            fallback_token = ks.create_fallback_token(user.id, payload.email)
            self.repo.commit()
            return LoginUncertainResponse(
                message=(
                    "Your typing pattern differed slightly from your enrolled profile. "
                    "Please retype your password to verify, or continue with password fallback."
                ),
                reasons=list(eval_res["reasons"]),
                long_press_detected=bool(eval_res["long_press_detected"]),
                typo_detected=bool(eval_res["typo_detected"]),
                fallback_token=fallback_token,
            )

        if status == "fallback":
            if profile is None and eval_res["should_update_profile"]:
                enrolled_profile = ks.build_profile_from_sample(sample)
                self.repo.upsert_keystroke_profile(
                    user.id,
                    ks.protect_profile(enrolled_profile),
                    int(enrolled_profile.get("sample_count") or 1),
                )
            return self._issue_login_success(
                user,
                "fallback",
                fallback_reason=eval_res["fallback_reason"],
                long_press_detected=bool(eval_res["long_press_detected"]),
            )

        if eval_res["should_update_profile"]:
            updated_profile = ks.update_profile_rolling(profile, sample)
            self.repo.upsert_keystroke_profile(
                user.id,
                ks.protect_profile(updated_profile),
                int(updated_profile.get("sample_count") or 1),
            )

        return self._issue_login_success(
            user,
            "match",
            typo_detected=bool(eval_res["typo_detected"]),
        )

    def update_profile(self, user: User, payload: ProfileUpdateRequest) -> ProfileUpdateResponse:
        user.full_name = payload.full_name
        user.phone = payload.phone
        user.street_address = payload.street_address
        user.city = payload.city
        user.country = payload.country
        user.bio = payload.bio
        user.profile_complete = all(
            [payload.full_name, payload.phone, payload.street_address, payload.city, payload.country]
        )
        self.repo.add_audit_log(
            actor_id=user.id,
            actor_role="admin" if user.is_admin else "user",
            action="PROFILE_UPDATED",
            entity_type="user",
            entity_id=user.id,
            details={"profile_complete": user.profile_complete},
        )
        self.repo.commit()
        return ProfileUpdateResponse(
            message="Profile updated.",
            profile_complete=bool(user.profile_complete),
            user=UserPublic.model_validate(user),
        )

    def change_password(self, user: User, payload: PasswordChangeRequest) -> PasswordChangeResponse:
        if not verify_password(payload.current_password, user.password_hash):
            raise BusinessValidationError("Current password is incorrect.")
        if verify_password(payload.new_password, user.password_hash):
            raise BusinessValidationError("New password must be different from your current password.")

        user.password_hash = hash_password(payload.new_password)
        user.token_version = int(user.token_version or 1) + 1

        sample = ks.features_from_payload(payload.keystroke)
        if sample["key_count"] >= 3 and sample["long_press_count"] == 0 and sample["backspace_count"] <= 1:
            fresh_profile = ks.build_profile_from_sample(sample)
            self.repo.upsert_keystroke_profile(
                user.id,
                ks.protect_profile(fresh_profile),
                int(fresh_profile.get("sample_count") or 1),
            )
        else:
            self.repo.delete_keystroke_profile(user.id)

        self.repo.add_audit_log(
            actor_id=user.id,
            actor_role="admin" if user.is_admin else "user",
            action="PASSWORD_UPDATED",
            entity_type="user",
            entity_id=user.id,
            details={"token_version": user.token_version},
        )
        self.repo.commit()

        fresh_token, expires_in = create_access_token(
            user_id=user.id,
            username=user.username,
            is_admin=bool(user.is_admin),
            profile_complete=bool(user.profile_complete),
            token_version=int(user.token_version),
        )
        return PasswordChangeResponse(
            message="Password updated successfully.",
            access_token=fresh_token,
            expires_in=expires_in,
        )

    def admin_unblock_user(self, target_user_id: int, admin_user: User) -> AdminUnblockResponse:
        target = self.repo.get_user_by_id(target_user_id)
        if not target:
            raise NotFoundError("User not found.")

        unblocked = self.repo.clear_active_blocks(target.id)
        target.failed_login_attempts = 0
        self.repo.create_notification(
            target.id,
            "Account access restored",
            "An administrator has verified and unblocked your account. You can now sign in.",
            notif_type="success",
        )
        self.repo.add_audit_log(
            actor_id=admin_user.id,
            actor_role="admin",
            action="ADMIN_UNBLOCK_USER",
            entity_type="user",
            entity_id=target.id,
            details={"unblocked_count": unblocked},
        )
        self.repo.commit()
        return AdminUnblockResponse(
            message=f"User {target.username} unblocked successfully.",
            user_id=target.id,
            unblocked_count=unblocked,
        )
