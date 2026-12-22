"""
auth_routes.py — GOMZI BOB PRO Authentication, OTP, RBAC & Session Management
"""

import os
from datetime import datetime, timedelta
from functools import wraps

from authlib.integrations.flask_client import OAuth
from email_validator import EmailNotValidError, validate_email
from flask import (
    Blueprint,
    current_app,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_login import LoginManager, current_user, login_required, login_user, logout_user
from sqlalchemy import func

from database import db
from models import (
    AuditLog,
    Company,
    EmailVerification,
    OtpRequest,
    PasswordResetToken,
    Role,
    User,
    UserNotification,
    UserRole,
    UserSession,
)
from services.auth_security import (
    constant_time_compare,
    create_user_session,
    generate_otp_code,
    generate_secure_token,
    get_client_ip,
    get_user_agent,
    hash_password,
    hash_token,
    is_brute_force_blocked,
    is_production_env,
    mask_email,
    record_audit_log,
    record_login_attempt,
    validate_password_strength,
    verify_password,
)
from services.email_service import (
    send_account_approval_email,
    send_account_rejection_email,
    send_new_login_alert_email,
    send_otp_email,
    send_password_reset_email,
    send_welcome_email,
)

auth_bp = Blueprint("auth", __name__)
login_manager = LoginManager()
limiter = Limiter(key_func=get_remote_address, storage_uri=os.getenv("RATELIMIT_STORAGE_URI", "memory://"))
oauth = OAuth()


def is_google_oauth_configured() -> bool:
    return bool(
        (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
        and (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()
    )


def init_auth(app):
    """Initialize Flask-Login, Flask-Limiter, and optional Google OAuth."""
    login_manager.init_app(app)
    login_manager.login_view = "auth.login_page"
    login_manager.session_protection = "strong"

    limiter.init_app(app)
    oauth.init_app(app)
    configure_google_oauth(app)


def configure_google_oauth(app):
    """Register Google OAuth client if credentials are present."""
    if is_google_oauth_configured() and "google" not in oauth._clients:
        oauth.register(
            name="google",
            client_id=os.getenv("GOOGLE_CLIENT_ID").strip(),
            client_secret=os.getenv("GOOGLE_CLIENT_SECRET").strip(),
            server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
            client_kwargs={"scope": "openid email profile"},
        )


@login_manager.user_loader
def load_user(user_id):
    try:
        return db.session.get(User, int(user_id))
    except Exception:
        return None


@login_manager.unauthorized_handler
def unauthorized():
    if request.path.startswith("/api/") or request.is_json:
        return jsonify({"error": "Authentication required", "login_url": "/login"}), 401
    return redirect(url_for("auth.login_page", next=request.path))


def roles_required(*allowed_roles):
    """Decorator enforcing backend role verification."""
    def decorator(fn):
        @wraps(fn)
        @login_required
        def wrapper(*args, **kwargs):
            if current_user.status != "active" or current_user.role not in allowed_roles:
                if request.path.startswith("/api/") or request.is_json:
                    return jsonify({"error": "Forbidden: insufficient permissions"}), 403
                return redirect(url_for("auth.pending_approval_page"))
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def _normalize_valid_email(raw_email: str):
    try:
        info = validate_email((raw_email or "").strip(), check_deliverability=False)
        return True, info.normalized.lower()
    except EmailNotValidError as exc:
        return False, str(exc)


def _complete_login_session(user: User, remember: bool = False):
    """Rotate session, create UserSession record, and bind Flask-Login."""
    # Rotate Flask session cleanly while keeping no stale pre-auth keys
    session.clear()
    raw_sess_token = create_user_session(user.id, remember=remember)
    session["auth_session_token"] = raw_sess_token
    session.permanent = bool(remember)

    user.last_login_at = datetime.utcnow()
    db.session.commit()

    login_user(user, remember=remember, fresh=True)
    record_audit_log(user.id, "auth.login", "user", str(user.id), f"Role={user.role}")


def _post_login_redirect_url(user: User) -> str:
    if user.is_admin_workspace_user:
        return "/"
    if user.role == "CUSTOMER" and user.status == "active":
        return "/customer/dashboard"
    return "/pending-approval"


def _issue_and_send_otp(email: str, purpose: str, user: User = None, recipient_name: str = ""):
    """
    Invalidate prior active OTPs for email+purpose, generate a fresh 6-digit OTP,
    store its HMAC hash with 5-minute TTL, and send via SMTP.
    """
    now = datetime.utcnow()
    # Enforce 60-second resend cooldown
    latest = (
        OtpRequest.query.filter_by(email=email, purpose=purpose, invalidated=False)
        .order_by(OtpRequest.created_at.desc())
        .first()
    )
    if latest and (now - latest.created_at).total_seconds() < 60:
        wait_sec = max(1, int(60 - (now - latest.created_at).total_seconds()))
        return False, f"Please wait {wait_sec} seconds before requesting another OTP.", 429

    # Invalidate any previous unused OTPs for this email + purpose
    OtpRequest.query.filter_by(email=email, purpose=purpose, used=False, invalidated=False).update(
        {"invalidated": True}
    )

    code = generate_otp_code()
    otp_row = OtpRequest(
        user_id=user.id if user else None,
        email=email,
        purpose=purpose,
        code_hash=hash_token(f"{email}:{purpose}:{code}"),
        attempts=0,
        max_attempts=5,
        used=False,
        invalidated=False,
        ip_address=get_client_ip(),
        expires_at=now + timedelta(minutes=5),
    )
    db.session.add(otp_row)
    db.session.flush()

    sent, err = send_otp_email(email, code, purpose=purpose, recipient_name=recipient_name)
    if not sent:
        db.session.rollback()
        return False, err, 502

    db.session.commit()
    return True, "", 200


# ---------------------------------------------------------------------------
# Public Auth Pages
# ---------------------------------------------------------------------------

@auth_bp.route("/login", methods=["GET"])
def login_page():
    if current_user.is_authenticated:
        return redirect(_post_login_redirect_url(current_user))
    return render_template(
        "auth/login.html",
        initial_tab="login",
        google_oauth_enabled=is_google_oauth_configured(),
        is_production=is_production_env(),
    )


@auth_bp.route("/signup", methods=["GET"])
def signup_page():
    if current_user.is_authenticated:
        return redirect(_post_login_redirect_url(current_user))
    return render_template(
        "auth/login.html",
        initial_tab="signup",
        google_oauth_enabled=is_google_oauth_configured(),
        is_production=is_production_env(),
    )


@auth_bp.route("/verify-otp", methods=["GET"])
def verify_otp_page():
    email = (request.args.get("email") or session.get("pending_otp_email") or "").strip()
    purpose = (request.args.get("purpose") or session.get("pending_otp_purpose") or "login").strip()
    if not email:
        return redirect(url_for("auth.login_page"))
    return render_template(
        "auth/verify_otp.html",
        masked_email=mask_email(email),
        email=email,
        purpose=purpose,
    )


@auth_bp.route("/forgot-password", methods=["GET"])
def forgot_password_page():
    return render_template("auth/forgot_password.html")


@auth_bp.route("/reset-password", methods=["GET"])
def reset_password_page():
    token = (request.args.get("token") or "").strip()
    email = (request.args.get("email") or "").strip()
    return render_template("auth/reset_password.html", token=token, email=email)


@auth_bp.route("/pending-approval", methods=["GET"])
@login_required
def pending_approval_page():
    if current_user.is_admin_workspace_user:
        return redirect("/")
    return render_template("auth/pending_approval.html", user=current_user)


# ---------------------------------------------------------------------------
# Auth API Endpoints
# ---------------------------------------------------------------------------

@auth_bp.route("/api/auth/login", methods=["POST"])
@limiter.limit("20 per minute")
def api_login():
    data = request.get_json(silent=True) or request.form
    identifier = (data.get("identifier") or data.get("username") or data.get("email") or "").strip()
    password = data.get("password") or ""
    remember = bool(data.get("remember") in (True, "true", "1", "on"))

    if not identifier or not password:
        return jsonify({"error": "Please enter your email or username and password."}), 400

    norm_id = identifier.lower()
    if is_brute_force_blocked(norm_id):
        record_login_attempt(norm_id, False, "brute_force_blocked")
        return jsonify({"error": "Too many failed login attempts. Please try again later."}), 429

    # Lookup by username (case-insensitive) or email (case-insensitive)
    user = User.query.filter(
        (func.lower(User.username) == norm_id) | (func.lower(User.email) == norm_id)
    ).first()

    if not user or not verify_password(user.password_hash, password):
        record_login_attempt(norm_id, False, "invalid_credentials")
        return jsonify({"error": "Invalid credentials. Please check your details and try again."}), 401

    # Production safety: block dev-seeded accounts in production
    if is_production_env() and (user.is_dev_seed or not user.email_verified):
        record_login_attempt(norm_id, False, "prod_dev_account_blocked")
        return jsonify({"error": "This account requires a verified email and production credentials."}), 403

    if user.status == "rejected":
        record_login_attempt(norm_id, False, "account_rejected")
        return jsonify({"error": "Your account request was declined. Contact an administrator."}), 403

    if user.status == "suspended":
        record_login_attempt(norm_id, False, "account_suspended")
        return jsonify({"error": "Your account is currently suspended. Contact an administrator."}), 403

    # Optional administrator 2FA via real email OTP (only if user has a verified/associated email)
    if user.two_factor_enabled and user.email:
        ok, err, code = _issue_and_send_otp(
            user.email, purpose="2fa", user=user, recipient_name=user.full_name
        )
        if not ok:
            return jsonify({"error": err}), code
        session["pending_otp_email"] = user.email
        session["pending_otp_purpose"] = "2fa"
        session["pending_2fa_remember"] = remember
        return jsonify({
            "requires_otp": True,
            "purpose": "2fa",
            "masked_email": mask_email(user.email),
            "redirect_url": url_for("auth.verify_otp_page", email=user.email, purpose="2fa"),
        }), 200

    record_login_attempt(norm_id, True, "")
    _complete_login_session(user, remember=remember)

    # Best-effort new login alert when user has an email
    if user.email:
        send_new_login_alert_email(user.email, user.full_name, get_client_ip(), get_user_agent())

    return jsonify({
        "ok": True,
        "user": user.to_dict(),
        "redirect_url": _post_login_redirect_url(user),
    }), 200


@auth_bp.route("/api/auth/signup", methods=["POST"])
@limiter.limit("10 per minute")
def api_signup():
    data = request.get_json(silent=True) or request.form
    full_name = (data.get("full_name") or "").strip()
    company_name = (data.get("company_name") or "").strip()
    raw_email = (data.get("email") or "").strip()
    password = data.get("password") or ""
    confirm_password = data.get("confirm_password") or ""
    accepted_terms = bool(data.get("terms") in (True, "true", "1", "on"))

    if not full_name or not company_name or not raw_email or not password:
        return jsonify({"error": "All required fields must be completed."}), 400
    if not accepted_terms:
        return jsonify({"error": "Please accept the Terms and Privacy Policy."}), 400
    if password != confirm_password:
        return jsonify({"error": "Passwords do not match."}), 400

    ok_pw, pw_err = validate_password_strength(password)
    if not ok_pw:
        return jsonify({"error": pw_err}), 400

    ok_email, norm_email_or_err = _normalize_valid_email(raw_email)
    if not ok_email:
        return jsonify({"error": "Please enter a valid email address."}), 400
    email = norm_email_or_err

    existing = User.query.filter(func.lower(User.email) == email).first()
    if existing:
        if existing.email_verified:
            return jsonify({"error": "An account with this email already exists."}), 409
        # Allow re-verification for unverified signup
        user = existing
        user.full_name = full_name
        user.company_name = company_name
        user.password_hash = hash_password(password)
        user.role = "CUSTOMER"
        user.status = "pending_approval"
    else:
        co = Company(
            name=company_name,
            contact_person=full_name,
            email=email,
            status="pending_approval",
        )
        db.session.add(co)
        db.session.flush()

        user = User(
            username=None,
            email=email,
            full_name=full_name,
            company_name=company_name,
            company_id=co.id,
            password_hash=hash_password(password),
            role="CUSTOMER",
            status="pending_approval",
            email_verified=False,
        )
        db.session.add(user)
        db.session.flush()

        cust_role = Role.query.filter_by(name="CUSTOMER").first()
        if cust_role and not UserRole.query.filter_by(user_id=user.id, role_id=cust_role.id).first():
            db.session.add(UserRole(user_id=user.id, role_id=cust_role.id))

    db.session.commit()

    ok_otp, err_otp, status_code = _issue_and_send_otp(
        email, purpose="signup", user=user, recipient_name=full_name
    )
    if not ok_otp:
        return jsonify({"error": err_otp}), status_code

    session["pending_otp_email"] = email
    session["pending_otp_purpose"] = "signup"
    record_audit_log(user.id, "auth.signup", "user", str(user.id), "Customer signup initiated")

    return jsonify({
        "ok": True,
        "masked_email": mask_email(email),
        "redirect_url": url_for("auth.verify_otp_page", email=email, purpose="signup"),
    }), 201


@auth_bp.route("/api/auth/otp/request", methods=["POST"])
@limiter.limit("10 per minute")
def api_otp_request():
    data = request.get_json(silent=True) or request.form
    raw_email = (data.get("email") or "").strip()
    purpose = (data.get("purpose") or "login").strip()
    if purpose not in ("login", "signup", "reset_password", "2fa", "verify_email"):
        return jsonify({"error": "Invalid OTP purpose."}), 400

    ok_email, email_or_err = _normalize_valid_email(raw_email)
    if not ok_email:
        return jsonify({"error": "Please enter a valid deliverable email address."}), 400
    email = email_or_err

    user = User.query.filter(func.lower(User.email) == email).first()

    if purpose == "login":
        if not user:
            return jsonify({"error": "Unable to send login OTP for this email address."}), 400
        if user.status in ("rejected", "suspended"):
            return jsonify({"error": "This account is not eligible for OTP login."}), 403
    elif purpose == "reset_password":
        if not user:
            return jsonify({"error": "No account with a verified email was found for this address."}), 404

    ok, err, code = _issue_and_send_otp(
        email, purpose=purpose, user=user, recipient_name=user.full_name if user else ""
    )
    if not ok:
        return jsonify({"error": err}), code

    session["pending_otp_email"] = email
    session["pending_otp_purpose"] = purpose

    return jsonify({
        "ok": True,
        "masked_email": mask_email(email),
        "purpose": purpose,
        "redirect_url": url_for("auth.verify_otp_page", email=email, purpose=purpose),
    }), 200


@auth_bp.route("/api/auth/otp/verify", methods=["POST"])
@limiter.limit("20 per minute")
def api_otp_verify():
    data = request.get_json(silent=True) or request.form
    raw_email = (data.get("email") or session.get("pending_otp_email") or "").strip()
    purpose = (data.get("purpose") or session.get("pending_otp_purpose") or "login").strip()
    code = (data.get("code") or data.get("otp") or "").strip()

    if not raw_email or not code or len(code) != 6 or not code.isdigit():
        return jsonify({"error": "Please enter the valid 6-digit verification code."}), 400

    ok_email, email_or_err = _normalize_valid_email(raw_email)
    if not ok_email:
        return jsonify({"error": "Invalid email address."}), 400
    email = email_or_err

    otp_row = (
        OtpRequest.query.filter_by(email=email, purpose=purpose, used=False, invalidated=False)
        .order_by(OtpRequest.created_at.desc())
        .first()
    )
    if not otp_row:
        return jsonify({"error": "No active verification code found. Please request a new code."}), 400

    now = datetime.utcnow()
    if now > otp_row.expires_at:
        otp_row.invalidated = True
        db.session.commit()
        return jsonify({"error": "This verification code has expired. Please request a new code."}), 400

    if otp_row.attempts >= otp_row.max_attempts:
        otp_row.invalidated = True
        db.session.commit()
        return jsonify({"error": "Maximum verification attempts exceeded. Please request a new code."}), 429

    expected_hash = hash_token(f"{email}:{purpose}:{code}")
    if not constant_time_compare(otp_row.code_hash, expected_hash):
        otp_row.attempts += 1
        if otp_row.attempts >= otp_row.max_attempts:
            otp_row.invalidated = True
        db.session.commit()
        remaining = max(0, otp_row.max_attempts - otp_row.attempts)
        return jsonify({"error": f"Incorrect verification code. {remaining} attempts remaining."}), 400

    # Valid OTP: mark single-use
    otp_row.used = True
    user = User.query.filter(func.lower(User.email) == email).first()

    if purpose in ("signup", "verify_email"):
        if user:
            user.email_verified = True
            db.session.add(EmailVerification(
                user_id=user.id,
                email=email,
                token_hash=otp_row.code_hash,
                expires_at=otp_row.expires_at,
                verified_at=now,
            ))
            db.session.commit()
            send_welcome_email(email, user.full_name)
            _complete_login_session(user, remember=False)
            return jsonify({
                "ok": True,
                "redirect_url": _post_login_redirect_url(user),
            }), 200
        db.session.commit()
        return jsonify({"ok": True, "redirect_url": "/login"}), 200

    if purpose in ("login", "2fa"):
        if not user:
            db.session.commit()
            return jsonify({"error": "Account not found."}), 404
        if user.status in ("rejected", "suspended"):
            db.session.commit()
            return jsonify({"error": "Account is not active."}), 403
        user.email_verified = True
        remember = bool(session.get("pending_2fa_remember", False))
        db.session.commit()
        record_login_attempt(email, True, "")
        _complete_login_session(user, remember=remember)
        return jsonify({
            "ok": True,
            "redirect_url": _post_login_redirect_url(user),
        }), 200

    if purpose == "reset_password":
        if not user:
            db.session.commit()
            return jsonify({"error": "Account not found."}), 404
        raw_reset = generate_secure_token(32)
        db.session.add(PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw_reset),
            expires_at=now + timedelta(minutes=15),
        ))
        db.session.commit()
        return jsonify({
            "ok": True,
            "reset_token": raw_reset,
            "redirect_url": url_for("auth.reset_password_page", token=raw_reset, email=email),
        }), 200

    db.session.commit()
    return jsonify({"ok": True}), 200


@auth_bp.route("/api/auth/password/forgot", methods=["POST"])
@limiter.limit("10 per minute")
def api_forgot_password():
    data = request.get_json(silent=True) or request.form
    raw_email = (data.get("email") or "").strip()
    mode = (data.get("mode") or "otp").strip()  # otp | link

    ok_email, email_or_err = _normalize_valid_email(raw_email)
    if not ok_email:
        return jsonify({"error": "Please enter a valid email address."}), 400
    email = email_or_err

    user = User.query.filter(func.lower(User.email) == email).first()
    if not user:
        return jsonify({"error": "No account with that email address was found."}), 404

    if mode == "link":
        raw_token = generate_secure_token(32)
        db.session.add(PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=datetime.utcnow() + timedelta(minutes=15),
        ))
        db.session.flush()
        reset_url = url_for("auth.reset_password_page", token=raw_token, email=email, _external=True)
        sent, err = send_password_reset_email(email, reset_url, user.full_name)
        if not sent:
            db.session.rollback()
            return jsonify({"error": err}), 502
        db.session.commit()
        return jsonify({"ok": True, "message": "Password reset link sent to your email."}), 200

    ok, err, code = _issue_and_send_otp(email, purpose="reset_password", user=user, recipient_name=user.full_name)
    if not ok:
        return jsonify({"error": err}), code
    session["pending_otp_email"] = email
    session["pending_otp_purpose"] = "reset_password"
    return jsonify({
        "ok": True,
        "masked_email": mask_email(email),
        "redirect_url": url_for("auth.verify_otp_page", email=email, purpose="reset_password"),
    }), 200


