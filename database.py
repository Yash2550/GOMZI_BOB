"""
database.py — SQLAlchemy + SQLite (dev) / PostgreSQL (prod) setup
=================================================================
Creates the SQLAlchemy `db` instance, configures the Flask app, runs safe
table/column migrations, and idempotently seeds RBAC roles, permissions,
and the development-only default admin account.
"""

import os
from flask_sqlalchemy import SQLAlchemy

# The single shared SQLAlchemy instance used across the project.
db = SQLAlchemy()


def _seed_auth_defaults():
    """Idempotently seed roles, permissions, and dev-only admin@123 account."""
    from models import Role, Permission, RolePermission, User, UserRole
    from services.auth_security import hash_password, is_production_env

    role_defs = {
        "SUPER_ADMIN": "Full system, security, API, and user administration access",
        "ADMIN":       "Admin workspace, customer approvals, projects, and studio access",
        "DESIGNER":    "Design studio, AI generator, OCR, CDR, and 3D packaging access",
        "CUSTOMER":    "Customer workspace and project approval access",
    }
    roles_by_name = {}
    for rname, rdesc in role_defs.items():
        role = Role.query.filter_by(name=rname).first()
        if not role:
            role = Role(name=rname, description=rdesc)
            db.session.add(role)
            db.session.flush()
        roles_by_name[rname] = role

    perm_defs = {
        "admin.dashboard":    "Access Admin Dashboard & analytics",
        "admin.users.manage": "Approve, reject, activate, or suspend users",
        "admin.roles.manage": "Assign user roles",
        "studio.edit":        "Use Design Studio, OCR, CDR, and 3D Preview",
        "ai.generate":        "Use AI Design Generator and providers",
        "api.manage":         "Manage API keys and provider configurations",
        "customer.workspace": "Access Customer Workspace",
    }
    perms_by_code = {}
    for pcode, pdesc in perm_defs.items():
        perm = Permission.query.filter_by(code=pcode).first()
        if not perm:
            perm = Permission(code=pcode, description=pdesc)
            db.session.add(perm)
            db.session.flush()
        perms_by_code[pcode] = perm

    role_perm_map = {
        "SUPER_ADMIN": list(perm_defs.keys()),
        "ADMIN":       ["admin.dashboard", "admin.users.manage", "studio.edit", "ai.generate", "api.manage"],
        "DESIGNER":    ["admin.dashboard", "studio.edit", "ai.generate"],
        "CUSTOMER":    ["customer.workspace"],
    }
    for rname, pcodes in role_perm_map.items():
        role = roles_by_name[rname]
        for pcode in pcodes:
            perm = perms_by_code[pcode]
            exists = RolePermission.query.filter_by(role_id=role.id, permission_id=perm.id).first()
            if not exists:
                db.session.add(RolePermission(role_id=role.id, permission_id=perm.id))

    # Development-only default administrator account (never created in production)
    if not is_production_env():
        dev_username = (os.getenv("DEV_ADMIN_USERNAME") or "admin@123").strip()
        dev_password = os.getenv("DEV_ADMIN_PASSWORD") or "admin123"
        admin_user = User.query.filter_by(username=dev_username).first()
        if not admin_user:
            admin_user = User(
                username=dev_username,
                email=None,  # Treated strictly as username, not a deliverable email
                full_name="GOMZI Admin",
                company_name="GOMZI Life Science LLP",
                password_hash=hash_password(dev_password),
                role="SUPER_ADMIN",
                status="active",
                email_verified=False,
                two_factor_enabled=False,
                is_dev_seed=True,
            )
            db.session.add(admin_user)
            db.session.flush()

        super_role = roles_by_name["SUPER_ADMIN"]
        if not UserRole.query.filter_by(user_id=admin_user.id, role_id=super_role.id).first():
            db.session.add(UserRole(user_id=admin_user.id, role_id=super_role.id))

        # Development-only demo customer account (never created in production)
        from models import Company
        dev_cust_email = (os.getenv("DEV_CUSTOMER_EMAIL") or "customer@gomzi.local").strip().lower()
        dev_cust_password = os.getenv("DEV_CUSTOMER_PASSWORD") or "customer123"
        cust_user = User.query.filter_by(email=dev_cust_email).first()
        if not cust_user:
            demo_co = Company.query.filter_by(name="Demo Nutrition LLP").first()
            if not demo_co:
                demo_co = Company(
                    name="Demo Nutrition LLP",
                    contact_person="Demo Customer",
                    email=dev_cust_email,
                    status="active",
                )
                db.session.add(demo_co)
                db.session.flush()
            cust_user = User(
                username=None,
                email=dev_cust_email,
                full_name="Demo Customer",
                company_name="Demo Nutrition LLP",
                company_id=demo_co.id,
                password_hash=hash_password(dev_cust_password),
                role="CUSTOMER",
                status="active",
                email_verified=True,
                is_dev_seed=True,
            )
            db.session.add(cust_user)
            db.session.flush()
        cust_role = roles_by_name["CUSTOMER"]
        if not UserRole.query.filter_by(user_id=cust_user.id, role_id=cust_role.id).first():
            db.session.add(UserRole(user_id=cust_user.id, role_id=cust_role.id))

    db.session.commit()


