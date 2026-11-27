"""
models.py — SQLAlchemy ORM Models
===================================
Defines the database tables for the Label Inpainter project.

Tables:
  - UploadedImage : every image the user uploads
  - JobHistory    : every prompt + result pair
"""

from datetime import datetime
from database import db


class UploadedImage(db.Model):
    """
    Stores metadata for every image uploaded by the user.

    Columns:
      id            : auto-increment primary key
      filename      : the saved filename on disk (e.g. "abc123_label.png")
      original_name : the original name as uploaded by the user
      file_path     : relative path under static/ (e.g. "static/uploads/abc123_label.png")
      description   : short description (populated from the first prompt used with this image)
      created_at    : UTC timestamp of upload
    """
    __tablename__ = "uploaded_images"

    id            = db.Column(db.Integer, primary_key=True)
    filename      = db.Column(db.String(256), nullable=False)
    original_name = db.Column(db.String(256), nullable=False)
    file_path     = db.Column(db.String(512), nullable=False)
    description   = db.Column(db.Text, default="")
    width         = db.Column(db.Integer, default=0)   # pixel width of the image
    height        = db.Column(db.Integer, default=0)   # pixel height of the image
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)

    # One image can have many job results
    jobs = db.relationship("JobHistory", backref="image", lazy=True, cascade="all, delete-orphan")

    def __init__(
        self,
        filename=None,
        original_name=None,
        file_path=None,
        description="",
        width=0,
        height=0,
        **kwargs,
    ):
        super().__init__(**kwargs)
        if filename is not None:
            self.filename = filename
        if original_name is not None:
            self.original_name = original_name
        if file_path is not None:
            self.file_path = file_path
        if description is not None:
            self.description = description
        if width is not None:
            self.width = width
        if height is not None:
            self.height = height
        for key, value in kwargs.items():
            setattr(self, key, value)

    def to_dict(self):
        return {
            "id":            self.id,
            "filename":      self.filename,
            "original_name": self.original_name,
            "file_path":     self.file_path,
            "description":   self.description,
            "width":         self.width,
            "height":        self.height,
            "created_at":    self.created_at.strftime("%Y-%m-%d %H:%M"),
            "url":           f"/static/uploads/{self.filename}",
        }


class JobHistory(db.Model):
    """
    Stores every AI edit / generation job that was run.

    Columns:
      id              : auto-increment primary key
      image_id        : FK to UploadedImage (NULL for text-to-image jobs)
      prompt          : the prompt the user typed
      result_filename : the result image filename in static/results/
      api_provider    : "recraft" | "nanobanana"
      mode            : "remove" | "add" | "replace" | "generate"
      created_at      : UTC timestamp
    """
    __tablename__ = "job_history"

    id              = db.Column(db.Integer, primary_key=True)
    image_id        = db.Column(db.Integer, db.ForeignKey("uploaded_images.id"), nullable=True)
    prompt          = db.Column(db.Text, nullable=False)
    result_filename = db.Column(db.String(256), nullable=False)
    api_provider    = db.Column(db.String(64), default="recraft")
    mode            = db.Column(db.String(32), default="remove")
    created_at      = db.Column(db.DateTime, default=datetime.utcnow)

    def __init__(
        self,
        image_id=None,
        prompt="",
        result_filename="",
        api_provider="recraft",
        mode="remove",
        **kwargs,
    ):
        super().__init__(**kwargs)
        if image_id is not None:
            self.image_id = image_id
        if prompt is not None:
            self.prompt = prompt
        if result_filename is not None:
            self.result_filename = result_filename
        if api_provider is not None:
            self.api_provider = api_provider
        if mode is not None:
            self.mode = mode
        for key, value in kwargs.items():
            setattr(self, key, value)

    def to_dict(self):
        return {
            "id":              self.id,
            "image_id":        self.image_id,
            "prompt":          self.prompt,
            "result_filename": self.result_filename,
            "result_url":      f"/static/results/{self.result_filename}",
            "api_provider":    self.api_provider,
            "mode":            self.mode,
            "created_at":      self.created_at.strftime("%Y-%m-%d %H:%M"),
            "original_url":    f"/static/uploads/{self.image.filename}" if self.image else None,
            "original_name":   self.image.original_name if self.image else "Text-to-Image",
        }