@auth_bp.route("/api/auth/password/reset", methods=["POST"])
@limiter.limit("10 per minute")
def api_reset_password():
    data = request.get_json(silent=True) or request.form
    token = (data.get("token") or "").strip()
    new_password = data.get("password") or ""
    confirm_password = data.get("confirm_password") or ""

    if not token or not new_password:
        return jsonify({"error": "Reset token and new password are required."}), 400
    if new_password != confirm_password:
        return jsonify({"error": "Passwords do not match."}), 400

    ok_pw, pw_err = validate_password_strength(new_password)
    if not ok_pw:
        return jsonify({"error": pw_err}), 400

    token_row = PasswordResetToken.query.filter_by(token_hash=hash_token(token), used=False).first()
    if not token_row or datetime.utcnow() > token_row.expires_at:
        return jsonify({"error": "Invalid or expired password reset token."}), 400

    user = db.session.get(User, token_row.user_id)
    if not user:
        return jsonify({"error": "User not found."}), 404

    user.password_hash = hash_password(new_password)
    user.is_dev_seed = False
    token_row.used = True
    # Revoke all existing sessions on password reset
    UserSession.query.filter_by(user_id=user.id, is_active=True).update({"is_active": False})
    db.session.commit()
    record_audit_log(user.id, "auth.password_reset", "user", str(user.id), "Password reset completed")

    return jsonify({"ok": True, "redirect_url": "/login"}), 200