def _seed_platform_defaults():
    """Seed internal company, migrate legacy records, and seed starter templates."""
    import json
    from models import Company, SavedProject, BrandKitProfile, User, TemplateItem

    internal_co = Company.query.filter_by(is_internal=True).first()
    if not internal_co:
        internal_co = Company(
            name="GOMZI Life Science LLP",
            contact_person="GOMZI Admin",
            email="",
            is_internal=True,
            status="active",
        )
        db.session.add(internal_co)
        db.session.flush()

    # Migrate legacy projects, brand kits, and admin users without company_id
    SavedProject.query.filter(SavedProject.company_id.is_(None)).update({"company_id": internal_co.id})
    BrandKitProfile.query.filter(BrandKitProfile.company_id.is_(None)).update({"company_id": internal_co.id})
    User.query.filter(User.company_id.is_(None), User.role.in_(["SUPER_ADMIN", "ADMIN", "DESIGNER"])).update(
        {"company_id": internal_co.id}
    )

    if TemplateItem.query.count() == 0:
        starter_templates = [
            ("Pure Whey Isolate 1kg", "Whey Protein", "Protein Jar", "Minimal", "#9BC028", "45.2 × 14.2 cm"),
            ("Micronized Creatine 250g", "Creatine", "Pouch", "Sports", "#202820", "24.0 × 16.0 cm"),
            ("BCAA 2:1:1 Recovery", "BCAA", "Sachet", "Premium", "#4C91D5", "12.0 × 16.0 cm"),
            ("Nitro Pre-Workout", "Pre-Workout", "Protein Jar", "Sports", "#DC4545", "32.0 × 11.5 cm"),
            ("Daily Multivitamin 60 Tabs", "Multivitamin", "Bottle", "Clinical", "#439B55", "18.5 × 7.5 cm"),
            ("Hair & Skin Biotin", "Biotin", "Bottle", "Luxury", "#D9A441", "16.0 × 6.5 cm"),
            ("Triple Strength Omega 3", "Omega 3", "Bottle", "Clinical", "#4C91D5", "18.0 × 7.5 cm"),
            ("Calcium + D3 Complex", "Calcium", "Box", "Clinical", "#687264", "14.0 × 10.0 cm"),
            ("PCOS Balance Formula", "PCOS", "Pouch", "Natural", "#9BC028", "22.0 × 15.0 cm"),
            ("Plant Protein Greens", "Other supplements", "Protein Jar", "Natural", "#439B55", "42.0 × 13.5 cm"),
            ("Electrolyte Hydration Mix", "FMCG products", "Sachet", "Minimal", "#9BC028", "10.0 × 14.0 cm"),
        ]
        for title, cat, pkg, style, color, dim in starter_templates:
            sample_canvas = {
                "version": "5.3.1",
                "objects": [
                    {
                        "type": "rect",
                        "left": 0, "top": 0, "width": 900, "height": 340,
                        "fill": "#FAFCF8", "selectable": False,
                    },
                    {
                        "type": "rect",
                        "left": 0, "top": 0, "width": 900, "height": 54,
                        "fill": color, "selectable": True,
                    },
                    {
                        "type": "textbox",
                        "left": 40, "top": 88, "width": 520,
                        "text": title.upper(),
                        "fontFamily": "Inter", "fontSize": 36, "fontWeight": "bold",
                        "fill": "#202820",
                    },
                    {
                        "type": "textbox",
                        "left": 40, "top": 146, "width": 460,
                        "text": f"{cat} · {pkg} · {style} Edition",
                        "fontFamily": "Inter", "fontSize": 18,
                        "fill": "#687264",
                    },
                ],
            }
            db.session.add(TemplateItem(
                title=title,
                category=cat,
                packaging_type=pkg,
                style=style,
                color_tag=color,
                dimensions=dim,
                canvas_json=json.dumps(sample_canvas),
                is_active=True,
            ))

    db.session.commit()


def _safe_add_columns(inspector, conn, table_name: str, col_defs: list):
    from sqlalchemy import text
    if table_name not in inspector.get_table_names():
        return
    existing = {c["name"] for c in inspector.get_columns(table_name)}
    for col_name, col_sql in col_defs:
        if col_name not in existing:
            conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_sql}"))