class SavedProject(db.Model):
    """
    Stores complete editable design projects for GOMZI BOB AI Studio.
    """
    __tablename__ = "saved_projects"

    id              = db.Column(db.String(128), primary_key=True)
    title           = db.Column(db.String(256), nullable=False, default="Untitled Project")
    product         = db.Column(db.String(128), default="Whey Protein Standard")
    container       = db.Column(db.String(128), default="1 kg Muscle Tub · 45.2 × 14.2 cm")
    brand_name      = db.Column(db.String(128), default="GOMZI NUTRITION")
    container_color = db.Column(db.String(32), default="#18181b")
    canvas_json     = db.Column(db.Text, default="{}")
    thumbnail       = db.Column(db.Text, default="")
    company_id      = db.Column(db.Integer, db.ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True)
    user_id         = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    assigned_designer_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    status          = db.Column(db.String(32), default="Draft")  # Draft, In Design, Pending Approval, Revision Requested, Approved, Completed, Archived
    priority        = db.Column(db.String(16), default="Normal")  # Low, Normal, High, Urgent
    due_date        = db.Column(db.String(32), default="")
    category        = db.Column(db.String(64), default="Whey Protein")
    packaging_type  = db.Column(db.String(64), default="Protein Jar")
    dimensions      = db.Column(db.String(64), default="45.2 × 14.2 cm")
    version_count   = db.Column(db.Integer, default=1)
    mockup_config   = db.Column(db.Text, default="{}")
    created_at      = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at      = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def to_dict(self, include_canvas=False):
        import json
        data = {
            "id":              self.id,
            "title":           self.title,
            "product":         self.product,
            "container":       self.container,
            "brand_name":      self.brand_name,
            "container_color": self.container_color,
            "thumbnail":       self.thumbnail or "",
            "company_id":      self.company_id,
            "user_id":         self.user_id,
            "assigned_designer_id": self.assigned_designer_id,
            "status":          self.status or "Draft",
            "priority":        self.priority or "Normal",
            "due_date":        self.due_date or "",
            "category":        self.category or "Whey Protein",
            "packaging_type":  self.packaging_type or "Protein Jar",
            "dimensions":      self.dimensions or "",
            "version_count":   int(self.version_count or 1),
            "created_at":      self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else "",
            "updated_at":      self.updated_at.strftime("%Y-%m-%d %H:%M:%S") if self.updated_at else "",
        }
        if include_canvas:
            try:
                data["canvas_json"] = json.loads(self.canvas_json) if self.canvas_json else {}
            except Exception:
                data["canvas_json"] = {}
        try:
            data["mockup_config"] = json.loads(self.mockup_config) if self.mockup_config else {}
        except Exception:
            data["mockup_config"] = {}
        return data


class ApiUsageLog(db.Model):
    """
    Tracks real AI API calls, provider/model usage, latency, status, and estimated cost.
    Never fabricates usage metrics.
    """
    __tablename__ = "api_usage_logs"

    id            = db.Column(db.Integer, primary_key=True)
    provider      = db.Column(db.String(64), nullable=False)
    model         = db.Column(db.String(128), default="")
    mode          = db.Column(db.String(64), default="generate")
    status        = db.Column(db.String(32), default="success")  # success | failed
    latency_ms    = db.Column(db.Integer, default=0)
    estimated_usd = db.Column(db.Float, default=0.0)
    error_message = db.Column(db.Text, default="")
    prompt_preview = db.Column(db.String(256), default="")
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            "id":             self.id,
            "provider":       self.provider,
            "model":          self.model,
            "mode":           self.mode,
            "status":         self.status,
            "latency_ms":     self.latency_ms,
            "estimated_usd":  round(float(self.estimated_usd or 0.0), 4),
            "error_message":  self.error_message or "",
            "prompt_preview": self.prompt_preview or "",
            "created_at":     self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else "",
        }