@auth_bp.route("/api/auth/logout", methods=["POST"])
@login_required
def api_logout():
    raw_token = session.get("auth_session_token")
    if raw_token:
        UserSession.query.filter_by(
            user_id=current_user.id,
            session_token_hash=hash_token(raw_token),
        ).update({"is_active": False})
        db.session.commit()
    record_audit_log(current_user.id, "auth.logout", "user", str(current_user.id), "")
    logout_user()
    session.clear()
    return jsonify({"ok": True, "redirect_url": "/login"}), 200


@auth_bp.route("/api/auth/csrf-token", methods=["GET"])
@login_required
def api_csrf_token():
    """Issue a fresh CSRF token for an already-authenticated session."""
    from flask_wtf.csrf import generate_csrf
    resp = jsonify({"csrf_token": generate_csrf()})
    resp.headers["Cache-Control"] = "no-store"
    return resp, 200


@auth_bp.route("/api/auth/me", methods=["GET"])
@login_required
def api_me():
    raw_token = session.get("auth_session_token")
    curr_hash = hash_token(raw_token) if raw_token else None
    sessions = (
        UserSession.query.filter_by(user_id=current_user.id, is_active=True)
        .order_by(UserSession.last_seen_at.desc())
        .all()
    )
    notifs = (
        UserNotification.query.filter_by(user_id=current_user.id)
        .order_by(UserNotification.created_at.desc())
        .limit(10)
        .all()
    )
    return jsonify({
        "user": current_user.to_dict(),
        "sessions": [s.to_dict(current_hash=curr_hash) for s in sessions],
        "notifications": [
            {
                "id": n.id,
                "title": n.title,
                "message": n.message,
                "type": n.notif_type,
                "is_read": n.is_read,
            }
            for n in notifs
        ],
    }), 200


