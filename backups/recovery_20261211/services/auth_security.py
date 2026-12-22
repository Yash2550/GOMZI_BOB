"""
services/auth_security.py — Password hashing, OTP generation, token hashing & audit helpers
"""

import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from flask import current_app, request
from database import db
from models import AuditLog, LoginAttempt, UserSession

_ph = PasswordHasher()


def is_production_env() -> bool:
    env = (
        os.getenv("APP_ENV")
        or os.getenv("FLASK_ENV")
        or os.getenv("ENV")
        or "development"
    ).strip().lower()
    return env in ("production", "prod")


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(stored_hash: str, password: str) -> bool:
    if not stored_hash or not password:
        return False
    try:
        return _ph.verify(stored_hash, password)
    except (VerifyMismatchError, InvalidHashError, Exception):
        return False


def generate_otp_code() -> str:
    """Cryptographically secure 6-digit numeric OTP."""
    return f"{secrets.randbelow(1_000_000):06d}"


def generate_secure_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def hash_token(raw_value: str) -> str:
    """HMAC-SHA256 hash using app SECRET_KEY so tokens/OTPs are never stored in plaintext."""
    secret = (
        current_app.config.get("SECRET_KEY")
        or os.getenv("SECRET_KEY")
        or "gomzi-bob-pro-dev-secret"
    )
    return hmac.new(
        secret.encode("utf-8"),
        raw_value.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def constant_time_compare(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def mask_email(email: str) -> str:
    if not email or "@" not in email:
        return email or ""
    local, domain = email.split("@", 1)
    if len(local) <= 1:
        masked_local = "*"
    elif len(local) == 2:
        masked_local = local[0] + "*"
    else:
        masked_local = local[0] + ("*" * min(len(local) - 2, 4)) + local[-1]
    return f"{masked_local}@{domain}"


def validate_password_strength(password: str):
    if not password or len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if not re.search(r"[A-Za-z]", password):
        return False, "Password must contain at least one letter."
    if not re.search(r"\d", password):
        return False, "Password must contain at least one number."
    return True, ""


def get_client_ip() -> str:
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return (request.remote_addr or "127.0.0.1")[:64]


def get_user_agent() -> str:
    return (request.headers.get("User-Agent") or "")[:512]


def record_login_attempt(identifier: str, success: bool, failure_reason: str = ""):
    try:
        attempt = LoginAttempt(
            identifier=(identifier or "")[:256],
            ip_address=get_client_ip(),
            success=bool(success),
            failure_reason=(failure_reason or "")[:128],
            user_agent=get_user_agent(),
        )
        db.session.add(attempt)
        db.session.commit()
    except Exception:
        db.session.rollback()


def is_brute_force_blocked(identifier: str, window_minutes: int = 15, max_failures: int = 10) -> bool:
    cutoff = datetime.utcnow() - timedelta(minutes=window_minutes)
    ip = get_client_ip()
    recent_id_fails = (
        LoginAttempt.query.filter(
            LoginAttempt.identifier == (identifier or "").lower(),
            LoginAttempt.success.is_(False),
            LoginAttempt.created_at >= cutoff,
        ).count()
    )
    if recent_id_fails >= max_failures:
        return True
    recent_ip_fails = (
        LoginAttempt.query.filter(
            LoginAttempt.ip_address == ip,
            LoginAttempt.success.is_(False),
            LoginAttempt.created_at >= cutoff,
        ).count()
    )
    return recent_ip_fails >= (max_failures * 2)


def record_audit_log(user_id, action: str, target_type: str = "", target_id: str = "", details: str = ""):
    try:
        entry = AuditLog(
            user_id=user_id,
            action=action[:128],
            target_type=(target_type or "")[:64],
            target_id=str(target_id or "")[:128],
            details=details or "",
            ip_address=get_client_ip(),
        )
        db.session.add(entry)
        db.session.commit()
    except Exception:
        db.session.rollback()


def create_user_session(user_id: int, remember: bool = False) -> str:
    raw_token = generate_secure_token(32)
    token_h = hash_token(raw_token)
    ttl_days = 30 if remember else 1
    sess = UserSession(
        user_id=user_id,
        session_token_hash=token_h,
        ip_address=get_client_ip(),
        user_agent=get_user_agent(),
        is_active=True,
        expires_at=datetime.utcnow() + timedelta(days=ttl_days),
    )
    db.session.add(sess)
    db.session.commit()
    return raw_token