class BrandKitProfile(db.Model):
    """Stores merchant brand kits (Brand name, colors, fonts, logo path)."""
    __tablename__ = "brand_kits"

    id         = db.Column(db.Integer, primary_key=True)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id", ondelete="CASCADE"), nullable=True, index=True)
    name       = db.Column(db.String(128), nullable=False, default="GOMZI NUTRITION")
    primary_color = db.Column(db.String(32), default="#74883D")
    secondary_color = db.Column(db.String(32), default="#25372A")
    font_family = db.Column(db.String(64), default="Montserrat")
    logo_url   = db.Column(db.String(512), default="/static/assets/gomzi_logo.svg")
    alt_logo_url = db.Column(db.String(512), default="")
    manufacturer_details = db.Column(db.Text, default="")
    contact_details = db.Column(db.Text, default="")
    guidelines = db.Column(db.Text, default="")
    is_default = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def to_dict(self):
        return {
            "id":              self.id,
            "company_id":      self.company_id,
            "name":            self.name,
            "primary_color":   self.primary_color,
            "secondary_color": self.secondary_color,
            "font_family":     self.font_family,
            "logo_url":        self.logo_url,
            "alt_logo_url":    self.alt_logo_url or "",
            "manufacturer_details": self.manufacturer_details or "",
            "contact_details": self.contact_details or "",
            "guidelines":      self.guidelines or "",
            "is_default":      bool(self.is_default),
        }


# ---------------------------------------------------------------------------
# Authentication, RBAC, OTP, Sessions & Security Audit Models
# ---------------------------------------------------------------------------

class Role(db.Model):
    __tablename__ = "roles"

    id          = db.Column(db.Integer, primary_key=True)
    name        = db.Column(db.String(64), unique=True, nullable=False)  # SUPER_ADMIN, ADMIN, DESIGNER, CUSTOMER
    description = db.Column(db.String(256), default="")
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)


class Permission(db.Model):
    __tablename__ = "permissions"

    id          = db.Column(db.Integer, primary_key=True)
    code        = db.Column(db.String(128), unique=True, nullable=False)
    description = db.Column(db.String(256), default="")
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)


class RolePermission(db.Model):
    __tablename__ = "role_permissions"

    id            = db.Column(db.Integer, primary_key=True)
    role_id       = db.Column(db.Integer, db.ForeignKey("roles.id", ondelete="CASCADE"), nullable=False)
    permission_id = db.Column(db.Integer, db.ForeignKey("permissions.id", ondelete="CASCADE"), nullable=False)
    __table_args__ = (db.UniqueConstraint("role_id", "permission_id", name="uq_role_perm"),)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)


class User(db.Model):
    __tablename__ = "users"

    id                 = db.Column(db.Integer, primary_key=True)
    username           = db.Column(db.String(128), unique=True, nullable=True, index=True)
    email              = db.Column(db.String(256), unique=True, nullable=True, index=True)
    full_name          = db.Column(db.String(128), nullable=False, default="")
    company_name       = db.Column(db.String(192), default="")
    company_id         = db.Column(db.Integer, db.ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True)
    phone              = db.Column(db.String(64), default="")
    password_hash      = db.Column(db.String(512), nullable=True)
    role               = db.Column(db.String(64), nullable=False, default="CUSTOMER")  # SUPER_ADMIN, ADMIN, DESIGNER, CUSTOMER
    status             = db.Column(db.String(32), nullable=False, default="pending_approval")  # active, pending_approval, rejected, suspended
    email_verified     = db.Column(db.Boolean, default=False)
    two_factor_enabled = db.Column(db.Boolean, default=False)
    is_dev_seed        = db.Column(db.Boolean, default=False)
    google_id          = db.Column(db.String(128), unique=True, nullable=True)
    last_login_at      = db.Column(db.DateTime, nullable=True)
    created_at         = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at         = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    # Flask-Login required properties/methods
    @property
    def is_authenticated(self):
        return True

    @property
    def is_active(self):
        # Allow active and pending_approval users to hold a session (pending users are
        # restricted to /pending-approval and blocked from Admin Workspace APIs with 403).
        return self.status in ("active", "pending_approval")

    @property
    def is_anonymous(self):
        return False

    def get_id(self):
        return str(self.id)

    @property
    def is_admin_workspace_user(self):
        return self.status == "active" and self.role in ("SUPER_ADMIN", "ADMIN", "DESIGNER")

    def to_dict(self):
        return {
            "id":                 self.id,
            "username":           self.username,
            "email":              self.email,
            "full_name":          self.full_name,
            "company_name":       self.company_name,
            "company_id":         self.company_id,
            "phone":              self.phone or "",
            "role":               self.role,
            "status":             self.status,
            "email_verified":     bool(self.email_verified),
            "two_factor_enabled": bool(self.two_factor_enabled),
            "is_dev_seed":        bool(self.is_dev_seed),
            "last_login_at":      self.last_login_at.strftime("%Y-%m-%d %H:%M:%S") if self.last_login_at else None,
            "created_at":         self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else None,
        }