@auth_bp.route("/api/auth/profile", methods=["POST"])
@login_required
def api_update_profile():
    data = request.get_json(silent=True) or {}
    full_name = (data.get("full_name") or "").strip()
    company_name = (data.get("company_name") or "").strip()
    raw_email = (data.get("email") or "").strip()

    if full_name:
        current_user.full_name = full_name
    if company_name:
        current_user.company_name = company_name
    if raw_email:
        ok_email, norm_email = _normalize_valid_email(raw_email)
        if not ok_email:
            return jsonify({"error": "Please enter a valid email address."}), 400
        conflict = User.query.filter(func.lower(User.email) == norm_email, User.id != current_user.id).first()
        if conflict:
            return jsonify({"error": "This email is already in use."}), 409
        if norm_email != (current_user.email or "").lower():
            current_user.email = norm_email
            current_user.email_verified = False

    db.session.commit()
    record_audit_log(current_user.id, "auth.profile_update", "user", str(current_user.id), "")
    return jsonify({"ok": True, "user": current_user.to_dict()}), 200


@auth_bp.route("/api/auth/change-password", methods=["POST"])
@login_required
def api_change_password():
    data = request.get_json(silent=True) or {}
    current_pw = data.get("current_password") or ""
    new_pw = data.get("new_password") or ""
    confirm_pw = data.get("confirm_password") or ""

    if not verify_password(current_user.password_hash, current_pw):
        return jsonify({"error": "Current password is incorrect."}), 400
    if new_pw != confirm_pw:
        return jsonify({"error": "New passwords do not match."}), 400
    ok_pw, pw_err = validate_password_strength(new_pw)
    if not ok_pw:
        return jsonify({"error": pw_err}), 400

    current_user.password_hash = hash_password(new_pw)
    current_user.is_dev_seed = False
    db.session.commit()
    record_audit_log(current_user.id, "auth.change_password", "user", str(current_user.id), "")
    return jsonify({"ok": True, "message": "Password updated successfully."}), 200