def init_db(app):
    """
    Bind the SQLAlchemy instance to a Flask app and create all tables.
    Call this once during app startup, before the first request.
    """
    db_uri = (os.getenv("DATABASE_URL") or "").strip() or "sqlite:///app.db"
    if db_uri.startswith("postgres://"):
        db_uri = db_uri.replace("postgres://", "postgresql://", 1)

    app.config.setdefault("SQLALCHEMY_DATABASE_URI", db_uri)
    app.config.setdefault("SQLALCHEMY_TRACK_MODIFICATIONS", False)

    db.init_app(app)

    if db_uri.startswith("sqlite:"):
        from sqlalchemy import event
        with app.app_context():
            @event.listens_for(db.engine, "connect")
            def _set_sqlite_pragmas(dbapi_conn, _conn_record):
                try:
                    cur = dbapi_conn.cursor()
                    cur.execute("PRAGMA journal_mode=WAL;")
                    cur.execute("PRAGMA synchronous=NORMAL;")
                    cur.execute("PRAGMA busy_timeout=15000;")
                    cur.close()
                except Exception:
                    pass

    # Import all models so SQLAlchemy knows about them before create_all()
    from models import (  # noqa: F401
        UploadedImage, JobHistory, SavedProject, ApiUsageLog, BrandKitProfile,
        Role, Permission, RolePermission, User, UserRole,
        EmailVerification, OtpRequest, PasswordResetToken,
        UserSession, LoginAttempt, AuditLog, UserNotification,
        Company, DesignVersion, TemplateItem, ApprovalRequest, ProjectMessage, ExportFile,
        TemplateImportJob, TemplateImportItem,
    )

    with app.app_context():
        db.create_all()

        # Safe migration: add new columns to existing DB if they don't exist yet.
        with db.engine.connect() as conn:
            from sqlalchemy import inspect as sa_inspect
            inspector = sa_inspect(db.engine)
            _safe_add_columns(inspector, conn, "uploaded_images", [
                ("width", "INTEGER DEFAULT 0"),
                ("height", "INTEGER DEFAULT 0"),
            ])
            _safe_add_columns(inspector, conn, "users", [
                ("company_id", "INTEGER"),
                ("phone", "VARCHAR(64) DEFAULT ''"),
            ])
            _safe_add_columns(inspector, conn, "saved_projects", [
                ("company_id", "INTEGER"),
                ("user_id", "INTEGER"),
                ("assigned_designer_id", "INTEGER"),
                ("status", "VARCHAR(32) DEFAULT 'Draft'"),
                ("priority", "VARCHAR(16) DEFAULT 'Normal'"),
                ("due_date", "VARCHAR(32) DEFAULT ''"),
                ("category", "VARCHAR(64) DEFAULT 'Whey Protein'"),
                ("packaging_type", "VARCHAR(64) DEFAULT 'Protein Jar'"),
                ("dimensions", "VARCHAR(64) DEFAULT '45.2 × 14.2 cm'"),
                ("version_count", "INTEGER DEFAULT 1"),
                ("mockup_config", "TEXT DEFAULT '{}'"),
            ])
            _safe_add_columns(inspector, conn, "brand_kits", [
                ("company_id", "INTEGER"),
                ("alt_logo_url", "VARCHAR(512) DEFAULT ''"),
                ("manufacturer_details", "TEXT DEFAULT ''"),
                ("contact_details", "TEXT DEFAULT ''"),
                ("guidelines", "TEXT DEFAULT ''"),
            ])
            _safe_add_columns(inspector, conn, "templates", [
                ("original_filename", "VARCHAR(256) DEFAULT ''"),
                ("file_hash", "VARCHAR(64) DEFAULT ''"),
                ("capacity", "VARCHAR(64) DEFAULT '1 kg'"),
                ("flavour", "VARCHAR(64) DEFAULT ''"),
                ("width_mm", "FLOAT DEFAULT 245.0"),
                ("height_mm", "FLOAT DEFAULT 95.0"),
                ("source_format", "VARCHAR(32) DEFAULT 'cdr'"),
                ("conversion_engine", "VARCHAR(64) DEFAULT 'seed'"),
                ("conversion_status", "VARCHAR(32) DEFAULT 'ready'"),
                ("editability_status", "VARCHAR(32) DEFAULT 'native_editable'"),
                ("publication_status", "VARCHAR(32) DEFAULT 'published'"),
                ("original_path", "VARCHAR(512) DEFAULT ''"),
                ("svg_path", "VARCHAR(512) DEFAULT ''"),
                ("pdf_path", "VARCHAR(512) DEFAULT ''"),
                ("preview_path", "VARCHAR(512) DEFAULT ''"),
                ("thumbnail_path", "VARCHAR(512) DEFAULT ''"),
                ("missing_fonts", "TEXT DEFAULT '[]'"),
                ("unsupported_features", "TEXT DEFAULT '[]'"),
                ("conversion_report", "TEXT DEFAULT '{}'"),
                ("updated_at", "DATETIME"),
            ])
            conn.commit()

        _seed_auth_defaults()
        _seed_platform_defaults()