class UserRole(db.Model):
    __tablename__ = "user_roles"

    id          = db.Column(db.Integer, primary_key=True)
    user_id     = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role_id     = db.Column(db.Integer, db.ForeignKey("roles.id", ondelete="CASCADE"), nullable=False)
    assigned_at = db.Column(db.DateTime, default=datetime.utcnow)
    __table_args__ = (db.UniqueConstraint("user_id", "role_id", name="uq_user_role"),)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)


class EmailVerification(db.Model):
    __tablename__ = "email_verifications"

    id          = db.Column(db.Integer, primary_key=True)
    user_id     = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    email       = db.Column(db.String(256), nullable=False)
    token_hash  = db.Column(db.String(128), nullable=False, index=True)
    expires_at  = db.Column(db.DateTime, nullable=False)
    verified_at = db.Column(db.DateTime, nullable=True)
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)


class OtpRequest(db.Model):
    __tablename__ = "otp_requests"

    id           = db.Column(db.Integer, primary_key=True)
    user_id      = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    email        = db.Column(db.String(256), nullable=False, index=True)
    purpose      = db.Column(db.String(32), nullable=False, default="login")  # login, signup, reset_password, 2fa, verify_email
    code_hash    = db.Column(db.String(128), nullable=False)
    attempts     = db.Column(db.Integer, default=0)
    max_attempts = db.Column(db.Integer, default=5)
    used         = db.Column(db.Boolean, default=False)
    invalidated  = db.Column(db.Boolean, default=False)
    ip_address   = db.Column(db.String(64), default="")
    expires_at   = db.Column(db.DateTime, nullable=False)
    created_at   = db.Column(db.DateTime, default=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)


class PasswordResetToken(db.Model):
    __tablename__ = "password_reset_tokens"

    id         = db.Column(db.Integer, primary_key=True)
    user_id    = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash = db.Column(db.String(128), nullable=False, index=True)
    used       = db.Column(db.Boolean, default=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)


class UserSession(db.Model):
    __tablename__ = "user_sessions"

    id                 = db.Column(db.Integer, primary_key=True)
    user_id            = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    session_token_hash = db.Column(db.String(128), unique=True, nullable=False, index=True)
    ip_address         = db.Column(db.String(64), default="")
    user_agent         = db.Column(db.String(512), default="")
    is_active          = db.Column(db.Boolean, default=True)
    created_at         = db.Column(db.DateTime, default=datetime.utcnow)
    last_seen_at       = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at         = db.Column(db.DateTime, nullable=False)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def to_dict(self, current_hash=None):
        return {
            "id":           self.id,
            "ip_address":   self.ip_address,
            "user_agent":   self.user_agent,
            "is_active":    bool(self.is_active),
            "is_current":   bool(current_hash and self.session_token_hash == current_hash),
            "created_at":   self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else "",
            "last_seen_at": self.last_seen_at.strftime("%Y-%m-%d %H:%M:%S") if self.last_seen_at else "",
            "expires_at":   self.expires_at.strftime("%Y-%m-%d %H:%M:%S") if self.expires_at else "",
        }


class LoginAttempt(db.Model):
    __tablename__ = "login_attempts"

    id             = db.Column(db.Integer, primary_key=True)
    identifier     = db.Column(db.String(256), nullable=False, index=True)
    ip_address     = db.Column(db.String(64), default="", index=True)
    success        = db.Column(db.Boolean, default=False)
    failure_reason = db.Column(db.String(128), default="")
    user_agent     = db.Column(db.String(512), default="")
    created_at     = db.Column(db.DateTime, default=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id          = db.Column(db.Integer, primary_key=True)
    user_id     = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action      = db.Column(db.String(128), nullable=False)
    target_type = db.Column(db.String(64), default="")
    target_id   = db.Column(db.String(128), default="")
    details     = db.Column(db.Text, default="")
    ip_address  = db.Column(db.String(64), default="")
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)