@auth_bp.route("/api/auth/security", methods=["POST"])
@login_required
def api_security_settings():
    data = request.get_json(silent=True) or {}
    two_factor = bool(data.get("two_factor_enabled"))
    if two_factor and not current_user.email:
        return jsonify({"error": "Associate a valid email address in My Profile before enabling 2FA."}), 400
    current_user.two_factor_enabled = two_factor
    db.session.commit()
    record_audit_log(current_user.id, "auth.security_update", "user", str(current_user.id), f"2FA={two_factor}")
    return jsonify({"ok": True, "user": current_user.to_dict()}), 200


@auth_bp.route("/api/auth/sessions/<int:sess_id>/revoke", methods=["POST"])
@login_required
def api_revoke_session(sess_id):
    sess = UserSession.query.filter_by(id=sess_id, user_id=current_user.id).first()
    if not sess:
        return jsonify({"error": "Session not found."}), 404
    sess.is_active = False
    db.session.commit()
    return jsonify({"ok": True}), 200


# ---------------------------------------------------------------------------
# Optional Google OAuth
# ---------------------------------------------------------------------------

@auth_bp.route("/api/auth/google/login", methods=["GET"])
def api_google_login():
    if not is_google_oauth_configured():
        return jsonify({"error": "Google OAuth is not configured on this server."}), 404
    configure_google_oauth(current_app)
    redirect_uri = url_for("auth.api_google_callback", _external=True)
    return oauth.google.authorize_redirect(redirect_uri)


@auth_bp.route("/api/auth/google/callback", methods=["GET"])
def api_google_callback():
    if not is_google_oauth_configured():
        return redirect(url_for("auth.login_page"))
    configure_google_oauth(current_app)
    token = oauth.google.authorize_access_token()
    userinfo = token.get("userinfo") or oauth.google.userinfo()
    email = (userinfo.get("email") or "").strip().lower()
    google_id = userinfo.get("sub")
    full_name = (userinfo.get("name") or email.split("@")[0]).strip()

    if not email:
        return redirect(url_for("auth.login_page"))

    user = User.query.filter((User.google_id == google_id) | (func.lower(User.email) == email)).first()
    if not user:
        user = User(
            email=email,
            google_id=google_id,
            full_name=full_name,
            company_name="",
            role="CUSTOMER",
            status="pending_approval",
            email_verified=bool(userinfo.get("email_verified", True)),
        )
        db.session.add(user)
        db.session.flush()
        cust_role = Role.query.filter_by(name="CUSTOMER").first()
        if cust_role:
            db.session.add(UserRole(user_id=user.id, role_id=cust_role.id))
        db.session.commit()
    elif not user.google_id:
        user.google_id = google_id
        user.email_verified = True
        db.session.commit()

    if user.status in ("rejected", "suspended"):
        return redirect(url_for("auth.login_page"))

    _complete_login_session(user, remember=True)
    return redirect(_post_login_redirect_url(user))