class UserNotification(db.Model):
    __tablename__ = "user_notifications"

    id         = db.Column(db.Integer, primary_key=True)
    user_id    = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title      = db.Column(db.String(256), nullable=False)
    message    = db.Column(db.Text, default="")
    notif_type = db.Column(db.String(32), default="info")
    is_read    = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)


# ---------------------------------------------------------------------------
# Multi-Tenant Platform Models (Companies, Versions, Templates, Approvals, Messages, Exports)
# ---------------------------------------------------------------------------

class Company(db.Model):
    __tablename__ = "companies"

    id                   = db.Column(db.Integer, primary_key=True)
    name                 = db.Column(db.String(192), nullable=False, index=True)
    contact_person       = db.Column(db.String(128), default="")
    email                = db.Column(db.String(256), default="")
    phone                = db.Column(db.String(64), default="")
    address              = db.Column(db.Text, default="")
    brand_notes          = db.Column(db.Text, default="")
    assigned_designer_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    is_internal          = db.Column(db.Boolean, default=False)
    status               = db.Column(db.String(32), default="active")  # active, pending_approval, suspended
    created_at           = db.Column(db.DateTime, default=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def to_dict(self):
        return {
            "id":                   self.id,
            "name":                 self.name,
            "contact_person":       self.contact_person or "",
            "email":                self.email or "",
            "phone":                self.phone or "",
            "address":              self.address or "",
            "brand_notes":          self.brand_notes or "",
            "assigned_designer_id": self.assigned_designer_id,
            "is_internal":          bool(self.is_internal),
            "status":               self.status or "active",
            "created_at":           self.created_at.strftime("%Y-%m-%d %H:%M") if self.created_at else "",
        }


class DesignVersion(db.Model):
    __tablename__ = "design_versions"

    id                 = db.Column(db.Integer, primary_key=True)
    project_id         = db.Column(db.String(128), db.ForeignKey("saved_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number     = db.Column(db.Integer, nullable=False, default=1)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    canvas_json        = db.Column(db.Text, default="{}")
    thumbnail          = db.Column(db.Text, default="")
    notes              = db.Column(db.String(512), default="")
    is_approved        = db.Column(db.Boolean, default=False)
    is_immutable       = db.Column(db.Boolean, default=False)
    created_at         = db.Column(db.DateTime, default=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def to_dict(self, include_canvas=False):
        import json
        d = {
            "id":                 self.id,
            "project_id":         self.project_id,
            "version_number":     self.version_number,
            "created_by_user_id": self.created_by_user_id,
            "thumbnail":          self.thumbnail or "",
            "notes":              self.notes or "",
            "is_approved":        bool(self.is_approved),
            "is_immutable":       bool(self.is_immutable),
            "created_at":         self.created_at.strftime("%Y-%m-%d %H:%M") if self.created_at else "",
        }
        if include_canvas:
            try:
                d["canvas_json"] = json.loads(self.canvas_json) if self.canvas_json else {}
            except Exception:
                d["canvas_json"] = {}
        return d


class TemplateItem(db.Model):
    __tablename__ = "templates"

    id                 = db.Column(db.Integer, primary_key=True)
    title              = db.Column(db.String(192), nullable=False)
    original_filename  = db.Column(db.String(256), default="")
    file_hash          = db.Column(db.String(64), default="", index=True)
    category           = db.Column(db.String(64), nullable=False, default="Whey Protein")
    packaging_type     = db.Column(db.String(64), nullable=False, default="Protein Jar")
    capacity           = db.Column(db.String(64), default="1 kg")
    flavour            = db.Column(db.String(64), default="")
    style              = db.Column(db.String(64), default="Minimal")
    color_tag          = db.Column(db.String(32), default="#9BC028")
    dimensions         = db.Column(db.String(64), default="45.2 × 14.2 cm")
    width_mm           = db.Column(db.Float, default=245.0)
    height_mm          = db.Column(db.Float, default=95.0)
    source_format      = db.Column(db.String(32), default="cdr")
    conversion_engine  = db.Column(db.String(64), default="seed")
    conversion_status  = db.Column(db.String(32), default="ready")       # ready, processing, needs_review, failed
    editability_status = db.Column(db.String(32), default="native_editable")  # native_editable, partially_editable, preview_only
    publication_status = db.Column(db.String(32), default="published")   # published, draft, archived
    original_path      = db.Column(db.String(512), default="")
    svg_path           = db.Column(db.String(512), default="")
    pdf_path           = db.Column(db.String(512), default="")
    preview_path       = db.Column(db.String(512), default="")
    thumbnail_path     = db.Column(db.String(512), default="")
    missing_fonts      = db.Column(db.Text, default="[]")
    unsupported_features = db.Column(db.Text, default="[]")
    conversion_report  = db.Column(db.Text, default="{}")
    canvas_json        = db.Column(db.Text, default="{}")
    thumbnail          = db.Column(db.Text, default="")
    is_active          = db.Column(db.Boolean, default=True)
    created_at         = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at         = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def to_dict(self, include_canvas=False):
        import json
        thumb_url = f"/api/templates/assets/{self.id}/thumbnail" if self.thumbnail_path else (self.thumbnail or "")
        preview_url = f"/api/templates/assets/{self.id}/preview" if self.preview_path else thumb_url
        d = {
            "id":                   self.id,
            "title":                self.title,
            "original_filename":    self.original_filename or "",
            "file_hash":            self.file_hash or "",
            "category":             self.category,
            "packaging_type":       self.packaging_type,
            "capacity":             self.capacity or "",
            "flavour":              self.flavour or "",
            "style":                self.style,
            "color_tag":            self.color_tag,
            "dimensions":           self.dimensions,
            "width_mm":             float(self.width_mm or 245.0),
            "height_mm":            float(self.height_mm or 95.0),
            "source_format":        self.source_format or "cdr",
            "conversion_engine":    self.conversion_engine or "seed",
            "conversion_status":    self.conversion_status or "ready",
            "editability_status":   self.editability_status or "native_editable",
            "publication_status":   self.publication_status or "published",
            "has_original":         bool(self.original_path),
            "has_svg":              bool(self.svg_path),
            "has_pdf":              bool(self.pdf_path),
            "thumbnail_url":        thumb_url,
            "preview_url":          preview_url,
            "thumbnail":            thumb_url,
            "is_active":            bool(self.is_active),
            "created_at":           self.created_at.strftime("%Y-%m-%d %H:%M") if self.created_at else "",
        }
        try:
            d["missing_fonts"] = json.loads(self.missing_fonts) if self.missing_fonts else []
        except Exception:
            d["missing_fonts"] = []
        try:
            d["unsupported_features"] = json.loads(self.unsupported_features) if self.unsupported_features else []
        except Exception:
            d["unsupported_features"] = []
        try:
            d["conversion_report"] = json.loads(self.conversion_report) if self.conversion_report else {}
        except Exception:
            d["conversion_report"] = {}
        if include_canvas:
            try:
                d["canvas_json"] = json.loads(self.canvas_json) if self.canvas_json else {}
            except Exception:
                d["canvas_json"] = {}
        return d


class TemplateImportJob(db.Model):
    __tablename__ = "template_import_jobs"

    id               = db.Column(db.String(64), primary_key=True)
    created_by_id    = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    status           = db.Column(db.String(32), default="queued")  # queued, running, completed, partial, failed, cancelled
    total_files      = db.Column(db.Integer, default=0)
    processed_files  = db.Column(db.Integer, default=0)
    success_count    = db.Column(db.Integer, default=0)
    review_count     = db.Column(db.Integer, default=0)
    failed_count     = db.Column(db.Integer, default=0)
    duplicate_count  = db.Column(db.Integer, default=0)
    cancelled        = db.Column(db.Boolean, default=False)
    created_at       = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at       = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def to_dict(self):
        return {
            "id":              self.id,
            "status":          self.status,
            "total_files":     self.total_files,
            "processed_files": self.processed_files,
            "success_count":   self.success_count,
            "review_count":    self.review_count,
            "failed_count":    self.failed_count,
            "duplicate_count": self.duplicate_count,
            "cancelled":       bool(self.cancelled),
            "created_at":      self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else "",
        }


class TemplateImportItem(db.Model):
    __tablename__ = "template_import_items"

    id                = db.Column(db.Integer, primary_key=True)
    job_id            = db.Column(db.String(64), db.ForeignKey("template_import_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    filename          = db.Column(db.String(256), nullable=False)
    file_size         = db.Column(db.Integer, default=0)
    file_hash         = db.Column(db.String(64), default="")
    staged_path       = db.Column(db.String(512), default="")
    stage             = db.Column(db.String(64), default="queued")   # queued, validating, converting, verifying, completed, duplicate, failed, cancelled
    status            = db.Column(db.String(32), default="queued")   # queued, running, ready, needs_review, duplicate, failed, cancelled
    conversion_engine = db.Column(db.String(64), default="")
    editability_status = db.Column(db.String(32), default="")
    error_message     = db.Column(db.Text, default="")
    template_id       = db.Column(db.Integer, db.ForeignKey("templates.id", ondelete="SET NULL"), nullable=True)
    created_at        = db.Column(db.DateTime, default=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def to_dict(self):
        return {
            "id":                 self.id,
            "job_id":             self.job_id,
            "filename":           self.filename,
            "file_size":          self.file_size,
            "file_hash":          self.file_hash,
            "stage":              self.stage,
            "status":             self.status,
            "conversion_engine":  self.conversion_engine or "",
            "editability_status": self.editability_status or "",
            "error_message":      self.error_message or "",
            "template_id":        self.template_id,
        }


class ApprovalRequest(db.Model):
    __tablename__ = "approvals"

    id                   = db.Column(db.Integer, primary_key=True)
    project_id           = db.Column(db.String(128), db.ForeignKey("saved_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    version_id           = db.Column(db.Integer, db.ForeignKey("design_versions.id", ondelete="SET NULL"), nullable=True)
    company_id           = db.Column(db.Integer, db.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    requested_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_by_user_id  = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    status               = db.Column(db.String(32), default="pending")  # pending, approved, revision_requested
    comments             = db.Column(db.Text, default="")
    created_at           = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at           = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def to_dict(self):
        return {
            "id":          self.id,
            "project_id":  self.project_id,
            "version_id":  self.version_id,
            "company_id":  self.company_id,
            "status":      self.status,
            "comments":    self.comments or "",
            "created_at":  self.created_at.strftime("%Y-%m-%d %H:%M") if self.created_at else "",
            "updated_at":  self.updated_at.strftime("%Y-%m-%d %H:%M") if self.updated_at else "",
        }


class ProjectMessage(db.Model):
    __tablename__ = "project_messages"

    id             = db.Column(db.Integer, primary_key=True)
    project_id     = db.Column(db.String(128), db.ForeignKey("saved_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    company_id     = db.Column(db.Integer, db.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    sender_user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    message        = db.Column(db.Text, nullable=False)
    attachment_url = db.Column(db.String(512), default="")
    is_read        = db.Column(db.Boolean, default=False)
    created_at     = db.Column(db.DateTime, default=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def to_dict(self):
        return {
            "id":             self.id,
            "project_id":     self.project_id,
            "company_id":     self.company_id,
            "sender_user_id": self.sender_user_id,
            "message":        self.message,
            "attachment_url": self.attachment_url or "",
            "is_read":        bool(self.is_read),
            "created_at":     self.created_at.strftime("%Y-%m-%d %H:%M") if self.created_at else "",
        }


class ExportFile(db.Model):
    __tablename__ = "export_files"

    id                  = db.Column(db.Integer, primary_key=True)
    project_id          = db.Column(db.String(128), db.ForeignKey("saved_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    version_id          = db.Column(db.Integer, db.ForeignKey("design_versions.id", ondelete="SET NULL"), nullable=True)
    company_id          = db.Column(db.Integer, db.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    file_format         = db.Column(db.String(32), nullable=False)  # PNG, HIGH_RES_PNG, JPG, SVG, VECTOR_PDF, PRINT_PDF
    file_path           = db.Column(db.String(512), nullable=False)
    file_size           = db.Column(db.Integer, default=0)
    is_approved_release = db.Column(db.Boolean, default=False)
    created_at          = db.Column(db.DateTime, default=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def to_dict(self):
        return {
            "id":                  self.id,
            "project_id":          self.project_id,
            "version_id":          self.version_id,
            "company_id":          self.company_id,
            "file_format":         self.file_format,
            "file_path":           self.file_path,
            "file_size":           self.file_size,
            "is_approved_release": bool(self.is_approved_release),
            "created_at":          self.created_at.strftime("%Y-%m-%d %H:%M") if self.created_at else "",
        }