# ---------------------------------------------------------------------------
# Admin User Approval & Role Management APIs
# ---------------------------------------------------------------------------

@auth_bp.route("/api/admin/users", methods=["GET"])
@roles_required("SUPER_ADMIN", "ADMIN")
def api_admin_list_users():
    status_filter = (request.args.get("status") or "").strip()
    role_filter = (request.args.get("role") or "").strip()
    query = User.query
    if status_filter:
        query = query.filter_by(status=status_filter)
    if role_filter:
        query = query.filter_by(role=role_filter)
    users = query.order_by(User.created_at.desc()).all()
    return jsonify({"users": [u.to_dict() for u in users]}), 200


@auth_bp.route("/api/admin/users/<int:user_id>/approve", methods=["POST"])
@roles_required("SUPER_ADMIN", "ADMIN")
def api_admin_approve_user(user_id):
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "User not found."}), 404
    user.status = "active"
    if user.company_id:
        co = db.session.get(Company, user.company_id)
        if co:
            co.status = "active"
    db.session.commit()
    record_audit_log(current_user.id, "admin.user_approve", "user", str(user.id), user.email or user.username or "")
    if user.email:
        send_account_approval_email(user.email, user.full_name)
    return jsonify({"ok": True, "user": user.to_dict()}), 200


@auth_bp.route("/api/admin/users/<int:user_id>/reject", methods=["POST"])
@roles_required("SUPER_ADMIN", "ADMIN")
def api_admin_reject_user(user_id):
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "User not found."}), 404
    if user.id == current_user.id:
        return jsonify({"error": "Cannot reject your own account."}), 400
    data = request.get_json(silent=True) or {}
    reason = (data.get("reason") or "").strip()
    user.status = "rejected"
    UserSession.query.filter_by(user_id=user.id, is_active=True).update({"is_active": False})
    db.session.commit()
    record_audit_log(current_user.id, "admin.user_reject", "user", str(user.id), reason)
    if user.email:
        send_account_rejection_email(user.email, user.full_name, reason)
    return jsonify({"ok": True, "user": user.to_dict()}), 200


@auth_bp.route("/api/admin/users/<int:user_id>/status", methods=["POST"])
@roles_required("SUPER_ADMIN", "ADMIN")
def api_admin_set_status(user_id):
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "User not found."}), 404
    if user.id == current_user.id:
        return jsonify({"error": "Cannot change your own status."}), 400
    data = request.get_json(silent=True) or {}
    new_status = (data.get("status") or "").strip()
    if new_status not in ("active", "suspended", "pending_approval", "rejected"):
        return jsonify({"error": "Invalid status."}), 400
    user.status = new_status
    if new_status != "active":
        UserSession.query.filter_by(user_id=user.id, is_active=True).update({"is_active": False})
    db.session.commit()
    record_audit_log(current_user.id, "admin.user_status", "user", str(user.id), new_status)
    return jsonify({"ok": True, "user": user.to_dict()}), 200


@auth_bp.route("/api/admin/users/<int:user_id>/role", methods=["POST"])
@roles_required("SUPER_ADMIN")
def api_admin_set_role(user_id):
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "User not found."}), 404
    if user.id == current_user.id:
        return jsonify({"error": "Cannot change your own role."}), 400
    data = request.get_json(silent=True) or {}
    new_role = (data.get("role") or "").strip()
    if new_role not in ("SUPER_ADMIN", "ADMIN", "DESIGNER", "CUSTOMER"):
        return jsonify({"error": "Invalid role."}), 400
    user.role = new_role
    role_obj = Role.query.filter_by(name=new_role).first()
    if role_obj:
        UserRole.query.filter_by(user_id=user.id).delete()
        db.session.add(UserRole(user_id=user.id, role_id=role_obj.id))
    db.session.commit()
    record_audit_log(current_user.id, "admin.user_role", "user", str(user.id), new_role)
    return jsonify({"ok": True, "user": user.to_dict()}), 200
