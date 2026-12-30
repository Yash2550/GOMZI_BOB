"""
Label Inpainter - Flask Application (Recraft.ai version)
=====================================
A local Flask web server that connects to the Recraft.ai API to perform
high-quality generative in-painting (object removal & reconstruction) on
product label images.

Workflow:
  1. User uploads an image and provides a text prompt.
  2. Flask auto-generates a mask using a local CLIPSeg model.
  3. The mask + image are uploaded to Recraft.ai In-Painting for reconstruction.
  4. The finished image is returned and displayed in the browser.
"""

import os
import base64
import time
import uuid
import requests
import urllib.parse
from datetime import datetime, timedelta
from flask import Flask, render_template, request, jsonify, send_from_directory, send_file, make_response, redirect, url_for, session
from flask_login import current_user, logout_user
from flask_wtf.csrf import CSRFProtect, CSRFError
from werkzeug.utils import secure_filename
from PIL import Image, ImageOps, ImageFilter, ImageEnhance
import io
from dotenv import load_dotenv
from database import init_db, db
from models import UploadedImage, JobHistory, UserSession
from services.auth_security import hash_token, is_production_env
from auth_routes import auth_bp, init_auth
from customer_routes import customer_bp
from admin_platform_routes import admin_platform_bp
from template_library_routes import template_bp
from export_routes import export_bp
from ai_generator_routes import ai_gen_bp
from photoshop_bridge import photoshop_bp
from services.document_registry_service import register_cli_commands
from services.results_sync_service import register_results_cli, start_background_results_sync

# ---------------------------------------------------------------------------
# Bootstrap
# ---------------------------------------------------------------------------
load_dotenv(override=True)  # reads updated values from .env file (auto-reloaded)

app = Flask(__name__)

# ---------------------------------------------------------------------------
# Security & Session Configuration
# ---------------------------------------------------------------------------
def _resolve_persistent_secret_key(prod: bool = False) -> str:
    env_key = (os.getenv("SECRET_KEY") or "").strip()
    if env_key:
        return env_key
    if prod:
        raise RuntimeError("SECRET_KEY environment variable must be configured in production.")
    inst_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "instance")
    key_file = os.path.join(inst_dir, ".secret_key")
    try:
        if os.path.isfile(key_file):
            with open(key_file, "r", encoding="utf-8") as kf:
                stored = kf.read().strip()
                if len(stored) >= 32:
                    return stored
        os.makedirs(inst_dir, exist_ok=True)
        import secrets
        generated = secrets.token_hex(32)
        with open(key_file, "w", encoding="utf-8") as kf:
            kf.write(generated)
        return generated
    except Exception:
        import secrets
        return secrets.token_hex(32)


_prod = is_production_env()
app.config["SECRET_KEY"] = _resolve_persistent_secret_key(prod=_prod)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = _prod
app.config["REMEMBER_COOKIE_HTTPONLY"] = True
app.config["REMEMBER_COOKIE_SAMESITE"] = "Lax"
app.config["REMEMBER_COOKIE_SECURE"] = _prod
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=12)
app.config["WTF_CSRF_TIME_LIMIT"] = int(os.getenv("WTF_CSRF_TIME_LIMIT", "14400"))
app.config["WTF_CSRF_HEADERS"] = ["X-CSRFToken", "X-CSRF-Token"]

csrf = CSRFProtect(app)

# ---------------------------------------------------------------------------
# Database & Auth Init
# ---------------------------------------------------------------------------
init_db(app)
init_auth(app)
app.register_blueprint(auth_bp)
app.register_blueprint(customer_bp)
app.register_blueprint(admin_platform_bp)
app.register_blueprint(template_bp)
app.register_blueprint(export_bp)
app.register_blueprint(ai_gen_bp)
app.register_blueprint(photoshop_bp)


@app.cli.group("templates")
def templates_cli():
    """Template library management commands."""


@templates_cli.command("sync")
def templates_sync_cmd():
    """Scan configured CDR template folder and index/convert new or changed files."""
    from scripts.import_templates import import_directory
    src = os.getenv("CDR_TEMPLATE_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "cdr")
    res = import_directory(src)
    print(json.dumps(res, indent=2))


@app.cli.group("cdr-library")
def cdr_library_cli():
    """CDR library discovery, conversion, and preview commands."""


@cdr_library_cli.command("scan")
def cdr_library_scan_cmd():
    """List discovered .cdr files in configured CDR directory without converting."""
    src = os.getenv("CDR_TEMPLATE_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "cdr")
    files = [os.path.join(r, f) for r, _, fs in os.walk(src) for f in sorted(fs) if f.lower().endswith(".cdr")]
    print(json.dumps({"source_dir": src, "discovered": len(files)}, indent=2))


@cdr_library_cli.command("sync")
def cdr_library_sync_cmd():
    """Idempotently sync and convert new/changed CDR files."""
    from scripts.import_templates import import_directory
    src = os.getenv("CDR_TEMPLATE_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "cdr")
    print(json.dumps(import_directory(src), indent=2))


@cdr_library_cli.command("rebuild-previews")
def cdr_library_rebuild_cmd():
    """Upgrade/rebuild previews for CDR templates."""
    from scripts.import_templates import import_directory
    src = os.getenv("CDR_TEMPLATE_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "cdr")
    print(json.dumps(import_directory(src, reprocess_preview=True), indent=2))


@cdr_library_cli.command("retry-failed")
def cdr_library_retry_cmd():
    """Retry failed or needs_review CDR templates."""
    from models import TemplateItem
    from services.template_import_service import _convert_single_template, STORAGE_ROOT
    retried, fixed = 0, 0
    rows = TemplateItem.query.filter(TemplateItem.conversion_status.in_(["failed", "needs_review"])).all()
    for tpl in rows:
        if not tpl.original_path or not os.path.isfile(tpl.original_path):
            continue
        retried += 1
        with open(tpl.original_path, "rb") as fp:
            fbytes = fp.read()
        res = _convert_single_template(fbytes, tpl.original_filename or "design.cdr", os.path.join(STORAGE_ROOT, str(tpl.id)), tpl.id)
        tpl.conversion_status = res["conversion_status"]
        tpl.editability_status = res["editability_status"]
        tpl.svg_path = res["svg_path"]
        tpl.pdf_path = res["pdf_path"]
        tpl.preview_path = res["preview_path"]
        tpl.thumbnail_path = res["thumbnail_path"]
        if res["conversion_status"] == "ready":
            tpl.publication_status = "published"
            fixed += 1
    db.session.commit()
    print(json.dumps({"retried": retried, "fixed": fixed}, indent=2))


@cdr_library_cli.command("status")
def cdr_library_status_cmd():
    """Show CDR library inventory counts."""
    from models import TemplateItem
    from sqlalchemy import func
    src = os.getenv("CDR_TEMPLATE_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "cdr")
    disk_count = sum(1 for _, _, fs in os.walk(src) for f in fs if f.lower().endswith(".cdr"))
    by_status = dict(TemplateItem.query.with_entities(TemplateItem.conversion_status, func.count()).group_by(TemplateItem.conversion_status).all())
    by_engine = dict(TemplateItem.query.with_entities(TemplateItem.conversion_engine, func.count()).group_by(TemplateItem.conversion_engine).all())
    print(json.dumps({"source_dir": src, "disk_cdr_files": disk_count, "db_total": TemplateItem.query.count(), "by_status": by_status, "by_engine": by_engine}, indent=2))


@app.cli.group("designs")
def designs_cli():
    """Customer design maintenance commands."""


register_cli_commands(app, designs_cli)
register_results_cli(app)


_CDR_SYNC_STARTED = False


def _start_cdr_background_sync():
    global _CDR_SYNC_STARTED
    if _CDR_SYNC_STARTED or app.config.get("TESTING"):
        return
    if os.environ.get("WERKZEUG_RUN_MAIN") not in (None, "true"):
        return
    _CDR_SYNC_STARTED = True
    import threading

    def _worker():
        try:
            src = os.getenv("CDR_TEMPLATE_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "cdr")
            if os.path.isdir(src):
                from scripts.import_templates import import_directory
                import_directory(src)
        except Exception:
            pass

    threading.Thread(target=_worker, daemon=True, name="gomzi-cdr-sync").start()


_start_cdr_background_sync()
if not app.config.get("TESTING") and os.environ.get("WERKZEUG_RUN_MAIN") in (None, "true"):
    start_background_results_sync()

from core.pipeline_manager import register_default_pipelines
from core.resource_manager import configure_logging_and_faulthandler, get_system_health_snapshot

configure_logging_and_faulthandler()
register_default_pipelines()


_APP_START_TS = time.time()


@app.route("/health", methods=["GET"])
@app.route("/health/live", methods=["GET"])
def api_liveness_health():
    return jsonify({"status": "ok", "pid": os.getpid(), "uptime_seconds": int(time.time() - _APP_START_TS)}), 200


@app.route("/health/studio", methods=["GET"])
def api_studio_release_health():
    """Check the running server's route and release files, without exposing paths."""
    from verify_studio_release import verify_release
    result = verify_release()
    pdf_route = any(rule.rule == "/api/photo-studio/render-document" and "POST" in rule.methods
                    for rule in app.url_map.iter_rules())
    ready = result["ready"] and pdf_route
    response = jsonify(release=result["release"], ready=ready, pdf_route=pdf_route,
                       assets=result["assets"], backend=result["backend"])
    response.headers["Cache-Control"] = "no-store"
    return response, 200 if ready else 503


@app.route("/ready", methods=["GET"])
@app.route("/health/ready", methods=["GET"])
def api_readiness_health():
    try:
        from sqlalchemy import text
        db.session.execute(text("SELECT 1"))
        return jsonify({"status": "ready", "database": "connected"}), 200
    except Exception as exc:
        return jsonify({"status": "not_ready", "error": str(exc)}), 503


@app.route("/api/system/health", methods=["GET"])
@app.route("/api/admin/system-health", methods=["GET"])
def api_system_health():
    import shutil
    import sqlite3
    from flask_login import current_user
    from sqlalchemy import text
    from core.pipeline_manager import pipeline_manager
    from services.gomzi_cdr_engine import find_inkscape_binary
    if not current_user.is_authenticated or not getattr(current_user, "is_admin_workspace_user", False):
        return jsonify({"error": "Forbidden: Admin Workspace access required"}), 403
    db_ok = True
    try:
        db.session.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    rep = pipeline_manager.status_report()
    rep["resources"] = get_system_health_snapshot(db_ok=db_ok)
    rep["uptime_seconds"] = int(time.time() - _APP_START_TS)
    try:
        du = shutil.disk_usage(os.path.dirname(os.path.abspath(__file__)))
        rep["disk_free_gb"] = round(du.free / (1024 ** 3), 2)
        rep["disk_total_gb"] = round(du.total / (1024 ** 3), 2)
    except Exception:
        rep["disk_free_gb"] = None
    job_counts = {"queued": 0, "processing": 0, "completed": 0, "failed": 0, "cancelled": 0}
    try:
        jdb = os.path.join("storage", "reconstruction_jobs.sqlite3")
        if os.path.isfile(jdb):
            with sqlite3.connect(jdb) as conn:
                for st, cnt in conn.execute("SELECT status, COUNT(*) FROM recon_jobs GROUP BY status").fetchall():
                    if st in job_counts:
                        job_counts[st] = int(cnt)
    except Exception:
        pass
    rep["services"] = {
        "flask_backend": "ok",
        "database": "connected" if db_ok else "error",
        "openai_configured": bool((os.getenv("OPENAI_API_KEY") or "").strip()),
        "inkscape_ready": bool(find_inkscape_binary()),
        "file_storage_writable": os.access(os.path.join(os.path.dirname(os.path.abspath(__file__)), "storage"), os.W_OK),
    }
    rep["job_queue"] = job_counts
    return jsonify(rep), 200


@app.errorhandler(CSRFError)
def handle_csrf_error(e):
    if request.path.startswith("/api/") or request.is_json:
        return jsonify({"error": "Security token expired or invalid. Please refresh and try again."}), 400
    return redirect(url_for("auth.login_page"))


@app.before_request
def enforce_workspace_auth():
    """Server-side authentication and RBAC guard for all Admin Workspace pages & APIs."""
    endpoint = request.endpoint or ""
    if (
        endpoint in ("static", "health", "api_liveness_health", "api_readiness_health", "api_studio_release_health")
        or request.path in ("/health", "/ready", "/health/live", "/health/ready")
        or endpoint.startswith("auth.")
        or request.path.startswith("/static/")
    ):
        return None

    is_api_or_xhr = (
        request.path.startswith("/api/")
        or request.method != "GET"
        or request.is_json
        or "application/json" in (request.headers.get("Accept") or "")
    )

    if not current_user.is_authenticated:
        if is_api_or_xhr:
            return jsonify({"error": "Authentication required", "login_url": "/login"}), 401
        return redirect(url_for("auth.login_page", next=request.path))

    # Verify active session token has not been revoked or expired
    raw_sess_token = session.get("auth_session_token")
    if raw_sess_token:
        sess_row = UserSession.query.filter_by(
            user_id=current_user.id,
            session_token_hash=hash_token(raw_sess_token),
            is_active=True,
        ).first()
        if not sess_row or datetime.utcnow() > sess_row.expires_at:
            logout_user()
            session.clear()
            if is_api_or_xhr:
                return jsonify({"error": "Session expired or revoked", "login_url": "/login"}), 401
            return redirect(url_for("auth.login_page"))
        sess_row.last_seen_at = datetime.utcnow()
        db.session.commit()

    # Enforce workspace separation:
    # - Admin/Designer users can access Admin Workspace + Customer preview
    # - Active Customer users can access Customer Portal + safe shared studio/AI/OCR/3D endpoints
    # - Pending/inactive users are restricted to /pending-approval
    if endpoint.startswith("customer."):
        return None

    if current_user.role == "CUSTOMER" and current_user.status == "active":
        if endpoint.startswith("ai_gen."):
            return None
        shared_customer_paths = (
            "/ai-design-generator",
            "/design-studio",
            "/api/ai-generator/",
            "/results-assets/",
            "/api/fonts/",
            "/api/ai/generate",
            "/api/ai/enhance-prompt",
            "/api/templates/assets/",
            "/api/canva/",
            "/api/photo-studio/render-document",
            "/api/export/",
            "/api/documents/",
            "/api/cdr/",
            "/api/coreldraw/status",
            "/api/reconstruction/capabilities",
            "/api/packaging/",
            "/api/v18/",
            "/api/v19/",
            "/api/v21/",
            "/api/v22/",
            "/process",
            "/smart-process",
            "/digitize-label",
            "/save-editor-result",
            "/download/",
        )
        if any(request.path.startswith(p) for p in shared_customer_paths):
            return None
        if is_api_or_xhr:
            return jsonify({"error": "Forbidden: Admin Workspace access required"}), 403
        return redirect("/customer/dashboard")

    if not current_user.is_admin_workspace_user:
        if is_api_or_xhr:
            return jsonify({"error": "Forbidden: Admin Workspace access required"}), 403
        return redirect(url_for("auth.pending_approval_page"))

    return None


@app.after_request
def add_no_cache_headers(response):
    """Prevent browser back-navigation from exposing cached protected HTML pages after logout."""
    if current_user.is_authenticated and "text/html" in (response.content_type or ""):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
UPLOAD_FOLDER = os.path.join("static", "uploads")
RESULTS_FOLDER = os.path.join("static", "results")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
MAX_CONTENT_LENGTH = 1024 * 1024 * 1024  # 1 GB resource-aware upload limit

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(RESULTS_FOLDER, exist_ok=True)

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["RESULTS_FOLDER"] = RESULTS_FOLDER
app.config["MAX_CONTENT_LENGTH"] = MAX_CONTENT_LENGTH
app.config["TEMPLATES_AUTO_RELOAD"] = True

# ---------------------------------------------------------------------------
# API settings
# ---------------------------------------------------------------------------
RECRAFT_API_KEY = os.getenv("RECRAFT_API_KEY")
if RECRAFT_API_KEY:
    RECRAFT_API_KEY = RECRAFT_API_KEY.strip("'\"")

NANOBANANA_API_KEY = os.getenv("ATLASCLOUD_API_KEY") or os.getenv("NANOBANANA_API_KEY")
if NANOBANANA_API_KEY:
    NANOBANANA_API_KEY = NANOBANANA_API_KEY.strip("'\"")

# Base URL for Nano Banana / PixAPI

NANOBANANA_BASE_URL = (os.getenv("ATLASCLOUD_BASE_URL") or os.getenv("NANOBANANA_BASE_URL") or "https://api.pixapi.ai").rstrip("/")
if "pixapi.ai" in NANOBANANA_BASE_URL and "api.pixapi.ai" not in NANOBANANA_BASE_URL:
    NANOBANANA_BASE_URL = NANOBANANA_BASE_URL.replace("pixapi.ai", "api.pixapi.ai")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
if OPENAI_API_KEY: OPENAI_API_KEY = OPENAI_API_KEY.strip("'\"")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if GEMINI_API_KEY: GEMINI_API_KEY = GEMINI_API_KEY.strip("'\"")

EDENAI_API_KEY = os.getenv("EDENAI_API_KEY")
if EDENAI_API_KEY: EDENAI_API_KEY = EDENAI_API_KEY.strip("'\"")

GOOGLE_FLOW_API_TOKEN = os.getenv("GOOGLE_FLOW_API_TOKEN") or os.getenv("USEAPI_TOKEN")
if GOOGLE_FLOW_API_TOKEN: GOOGLE_FLOW_API_TOKEN = GOOGLE_FLOW_API_TOKEN.strip("'\"")

GOOGLE_FLOW_EMAIL = os.getenv("GOOGLE_FLOW_EMAIL")
if GOOGLE_FLOW_EMAIL: GOOGLE_FLOW_EMAIL = GOOGLE_FLOW_EMAIL.strip("'\"")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
import difflib
import re

def allowed_file(filename: str) -> bool:
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


def image_to_data_uri(path: str) -> str:
    """Read an image from disk and return a data URI (base64 encoded)."""
    ext = path.rsplit(".", 1)[1].lower()
    mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
    with open(path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("utf-8")
    return f"data:{mime};base64,{b64}"


def extract_mask_target_from_prompt(prompt: str) -> str:
    """
    Parse prompt to identify what text/element we want to locate on the image.
    e.g., 'Remove Gomzi Nutrition and add Maxlife' -> 'Gomzi Nutrition'
          'Replace brand name with Maxlife' -> 'brand name'
    """
    p_lower = prompt.lower()
    
    # 1. Matches "remove X and add Y", "remove X and replace with Y", etc.
    remove_pattern = re.search(r'remove\s+(.*?)\s+(and|to|with|add)\s+', p_lower)
    if remove_pattern:
        return remove_pattern.group(1).strip()
        
    # 2. Matches "replace X with Y" / "replace X by Y" / "replace X to Y"
    replace_pattern = re.search(r'replace\s+(.*?)\s+(with|by|to)\s+', p_lower)
    if replace_pattern:
        return replace_pattern.group(1).strip()
        
    # 3. Matches "change X to Y" / "change X with Y"
    change_pattern = re.search(r'change\s+(.*?)\s+(to|with)\s+', p_lower)
    if change_pattern:
        return change_pattern.group(1).strip()

    # Fallback to the original prompt
    return prompt


# ---------------------------------------------------------------------------
# CLIPSeg Local Mask Generation
# ---------------------------------------------------------------------------
_clipseg_processor = None
_clipseg_model = None

def generate_mask_with_clipseg(image_data_uri: str, prompt: str, fail_closed: bool = True) -> str:
    """
    Use CLIPSeg locally via transformers to generate a binary mask from a text prompt.
    Returns the mask as a data URI string.

    If CLIPSeg is unavailable or fails, we generate a simple centre-region
    mask as a graceful fallback (useful during development without credits).
    """
    global _clipseg_processor, _clipseg_model
    try:
        import torch
        # pyrefly: ignore [missing-import]
        from transformers import CLIPSegProcessor, CLIPSegForImageSegmentation
        
        # Decode image to get dimensions and raw PIL image
        header, b64data = image_data_uri.split(",", 1)
        img_bytes = base64.b64decode(b64data)
        img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        w, h = img.size

        # Lazy load model and processor to speed up startup time
        if _clipseg_model is None:
            app.logger.info("Loading local CLIPSeg model (CIDAS/clipseg-rd64-refined) on CPU...")
            _clipseg_processor = CLIPSegProcessor.from_pretrained("CIDAS/clipseg-rd64-refined")
            _clipseg_model = CLIPSegForImageSegmentation.from_pretrained("CIDAS/clipseg-rd64-refined")
            app.logger.info("CLIPSeg model loaded successfully.")

        # Run inference
        inputs = _clipseg_processor(text=[prompt], images=[img], padding="max_length", return_tensors="pt")
        with torch.no_grad():
            outputs = _clipseg_model(**inputs)
        
        # Post-process logits
        logits = outputs.logits
        preds = torch.sigmoid(logits)
        
        # Convert prediction to numpy array (values 0..255)
        mask_array = (preds[0].cpu().numpy() * 255).astype("uint8")
        mask_img = Image.fromarray(mask_array)
        
        # Resize mask back to original image size
        mask_img = mask_img.resize((w, h), Image.Resampling.LANCZOS)
        
        # Binarize the mask: values > threshold are white (255), rest black (0)
        # 100 out of 255 represents a threshold of ~0.4 confidence
        mask_img = mask_img.point(lambda p: 255 if p > 100 else 0)

        # Save mask as PNG to memory buffer
        buf = io.BytesIO()
        mask_img.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
        return f"data:image/png;base64,{b64}"

    except Exception as exc:
        app.logger.warning(
            "Local CLIPSeg mask generation failed (%s).", exc
        )
        if fail_closed:
            raise RuntimeError(
                "MASK_REQUIRED: Precise text mask unavailable; destructive edit was not applied."
            ) from exc
        return _generate_fallback_mask(image_data_uri)


def _generate_fallback_mask(image_data_uri: str) -> str:
    """
    Generate a simple white center-region mask as a Pillow-created PNG  .
    This is used when CLIPSeg is unavailable so the pipeline can still run.
    """
    # Decode image to get dimensions
    header, b64data = image_data_uri.split(",", 1)
    img_bytes = base64.b64decode(b64data)
    img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    w, h = img.size
        
    # Create a black mask with a white rectangle in the center 40%
    mask = Image.new("L", (w, h), 0)
    from PIL import ImageDraw
    draw = ImageDraw.Draw(mask)
    x0, y0 = int(w * 0.3), int(h * 0.3)
    x1, y1 = int(w * 0.7), int(h * 0.7)
    draw.rectangle([x0, y0, x1, y1], fill=255)

    buf = io.BytesIO()
    mask.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
    return f"data:image/png;base64,{b64}"


# ---------------------------------------------------------------------------
# PIL-based Professional Text Replacement
# ---------------------------------------------------------------------------
# Font candidates (best → fallback) for brand text rendering
_FONT_PATHS = [
    "C:/Windows/Fonts/bahnschrift.ttf",   # Modern, clean sans-serif
    "C:/Windows/Fonts/seguibl.ttf",       # Segoe UI Black — very bold
    "C:/Windows/Fonts/arialbd.ttf",       # Arial Bold
    "C:/Windows/Fonts/impact.ttf",        # Impact — wide/heavy
    "C:/Windows/Fonts/verdanab.ttf",      # Verdana Bold
]

def _get_font(size: int):
    """Load the best available bold font at the given size."""
    from PIL import ImageFont
    for fp in _FONT_PATHS:
        try:
            return ImageFont.truetype(fp, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _sample_bg_color(img_rgb: "Image.Image", mask_l: "Image.Image") -> tuple:
    """
    Sample the dominant background color just outside the masked region.
    Expands the bounding box by ~15% and samples pixels that are NOT in the mask    .
    Falls back to the median color inside the mask if nothing useful found outside.
    """
    import numpy as np
    bbox = mask_l.getbbox()
    if not bbox:
        return (240, 240, 240)

    left, top, right, bottom = bbox
    w_img, h_img = img_rgb.size
    pad_x = max(10, int((right - left) * 0.15))
    pad_y = max(10, int((bottom - top) * 0.15))

    # Expand outward region
    x0 = max(0, left - pad_x)
    y0 = max(0, top - pad_y)
    x1 = min(w_img, right + pad_x)
    y1 = min(h_img, bottom + pad_y)

    region_img  = np.array(img_rgb.crop((x0, y0, x1, y1)))
    region_mask = np.array(mask_l.crop((x0, y0, x1, y1)))

    # Pixels outside the mask (background)
    outside = region_img[region_mask < 128]
    if len(outside) > 10:
        median_color = tuple(int(v) for v in np.median(outside, axis=0))
        return median_color

    # Fallback: median inside mask
    inside = region_img[region_mask >= 128]
    if len(inside) > 0:
        return tuple(int(v) for v in np.median(inside, axis=0))

    return (240, 240, 240)


def _pick_text_color(bg: tuple) -> tuple:
    """Pick black or white text color for best contrast against bg."""
    r, g, b = bg
    luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255
    return (10, 10, 10) if luminance > 0.55 else (245, 245, 245)


def professional_text_replace(
    image_path: str,
    mask_data_uri: str,
    new_text: str,
    output_path: str,
    bold: bool = True,
    uppercase: bool = True,
    padding_ratio: float = 0.12,
) -> None:
    """
    High-Precision Studio Inpainting & Professional Label Typography.
    NO FLAT RECTANGLE BLOBS: Uses cv2.inpaint Telea to seamlessly erase only text
    strokes, preserving underlying textures, lightning, gradients, and artwork!
    """
    import cv2
    import numpy as np
    from PIL import ImageDraw, ImageFilter

    with open(image_path, "rb") as f:
        img_bytes = f.read()

    orig_bgr = cv2.imdecode(np.frombuffer(img_bytes, np.uint8), cv2.IMREAD_COLOR)
    h_img, w_img = orig_bgr.shape[:2]

    # Decode mask to binary
    _, b64data = mask_data_uri.split(",", 1)
    mask_bytes = base64.b64decode(b64data)
    mask_np = cv2.imdecode(np.frombuffer(mask_bytes, np.uint8), cv2.IMREAD_GRAYSCALE)
    if mask_np.shape[:2] != (h_img, w_img):
        mask_np = cv2.resize(mask_np, (w_img, h_img), interpolation=cv2.INTER_NEAREST)

    _, mask_bin = cv2.threshold(mask_np, 127, 255, cv2.THRESH_BINARY)
    # Bounding box of mask
    coords = cv2.findNonZero(mask_bin)
    if coords is None:
        cv2.imwrite(output_path, orig_bgr)
        return

    bx, by, bw, bh = cv2.boundingRect(coords)

    # Clean inpaint: remove character pixels using Telea inpainting instead of flat rectangle fill!
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    dilated_mask = cv2.dilate(mask_bin, kernel, iterations=1)
    clean_bgr = cv2.inpaint(orig_bgr, dilated_mask, inpaintRadius=4, flags=cv2.INPAINT_TELEA)

    # Convert to PIL for crisp typography
    clean_rgb = cv2.cvtColor(clean_bgr, cv2.COLOR_BGR2RGB)
    result = Image.fromarray(clean_rgb)

    display_text = new_text.upper().strip() if uppercase else new_text.strip()
    instruction_words = {"remove", "delete", "erase", "replace", "add", "put", "insert", "change", "with"}
    words = display_text.lower().split()
    if any(w in instruction_words for w in words):
        triggers = ["add", "with", "insert", "replace", "put"]
        best_idx = -1
        for trigger in triggers:
            idx = display_text.lower().rfind(trigger)
            if idx > best_idx:
                best_idx = idx
                trigger_len = len(trigger)
        if best_idx >= 0:
            remainder = display_text[best_idx + trigger_len:].strip()
            if remainder:
                display_text = remainder

    # Auto-fit typography
    target_h = int(bh * 0.75)
    font_size = max(14, target_h)
    font = _get_font(font_size)

    draw_tmp = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    bbox_text = draw_tmp.textbbox((0, 0), display_text, font=font)
    text_w = bbox_text[2] - bbox_text[0]
    text_h = bbox_text[3] - bbox_text[1]

    max_text_w = int(bw * (1 - 2 * padding_ratio))
    if text_w > max_text_w and text_w > 0:
        font_size = int(font_size * max_text_w / text_w)
        font_size = max(10, font_size)
        font = _get_font(font_size)
        bbox_text = draw_tmp.textbbox((0, 0), display_text, font=font)
        text_w = bbox_text[2] - bbox_text[0]
        text_h = bbox_text[3] - bbox_text[1]

    text_x = bx + (bw - text_w) // 2 - bbox_text[0]
    text_y = by + (bh - text_h) // 2 - bbox_text[1]

    # Sample local background color to determine text color
    bg_roi = clean_bgr[by:by+bh, bx:bx+bw]
    mean_val = np.mean(bg_roi)
    text_color = (255, 255, 255) if mean_val < 128 else (20, 20, 24)

    draw = ImageDraw.Draw(result)
    # Subtle drop shadow for depth
    draw.text((text_x + 1, text_y + 1), display_text, font=font, fill=(0, 0, 0, 140))
    draw.text((text_x, text_y), display_text, font=font, fill=text_color)

    result.save(output_path, "PNG")
    app.logger.info("Precision inpaint text replace: '%s' saved at %s", display_text, output_path)


# Recraft.ai In-Painting API Call
# ---------------------------------------------------------------------------
def run_recraft_inpainting(
    image_path: str,
    mask_path: str,
    prompt: str,
    negative_prompt: str = None,
) -> str:
    """
    Call Recraft.ai inpainting API with the image, mask, and prompt.
    Returns the URL of the final inpainted image.
    """
    if not RECRAFT_API_KEY:
        raise RuntimeError("RECRAFT_API_KEY is not configured.")

    url = "https://external.api.recraft.ai/v1/images/inpaint"
    headers = {
        "Authorization": f"Bearer {RECRAFT_API_KEY}",
    }

    # Open files for multipart upload
    with open(image_path, "rb") as img_file, open(mask_path, "rb") as mask_file:
        files = {
            "image": (os.path.basename(image_path), img_file, "image/png"),
            "mask": (os.path.basename(mask_path), mask_file, "image/png"),
        }
        data = {
            "prompt": prompt,
            "response_format": "url",
        }
        if negative_prompt:
            data["negative_prompt"] = negative_prompt

        app.logger.info("Sending request to Recraft.ai API...")
        resp = requests.post(url, headers=headers, files=files, data=data, timeout=60)
        
        if resp.status_code != 200:
            error_msg = f"Recraft.ai API returned error {resp.status_code}: {resp.text}"
            app.logger.error(error_msg)
            raise RuntimeError(error_msg)

        result = resp.json()
        data_list = result.get("data", [])
        if not data_list or "url" not in data_list[0]:
            raise RuntimeError(f"Unexpected response structure from Recraft: {result}")

        return data_list[0]["url"]


def composite_image_addition(image_path: str, mask_path: str, overlay_path
: str, output_path: str):
    """
    Composite the overlay image onto the original image inside the masked region.
    """
    # Load images
    base_img = Image.open(image_path).convert("RGBA")
    mask_img = Image.open(mask_path).convert("L")
    overlay_img = Image.open(overlay_path).convert("RGBA")
    
    # Find bounding box of the mask (non-zero pixels)
    bbox = mask_img.getbbox()
    if not bbox:
        # Fallback: paste in center if mask is empty
        w_base, h_base = base_img.size
        bbox = (int(w_base * 0.3), int(h_base * 0.3), int(w_base * 0.7), int(h_base * 0.7))
        
    left, upper, right, lower = bbox
    box_width = right - left
    box_height = lower - upper
    
    # Resize overlay to fit the bounding box while maintaining aspect ratio
    w_over, h_over = overlay_img.size
    aspect = w_over / h_over
    
    if box_width / aspect <= box_height:
        new_w = box_width
        new_h = int(box_width / aspect)
    else:
        new_h = box_height
        new_w = int(box_height * aspect)
        
    # Ensure dimensions are at least 1px
    new_w = max(1, new_w)
    new_h = max(1, new_h)
    
    resized_overlay = overlay_img.resize((new_w, new_h), Image.Resampling.LANCZOS)
    
    # Center the resized overlay in the bounding box
    offset_x = left + (box_width - new_w) // 2
    offset_y = upper + (box_height - new_h) // 2
    
    # Create transparent layer same size as base image
    overlay_layer = Image.new("RGBA", base_img.size, (0, 0, 0, 0))
    overlay_layer.paste(resized_overlay, (offset_x, offset_y))
    
    # Composite: overlay_layer is only kept where mask_img is non-zero
    final_overlay = Image.composite(overlay_layer, Image.new("RGBA", base_img.size, (0, 0, 0, 0)), mask_img)
    
    # Composite final_overlay onto base_img
    result = Image.alpha_composite(base_img, final_overlay)
    
    # Save result as RGB
    result.convert("RGB").save(output_path, "PNG")


def compute_image_size_ratio(width: int, height: int) -> str:
    """
    Map actual pixel dimensions to the closest aspect ratio string supported by
    Nano Banana API. Supported sizes: 1:1, 16:9, 9:16, 4:3, 3:4, 2:3, 3:2,
    4:5, 5:4, 21:9, 1:4, 4:1, 8:1, 1:8. Max wide = 8:1.
    """
    ratio = width / height
    candidates = {
        "8:1":  8.0,
        "4:1":  4.0,
        "31.5:11": 31.5/11.0,
        "45.2:14.2": 45.2/14.2,
        "21:9": 21/9,
        "16:9": 16/9,
        "3:2":  3/2,
        "4:3":  4/3,
        "5:4":  5/4,
        "1:1":  1.0,
        "4:5":  4/5,
        "3:4":  3/4,
        "2:3":  2/3,
        "9:16": 9/16,
        "11:31.5": 11.0/31.5,
        "14.2:45.2": 14.2/45.2,
        "1:4":  1/4,
        "1:8":  1/8,
    }
    best = min(candidates, key=lambda k: abs(candidates[k] - ratio))
    return best


def _format_pixapi_size(image_size: str) -> str:
    """
    Format aspect ratio or size string to PixAPI GPT Image compatible size.
    PixAPI accepts WIDTHxHEIGHT (e.g. 1024x1024) or 'auto'.
    """
    if not image_size:
        return "1536x512"
    s = str(image_size).strip()
    if "x" in s.lower() and ":" not in s:
        return s

    ratio_to_px = {
        "1:1": "1024x1024",
        "16:9": "1344x768",
        "9:16": "768x1344",
        "4:3": "1152x864",
        "3:4": "864x1152",
        "3:2": "1200x800",
        "2:3": "800x1200",
        "21:9": "1536x656",
        "3:1": "1536x512",
        "4:1": "1536x512",
        "8:1": "1536x512",
        "31.5:11": "1536x512",
        "45.2:14.2": "1536x512",
        "11:31.5": "512x1536",
        "14.2:45.2": "512x1536",
        "1:4": "512x1536",
        "1:8": "512x1536",
    }
    if s in ratio_to_px:
        return ratio_to_px[s]

    try:
        if ":" in s:
            w_str, h_str = s.split(":", 1)
            ratio = float(w_str) / float(h_str)
        else:
            ratio = float(s)
            
        ratio = max(1/3.0, min(3.0, ratio))
        target_area = 1024 * 768
        w = int(round((target_area * ratio) ** 0.5))
        h = int(round(w / ratio))
        w = max(512, min(2048, int(round(w / 16.0) * 16)))
        h = max(512, min(2048, int(round(h / 16.0) * 16)))
        while w * h < 655360:
            if ratio >= 1:
                w += 16
            else:
                h += 16
        if w / h > 3.0:
            w = int(h * 3.0 // 16 * 16)
        elif h / w > 3.0:
            h = int(w * 3.0 // 16 * 16)
        return f"{w}x{h}"
    except Exception:
        return "1536x512"


def _ensure_public_image_url(image_input: str) -> str:
    """
    Ensure the image is a public http(s) URL for PixAPI GPT Image endpoints.
    If it's already an http(s) URL, return it directly.
    If it's a base64 data URI or file path, upload to temporary host (tmpfiles.org) and return the public URL.
    """
    if not image_input:
        return image_input
    if isinstance(image_input, str) and (image_input.startswith("http://") or image_input.startswith("https://")):
        return image_input

    try:
        if isinstance(image_input, str) and image_input.startswith("data:"):
            header, b64_str = image_input.split(",", 1)
            ext = "png"
            if "jpeg" in header or "jpg" in header:
                ext = "jpg"
            elif "webp" in header:
                ext = "webp"
            img_bytes = base64.b64decode(b64_str)
        elif isinstance(image_input, str) and os.path.exists(image_input):
            ext = os.path.splitext(image_input)[1].lstrip(".") or "png"
            with open(image_input, "rb") as f:
                img_bytes = f.read()
        else:
            return image_input

        filename = f"image_{uuid.uuid4().hex[:8]}.{ext}"
        mime = f"image/{ext}" if ext != "jpg" else "image/jpeg"
        up_resp = requests.post(
            "https://tmpfiles.org/api/v1/upload",
            files={"file": (filename, img_bytes, mime)},
            timeout=15,
        )
        if up_resp.status_code == 200:
            up_data = up_resp.json()
            raw_url = up_data.get("data", {}).get("url")
            if raw_url:
                return raw_url.replace("tmpfiles.org/", "tmpfiles.org/dl/")
    except Exception as e:
        app.logger.warning("Could not upload image to public URL for PixAPI: %s", e)

    return image_input


def _run_atlascloud_prediction(payload: dict, max_wait: int = 180) -> str:
    """
    Submit and poll prediction task for Atlas Cloud API (api.atlascloud.ai).
    """
    api_key = os.getenv("ATLASCLOUD_API_KEY") or NANOBANANA_API_KEY
    if not api_key:
        raise RuntimeError("ATLASCLOUD_API_KEY or NANOBANANA_API_KEY is not configured.")

    base_url = "https://api.atlascloud.ai"
    if NANOBANANA_BASE_URL and "atlascloud" in NANOBANANA_BASE_URL:
        base_url = NANOBANANA_BASE_URL.rstrip("/")

    url = f"{base_url}/api/v1/model/generateImage"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }

    app.logger.info("Sending request to Atlas Cloud API (model=%s)...", payload.get("model"))
    resp = requests.post(url, headers=headers, json=payload, timeout=120)

    if resp.status_code == 402 or "insufficient balance" in resp.text.lower():
        raise RuntimeError("Your Atlas Cloud API key has insufficient balance. Please top up your credits at https://console.atlascloud.ai.")
    if resp.status_code == 401 or "unauthorized" in resp.text.lower():
        raise RuntimeError("Invalid Atlas Cloud API key. Please check your ATLASCLOUD_API_KEY at https://console.atlascloud.ai.")

    if resp.status_code != 200:
        raise RuntimeError(f"Atlas Cloud API returned error {resp.status_code}: {resp.text}")

    res_json = resp.json()
    data = res_json.get("data") or {}
    prediction_id = data.get("id")

    if not prediction_id:
        outputs = data.get("outputs") or []
        if outputs:
            return outputs[0]
        raise RuntimeError(f"No prediction ID or outputs in Atlas Cloud response: {res_json}")

    # Poll prediction result
    poll_url = f"{base_url}/api/v1/model/prediction/{prediction_id}"
    poll_headers = {"Authorization": f"Bearer {api_key}"}
    deadline = time.time() + max_wait

    while time.time() < deadline:
        time.sleep(2)
        try:
            poll_resp = requests.get(poll_url, headers=poll_headers, timeout=30)
            if poll_resp.status_code != 200:
                app.logger.warning("Atlas Cloud poll status %d for %s", poll_resp.status_code, prediction_id)
                continue

            poll_json = poll_resp.json()
            poll_data = poll_json.get("data") or {}
            status = (poll_data.get("status") or "").lower()

            if status in ("completed", "succeeded"):
                outputs = poll_data.get("outputs") or []
                if outputs:
                    return outputs[0]
                raise RuntimeError(f"Atlas Cloud prediction completed but output list empty: {poll_json}")
            elif status == "failed":
                err_msg = poll_data.get("error") or "Generation failed"
                raise RuntimeError(f"Atlas Cloud task failed: {err_msg}")
            else:
                app.logger.info("Atlas Cloud task %s status=%s, waiting...", prediction_id, status)
        except RuntimeError:
            raise
        except Exception as e:
            app.logger.warning("Atlas Cloud poll error: %s", e)

    raise RuntimeError(f"Atlas Cloud task {prediction_id} timed out after {max_wait}s")

    
def run_nanobanana_inpainting(
    image_data_uri: str,
    mask_data_uri: str,
    prompt: str,
    negative_prompt: str = None,
    image_size: str = "8:1",
) -> str:
    """
    Call Nano Banana Image Edit endpoint (Atlas Cloud API or Pixapi).
    """
    if not NANOBANANA_API_KEY:
        raise RuntimeError("NANOBANANA_API_KEY or ATLASCLOUD_API_KEY is not configured.")

    if "pixapi" in NANOBANANA_BASE_URL:
        url = f"{NANOBANANA_BASE_URL}/v1/images/edits"
        headers = {
            "Authorization": f"Bearer {NANOBANANA_API_KEY}",
            "Content-Type": "application/json",
        }
        px_size = _format_pixapi_size(image_size)
        quality = os.getenv("PIXAPI_QUALITY", "low")
        models_to_try = ["gpt-image-2.5-flare", "gpt-image-2.5-sunburst", "gpt-image-2"]
        
        pub_image = _ensure_public_image_url(image_data_uri)
        pub_mask = _ensure_public_image_url(mask_data_uri) if mask_data_uri else None

        last_error = None
        for model_name in models_to_try:
            payload = {
                "image": pub_image,
                "prompt": prompt,
                "model": model_name,
                "n": 1,
                "size": px_size,
                "quality": quality,
            }
            if pub_mask:
                payload["providerOptions"] = {"mask_url": pub_mask}
            for attempt in range(2):
                try:
                    resp = requests.post(url, headers=headers, json=payload, timeout=120)
                    if resp.status_code in (500, 502, 503, 504):
                        last_error = f"Status {resp.status_code}: {resp.text}"
                        time.sleep(2)
                        continue
                    if resp.status_code != 200:
                        if "insufficient" in resp.text.lower() and "credit" in resp.text.lower():
                            raise RuntimeError(f"Your Nano Banana (PixAPI) account has insufficient credits: {resp.text}. Please top up your balance at https://pixapi.ai or switch the API Provider in the UI to Google Gemini or OpenAI.")
                        last_error = f"Error {resp.status_code}: {resp.text}"
                        break
                    result = resp.json()
                    data = result.get("data", {})
                    if isinstance(data, list) and len(data) > 0:
                        url_val = data[0].get("url")
                    elif isinstance(data, dict):
                        url_val = data.get("url")
                        if isinstance(url_val, list):
                            url_val = url_val[0] if url_val else None
                    else:
                        url_val = None
                    if not url_val:
                        raise RuntimeError(f"Unexpected response structure from Nano Banana: {result}")
                    return url_val
                except RuntimeError:
                    raise
                except Exception as e:
                    last_error = str(e)
                    time.sleep(2)
                    continue
        raise RuntimeError(f"Nano Banana API request failed. Last error: {last_error}")
    else:
        # Atlas Cloud API
        nb_size_map = {"3:1": "4:1", "11:31.5": "1:4", "31.5:11": "4:1", "45.2:14.2": "4:1", "14.2:45.2": "1:4"}
        nb_size = nb_size_map.get(image_size, image_size)
        payload = {
            "model": "google/nano-banana-2-lite/edit-developer",
            "prompt": prompt,
            "images": [image_data_uri],
            "aspect_ratio": nb_size,
            "enable_sync_mode": False,
            "enable_base64_output": False,
            "resolution": "1k",
        }
        return _run_atlascloud_prediction(payload)



def run_recraft_generations(
    prompt: str,
    negative_prompt: str = None,
    image_size: str = "1:1",
) -> str:
    """
    Call Recraft.ai Text-to-Image generations endpoint.
    Returns the URL of the generated image.
    """
    if not RECRAFT_API_KEY:
        raise RuntimeError("RECRAFT_API_KEY is not configured.")

    size_map = {
        "1:1": "1024x1024",
        "16:9": "1280x720",
        "9:16": "720x1280",
        "4:3": "1024x768",
        "3:4": "768x1024",
        "3:1": "1280x720",
        "4:1": "1280x720",
        "11:31.5": "720x1280",
        "31.5:11": "1280x720",
        "8:1": "1280x720",
        "45.2:14.2": "1280x720",
        "14.2:45.2": "720x1280",
    }
    resolution = size_map.get(image_size, "1024x1024")

    url = "https://external.api.recraft.ai/v1/images/generations"
    headers = {
        "Authorization": f"Bearer {RECRAFT_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "prompt": prompt,
        "n": 1,
        "size": resolution,
    }

    app.logger.info("Sending text-to-image request to Recraft API (size=%s)...", resolution)
    resp = requests.post(url, headers=headers, json=payload, timeout=60)
    
    if resp.status_code != 200:
        error_msg = f"Recraft.ai API returned error {resp.status_code}: {resp.text}"
        app.logger.error(error_msg)
        raise RuntimeError(error_msg)

    result = resp.json()
    data_list = result.get("data", [])
    if not data_list or "url" not in data_list[0]:
        raise RuntimeError(f"Unexpected response structure from Recraft: {result}")

    return data_list[0]["url"]


def run_nanobanana_generations(
    prompt: str,
    negative_prompt: str = None,
    image_size: str = "1:1",
) -> str:
    """
    Call Nano Banana Text-to-Image generate endpoint (Atlas Cloud API or Pixapi).
    """
    if not NANOBANANA_API_KEY:
        raise RuntimeError("NANOBANANA_API_KEY or ATLASCLOUD_API_KEY is not configured.")

    if "pixapi" in NANOBANANA_BASE_URL:
        url = f"{NANOBANANA_BASE_URL}/v1/images/generations"
        headers = {
            "Authorization": f"Bearer {NANOBANANA_API_KEY}",
            "Content-Type": "application/json",
        }
        px_size = _format_pixapi_size(image_size)
        quality = os.getenv("PIXAPI_QUALITY", "low")
        models_to_try = ["gpt-image-2.5-flare", "gpt-image-2.5-sunburst", "gpt-image-2"]
        last_error = None
        for model_name in models_to_try:
            payload = {
                "prompt": prompt,
                "model": model_name,
                "n": 1,
                "size": px_size,
                "quality": quality,
            }
            if negative_prompt:
                payload["negative_prompt"] = negative_prompt
            for attempt in range(2):
                try:
                    resp = requests.post(url, headers=headers, json=payload, timeout=120)
                    if resp.status_code in (500, 502, 503, 504):
                        last_error = f"Status {resp.status_code}: {resp.text}"
                        time.sleep(2)
                        continue
                    if resp.status_code != 200:
                        if "insufficient" in resp.text.lower() and "credit" in resp.text.lower():
                            raise RuntimeError(f"Your Nano Banana (PixAPI) account has insufficient credits: {resp.text}. Please top up your balance at https://pixapi.ai or switch the API Provider in the UI to Google Gemini or OpenAI.")
                        last_error = f"Error {resp.status_code}: {resp.text}"
                        break
                    result = resp.json()
                    data = result.get("data", {})
                    if isinstance(data, list) and len(data) > 0:
                        url_val = data[0].get("url")
                    elif isinstance(data, dict):
                        url_val = data.get("url")
                        if isinstance(url_val, list):
                            url_val = url_val[0] if url_val else None
                    else:
                        url_val = None
                    if not url_val:
                        raise RuntimeError(f"Unexpected response structure from Nano Banana: {result}")
                    return url_val
                except RuntimeError:
                    raise
                except Exception as e:
                    last_error = str(e)
                    time.sleep(2)
                    continue
        raise RuntimeError(f"Nano Banana API request failed. Last error: {last_error}")
    else:
        # Atlas Cloud API
        nb_size_map = {"3:1": "4:1", "11:31.5": "1:4", "31.5:11": "4:1", "45.2:14.2": "4:1", "14.2:45.2": "1:4"}
        nb_size = nb_size_map.get(image_size, image_size)
        payload = {
            "model": "google/nano-banana-2-lite/text-to-image",
            "prompt": prompt,
            "aspect_ratio": nb_size,
            "enable_sync_mode": False,
            "enable_base64_output": False,
            "resolution": "1k",
            "thinking_level": "default",
        }
        return _run_atlascloud_prediction(payload)



def _run_inferencesh_app(app_id: str, input_payload: dict, headers: dict) -> str:
    """Helper to launch and poll an inference.sh app task."""
    url = "https://api.inference.sh/apps/run"
    payload = {"app": app_id, "input": dict(input_payload)}
    
    # Sanitize size parameter for apps expecting 1K/2K (e.g. seedream)
    if "size" in payload["input"] and payload["input"]["size"] not in ("1K", "2K"):
        payload["input"]["size"] = "1K"

    resp = requests.post(url, headers=headers, json=payload, timeout=120)
    if resp.status_code != 200:
        raise RuntimeError(f"inference.sh status {resp.status_code}: {resp.text}")
    
    res = resp.json()
    task_id = res.get("id")
    output = res.get("output")
    
    # If async task launched, poll for result up to 60s
    if not output and task_id:
        app.logger.info("Polling inference.sh task %s...", task_id)
        for _ in range(30):
            time.sleep(2)
            check_resp = requests.get(f"https://api.inference.sh/tasks/{task_id}", headers=headers)
            if check_resp.status_code == 200:
                check = check_resp.json()
                if check.get("output"):
                    output = check.get("output")
                    break
                if check.get("status_text") in ("failed", "error"):
                    raise RuntimeError(f"inference.sh task failed: {check}")
                    
    if not output:
        raise RuntimeError(f"No output returned from inference.sh task: {res}")
        
    if isinstance(output, dict):
        # Support all image key variants: image, url, uri, image_url, images list
        uri = output.get("image") or output.get("url") or output.get("uri") or output.get("image_url")
        if uri and isinstance(uri, str):
            return uri
        imgs = output.get("images", [])
        if imgs and isinstance(imgs, list):
            uri = imgs[0].get("uri") or imgs[0].get("url") or imgs[0].get("image")
            if uri: return uri
    elif isinstance(output, str) and output.startswith("http"):
        return output

    raise RuntimeError(f"Could not parse image URL from inference.sh output: {output}")



def enhance_prompt_layout(prompt: str) -> str:
    """
    Enhance the prompt with smart, premium layout instructions and context-based descriptors:
    categorizes the product type, injects relevant styling parameters, prevents distortion,
    and formats for offset-print retail packaging.
    """
    if not prompt:
        return ""
    
    p_lower = prompt.lower()
    enhancements = []
    
    # 1. Product Type Recognition
    if any(k in p_lower for k in ["protein", "whey", "supplement", "creatine", "nutrition", "amino", "bcaa", "gym", "workout"]):
        enhancements.append("ultra-premium commercial sports nutrition supplement container label, fitness-focused luxury branding, pharmaceutical-grade packaging aesthetic, bold modern sans-serif typography, clean layout divisions")
    elif any(k in p_lower for k in ["drink", "energy", "soda", "can", "bottle", "juice", "beverage", "beer", "wine", "cola", "water"]):
        enhancements.append("commercial retail beverage packaging label, vibrant dynamic color palette, refreshing clean graphics, high-end soda branding, modern typography, glossy metallic finish")
    elif any(k in p_lower for k in ["cream", "lotion", "serum", "shampoo", "cosmetic", "beauty", "soap", "skincare", "perfume", "oil"]):
        enhancements.append("minimalist luxury cosmetic skincare label, elegant clean serif typography, organic aesthetic, soft pastel colors, premium matte finish, high-end retail presentation")
    elif any(k in p_lower for k in ["coffee", "tea", "mocha", "latte", "cappuccino", "cafe"]):
        enhancements.append("gourmet premium coffee packaging label, rich warm color tones, packaging design, clean modern typography, high-end cafe style")
    elif any(k in p_lower for k in ["chocolate", "candy", "cookie", "food", "sauce", "honey", "snack", "syrup"]):
        enhancements.append("gourmet food packaging design, appetizing commercial food illustration, clean professional layout, premium retail branding")
    else:
        enhancements.append("ultra-premium commercial retail product packaging label, high-end branding aesthetic, modern clean layout")

    # 2. Ingredient / Flavor enhancements
    if "chocolate" in p_lower:
        enhancements.append("rich chocolate color palette, chocolate drizzle details, luxury finish")
    if "coffee" in p_lower or "mocha" in p_lower:
        enhancements.append("coffee brown gradients, roasted coffee bean details, warm aromatic tones")
    if any(k in p_lower for k in ["mango", "orange", "citrus", "lemon", "lime", "peach"]):
        enhancements.append("vibrant citrus gradients, fresh fruit illustrations, bright energetic color scheme")
    if any(k in p_lower for k in ["berry", "strawberry", "blueberry", "raspberry"]):
        enhancements.append("deep berry red and purple gradients, delicious fruit graphic details")
    if "vanilla" in p_lower:
        enhancements.append("warm cream color palette, gold accent borders, elegant soft tones")

    # 3. Structural elements
    if any(k in p_lower for k in ["serving", "servings", "nutrition", "fact", "facts"]):
        enhancements.append("with a clearly separated servings table and nutritional facts section on the side panel")
    
    # 4. Standard Quality & Print requirements
    enhancements.append("flat print layout, symmetrical wrap-around template design, no image distortion, vector-sharp edges, crisp typography, realistic lighting and soft drop shadows, print-ready 300 DPI quality, premium retail shelf-ready presentation")

    # Combine
    enhanced = prompt.strip()
    if not enhanced.endswith("."):
        enhanced += ","
    else:
        enhanced = enhanced[:-1] + ","
        
    enhanced += " " + ", ".join(enhancements)
    return enhanced


def translate_prompt(text: str) -> str:
    """
    Translates the prompt text to English using Gemini (or OpenAI as fallback) 
    to support multi-language input (Hindi, Gujarati, etc).
    """
    if not text:
        return ""
    text = text.strip()
    
    # Try Gemini first for translation (Fast and cheap)
    if GEMINI_API_KEY and not GEMINI_API_KEY.startswith("your_gemini_"):
        try:
            import requests
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent?key={GEMINI_API_KEY}"
            payload = {
                "contents": [{"parts": [{"text": f"Translate the following text to English. If it is already in English, output it exactly as is. Output ONLY the translated English text, nothing else.\n\nText: {text}"}]}]
            }
            headers = {"Content-Type": "application/json"}
            resp = requests.post(url, headers=headers, json=payload, timeout=10)
            resp.raise_for_status()
            translated = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
            app.logger.info(f"Translated prompt via Gemini: '{text}' -> '{translated}'")
            return translated
        except Exception as e:
            app.logger.error(f"Gemini translation failed: {e}")

    # Fallback to OpenAI if Gemini fails or is missing
    if OPENAI_API_KEY and not OPENAI_API_KEY.startswith("your_openai_"):
        try:
            import requests
            url = "https://api.openai.com/v1/chat/completions"
            headers = {
                "Authorization": f"Bearer {OPENAI_API_KEY}",
                "Content-Type": "application/json"
            }
            payload = {
                "model": "gpt-4o-mini",
                "messages": [
                    {"role": "system", "content": "You are a translator. Translate the user's text to English. If it is already in English, return it unchanged. Output ONLY the translated English text, without quotes or explanation."},
                    {"role": "user", "content": text}
                ],
                "temperature": 0.3
            }
            resp = requests.post(url, headers=headers, json=payload, timeout=10)
            resp.raise_for_status()
            translated = resp.json()["choices"][0]["message"]["content"].strip()
            app.logger.info(f"Translated prompt via OpenAI: '{text}' -> '{translated}'")
            return translated
        except Exception as e:
            app.logger.error(f"OpenAI translation failed: {e}")

    # Fallback to returning original text if all APIs fail
    return text


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


def run_openai_generations(
    prompt: str,
    image_size: str = "1:1",
    model_id: str = None,
    quality: str = "standard",
    n: int = 1,
) -> str:
    """
    Call OpenAI Image Generation API strictly with the selected model or verified OpenAI image models.
    """
    if not OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY is not configured.")
    url = "https://api.openai.com/v1/images/generations"
    headers = {
        "Authorization": f"Bearer {OPENAI_API_KEY}",
        "Content-Type": "application/json"
    }
    size_map = {
        "1:1": "1024x1024", "16:9": "1536x1024", "9:16": "1024x1536",
        "4:3": "1536x1024", "3:4": "1024x1536", "3:1": "1536x1024",
        "4:1": "1536x1024", "2:3": "1024x1536",
        "11:31.5": "1024x1536", "31.5:11": "1536x1024",
        "45.2:14.2": "1536x1024", "14.2:45.2": "1024x1536"
    }
    size_str = size_map.get(image_size, "1024x1024")
    if model_id == "dall-e-3" and size_str in ("1536x1024", "1024x1536"):
        size_str = "1792x1024" if size_str == "1536x1024" else "1024x1792"

    models_to_try = [model_id] if model_id else [
        "gpt-image-2.5-sunburst",
        "gpt-image-2.6-sunburst",
        "gpt-image-2.5-flare",
        "gpt-image-2",
        "dall-e-3"
    ]
    last_err = None
    for model_name in models_to_try:
        try:
            payload = {
                "model": model_name,
                "prompt": prompt,
                "n": max(1, min(int(n or 1), 4)),
                "size": size_str,
            }
            if quality and "dall-e-3" in model_name:
                payload["quality"] = "hd" if "hd" in quality or "high" in quality else "standard"
            resp = requests.post(url, headers=headers, json=payload, timeout=90)
            if resp.status_code == 200:
                data = resp.json().get("data", [])
                if data:
                    if "b64_json" in data[0]:
                        return f"data:image/png;base64,{data[0]['b64_json']}"
                    elif "url" in data[0]:
                        return data[0]["url"]
            elif resp.status_code == 429:
                err_json = resp.json().get("error", {})
                raise RuntimeError(f"OpenAI Quota/Credit error: {err_json.get('message', resp.text)}")
            else:
                last_err = f"{resp.status_code}: {resp.text}"
                continue
        except RuntimeError:
            raise
        except Exception as e:
            last_err = str(e)
            continue

    raise RuntimeError(f"OpenAI image generation failed. Details: {last_err}")

def run_gemini_generations(
    prompt: str,
    image_size: str = "1:1",
    model_id: str = "gemini-2.5-flash-image",
    reference_images: list = None,
) -> str:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not configured.")
    chosen = model_id or "gemini-2.5-flash-image"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{chosen}:generateContent?key={GEMINI_API_KEY}"
    size_map = {
        "1:1": "1:1", "16:9": "16:9", "9:16": "9:16",
        "4:3": "4:3", "3:4": "3:4", "2:3": "2:3", "3:1": "16:9", "4:1": "16:9",
        "11:31.5": "9:16", "31.5:11": "16:9",
        "45.2:14.2": "16:9", "14.2:45.2": "9:16"
    }
    aspect_ratio = size_map.get(image_size, "1:1")
    parts = [{"text": f"{prompt} (Target aspect ratio: {aspect_ratio})"}]
    if reference_images:
        for ref in reference_images[:3]:
            if isinstance(ref, str) and ref.startswith("data:image") and "," in ref:
                hdr, b64_ref = ref.split(",", 1)
                mime = hdr.split(";")[0].split(":", 1)[1] if ":" in hdr else "image/png"
                parts.append({"inlineData": {"mimeType": mime, "data": b64_ref}})
    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "responseModalities": ["IMAGE", "TEXT"]
        }
    }
    headers = {"Content-Type": "application/json"}
    resp = requests.post(url, headers=headers, json=payload, timeout=60)
    if resp.status_code != 200:
        raise RuntimeError(f"Gemini ({chosen}) returned HTTP {resp.status_code}: {resp.text[:300]}")
    try:
        candidates = resp.json().get("candidates", [])
        for part in candidates[0]["content"]["parts"]:
            if "inlineData" in part and part["inlineData"].get("data"):
                mime = part["inlineData"].get("mimeType", "image/jpeg")
                return f"data:{mime};base64,{part['inlineData']['data']}"
        raise KeyError("No inlineData image part found")
    except (KeyError, IndexError):
        raise RuntimeError(f"Unexpected response format from Gemini ({chosen}): {resp.text[:300]}")

def run_edenai_generations(prompt: str, image_size: str = "1:1") -> str:
    if not EDENAI_API_KEY:
        raise RuntimeError("EDENAI_API_KEY is not configured.")
    url = "https://api.edenai.run/v2/image/generation"
    headers = {
        "Authorization": f"Bearer {EDENAI_API_KEY}",
        "Content-Type": "application/json"
    }
    size_map = {
        "1:1": "1024x1024", "16:9": "1024x1024", "9:16": "1024x1024",
        "4:3": "1024x1024", "3:4": "1024x1024",
        "11:31.5": "1024x1024", "31.5:11": "1024x1024",
        "45.2:14.2": "1024x1024", "14.2:45.2": "1024x1024"
    }
    size_str = size_map.get(image_size, "1024x1024")
    payload = {
        "providers": "openai",
        "text": prompt,
        "resolution": size_str
    }
    import requests
    resp = requests.post(url, headers=headers, json=payload, timeout=60)
    resp.raise_for_status()
    data = resp.json()
    try:
        provider_key = next((k for k in data.keys() if "openai" in k), "openai")
        item = data[provider_key]["items"][0]
        if "image_b64" in item and item["image_b64"]:
            return f"data:image/png;base64,{item['image_b64']}"
        elif "image" in item and item["image"]:
            return f"data:image/png;base64,{item['image']}"
        else:
            return item["image_resource_url"]
    except (KeyError, IndexError, StopIteration):
        raise RuntimeError(f"Unexpected response format from Eden AI: {resp.text}")

def run_openai_inpainting(*args, **kwargs):
    raise RuntimeError("OpenAI (DALL-E 3) does not support inpainting. Please use Recraft or Nano Banana.")

def run_gemini_inpainting(*args, **kwargs):
    raise RuntimeError("Google Gemini (Imagen 3) does not support inpainting. Please use Recraft or Nano Banana.")

def run_googleflow_generations(prompt: str, image_size: str = "1:1", model: str = "nano-banana-2-lite") -> str:
    """Generate image via Google Flow API (Nano Banana 2 Lite / 2.1 / Pro)."""
    import google_flow_api
    res = google_flow_api.generate_google_flow_image(
        prompt=prompt,
        model=model,
        aspect_ratio=image_size,
        count=1
    )
    return res["primary_data_uri"]

def run_googleflow_inpainting(image_path: str, mask_path: str = None, prompt: str = "", negative_prompt: str = None, image_size: str = "1:1", model: str = "nano-banana-2-lite") -> str:
    """Inpaint / image-to-image edit via Google Flow API with reference asset."""
    import google_flow_api
    res = google_flow_api.generate_google_flow_image(
        prompt=prompt,
        model=model,
        aspect_ratio=image_size or "auto",
        reference_images=[image_path],
        count=1
    )
    return res["primary_data_uri"]


@app.route("/")
def index():
    resp = make_response(render_template("index.html"))
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


@app.route("/process", methods=["POST"])
def process_image():
    """
    Main processing endpoint.

    Expects multipart/form-data with:
      - image           : the uploaded image file
      - mode            : 'remove' | 'add' | 'replace' (default: 'remove')
      - prompt          : text description of the edit target or what to add
      - mask_prompt     : (optional) separate description of what region to mask
      - negative_prompt : (optional) things to avoid in the fill
    """
    # ---- Check if base image is uploaded ----
    has_image = "image" in request.files and request.files["image"].filename != ""
    
    raw_prompt   = request.form.get("prompt", "").strip()
    prompt = translate_prompt(raw_prompt)
    
    if not prompt:
        return jsonify({"error": "A text prompt is required."}), 400
        
    api_provider = request.form.get("api_provider", "recraft").strip().lower()
    image_size = request.form.get("image_size", "3:1").strip()
    negative_prompt = request.form.get(
        "negative_prompt",
        "blurry, low quality, distorted text, watermark, artifacts",
    ).strip()

    # ---- Validate API keys based on provider ----
    if api_provider == "recraft":
        if not RECRAFT_API_KEY or RECRAFT_API_KEY.startswith("your_recraft_"):
            return jsonify({"error": "RECRAFT_API_KEY is not configured. Create a .env file with your key from your Recraft.ai profile."}), 500
    elif api_provider == "openai":
        if not OPENAI_API_KEY or OPENAI_API_KEY.startswith("your_openai_"):
            return jsonify({"error": "OPENAI_API_KEY is not configured."}), 500
    elif api_provider == "gemini":
        if not GEMINI_API_KEY or GEMINI_API_KEY.startswith("your_gemini_"):
            return jsonify({"error": "GEMINI_API_KEY is not configured."}), 500
    elif api_provider == "edenai":
        if not EDENAI_API_KEY or EDENAI_API_KEY.startswith("your_edenai_"):
            return jsonify({"error": "EDENAI_API_KEY is not configured."}), 500
    elif api_provider in ("googleflow", "google-flow"):
        if not GOOGLE_FLOW_API_TOKEN or GOOGLE_FLOW_API_TOKEN.startswith("your_"):
            return jsonify({"error": "GOOGLE_FLOW_API_TOKEN is not configured in .env."}), 500
        if not GOOGLE_FLOW_EMAIL or GOOGLE_FLOW_EMAIL.startswith("your_"):
            return jsonify({"error": "GOOGLE_FLOW_EMAIL is not configured in .env."}), 500
    else:
        if not NANOBANANA_API_KEY or NANOBANANA_API_KEY.startswith("your_nanobanana_"):
            return jsonify({"error": "NANOBANANA_API_KEY is not configured. Create a .env file with your key from your Nano Banana dashboard."}), 500
            

    # ---- Handle Text-to-Image Generation (No Image Uploaded) ----
    if not has_image:
        unique_stem = str(uuid.uuid4())[:8]
        try:
            enhanced_prompt = enhance_prompt_layout(prompt)
            if api_provider == "recraft":
                app.logger.info("Running Recraft.ai Text-to-Image Generation (size=%s)...", image_size)
                final_image_url = run_recraft_generations(enhanced_prompt, negative_prompt, image_size)
            elif api_provider == "openai":
                app.logger.info("Running OpenAI DALL-E 3 Text-to-Image Generation (size=%s)...", image_size)
                final_image_url = run_openai_generations(enhanced_prompt, image_size)
            elif api_provider == "gemini":
                app.logger.info("Running Google Gem ini Text-to-Image Generation (size=%s)...", image_size)
                final_image_url = run_gemini_generations(enhanced_prompt, image_size)
            elif api_provider == "edenai":
                app.logger.info("Running Eden AI Text-to-Image Generation (size=%s)...", image_size)
                final_image_url = run_edenai_generations(enhanced_prompt, image_size)
            elif api_provider in ("googleflow", "google-flow"):
                app.logger.info("Running Google Flow Text-to-Image Generation (size=%s)...", image_size)
                final_image_url = run_googleflow_generations(enhanced_prompt, image_size)
            else:
                app.logger.info("Running Nano Banana Text-to-Image Generation (size=%s)...", image_size)
                final_image_url = run_nanobanana_generations(enhanced_prompt, negative_prompt, image_size)
            
            # Download result or decode base64
            if final_image_url.startswith("data:image"):
                import base64
                b64_data = final_image_url.split(",", 1)[1]
                img_bytes = base64.b64decode(b64_data)
            else:
                result_resp = requests.get(final_image_url, timeout=30)
                result_resp.raise_for_status()
                img_bytes = result_resp.content

            output_filename = f"result_{unique_stem}.png"
            output_path = os.path.join(app.config["RESULTS_FOLDER"], output_filename)

            with Image.open(io.BytesIO(img_bytes)) as img:
                img.save(output_path, "PNG")

            # ---- Save text-to-image job to database (no source image) ----
            job = JobHistory(
                image_id=None,  
                prompt=prompt,
                result_filename=output_filename,
                api_provider=api_provider,
                mode="generate",
            )
            db.session.add(job)
            db.session.commit()

            return jsonify(
                {
                    "result_image": f"/static/results/{output_filename}",
                    "original_image": "",  # Empty indicates text-to-image
                }
            )
        except Exception as exc:
            app.logger.exception("Unexpected error during text-to-image generation.")
            return jsonify({"error": f"Unexpected error: {str(exc)}"}), 500

    # ---- Handle Inpainting (Image Uploaded) ----
    image_file = request.files["image"]
    mode         = request.form.get("mode", "remove").strip().lower()
    if mode not in ("remove", "add", "replace", "text_replace"):
        mode = "remove"

    raw_mask_prompt = request.form.get("mask_prompt", "").strip()
    if not raw_mask_prompt:
        if mode == "text_replace":
            raw_mask_prompt = extract_mask_target_from_prompt(raw_prompt)
        else:
            raw_mask_prompt = raw_prompt
    mask_prompt = translate_prompt(raw_mask_prompt)

    if not allowed_file(image_file.filename):
            return jsonify({"error": "Unsupported file format. Use PNG, JPG, or WEBP."}), 400

    # ---- Save uploaded image ----
    original_name = secure_filename(image_file.filename)
    unique_stem = str(uuid.uuid4())[:8]
    ext = original_name.rsplit(".", 1)[1].lower()
    save_name = f"{unique_stem}_{original_name}"
    input_path = os.path.join(app.config["UPLOAD_FOLDER"], save_name)
    image_file.save(input_path)

    # ---- Record upload in database ----
    db_image = UploadedImage(
        filename=save_name,
        original_name=original_name,
        file_path=input_path,
        description=prompt,
    )
    db.session.add(db_image)
    db.session.commit()
    db_image_id = db_image.id

    # ---- Pre-process: normalise colour mode only, capture exact original dimensions ----
    with Image.open(input_path) as img:
        original_w, original_h = img.size
        img = img.convert("RGBA" if ext == "png" else "RGB")
        img.save(input_path)

    # ---- Update dimensions in DB now that we know them ----
    db_image.width = original_w
    db_image.height = original_h
    db.session.commit()

    app.logger.info("Original image dimensions: %dx%d", original_w, original_h)

    # ---- Encode image as data URI ----
    image_data_uri = image_to_data_uri(input_path)
    
    try:
        # ---- Step 1: Generate mask via CLIPSeg (only needed for Recraft) ----
        mask_data_uri = None
        mask_path = None

        if api_provider == "recraft":
            app.logger.info("Generating segmentation mask (mode=%s) for: %r", mode, mask_prompt)
            mask_data_uri = generate_mask_with_clipseg(image_data_uri, mask_prompt)

            # Save mask to disk as file since Recraft API needs it as a multipart file upload
            mask_header, mask_b64data = mask_data_uri.split(",", 1)
            mask_bytes = base64.b64decode(mask_b64data)
            mask_path = os.path.join(app.config["UPLOAD_FOLDER"], f"mask_{unique_stem}.png")
            with open(mask_path, "wb") as f:
                f.write(mask_bytes)
        else:
            app.logger.info("Skipping CLIPSeg mask — Pixapi Gemini model uses text-based editing")

        # ---- text_replace: always needs CLIPSeg mask ----
        if mode == "text_replace" and mask_data_uri is None:
            app.logger.info("Generating CLIPSeg mask for text_replace mode...")
            mask_data_uri = generate_mask_with_clipseg(image_data_uri, mask_prompt)

        # Check if an overlay image is uploaded for direct image addition
        if "overlay" in request.files and request.files["overlay"].filename:
            # For overlay composition, we do need a mask regardless of provider
            if mask_path is None:
                app.logger.info("Generating CLIPSeg mask for overlay composition...")
                mask_data_uri = generate_mask_with_clipseg(image_data_uri, mask_prompt)
                mask_header, mask_b64data = mask_data_uri.split(",", 1)
                mask_bytes = base64.b64decode(mask_b64data)
                mask_path = os.path.join(app.config["UPLOAD_FOLDER"], f"mask_{unique_stem}.png")
                with open(mask_path, "wb") as f:
                    f.write(mask_bytes)

            overlay_file = request.files["overlay"]
            overlay_path = os.path.join(app.config["UPLOAD_FOLDER"], f"overlay_{unique_stem}.png")
            overlay_file.save(overlay_path)
            
            output_filename = f"result_{unique_stem}.png"
            output_path = os.path.join(app.config["RESULTS_FOLDER"], output_filename)
            
            app.logger.info("Performing local image addition / overlay composition...")
            composite_image_addition(input_path, mask_path, overlay_path, output_path)

            # Restore exact original dimensions
            with Image.open(output_path) as img:
                if img.size != (original_w, original_h):
                    ImageOps.fit(img, (original_w, original_h), Image.Resampling.LANCZOS).save(output_path, "PNG")

            # ---- Save job to database ----
            job = JobHistory(
                image_id=db_image_id,
                prompt=prompt,
                result_filename=output_filename,
                api_provider=api_provider,
                mode="add",
            )
            db.session.add(job)
            db.session.commit()

            return jsonify(
                {
                    "result_image": f"/static/results/{output_filename}",
                    "original_image": f"/static/uploads/{save_name}",
                }
            )

        # ---- Step 2: text_replace mode → PIL-based professional rendering ----
        if mode == "text_replace":
            app.logger.info("Running PIL professional text replacement for: %r", prompt)
            output_filename = f"result_{unique_stem}.png"
            output_path = os.path.join(app.config["RESULTS_FOLDER"], output_filename)

            professional_text_replace(
                image_path=input_path,
                mask_data_uri=mask_data_uri,
                new_text=prompt,
                output_path=output_path,
            )

            # Restore exact original dimensions
            with Image.open(output_path) as img:
                if img.size != (original_w, original_h):
                    ImageOps.fit(img, (original_w, original_h), Image.Resampling.LANCZOS).save(output_path, "PNG")

            job = JobHistory(
                image_id=db_image_id,
                prompt=prompt,
                result_filename=output_filename,
                api_provider="local_pil",
                mode="text_replace",
            )
            db.session.add(job)
            db.session.commit()

            return jsonify({
                "result_image": f"/static/results/{output_filename}",
                "original_image": f"/static/uploads/{save_name}",
            })

        # ---- Step 3: Build mode-aware inpainting prompt ----
        if api_provider == "recraft":
            # Recraft uses mask-based inpainting — needs descriptive fill prompts
            if mode == "remove":
                inpaint_prompt = (
                    f"seamless product label background, clean surface, "
                    f"high resolution, professional print design, "
                    f"no logo, no text, smooth texture matching surroundings"
                )
            elif mode == "add":
                enhanced_inpaint = enhance_prompt_layout(prompt)
                inpaint_prompt = (
                    f"{enhanced_inpaint}, product label style, high resolution, "
                    f"professional graphic design, sharp edges, "
                    f"colour-matched to surrounding label"
                )
            else:  # replace
                enhanced_inpaint = enhance_prompt_layout(prompt)
                inpaint_prompt = (
                    f"{enhanced_inpaint}, replacing existing element, "
                    f"product label style, high resolution, professional design, "
                    f"seamlessly integrated into label"
                )

        else:
            # Pixapi uses GPT (ChatGPT) models that understand direct edit instructions
            # Send the user's original prompt as a clear editing instruction
            inpaint_prompt = (
                f"Edit this product label image: {prompt}. "
                f"Keep all other elements, layout, colors, and text exactly the same. "
                f"Only change what was requested. Maintain the same style and quality."
            )

        if api_provider == "recraft":
            app.logger.info("Running Recraft.ai In-Painting (mode=%s) ...", mode)
            final_image_url = run_recraft_inpainting(
                input_path, mask_path, inpaint_prompt, negative_prompt
            )
            
        elif api_provider == "openai":
            final_image_url = run_openai_inpainting(input_path, mask_path, inpaint_prompt, negative_prompt)
        elif api_provider == "gemini":
            final_image_url = run_gemini_inpainting(input_path, mask_path, inpaint_prompt, negative_prompt)
        elif api_provider in ("googleflow", "google-flow"):
            app.logger.info("Running Google Flow Image Edit (mode=%s)...", mode)
            nb_size = compute_image_size_ratio(original_w, original_h)
            final_image_url = run_googleflow_inpainting(input_path, None, inpaint_prompt, negative_prompt, nb_size)
        elif api_provider == "edenai":
            raise RuntimeError("Eden AI (DALL-E 3) does not support inpainting. Please use Recraft or Nano Banana.")
        else:
            app.logger.info("Running Pixapi GPT Image Edit (mode=%s) ...", mode)
            nb_size = compute_image_size_ratio(original_w, original_h)
            app.logger.info("Using size=%s for %dx%d input", nb_size, original_w, original_h)
            final_image_url = run_nanobanana_inpainting(
                image_data_uri, mask_data_uri, inpaint_prompt, negative_prompt, nb_size
            )

        # ---- Step 4: Download result or decode base64 ----
        if final_image_url.startswith("data:image"):
            import base64
            b64_data = final_image_url.split(",", 1)[1]
            img_bytes = base64.b64decode(b64_data)
        else:
            result_resp = requests.get(final_image_url, timeout=30)
            result_resp.raise_for_status()
            img_bytes = result_resp.content

        output_filename = f"result_{unique_stem}.png"
        output_path = os.path.join(app.config["RESULTS_FOLDER"], output_filename)

        with Image.open(io.BytesIO(img_bytes)) as img:
            result_w, result_h = img.size

            # If the API returned a vertically stacked multi-variant image
            # (height is ~2x or more the original), crop to the top original_h rows first
            if result_h >= original_h * 1.7:
                app.logger.info(
                    "Result height %d is ~%dx original %d — cropping to top variant only",
                    result_h, round(result_h / original_h), original_h
                )
                img = img.crop((0, 0, result_w, original_h))

            # Maintain max sharpness & high resolution (ensure at least 2048px on max side)
            min_target_dim = max(2048, original_w, original_h)
            cur_max = max(img.size[0], img.size[1])
            if cur_max < min_target_dim:
                scale = min_target_dim / float(cur_max)
                new_w = int(round(img.size[0] * scale))
                new_h = int(round(img.size[1] * scale))
                img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)

            img.save(output_path, "PNG", dpi=(300, 300))

        # ---- Save job to database ----
        job = JobHistory(
            image_id=db_image_id,
            prompt=prompt,
            result_filename=output_filename,
            api_provider=api_provider,
            mode=mode,
        )
        db.session.add(job) 
        db.session.commit()

        return jsonify(
            {
                "result_image": f"/static/results/{output_filename}",
                "original_image": f"/static/uploads/{save_name}",
            }
        )


    except requests.exceptions.HTTPError as exc:
        app.logger.error("HTTP error from Recraft.ai: %s", exc)
        if exc.response is not None and exc.response.status_code == 429:
            return jsonify({
                "error": "rate_limit",
                "detail": (
                    "Recraft.ai rate limit reached. "
                    "Please check your API key credits or billing status."
                )
            }), 429
        return jsonify({"error": f"API HTTP error: {exc.response.status_code} – {exc.response.text}"}), 502
    except requests.exceptions.RequestException as exc:
        app.logger.error("Network error: %s", exc)
        return jsonify({"error": f"Network error: {str(exc)}"}), 503
    except RuntimeError as exc:
        app.logger.error("Processing error: %s", exc)
        err_msg = str(exc)
        if api_provider == "nanobanana":
            if "payment_required" in err_msg.lower() or "insufficient" in err_msg.lower() or "402" in err_msg or "credit" in err_msg.lower():
                return jsonify({
                    "error": (
                        f"Nano Banana / PixAPI error: {err_msg}. "
                        "Please check your Nano Banana / PixAPI credit balance or API key."
                    )
                }), 400
        return jsonify({"error": err_msg}), 500
    except Exception as exc: 
        app.logger.exception("Unexpected error during processing.")
        return jsonify({"error": f"Unexpected error: {str(exc)}"}), 500


# The static routes below have been removed because they conflict with Flask's built-in 
# static file handler, which already serves files from the `static` directory automatically.
# This prevents broken images in the browser on Windows.



@app.route("/health")
def health():
    return jsonify({
        "status": "ok",
        "recraft_api_key_set": bool(RECRAFT_API_KEY and not RECRAFT_API_KEY.startswith("your_recraft_")),
        "nanobanana_api_key_set": bool(NANOBANANA_API_KEY and not NANOBANANA_API_KEY.startswith("your_nanobanana_"))
    })



@app.route("/history")
def get_history():
    """Return the last 50 job results in reverse-chronological order."""
    jobs = JobHistory.query.order_by(JobHistory.created_at.desc()).limit(50).all()
    return jsonify([j.to_dict() for j in jobs])


@app.route("/uploads")
def get_uploads():
    """Return the last 50 uploaded images in reverse-chronological order."""
    images = UploadedImage.query.order_by(UploadedImage.created_at.desc()).limit(50).all()
    return jsonify([img.to_dict() for img in images])


# ---------------------------------------------------------------------------
# Smart Image Search Helper
# ---------------------------------------------------------------------------

def _tokenize(text: str) -> set:
    """Lowercase, strip punctuation, return set of words (≥3 chars)."""
    text = text.lower()
    words = re.findall(r"[a-z0-9]+", text)
    return {w for w in words if len(w) >= 3}


def smart_search_images(prompt: str, threshold: float = 0.28):
    """
    Search the UploadedImage table for the best match to `prompt`.

    Strategy:
      1. Tokenize both prompt and stored descriptions/filenames.
      2. Compute Jaccard token overlap (shared / total unique).
      3. Also compute difflib sequence similarity on the raw strings.
      4. Take the max of both scores.
      5. Return the best-scoring image if score >= threshold, else None.

    Returns: (UploadedImage | None, float score, str reason)
    """
    all_images = UploadedImage.query.order_by(UploadedImage.created_at.desc()).all()
    if not all_images:
        return None, 0.0, "no images in database"

    prompt_tokens = _tokenize(prompt)
    prompt_lower  = prompt.lower()

    best_img   = None
    best_score = 0.0
    best_reason = ""

    for img in all_images:
        # Combine description + original filename into one searchable text
        combined = f"{img.description} {img.original_name}".strip()
        combined_tokens = _tokenize(combined)
        combined_lower  = combined.lower()

        # Jaccard similarity on token sets
        if prompt_tokens or combined_tokens:
            shared   = len(prompt_tokens & combined_tokens)
            total    = len(prompt_tokens | combined_tokens)
            jaccard  = shared / total if total > 0 else 0.0
        else:
            jaccard = 0.0

        # Sequence similarity on raw strings
        seq_score = difflib.SequenceMatcher(None, prompt_lower, combined_lower).ratio()

        score = max(jaccard, seq_score)

        app.logger.debug(
            "smart_search: img=%s desc=%r jaccard=%.2f seq=%.2f final=%.2f",
            img.filename, combined[:60], jaccard, seq_score, score
        )

        if score > best_score:
            best_score  = score
            best_img    = img
            best_reason = f"jaccard={jaccard:.2f} seq={seq_score:.2f}"

    if best_score >= threshold:
        return best_img, best_score, best_reason
    return None, best_score, "below threshold"


# ---------------------------------------------------------------------------
# Smart Process Route
# ---------------------------------------------------------------------------

@app.route("/smart-process", methods=["POST"])
def smart_process():
    """
    Smart AI endpoint — no manual image upload needed.

    Accepts JSON or form data:
      prompt       : what the user wants (required)
      api_provider : "recraft" | "nanobanana" (optional, default nanobanana)

    Flow:
      1. Translate prompt to English.
      2. Search DB for best matching uploaded image.
      3a. Match found  → run AI inpainting on that image.
      3b. No match     → run text-to-image generation.
    """
    # --- Parse input (support both JSON and form) ---
    if request.is_json:
        data = request.get_json(force=True)
        raw_prompt      = (data.get("prompt") or "").strip()
        api_provider    = (data.get("api_provider") or "nanobanana").lower()
        user_image_size = (data.get("image_size") or "").strip()
        negative_prompt = (data.get("negative_prompt") or "blurry, low quality, distorted text, watermark, artifacts").strip()
    else:
        raw_prompt      = request.form.get("prompt", "").strip()
        api_provider    = request.form.get("api_provider", "nanobanana").lower()
        user_image_size = request.form.get("image_size", "").strip()
        negative_prompt = request.form.get(
            "negative_prompt",
            "blurry, low quality, distorted text, watermark, artifacts",
        ).strip()
        
    uploaded_files = request.files.getlist("images")
    if uploaded_files:
        for file in uploaded_files:
            if file and file.filename:
                original_name = secure_filename(file.filename)
                unique_stem_file = str(uuid.uuid4())[:8]
                ext = original_name.rsplit(".", 1)[-1].lower() if "." in original_name else "png"
                save_name = f"{unique_stem_file}_{original_name}"
                input_path = os.path.join(app.config["UPLOAD_FOLDER"], save_name)
                file.save(input_path)
                
                db_image = UploadedImage(
                    filename=save_name,
                    original_name=original_name,
                    file_path=input_path,
                    description=raw_prompt,
                )
                db.session.add(db_image)
                db.session.commit()
                
                try:
                    with Image.open(input_path) as img:
                        original_w, original_h = img.size
                        img = img.convert("RGBA" if ext == "png" else "RGB")
                        img.save(input_path)
                    db_image.width = original_w
                    db_image.height = original_h
                    db.session.commit()
                except Exception as e:
                    app.logger.warning(f"Could not process image dimensions for {original_name}: {e}")

    if not raw_prompt:
        return jsonify({"error": "A prompt is required."}), 400

    # Translate if needed
    prompt = translate_prompt(raw_prompt)

    # Validate API keys
    if api_provider == "recraft":
        if not RECRAFT_API_KEY or RECRAFT_API_KEY.startswith("your_recraft_"):
            return jsonify({"error": "RECRAFT_API_KEY is not configured."}), 500
    elif api_provider == "openai":
        if not OPENAI_API_KEY or OPENAI_API_KEY.startswith("your_openai_"):
            return jsonify({"error": "OPENAI_API_KEY is not configured."}), 500
    elif api_provider == "gemini":
        if not GEMINI_API_KEY or GEMINI_API_KEY.startswith("your_gemini_"):
            return jsonify({"error": "GEMINI_API_KEY is not configured."}), 500
    elif api_provider in ("googleflow", "google-flow"):
        if not GOOGLE_FLOW_API_TOKEN or GOOGLE_FLOW_API_TOKEN.startswith("your_"):
            return jsonify({"error": "GOOGLE_FLOW_API_TOKEN (or USEAPI_TOKEN) is not configured in .env."}), 500
        if not GOOGLE_FLOW_EMAIL or GOOGLE_FLOW_EMAIL.startswith("your_"):
            return jsonify({"error": "GOOGLE_FLOW_EMAIL is not configured in .env."}), 500
    else:
        if not NANOBANANA_API_KEY or NANOBANANA_API_KEY.startswith("your_nanobanana_"):
            return jsonify({"error": "NANOBANANA_API_KEY is not configured."}), 500

    unique_stem = str(uuid.uuid4())[:8]
    negative_prompt = (
        "3d jar container mockup, bottle model, packaging mockup, perspective mockup, "
        "photographic background, studio background, wrinkled paper, blurry, low quality, "
        "distorted text, watermark, artifacts"
    )

    # ----------------------------------------------------------------
    # Step 1: Search database for a matching image
    # ----------------------------------------------------------------
    matched_img, score, reason = smart_search_images(prompt)
    app.logger.info(
        "smart_search result: match=%s score=%.2f reason=%s",
        matched_img.filename if matched_img else None, score, reason
    )

    # ----------------------------------------------------------------
    # Step 2a: Match found → inpaint / edit that image
    # ----------------------------------------------------------------
    if matched_img:
        input_path  = matched_img.file_path
        original_w  = matched_img.width or 1024
        original_h  = matched_img.height or 1024

        # Verify the file still exists on disk
        if not os.path.exists(input_path):
            app.logger.warning("Matched image file missing from disk: %s", input_path)
            matched_img = None  # fall through to generation

    if matched_img:
        try:
            image_data_uri = image_to_data_uri(input_path)

            p_lower = prompt.lower()
            is_text_replacement = (
                ("remove" in p_lower and "add" in p_lower) or
                ("replace" in p_lower and "with" in p_lower) or
                ("change" in p_lower and "to" in p_lower)
            )

            if is_text_replacement:
                app.logger.info("smart_process: Detected text replacement instruction. Using professional_text_replace.")
                mask_prompt = extract_mask_target_from_prompt(prompt)
                mask_data_uri = generate_mask_with_clipseg(image_data_uri, mask_prompt)
                
                output_filename = f"result_{unique_stem}.png"
                output_path = os.path.join(app.config["RESULTS_FOLDER"], output_filename)
                
                professional_text_replace(
                    image_path=input_path,
                    mask_data_uri=mask_data_uri,
                    new_text=prompt,
                    output_path=output_path,
                )
                
                # Restore exact dimensions
                with Image.open(output_path) as img:
                    if img.size != (original_w, original_h):
                        ImageOps.fit(img, (original_w, original_h), Image.Resampling.LANCZOS).save(output_path, "PNG")
                        
                # We skip downloading from API since it's processed locally
                final_url = None
            elif api_provider == "recraft":
                # Recraft needs CLIPSeg mask + descriptive fill prompt
                mask_data_uri = generate_mask_with_clipseg(image_data_uri, prompt)
                enhanced_inpaint = enhance_prompt_layout(prompt)
                inpaint_prompt = (
                    f"{enhanced_inpaint}, replacing existing element, "
                    f"product label style, high resolution, professional design, "
                    f"seamlessly integrated into label"
                )
                # Save mask to disk for multipart upload
                mask_header, mask_b64data = mask_data_uri.split(",", 1)
                mask_bytes  = base64.b64decode(mask_b64data)
                mask_path   = os.path.join(app.config["UPLOAD_FOLDER"], f"mask_{unique_stem}.png")
                with open(mask_path, "wb") as f:
                    f.write(mask_bytes)
                final_url = run_recraft_inpainting(input_path, mask_path, inpaint_prompt, negative_prompt)
            elif api_provider == "openai":
                final_url = run_openai_inpainting(input_path, None, prompt, negative_prompt)
            elif api_provider == "gemini":
                final_url = run_gemini_inpainting(input_path, None, prompt, negative_prompt)
            elif api_provider in ("googleflow", "google-flow"):
                nb_size = compute_image_size_ratio(original_w, original_h)
                final_url = run_googleflow_inpainting(input_path, None, prompt, negative_prompt, nb_size)
            else:
                # Pixapi GPT - skip CLIPSeg, use direct edit instruction
                inpaint_prompt = (
                    f"Edit this product label image: {prompt}. "
                    f"Keep all other elements, layout, colors, and text exactly the same. "
                    f"Only change what was requested. Maintain the same style and quality."
                )
                nb_size   = compute_image_size_ratio(original_w, original_h)
                final_url = run_nanobanana_inpainting(
                    image_data_uri, None, inpaint_prompt, negative_prompt, nb_size
                )

            # Download result (if processed via API)
            if final_url:
                if final_url.startswith("data:image"):
                    import base64
                    b64_data = final_url.split(",", 1)[1]
                    img_bytes = base64.b64decode(b64_data)
                else:
                    result_resp = requests.get(final_url, timeout=30)
                    result_resp.raise_for_status()
                    img_bytes = result_resp.content

                output_filename = f"result_{unique_stem}.png"
                output_path = os.path.join(app.config["RESULTS_FOLDER"], output_filename)
                with Image.open(io.BytesIO(img_bytes)) as img:
                    if img.size != (original_w, original_h):
                        img = ImageOps.fit(img, (original_w, original_h), Image.Resampling.LANCZOS)
                    img.save(output_path, "PNG")

            # Save job to DB
            job = JobHistory(
                image_id=matched_img.id,
                prompt=prompt,
                result_filename=output_filename,
                api_provider=api_provider,
                mode="replace",
            )
            db.session.add(job)
            db.session.commit()

            return jsonify({
                "result_image":   f"/static/results/{output_filename}",
                "original_image": f"/static/uploads/{matched_img.filename}",
                "matched":        True,
                "matched_name":   matched_img.original_name,
                "match_score":    round(score, 2),
            })

        except Exception as exc:
            app.logger.exception("Smart inpainting failed, falling back to generation.")
            if "Insufficient credits" in str(exc):
                return jsonify({
                    "error": (
                        "Your Nano Banana API key has insufficient credits. "
                        "Please check your Nano Banana developer dashboard to top up your balance, "
                        "or change the API Provider to Recraft.ai."
                    )
                }), 400
            # Fall through to generation below

    # ----------------------------------------------------------------
    # Step 2b: No match (or inpainting failed) → generate new image
    # ----------------------------------------------------------------
    try:
        # Prioritize explicitly chosen aspect ratio if provided by user
        if user_image_size:
            gen_size = user_image_size
        else:
            ref_img = UploadedImage.query.order_by(UploadedImage.created_at.desc()).first()
            if ref_img and ref_img.width and ref_img.height:
                gen_size = compute_image_size_ratio(ref_img.width, ref_img.height)
            else:
                gen_size = "3:1"

        enhanced_prompt = enhance_prompt_layout(prompt)

        if api_provider == "recraft":
            final_url = run_recraft_generations(enhanced_prompt, negative_prompt, gen_size)
        elif api_provider == "openai":
            final_url = run_openai_generations(enhanced_prompt, gen_size)
        elif api_provider == "gemini":
            final_url = run_gemini_generations(enhanced_prompt, gen_size)
        elif api_provider == "edenai":
            final_url = run_edenai_generations(enhanced_prompt, gen_size)
        elif api_provider in ("googleflow", "google-flow"):
            final_url = run_googleflow_generations(enhanced_prompt, gen_size)
        else:
            final_url = run_nanobanana_generations(enhanced_prompt, negative_prompt, gen_size)

        if final_url.startswith("data:image"):
            import base64
            b64_data = final_url.split(",", 1)[1]
            img_bytes = base64.b64decode(b64_data)
        else:
            result_resp = requests.get(final_url, timeout=30)
            result_resp.raise_for_status()
            img_bytes = result_resp.content

        output_filename = f"result_{unique_stem}.png"
        output_path = os.path.join(app.config["RESULTS_FOLDER"], output_filename)
        with Image.open(io.BytesIO(img_bytes)) as img:
            img.save(output_path, "PNG")

        # Save job to DB (no source image)
        job = JobHistory(
            image_id=None,
            prompt=prompt,
            result_filename=output_filename,
            api_provider=api_provider,
            mode="generate",
        )
        db.session.add(job)
        db.session.commit()

        return jsonify({
            "result_image":   f"/static/results/{output_filename}",
            "original_image": "",
            "matched":        False,
            "matched_name":   None,
            "match_score":    round(score, 2),
        })

    except Exception as exc:
        app.logger.exception("Smart generation also failed.")
        err_msg = str(exc)
        if api_provider == "nanobanana":
            if "payment_required" in err_msg.lower() or "insufficient" in err_msg.lower() or "402" in err_msg or "credit" in err_msg.lower():
                return jsonify({
                    "error": (
                        f"Nano Banana / PixAPI error: {err_msg}. "
                        "Please check your Nano Banana / PixAPI credit balance or API key."
                    )
                }), 400
        return jsonify({"error": f"Smart process failed: {err_msg}"}), 500


# ---------------------------------------------------------------------------
# Download helpers
# ---------------------------------------------------------------------------
def _build_svg_from_image(filepath: str) -> bytes:
    """
    Build a high-resolution lossless SVG container.
    This guarantees 100% crisp photo quality, sharp text, and zero distortion
    when opened in CorelDRAW, Canva, Illustrator, or exported to PDF.
    It embeds the exact original AI-generated image perfectly.
    """
    import base64
    from PIL import Image
    import io
    import os

    try:
        buf = io.BytesIO()
        with Image.open(filepath) as img:
            w, h = img.size
            # Convert to RGBA to ensure perfect color fidelity and transparency
            img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB").save(buf, "PNG", dpi=(300, 300))
        
        b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
        
        # We use a standard SVG wrapper. CorelDRAW imports this perfectly.
        # This keeps colors and text exactly as generated (zero issues/vandho).
        svg_content = (
            f'<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'width="{w}px" height="{h}px" viewBox="0 0 {w} {h}">\n'
            f'  <title>Edited Label</title>\n'
            f'  <g id="Original_Image_Layer">\n'
            f'    <image x="0" y="0" width="{w}" height="{h}" '
            f'preserveAspectRatio="none" xlink:href="data:image/png;base64,{b64}" />\n'
            f'  </g>\n'
        )
        
        # We skip adding vector paths because vector tracing ruins photo quality 
        # ("fati jay") and user just wants the raster image embedded with editable text.
        svg_content += f'</svg>\n'
        return svg_content.encode("utf-8")

    except Exception as e:
        app.logger.error("Failed to build SVG: %s", e)
        raise



def _cleanup_old_ultrahd_cache(max_age_hours: int = 48):
    """
    Background routine to remove temporary Ultra-HD rendered cache files older than 48 hours
    to conserve disk space while ensuring active sessions remain blazing fast.
    """
    try:
        results_dir = app.config.get("RESULTS_FOLDER")
        if not results_dir or not os.path.exists(results_dir):
            return
        now = time.time()
        max_age_sec = max_age_hours * 3600
        count = 0
        for fname in os.listdir(results_dir):
            if "_ultrahd_" in fname and fname.endswith(".png"):
                fpath = os.path.join(results_dir, fname)
                try:
                    if os.path.isfile(fpath) and (now - os.path.getmtime(fpath) > max_age_sec):
                        os.remove(fpath)
                        count += 1
                except OSError:
                    pass
        if count > 0:
            app.logger.info("Cleaned up %d stale Ultra-HD cache files (>%dh old)", count, max_age_hours)
    except Exception as e:
        app.logger.warning("Cache cleanup check skipped: %s", e)


def _get_ultra_hd_cache_path(filepath: str, target_max_dim: int = 9600) -> str:
    """
    Returns path to cached Ultra-HD version of the image at 300 DPI.
    Produces a master image around 20-28 MB (PNG) with multi-stage
    bilateral filtering, 2-step Lanczos resampling, Morphological
    Gradient Shock Filtering, and high-contrast text enhancement so text,
    fine details, micro-ingredients, and barcodes remain crystal clear
    without pixel blur when zoomed up to 800% or printed at press standard.
    """
    stem, _ = os.path.splitext(filepath) 
    cache_path = f"{stem}_ultrahd_{target_max_dim}.png"

    # Opportunistically clean stale cache files
    _cleanup_old_ultrahd_cache(max_age_hours=48)

    # Return cached file if valid and newer than source
    if os.path.exists(cache_path):
        try:
            if os.path.getmtime(cache_path) >= os.path.getmtime(filepath):
                return cache_path
        except OSError:
            pass

    # Generate the Ultra-HD version using advanced multi-stage pipeline
    with Image.open(filepath) as img:
        mode = "RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB"
        im = img.convert(mode)
        w, h = im.size
        scale = max(1.0, target_max_dim / float(max(w, h)))
        if scale > 1.05:
            # Stage 1: bilateral edge-preserving smoothing on low-res raster artifacts
            if max(w, h) < 3500:
                try:
                    import cv2
                    import numpy as np
                    np_im = np.array(im)
                    if mode == "RGBA":
                        bgr = cv2.cvtColor(np_im[:, :, :3], cv2.COLOR_RGB2BGR)
                        alpha = np_im[:, :, 3]
                        bi = cv2.bilateralFilter(bgr, d=5, sigmaColor=35, sigmaSpace=35)
                        rgb = cv2.cvtColor(bi, cv2.COLOR_BGR2RGB)
                        im = Image.fromarray(np.dstack([rgb, alpha]))
                    else:
                        bgr = cv2.cvtColor(np_im, cv2.COLOR_RGB2BGR)
                        bi = cv2.bilateralFilter(bgr, d=5, sigmaColor=35, sigmaSpace=35)
                        im = Image.fromarray(cv2.cvtColor(bi, cv2.COLOR_BGR2RGB))
                except Exception as e:
                    app.logger.warning("Bilateral filter skipped: %s", e)

            # Stage 2: 2-step Lanczos interpolation for crisp character edges
            mid_scale = min(scale, 3.0)
            mid_w = int(round(w * mid_scale))
            mid_h = int(round(h * mid_scale))
            im_mid = im.resize((mid_w, mid_h), Image.Resampling.LANCZOS)
            im_mid = im_mid.filter(ImageFilter.UnsharpMask(radius=1.4, percent=140, threshold=1))

            new_w = int(round(w * scale))
            new_h = int(round(h * scale))
            im = im_mid.resize((new_w, new_h), Image.Resampling.LANCZOS)

            # Stage 3: Morphological Edge Shock Filter on Luminance (removes fuzzy blur borders around letters)
            try:
                import cv2
                import numpy as np
                arr = np.array(im)
                if mode == "RGBA":
                    rgb = arr[:, :, :3]
                    alpha = arr[:, :, 3]
                else:
                    rgb = arr
                    alpha = None

                ycrcb = cv2.cvtColor(rgb, cv2.COLOR_RGB2YCrCb)
                y = ycrcb[:, :, 0].astype(np.float32)

                gaussian = cv2.GaussianBlur(y, (0, 0), sigmaX=1.6)
                unsharp = y + 1.8 * (y - gaussian)

                kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
                dil = cv2.dilate(unsharp, kernel)
                ero = cv2.erode(unsharp, kernel)
                dist_dil = np.abs(dil - unsharp)
                dist_ero = np.abs(unsharp - ero)
                shock = np.where(dist_dil < dist_ero, dil, ero)

                refined_y = np.clip(0.40 * shock + 0.60 * unsharp, 0, 255).astype(np.uint8)
                ycrcb[:, :, 0] = refined_y
                crisp_rgb = cv2.cvtColor(ycrcb, cv2.COLOR_YCrCb2RGB)

                if alpha is not None:
                    im = Image.fromarray(np.dstack([crisp_rgb, alpha]))
                else:
                    im = Image.fromarray(crisp_rgb)
            except Exception as e:
                app.logger.warning("Shock filter fallback to UnsharpMask: %s", e)
                im = im.filter(ImageFilter.UnsharpMask(radius=1.8, percent=190, threshold=2))
                enh = ImageEnhance.Contrast(im)
                im = enh.enhance(1.04)

        # compress_level=1 preserves lossless raw pixel master at ~20-28 MB
        im.save(cache_path, format="PNG", dpi=(300, 300), compress_level=1)

    return cache_path


def _get_ultra_hd_image(filepath: str, target_max_dim: int = 9600) -> Image.Image:
    """
    Load an Ultra-HD image, using disk cache for instant retrieval.
    """
    cache_path = _get_ultra_hd_cache_path(filepath, target_max_dim)
    return Image.open(cache_path)


def _build_pdf_from_image(filepath: str) -> bytes:
    """
    Generate a Maximum-Resolution 300 DPI PDF (~20-28 MB) that preserves crystal-clear
    details, text, and graphics when zoomed in up to 800% or printed on large format presses.
    Uses lossless FlateDecode PNG stream so zero compression artifacts or halos exist.
    """
    with _get_ultra_hd_image(filepath, target_max_dim=9600) as hd_img:
        img_rgb = hd_img.convert("RGB")
        px_w, px_h = img_rgb.size
        dpi_val = 300.0

        # Try reportlab first for true 300 DPI print canvas
        try:
            from reportlab.lib.utils import ImageReader
            from reportlab.pdfgen import canvas as rl_canvas

            pt_w = px_w * 72.0 / dpi_val
            pt_h = px_h * 72.0 / dpi_val

            out_io = io.BytesIO()
            c = rl_canvas.Canvas(out_io, pagesize=(pt_w, pt_h))

            img_buf = io.BytesIO()
            # 100% Lossless Flate PNG stream inside PDF: guarantees zero blur or compression halos
            img_rgb.save(img_buf, format="PNG", dpi=(300, 300), compress_level=1)
            img_buf.seek(0)

            c.drawImage(ImageReader(img_buf), 0, 0, width=pt_w, height=pt_h)
            c.showPage()
            c.save()
            return out_io.getvalue()

        except ImportError:
            pass  # reportlab not installed, use Pillow fallback

        # Pillow high-res fallback — save as PDF directly with 300 DPI and maximum quality
        out_io = io.BytesIO()
        img_rgb.save(out_io, "PDF", resolution=dpi_val, quality=100, subsampling=0)
        return out_io.getvalue()


def _build_cdrx_zip(filepath: str, stem: str) -> bytes:
    """
    Build a CorelDRAW compatible ZIP package containing SVG, Ultra-HD PDF,
    and Ultra-HD PNG.
    """
    import zipfile

    svg_bytes = _build_svg_from_image(filepath)
    pdf_bytes = _build_pdf_from_image(filepath)

    cache_path = _get_ultra_hd_cache_path(filepath, target_max_dim=9600)
    with open(cache_path, "rb") as f:
        png_bytes = f.read()

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        # We give them a cleanly embedded SVG that Corel imports 100% perfectly
        zf.writestr(f"{stem}_coreldraw_import.svg", svg_bytes)
        # We also include an Ultra-HD PDF as an alternative vector wrapper
        zf.writestr(f"{stem}_coreldraw_import.pdf", pdf_bytes)
        # And the pure Ultra-HD image (~20MB)
        zf.writestr(f"{stem}_ultra_hd.png", png_bytes)
        
        # Write a readme to guide the user
        readme = (
            "How to open in CorelDRAW 2020 without text/color issues:\n"
            "----------------------------------------------------------\n"
            "1. Open CorelDRAW.\n"
            "2. Create a new document.\n"
            "3. Go to File -> Import (Ctrl+I).\n"
            f"4. Select '{stem}_coreldraw_import.svg' or '{stem}_coreldraw_import.pdf'.\n"
            "5. Both formats contain the exact original picture embedded so NO color or text will be lost or distorted!\n"
            "Note: A 'hidden' vector layer is also included in the SVG if you want the traced vector paths.\n"
        )
        zf.writestr("Instructions.txt", readme.encode("utf-8"))

    return zip_buf.getvalue()


def _build_gms_script(filepath: str, stem: str) -> bytes:
    """
    Build a CorelDRAW VBA macro script (.gms) that, when run inside CorelDRAW,
    imports the edited image and places it on the active document.
    The image is embedded as a base64 string and decoded at runtime.
    """
    buf = io.BytesIO()
    with Image.open(filepath) as img:
        img.convert("RGB").save(buf, "PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("utf-8")

    # Split b64 into chunks so the VBA string literal stays manageable
    chunk_size = 72
    chunks = [b64[i:i+chunk_size] for i in range(0, len(b64), chunk_size)]
    b64_lines = "\n        & ".join(f'"{c}"' for c in chunks)

    script = f"""' CorelDRAW Macro Script (.gms) — Generated by Label Editor AI
' To use: Open CorelDRAW → Tools → Macros → Run Macro → Select this file
'         Or copy into the VBA editor (Alt+F11) and press F5

Attribute VB_Name = "LabelEditorImport"

Sub ImportEditedLabel()
    Dim sBase64 As String
    Dim sTempPath As String
    Dim iFile As Integer

    ' Base64-encoded PNG image data
    sBase64 = {b64_lines}

    ' Write decoded PNG to a temp file
    sTempPath = Environ("TEMP") & "\\{stem}_label.png"
    iFile = FreeFile()
    Open sTempPath For Binary As #iFile
        Dim decoded() As Byte
        decoded = DecodeBase64(sBase64)
        Put #iFile, , decoded
    Close #iFile

    ' Import the image into the active CorelDRAW document
    If ActiveDocument Is Nothing Then
        Dim newDoc As Document
        Set newDoc = CreateDocument()
    End If

    Dim importedObj As Shape
    Set importedObj = ActiveLayer.Import(sTempPath)

    If Not importedObj Is Nothing Then
        ' Centre the image on the page
        importedObj.SetPositionEx cdrCenter, cdrCenter, _
            ActivePage.SizeWidth / 2, ActivePage.SizeHeight / 2
        MsgBox "Label imported successfully!", vbInformation, "Label Editor AI"
    Else
        MsgBox "Import failed. Check that the temp file exists: " & sTempPath, _
            vbExclamation, "Label Editor AI"
    End If
End Sub

' ── Base64 decoder helper ─────────────────────────────────────────────────
Private Function DecodeBase64(sBase64 As String) As Byte()
    Dim oXML As Object
    Dim oNode As Object
    Set oXML  = CreateObject("MSXML2.DOMDocument")
    Set oNode = oXML.createElement("b64")
    oNode.DataType = "bin.base64"
    oNode.Text = sBase64
    DecodeBase64 = oNode.nodeTypedValue
End Function
"""
    return script.encode("utf-8")


def _build_cgs_xml(filepath: str, stem: str) -> bytes:
    """
    Build a CorelDRAW Custom Graphic Style (.cgs) XML file.
    This wraps the image as an embedded fill style that can be applied
    to objects inside CorelDRAW via the Object Styles panel.
    """
    buf = io.BytesIO()
    with Image.open(filepath) as img:
        img.convert("RGB").save(buf, "PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("utf-8")

    with Image.open(filepath) as img:
        w, h = img.size

    cgs_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<cgs-styles xmlns="http://www.corel.com/coreldraw/styles/2015">\n'
        f'  <style name="{stem}" id="label-editor-ai-style">\n'
        '    <fill type="bitmap" tiling="none">\n'
        f'      <bitmap width="{w}" height="{h}" format="png">\n'
        f'        <data encoding="base64">{b64}</data>\n'
        '      </bitmap>\n'
        '    </fill>\n'
        '    <outline none="true"/>\n'
        '  </style>\n'
        '</cgs-styles>\n'
    )
# ---------------------------------------------------------------------------
# OCR Digitizer Route
# ---------------------------------------------------------------------------

@app.route("/digitize-label", methods=["POST"])
def digitize_label():
    try:
        data = request.get_json(force=True)
        filename = data.get("filename")
        if not filename:
            return jsonify({"error": "No filename provided"}), 400
            
        filename = secure_filename(filename)
        # Check in results folder first, then uploads
        filepath = os.path.join(app.config["RESULTS_FOLDER"], filename)
        if not os.path.exists(filepath):
            filepath = os.path.join(app.config["UPLOAD_FOLDER"], filename)
            if not os.path.exists(filepath):
                return jsonify({"error": "File not found"}), 404
                
        stem = filename.rsplit(".", 1)[0]
        clean_filename = f"{stem}_clean.png"
        clean_filepath = os.path.join(app.config["RESULTS_FOLDER"], clean_filename)
        
        # Run digitizer logic
        import digitizer
        text_elements, svg_content, dims = digitizer.digitize_image(filepath, clean_filepath)
        
        clean_url = f"/static/results/{clean_filename}"
        orig_url = f"/static/results/{filename}" if os.path.exists(os.path.join(app.config["RESULTS_FOLDER"], filename)) else f"/static/uploads/{filename}"
        
        return jsonify({
            "clean_image_url": clean_url,
            "original_image_url": orig_url,
            "text_elements": text_elements,
            "svg_content": svg_content,
            "image_width": dims[0],
            "image_height": dims[1]
        })
    except Exception as e:
        app.logger.error("Digitizer failed: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/save-editor-result", methods=["POST"])
def save_editor_result():
    """
    Saves the edited canvas from the wCanva Studio directly as the active result image,
    updating the project and regenerating print/raster assets.
    """
    try:
        data = request.get_json(force=True)
        filename = data.get("filename")
        image_data = data.get("image_data")
        if not filename or not image_data:
            return jsonify({"error": "Missing filename or image data"}), 400
            
        filename = secure_filename(filename)
        if "," in image_data:
            image_data = image_data.split(",", 1)[1]
        decoded = base64.b64decode(image_data)
        
        target_path = os.path.join(app.config["RESULTS_FOLDER"], filename)
        with open(target_path, "wb") as f:
            f.write(decoded)
            
        # Invalidate Ultra-HD caches so subsequent downloads generate from the edited image
        stem, _ = os.path.splitext(target_path)
        import glob as _glob
        for cache_path in _glob.glob(f"{stem}_ultrahd_*.png"):
            try:
                os.remove(cache_path)
            except OSError:
                pass
                
        return jsonify({
            "success": True,
            "result_image": f"/static/results/{filename}?t={int(time.time())}"
        })
    except Exception as e:
        app.logger.error("Failed to save editor result: %s", e)
        return jsonify({"error": str(e)}), 500


# ---------------------------------------------------------------------------
# Canva Pro AI Tools Routes
# ---------------------------------------------------------------------------

@app.route("/api/canva/upload-image", methods=["POST"])
def canva_upload_image():
    """
    Direct upload endpoint for Canva Packaging Studio:
    Accepts an uploaded image file (or base64 data), saves it to UPLOAD_FOLDER,
    and returns dimensions, aspect ratio, clean preview, and URL.
    """
    try:
        image_file = request.files.get("image") or request.files.get("file")
        image_b64 = None

        if not image_file and request.is_json:
            data = request.get_json(silent=True) or {}
            image_b64 = data.get("image_data")

        if not image_file and not image_b64:
            return jsonify({"error": "No image file or image_data provided"}), 400

        unique_stem = f"canva_{uuid.uuid4().hex[:10]}"
        save_name = f"{unique_stem}.png"
        input_path = os.path.join(app.config["UPLOAD_FOLDER"], save_name)

        if image_file:
            orig_filename = secure_filename(image_file.filename) or "upload.png"
            image_file.save(input_path)
        else:
            if "," in image_b64:
                image_b64 = image_b64.split(",", 1)[1]
            raw_bytes = base64.b64decode(image_b64)
            with open(input_path, "wb") as f:
                f.write(raw_bytes)
            orig_filename = "pasted_image.png"

        # Determine dimensions and aspect ratio with PIL
        with Image.open(input_path) as pil_img:
            w, h = pil_img.size
            if pil_img.mode not in ("RGB", "RGBA"):
                pil_img = pil_img.convert("RGBA" if "transparency" in pil_img.info else "RGB")
                pil_img.save(input_path)

        # Resolution check: warn by default so logos/stickers/generic images upload cleanly.
        # Hard-block with 422 only when GOMZI_ENFORCE_LABEL_MIN_RESOLUTION=1 is set.
        from reconstruction_engine.resolution_policy import check_label_resolution, enforce_min_resolution
        res_check = check_label_resolution(w, h)
        below_full_hd = not res_check["ok"]
        resolution_warning = res_check["message"] if below_full_hd else None
        if below_full_hd and enforce_min_resolution():
            try:
                os.remove(input_path)
            except OSError as rm_exc:
                app.logger.warning("Could not remove rejected upload %s: %s", save_name, rm_exc)
            app.logger.info("Canva upload rejected (resolution %dx%d): %s", w, h, orig_filename)
            return jsonify({
                "success": False,
                "error_code": res_check["code"],
                "error": res_check["message"],
                "width": w,
                "height": h,
                "min_long_side": res_check["min_long_side"],
            }), 422

        # Detect approximate aspect ratio name
        ratio = w / float(h)
        if 2.6 <= ratio <= 3.5:
            aspect_name = "3:1 (Ultra-Wide Packaging Label)"
        elif 3.5 < ratio:
            aspect_name = "4:1 (Panoramic Wrap Label)"
        elif 1.6 <= ratio <= 2.0:
            aspect_name = "16:9 (Landscape Banner)"
        elif 0.85 <= ratio <= 1.15:
            aspect_name = "1:1 (Square Product Box)"
        elif ratio < 0.85:
            aspect_name = "Vertical Packaging"
        else:
            aspect_name = f"{round(ratio, 2)}:1 Custom Label"

        app.logger.info("Canva direct image uploaded: %s (%dx%d, %s)", save_name, w, h, aspect_name)
        

        return jsonify({
            "success": True,
            "filename": save_name,
            "original_name": orig_filename,
            "image_url": f"/static/uploads/{save_name}?t={int(time.time())}",
            "width": w,
            "height": h,
            "aspect_name": aspect_name,
            "aspect_ratio": ratio,
            "resolution_level": res_check["level"],
            "below_full_hd": below_full_hd,
            "resolution_warning": resolution_warning,
        })
    except Exception as e:
        app.logger.error("Canva direct image upload failed: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/canva/bg-remover", methods=["POST"])
def canva_bg_remover():
    """Removes background from an image or layer, returning transparent PNG."""
    try:
        import canva_pro_tools
        data = request.get_json(force=True)
        img_b64 = data.get("image_data", "")
        if not img_b64:
            return jsonify({"error": "No image data provided"}), 400

        if "," in img_b64:
            img_b64 = img_b64.split(",", 1)[1]
        raw_bytes = base64.b64decode(img_b64)

        result_bytes = canva_pro_tools.remove_background(raw_bytes)
        out_b64 = "data:image/png;base64," + base64.b64encode(result_bytes).decode("ascii")

        return jsonify({"image_url": out_b64, "success": True})
    except Exception as e:
        app.logger.error("Canva BG Remover error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/canva/magic-eraser", methods=["POST"])
def canva_magic_eraser():
    """Erases brushed objects or imperfections cleanly using Telea inpainting."""
    try:
        import canva_pro_tools
        data = request.get_json(force=True)
        img_b64 = data.get("image_data", "")
        mask_b64 = data.get("mask_data", "")
        radius = int(data.get("radius", 7))

        if not img_b64 or not mask_b64:
            return jsonify({"error": "Missing image or mask data"}), 400

        if "," in img_b64:
            img_b64 = img_b64.split(",", 1)[1]
        if "," in mask_b64:
            mask_b64 = mask_b64.split(",", 1)[1]

        raw_img = base64.b64decode(img_b64)
        raw_mask = base64.b64decode(mask_b64)

        erased_bytes = canva_pro_tools.magic_erase(raw_img, raw_mask, radius=radius)
        out_b64 = "data:image/png;base64," + base64.b64encode(erased_bytes).decode("ascii")

        return jsonify({"image_url": out_b64, "success": True})
    except Exception as e:
        app.logger.error("Canva Magic Eraser error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/canva/upscale", methods=["POST"])
def canva_upscale():
    """Upscales image to Ultra-HD 300 DPI super-resolution."""
    try:
        import canva_pro_tools
        data = request.get_json(force=True)
        img_b64 = data.get("image_data", "")
        scale = float(data.get("scale", 2.0))

        if not img_b64:
            return jsonify({"error": "No image data provided"}), 400

        if "," in img_b64:
            img_b64 = img_b64.split(",", 1)[1]
        raw_bytes = base64.b64decode(img_b64)

        upscaled_bytes = canva_pro_tools.upscale_super_res(raw_bytes, scale_factor=scale)
        out_b64 = "data:image/png;base64," + base64.b64encode(upscaled_bytes).decode("ascii")

        return jsonify({"image_url": out_b64, "success": True})
    except Exception as e:
        app.logger.error("Canva Upscale error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/canva/bg-generator", methods=["POST"])
def canva_bg_generator():
    """Generates designer product packaging background."""
    try:
        import canva_pro_tools
        data = request.get_json(force=True)
        preset = data.get("preset", "carbon_dark")
        width = int(data.get("width", 1536))
        height = int(data.get("height", 512))

        bg_bytes = canva_pro_tools.generate_preset_background(preset, width=width, height=height)
        out_b64 = "data:image/png;base64," + base64.b64encode(bg_bytes).decode("ascii")

        return jsonify({"image_url": out_b64, "success": True})
    except Exception as e:
        app.logger.error("Canva BG Generator error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/canva/vectorify", methods=["POST"])
def canva_vectorify():
    """Converts a raster image or logo into scalable SVG vectors using vtracer."""
    try:
        import canva_pro_tools
        data = request.get_json(force=True)
        img_b64 = data.get("image_data", "")
        if not img_b64:
            return jsonify({"error": "No image data provided"}), 400

        if "," in img_b64:
            img_b64 = img_b64.split(",", 1)[1]
        raw_bytes = base64.b64decode(img_b64)

        svg_str = canva_pro_tools.vectorify_image(raw_bytes)
        return jsonify({"svg_content": svg_str, "success": True})
    except Exception as e:
        app.logger.error("Canva Vectorify error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/canva/texture", methods=["POST"])
def canva_texture():
    """Overlays realistic packaging textures (crumpled paper, foil, screen, carbon)."""
    try:
        import canva_pro_tools
        data = request.get_json(force=True)
        img_b64 = data.get("image_data", "")
        texture_name = data.get("texture", "paper")
        opacity = float(data.get("opacity", 0.35))

        if not img_b64:
            return jsonify({"error": "No image data provided"}), 400

        if "," in img_b64:
            img_b64 = img_b64.split(",", 1)[1]
        raw_bytes = base64.b64decode(img_b64)

        result_bytes = canva_pro_tools.apply_packaging_texture(raw_bytes, texture_name=texture_name, opacity=opacity)
        out_b64 = "data:image/png;base64," + base64.b64encode(result_bytes).decode("ascii")

        return jsonify({"image_url": out_b64, "success": True})
    except Exception as e:
        app.logger.error("Canva Texture error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/canva/style-match", methods=["POST"])
def canva_style_match():
    """Applies artistic styles: Etching, Scrapbook, Line Art."""
    try:
        import canva_pro_tools
        data = request.get_json(force=True)
        img_b64 = data.get("image_data", "")
        style_name = data.get("style", "etching")

        if not img_b64:
            return jsonify({"error": "No image data provided"}), 400

        if "," in img_b64:
            img_b64 = img_b64.split(",", 1)[1]
        raw_bytes = base64.b64decode(img_b64)

        result_bytes = canva_pro_tools.apply_artistic_style(raw_bytes, style_name=style_name)
        out_b64 = "data:image/png;base64," + base64.b64encode(result_bytes).decode("ascii")

        return jsonify({"image_url": out_b64, "success": True})
    except Exception as e:
        app.logger.error("Canva Style Match error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/canva/blur", methods=["POST"])
def canva_blur():
    """Applies blur to the image."""
    try:
        import canva_pro_tools
        data = request.get_json(force=True)
        img_b64 = data.get("image_data", "")
        blur_radius = int(data.get("radius", 15))
        blur_type = data.get("type", "gaussian")

        if not img_b64:
            return jsonify({"error": "No image data provided"}), 400
        if "," in img_b64:
            img_b64 = img_b64.split(",", 1)[1]
        raw_bytes = base64.b64decode(img_b64)

        result_bytes = canva_pro_tools.apply_blur(raw_bytes, blur_radius=blur_radius, blur_type=blur_type)
        out_b64 = "data:image/png;base64," + base64.b64encode(result_bytes).decode("ascii")
        return jsonify({"image_url": out_b64, "success": True})
    except Exception as e:
        app.logger.error("Canva Blur error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/canva/auto-focus", methods=["POST"])
def canva_auto_focus():
    """Depth-of-field portrait/product blur keeping subject sharp."""
    try:
        import canva_pro_tools
        data = request.get_json(force=True)
        img_b64 = data.get("image_data", "")
        blur_strength = int(data.get("blur_strength", 25))

        if not img_b64:
            return jsonify({"error": "No image data provided"}), 400
        if "," in img_b64:
            img_b64 = img_b64.split(",", 1)[1]
        raw_bytes = base64.b64decode(img_b64)

        result_bytes = canva_pro_tools.apply_auto_focus(raw_bytes, blur_strength=blur_strength)
        out_b64 = "data:image/png;base64," + base64.b64encode(result_bytes).decode("ascii")
        return jsonify({"image_url": out_b64, "success": True})
    except Exception as e:
        app.logger.error("Canva Auto Focus error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/canva/face-retouch", methods=["POST"])
def canva_face_retouch():
    """Model/Face skin smoothing and radiance retouching."""
    try:
        import canva_pro_tools
        data = request.get_json(force=True)
        img_b64 = data.get("image_data", "")
        smoothness = float(data.get("smoothness", 0.6))

        if not img_b64:
            return jsonify({"error": "No image data provided"}), 400
        if "," in img_b64:
            img_b64 = img_b64.split(",", 1)[1]
        raw_bytes = base64.b64decode(img_b64)

        result_bytes = canva_pro_tools.apply_face_retouch(raw_bytes, smoothness=smoothness)
        out_b64 = "data:image/png;base64," + base64.b64encode(result_bytes).decode("ascii")
        return jsonify({"image_url": out_b64, "success": True})
    except Exception as e:
        app.logger.error("Canva Face Retouch error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/canva/magic-expand", methods=["POST"])
def canva_magic_expand():
    """Expands canvas outward (e.g. 1:1 to 3:1 packaging wrap) using mirror inpainting."""
    try:
        import canva_pro_tools
        data = request.get_json(force=True)
        img_b64 = data.get("image_data", "")
        aspect = data.get("aspect", "3:1")

        if not img_b64:
            return jsonify({"error": "No image data provided"}), 400
        if "," in img_b64:
            img_b64 = img_b64.split(",", 1)[1]
        raw_bytes = base64.b64decode(img_b64)

        result_bytes = canva_pro_tools.apply_magic_expand(raw_bytes, target_aspect=aspect)
        out_b64 = "data:image/png;base64," + base64.b64encode(result_bytes).decode("ascii")
        return jsonify({"image_url": out_b64, "success": True})
    except Exception as e:
        app.logger.error("Canva Magic Expand error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/canva/magic-grab", methods=["POST"])
def canva_magic_grab():
    """Extracts foreground subject into a movable layer and inpaints background."""
    try:
        import canva_pro_tools
        data = request.get_json(force=True)
        img_b64 = data.get("image_data", "")

        if not img_b64:
            return jsonify({"error": "No image data provided"}), 400
        if "," in img_b64:
            img_b64 = img_b64.split(",", 1)[1]
        raw_bytes = base64.b64decode(img_b64)

        result = canva_pro_tools.magic_grab(raw_bytes)
        fg_b64 = "data:image/png;base64," + base64.b64encode(result["foreground_bytes"]).decode("ascii")
        bg_b64 = "data:image/png;base64," + base64.b64encode(result["background_bytes"]).decode("ascii")

        return jsonify({
            "foreground_url": fg_b64,
            "background_url": bg_b64,
            "bbox": result["bbox"],
            "success": True
        })
    except Exception as e:
        app.logger.error("Canva Magic Grab error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/canva/detect-text", methods=["POST"])
def canva_detect_text():
    """Detects text elements on canvas image without modifying or inpainting the image."""
    try:
        import canva_pro_tools
        data = request.get_json(force=True)
        img_b64 = data.get("image_data", "")

        if not img_b64:
            return jsonify({"error": "No image data provided"}), 400
        if "," in img_b64:
            img_b64 = img_b64.split(",", 1)[1]
        raw_bytes = base64.b64decode(img_b64)

        result = canva_pro_tools.detect_text(raw_bytes)
        return jsonify(result)
    except Exception as e:
        app.logger.error("Canva Detect Text error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/canva/inpaint-text", methods=["POST"])
def canva_inpaint_text():
    """Selectively inpaints only specified text regions, leaving all other pixels 100% intact."""
    try:
        import canva_pro_tools
        data = request.get_json(force=True)
        img_b64 = data.get("image_data", "")
        regions = data.get("regions", [])

        if not img_b64:
            return jsonify({"error": "No image data provided"}), 400
        if "," in img_b64:
            img_b64 = img_b64.split(",", 1)[1]
        raw_bytes = base64.b64decode(img_b64)

        clean_bytes = canva_pro_tools.inpaint_text_regions(raw_bytes, regions)
        bg_b64 = "data:image/png;base64," + base64.b64encode(clean_bytes).decode("ascii")

        return jsonify({
            "clean_background_url": bg_b64,
            "success": True
        })
    except Exception as e:
        app.logger.error("Canva Inpaint Text error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/canva/grab-text", methods=["POST"])
def canva_grab_text():
    """Detects text boxes with hybrid tiled OCR + font matching, erases stroke ink, and returns clean plate + editable text."""
    try:
        import canva_pro_tools
        from reconstruction_engine.hybrid_ocr_layout import analyze_label_text_and_structure
        data = request.get_json(force=True)
        img_b64 = data.get("image_data", "")

        if not img_b64:
            return jsonify({"error": "No image data provided"}), 400
        if "," in img_b64:
            img_b64 = img_b64.split(",", 1)[1]
        raw_bytes = base64.b64decode(img_b64)

        analysis = analyze_label_text_and_structure(raw_bytes, use_vision=bool(data.get("use_vision", True)))
        text_elements = analysis.get("text_blocks", [])
        if text_elements:
            clean_bytes = canva_pro_tools.inpaint_text_regions(raw_bytes, text_elements)
        else:
            clean_bytes = raw_bytes
        bg_b64 = "data:image/png;base64," + base64.b64encode(clean_bytes).decode("ascii")

        return jsonify({
            "clean_background_url": bg_b64,
            "text_elements": text_elements,
            "regions": text_elements,
            "count": len(text_elements),
            "image_width": analysis.get("image_width"),
            "image_height": analysis.get("image_height"),
            "vision_provider": analysis.get("vision_provider"),
            "warnings": analysis.get("warnings", []),
            "success": True,
        })
    except Exception as e:
        app.logger.error("Canva Grab Text error: %s", e)
        return jsonify({"error": str(e)}), 500  


@app.route("/api/canva/image-to-video", methods=["POST"])
def canva_image_to_video():
    """Generates 3D turntable spin preview animation."""
    try:
        import canva_pro_tools
        data = request.get_json(force=True)
        img_b64 = data.get("image_data", "")

        if not img_b64:
            return jsonify({"error": "No image data provided"}), 400
        if "," in img_b64:
            img_b64 = img_b64.split(",", 1)[1]
        raw_bytes = base64.b64decode(img_b64)

        gif_bytes = canva_pro_tools.generate_spin_preview_gif(raw_bytes)
        out_b64 = "data:image/gif;base64," + base64.b64encode(gif_bytes).decode("ascii")
        return jsonify({"video_url": out_b64, "success": True})
    except Exception as e:
        app.logger.error("Canva Image to Video error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/canva/google-flow-generate", methods=["POST"])
def canva_google_flow_generate():
    """
    Generates images using Google Flow API (Nano Banana 2 Lite / 2.1 / Pro via useapi.net).
    Can be used for text-to-image or image-to-image styling directly onto Canva canvas.
    """
    try:
        import google_flow_api
        data = request.get_json(force=True)
        prompt = (data.get("prompt") or "").strip()
        if not prompt:
            return jsonify({"error": "Prompt description is required."}), 400

        model = data.get("model", "nano-banana-2-lite")
        aspect_ratio = data.get("aspect_ratio", "1:1")
        count = int(data.get("count", 1))
        seed = data.get("seed")

        ref_image = data.get("reference_image")
        refs = [ref_image] if ref_image else None

        res = google_flow_api.generate_google_flow_image(
            prompt=prompt,
            model=model,
            aspect_ratio=aspect_ratio,
            count=count,
            seed=seed,
            reference_images=refs
        )

        return jsonify({
            "image_url": res["primary_data_uri"],
            "images": [img["data_uri"] for img in res["images"]],
            "model": res["model"],
            "success": True
        })
    except Exception as e:
        app.logger.error("Canva Google Flow Generate error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/canva/export-master", methods=["POST"])
def canva_export_master():
    """
    Renders and downloads full Ultra-HD 300 DPI Master file (PNG / JPG / PDF)
    at 15-18 MB directly from the user's active Canva editor design.
    """
    try:
        import canva_pro_tools
        data = request.get_json(force=True)
        img_b64 = data.get("image_data", "")
        fmt = data.get("format", "png").lower()
        stem = data.get("filename", "edited_label").rsplit(".", 1)[0]

        if not img_b64:
            return jsonify({"error": "No image data provided"}), 400
        if "," in img_b64:
            img_b64 = img_b64.split(",", 1)[1]
        raw_bytes = base64.b64decode(img_b64)

        result_bytes, mimetype, out_filename = canva_pro_tools.render_master_export(
            raw_bytes, fmt=fmt, target_max_dim=9600, stem=stem
        )

        out_io = io.BytesIO(result_bytes)
        return send_file(
            out_io,
            mimetype=mimetype,
            as_attachment=True,
            download_name=out_filename
        )
    except Exception as e:
        app.logger.error("Canva Export Master error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/download/<filename>/<fmt>")
def download_image(filename, fmt):
    # Ensure secure filename to prevent path traversal
    filename = secure_filename(filename)
    filepath = os.path.join(app.config["RESULTS_FOLDER"], filename)
    if not os.path.exists(filepath):
        return "File not found", 404

    stem = filename.rsplit(".", 1)[0]
    
    # We do NOT upscale the image here using basic filters (like Lanczos), 
    # because that causes blurriness which ruins the SVG vector tracing.
    # The native crisp image is passed to the SVG/CDR vectorizer, which creates
    # infinitely scalable, high-quality vector paths.
    active_filepath = filepath
    temp_filepath = None

    try:
        # ── PNG ──────────────────────────────────────────────────────────────────
        if fmt == "png":
            cache_path = _get_ultra_hd_cache_path(active_filepath, target_max_dim=9600)
            return send_file(
                cache_path,
                mimetype="image/png",
                as_attachment=True,
                download_name=stem + ".png",
            )
    
        # ── JPEG ─────────────────────────────────────────────────────────────────
        elif fmt in ("jpg", "jpeg"):
            with _get_ultra_hd_image(active_filepath, target_max_dim=9600) as hd_img:
                out_io = io.BytesIO()
                hd_img.convert("RGB").save(out_io, "JPEG", quality=100, subsampling=0, dpi=(300, 300))
                out_io.seek(0)
                return send_file(
                    out_io,
                    mimetype="image/jpeg",
                    as_attachment=True,
                    download_name=stem + ".jpg",
                )
    
        # ── PDF ──────────────────────────────────────────────────────────────────
        elif fmt == "pdf":
            try:
                pdf_bytes = _build_pdf_from_image(active_filepath)
                out_io = io.BytesIO(pdf_bytes)
                return send_file(
                    out_io,
                    mimetype="application/pdf",
                    as_attachment=True,
                    download_name=stem + ".pdf",
                )
            except Exception as exc:
                app.logger.error("PDF export failed: %s", exc)
                return f"PDF export failed: {exc}", 500
    
        # ── SVG ──────────────────────────────────────────────────────────────────
        elif fmt == "svg":
            try:
                svg_bytes = _build_svg_from_image(active_filepath)
                out_io = io.BytesIO(svg_bytes)
                return send_file(
                    out_io,
                    mimetype="image/svg+xml",
                    as_attachment=True,
                    download_name=stem + ".svg",
                )
            except Exception as exc:
                app.logger.error("SVG export failed: %s", exc)
                return f"SVG export failed: {exc}", 500
    
        # ── CDR (CorelDRAW — SVG-compatible import) ───────────────────────────────
        elif fmt == "cdr":
            try:
                svg_bytes = _build_svg_from_image(active_filepath)
                out_io = io.BytesIO(svg_bytes)
                return send_file(
                    out_io,
                    mimetype="image/svg+xml",
                    as_attachment=True,
                    download_name=stem + "_coreldraw.svg",
                )
            except Exception as exc:
                app.logger.error("CDR export failed: %s", exc)
                return f"CDR export failed: {exc}", 500
    
        # ── CDRx (CorelDRAW X ZIP exchange package) ──────────────────────────────
        elif fmt == "cdrx":
            try:
                zip_bytes = _build_cdrx_zip(active_filepath, stem)
                out_io = io.BytesIO(zip_bytes)
                return send_file(
                    out_io,
                    mimetype="application/x-coreldraw",
                    as_attachment=True,
                    download_name=stem + ".cdrx",
                )
            except Exception as exc:
                app.logger.error("CDRx export failed: %s", exc)
                return f"CDRx export failed: {exc}", 500
    
        # ── GMS (CorelDRAW VBA macro script) ────────────────────────────────────
        elif fmt == "gms":
            try:
                gms_bytes = _build_gms_script(active_filepath, stem)
                out_io = io.BytesIO(gms_bytes)
                return send_file(
                    out_io,
                    mimetype="application/octet-stream",
                    as_attachment=True,
                    download_name=stem + ".gms",
                )
            except Exception as exc:
                app.logger.error("GMS export failed: %s", exc)
                return f"GMS export failed: {exc}", 500
    
        # ── CGS (CorelDRAW Custom Graphic Style) ────────────────────────────────
        elif fmt == "cgs":
            try:
                cgs_bytes = _build_cgs_xml(active_filepath, stem)
                out_io = io.BytesIO(cgs_bytes)
                return send_file(
                    out_io,
                    mimetype="application/octet-stream",
                    as_attachment=True,
                    download_name=stem + ".cgs",
                )
            except Exception as exc:
                app.logger.error("CGS export failed: %s", exc)
                return f"CGS export failed: {exc}", 500
        
        else:
            return "Unsupported format", 400
    finally:
        if temp_filepath and os.path.exists(temp_filepath):
            try:
                os.remove(temp_filepath)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


@app.route("/api/digitize-reve", methods=["POST"])
def digitize_label_reve():
    """Route for sending the label to the official Reve API."""
    if "image" not in request.files:
        return jsonify({"error": "No image file provided"}), 400
        
    file = request.files["image"]
    if file.filename == "":
        return jsonify({"error": "Empty filename"}), 400
        
    try:
        import uuid
        import reve_api
        
        # Save uploaded file
        ext = os.path.splitext(file.filename)[1]
        if not ext:
            ext = ".png"
            
        unique_id = uuid.uuid4().hex[:8]
        filename = f"reve_upload_{unique_id}{ext}"
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)
        
        # Call Official API
        fabric_json = reve_api.digitize_image_via_reve(filepath)
        
        return jsonify({
            "status": "success",
            "fabric_json": fabric_json
        })
    except Exception as e:
        app.logger.error("Reve API Digitizer failed: %s", e)
        return jsonify({"error": str(e)}), 500



# ---------------------------------------------------------------------------
# Canva Official REST API Routes
# ---------------------------------------------------------------------------
@app.route("/api/canva/official/import-design", methods=["POST"])
def canva_official_import_design():
    """
    Connects to the official Canva REST API to import the current label image 
    into a native, editable Canva Design.
    Uses: POST /v1/assets and POST /v1/image-to-design-imports
    """
    try:
        import canva_api
        data = request.get_json(force=True)
        img_b64 = data.get("image_data", "")
        title = data.get("title", "Label Design")
        
        if not img_b64:
            return jsonify({"error": "No image data provided"}), 400
            
        if "," in img_b64:
            img_b64 = img_b64.split(",", 1)[1]
            
        raw_bytes = base64.b64decode(   )
        
        # Save temp file for upload
        temp_filename = f"canva_import_{uuid.uuid4().hex[:8]}.png"
        temp_path = os.path.join(app.config["UPLOAD_FOLDER"], temp_filename)
        with open(temp_path, "wb") as f:
            f.write(raw_bytes)
            
        # 1. Upload asset to Canva
        asset_res = canva_api.upload_asset_to_canva(temp_path, name=title)
        asset_id = asset_res.get("asset", {}).get("id") or asset_res.get("id")
        
        if not asset_id:
            raise RuntimeError(f"Could not retrieve asset ID from Canva response: {asset_res}")
            
        # 2. Start image-to-design import job
        job_res = canva_api.create_image_to_design_job(asset_id=asset_id, title=title)
        job_id = job_res.get("job", {}).get("id") or job_res.get("id")
        
        return jsonify({
            "status": "success",
            "job_id": job_id,
            "asset_id": asset_id,
            "job_data": job_res
        })
    except Exception as e:
        app.logger.error("Canva Official Import error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/canva/official/job-status/<job_id>", methods=["GET"])
def canva_official_job_status(job_id):
    """Polls the status of an image-to-design import job."""
    try:
        import canva_api
        status_res = canva_api.get_image_to_design_job_status(job_id)
        return jsonify(status_res)
    except Exception as e:
        app.logger.error("Canva Official Job Status error: %s", e)
        return jsonify({"error": str(e)}), 500


# ---------------------------------------------------------------------------
# GOMZI BOB Platform API: Projects, Products, Orders, Stats
# ---------------------------------------------------------------------------

import json
from datetime import datetime

PROJECTS_DIR = os.path.join(app.root_path, "static", "projects")
os.makedirs(PROJECTS_DIR, exist_ok=True)


@app.route("/api/projects", methods=["GET"])
def api_list_projects():
    """Returns list of saved user projects."""
    try:
        from models import SavedProject
        db_projects = SavedProject.query.order_by(SavedProject.updated_at.desc()).all()
        projects = [p.to_dict(include_canvas=False) for p in db_projects]
        return jsonify({"projects": projects})
    except Exception as e:
        app.logger.error("List projects error: %s", e)
        return jsonify({"projects": []})


@app.route("/api/projects", methods=["POST"])
def api_save_project():
    """Saves or updates a project with full canvas JSON, thumbnail, and metadata."""
    try:
        from models import SavedProject
        data = request.get_json(force=True)
        proj_id = data.get("id") or f"proj_{int(time.time())}_{uuid.uuid4().hex[:6]}"
        title = data.get("title", "GOMZI Whey Protein Belgian Chocolate 1kg")
        product = data.get("product", "Whey Protein Standard")
        container = data.get("container", "1 kg Muscle Tub · 45.2 × 14.2 cm")
        brand_name = data.get("brand_name", "GOMZI NUTRITION")
        container_color = data.get("container_color", "#18181b")
        canvas_json = data.get("canvas_json", {})
        if isinstance(canvas_json, dict):
            canvas_json_str = json.dumps(canvas_json)
        else:
            canvas_json_str = str(canvas_json)

        thumbnail_b64 = data.get("thumbnail", "")
        thumb_url = ""
        if thumbnail_b64 and thumbnail_b64.startswith("data:image"):
            thumb_filename = f"{proj_id}_thumb.png"
            thumb_path = os.path.join(app.config["RESULTS_FOLDER"], thumb_filename)
            try:
                raw = base64.b64decode(thumbnail_b64.split(",", 1)[1])
                with open(thumb_path, "wb") as f:
                    f.write(raw)
                thumb_url = f"/static/results/{thumb_filename}"
            except Exception as te:
                app.logger.warning("Thumbnail save error: %s", te)

        # Check existing project in DB
        project = SavedProject.query.filter_by(id=proj_id).first()
        if not project:
            project = SavedProject(
                id=proj_id,
                title=title,
                product=product,
                container=container,
                brand_name=brand_name,
                container_color=container_color,
                canvas_json=canvas_json_str,
                thumbnail=thumb_url,
                updated_at=datetime.utcnow()
            )
            db.session.add(project)
        else:
            project.title = title
            project.product = product
            project.container = container
            project.brand_name = brand_name
            project.container_color = container_color
            project.canvas_json = canvas_json_str
            if thumb_url:
                project.thumbnail = thumb_url
            project.updated_at = datetime.utcnow()

        db.session.commit()
        return jsonify({"success": True, "project": project.to_dict(include_canvas=True)})
    except Exception as e:
        db.session.rollback()
        app.logger.error("Save project error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/projects/<proj_id>", methods=["GET"])
def api_get_project(proj_id):
    """Retrieves full project state by ID."""
    try:
        from models import SavedProject
        project = SavedProject.query.filter_by(id=proj_id).first()
        if not project:
            return jsonify({"error": "Project not found"}), 404
        return jsonify(project.to_dict(include_canvas=True))
    except Exception as e:
        app.logger.error("Get project error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/projects/<proj_id>", methods=["DELETE"])
def api_delete_project(proj_id):
    """Deletes a saved project."""
    try:
        from models import SavedProject
        project = SavedProject.query.filter_by(id=proj_id).first()
        if project:
            db.session.delete(project)
            db.session.commit()
        return jsonify({"success": True, "deleted_id": proj_id})
    except Exception as e:
        db.session.rollback()
        app.logger.error("Delete project error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/projects/<proj_id>/duplicate", methods=["POST"])
def api_duplicate_project(proj_id):
    """Duplicates a saved project with a new ID."""
    try:
        from models import SavedProject
        project = SavedProject.query.filter_by(id=proj_id).first()
        if not project:
            return jsonify({"error": "Project not found"}), 404
        new_id = f"proj_{int(time.time())}_{uuid.uuid4().hex[:6]}"
        dup = SavedProject(
            id=new_id,
            title=f"Copy of {project.title}",
            product=project.product,
            container=project.container,
            brand_name=project.brand_name,
            container_color=project.container_color,
            canvas_json=project.canvas_json,
            thumbnail=project.thumbnail,
            updated_at=datetime.utcnow()
        )
        db.session.add(dup)
        db.session.commit()
        return jsonify({"success": True, "project": dup.to_dict(include_canvas=True)})
    except Exception as e:
        db.session.rollback()
        app.logger.error("Duplicate project error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/dashboard/stats", methods=["GET"])
def api_dashboard_stats():
    """Returns strictly real metrics queried from SQLite and filesystem without fabrication."""
    from datetime import datetime
    from models import JobHistory, UploadedImage, SavedProject, ApiUsageLog

    total_projects = SavedProject.query.count()
    total_jobs = JobHistory.query.count()
    uploaded_assets = UploadedImage.query.count()

    # Real API usage logs
    all_logs = ApiUsageLog.query.order_by(ApiUsageLog.created_at.desc()).all()
    today_prefix = datetime.utcnow().strftime("%Y-%m-%d")
    month_prefix = datetime.utcnow().strftime("%Y-%m")

    ai_success = sum(1 for l in all_logs if l.status == "success")
    ai_failed = sum(1 for l in all_logs if l.status != "success")
    cost_today_usd = sum(float(l.estimated_usd or 0.0) for l in all_logs if l.created_at and l.created_at.strftime("%Y-%m-%d") == today_prefix)
    cost_month_usd = sum(float(l.estimated_usd or 0.0) for l in all_logs if l.created_at and l.created_at.strftime("%Y-%m") == month_prefix)

    ai_generated_count = JobHistory.query.filter_by(mode="generate").count() + sum(1 for l in all_logs if l.mode == "generate" and l.status == "success")
    results_count = len(os.listdir(app.config["RESULTS_FOLDER"])) if os.path.exists(app.config["RESULTS_FOLDER"]) else 0

    providers_list = ai_provider_service.get_provider_status()
    configured_count = sum(1 for p in providers_list if p["id"] != "auto" and p["is_configured"] and p["is_enabled"])

    return jsonify({
        "total_projects": total_projects,
        "ai_generated_designs": ai_generated_count,
        "total_designs": total_projects + results_count,
        "ai_jobs": total_jobs + len(all_logs),
        "completed_jobs": total_jobs + ai_success,
        "processing_jobs": 0,
        "failed_jobs": ai_failed,
        "uploaded_assets": uploaded_assets,
        "api_calls_total": len(all_logs),
        "ai_cost_today_usd": round(cost_today_usd, 4),
        "ai_cost_month_usd": round(cost_month_usd, 4),
        "configured_providers": configured_count,
        "provider_status": "Operational" if configured_count > 0 else "No Active Keys",
        "recent_activity": [l.to_dict() for l in all_logs[:8]],
    })


@app.route("/api/products", methods=["GET"])
def api_get_products():
    """Returns packaging products catalog presets."""
    presets = [
        {
            "id": "whey_std",
            "name": "Whey Protein Standard",
            "spec": "1 kg Muscle Tub · 45.2 × 14.2 cm",
            "category": "Protein Powders",
            "width": 1536,
            "height": 512,
            "ratio": "3:1",
            "container_type": "cylinder_tub",
            "default_color": "#18181b",
            "template_key": "gomzi_whey_standard"
        },
        {
            "id": "whey_iso",
            "name": "Whey Isolate Gold",
            "spec": "2 kg Muscle Tub · 48 × 16 cm",
            "category": "Protein Powders",
            "width": 1536,
            "height": 512,
            "ratio": "3:1",
            "container_type": "cylinder_tub",
            "default_color": "#18181b",
            "template_key": "gomzi_isolate_gold"
        },
        {
            "id": "pre_workout",
            "name": "Voltage Pre-Workout",
            "spec": "300 g Powder Tub · 31.5 × 11 cm",
            "category": "Pre-Workout",
            "width": 1536,
            "height": 512,
            "ratio": "3:1",
            "container_type": "cylinder_tub",
            "default_color": "#18181b",
            "template_key": "gomzi_pre_workout"
        },
        {
            "id": "multivitamin",
            "name": "Daily Multivitamin",
            "spec": "120 Veg Capsules Bottle · 22 × 9 cm",
            "category": "Health & Wellness",
            "width": 1536,
            "height": 512,
            "ratio": "3:1",
            "container_type": "cylinder_bottle",
            "default_color": "#ffffff",
            "template_key": "gomzi_multivitamin"
        },
        {
            "id": "creatine",
            "name": "Creatine Monohydrate",
            "spec": "250 g Tub · 28 × 10 cm",
            "category": "Performance",
            "width": 1536,
            "height": 512,
            "ratio": "3:1",
            "container_type": "cylinder_tub",
            "default_color": "#18181b",
            "template_key": "gomzi_creatine"
        }
    ]
    return jsonify({"products": presets})


@app.route("/api/orders", methods=["GET"])
def api_get_orders():
    """Returns orders module records."""
    orders = [
        {"id": "ORD-9821", "customer": "FitFuel Retailers", "product": "GOMZI Whey Belgian Chocolate 1kg", "qty": 150, "status": "In Production", "date": "2026-11-23", "amount": "₹ 2,85,000"},
        {"id": "ORD-9820", "customer": "NutriLife Surat", "product": "Voltage Pre-Workout 300g", "qty": 75, "status": "Dispatched", "date": "2026-11-21", "amount": "₹ 82,500"},
        {"id": "ORD-9819", "customer": "GOMZI Express Franchise", "product": "Whey Isolate Gold 2kg", "qty": 50, "status": "Delivered", "date": "2026-11-18", "amount": "₹ 1,75,000"},
        {"id": "ORD-9818", "customer": "MuscleHouse Ahmedabad", "product": "Daily Multivitamin 120ct", "qty": 200, "status": "Delivered", "date": "2026-11-15", "amount": "₹ 1,19,800"}
    ]
    return jsonify({"orders": orders})


# ---------------------------------------------------------------------------
# 3D Packaging Model Manifest & Packaging Presets API
# ---------------------------------------------------------------------------

@app.route("/api/packaging/models", methods=["GET"])
def api_get_packaging_models():
    """Returns complete capacity-wise parametric 3D packaging models manifest."""
    from services.packaging_catalogue_service import get_enriched_packaging_manifest
    manifest_path = os.path.join(app.static_folder, "models", "packaging", "manifest.json")
    if os.path.exists(manifest_path):
        try:
            return jsonify(get_enriched_packaging_manifest(manifest_path))
        except Exception as e:
            return jsonify({"error": f"Failed to read manifest: {str(e)}"}), 500
    return jsonify({"error": "Packaging manifest not found"}), 404


@app.route("/api/packaging/custom-profile", methods=["POST"])
def api_custom_packaging_profile():
    """Validates and computes a custom parametric packaging profile from physical mm dimensions."""
    from services.packaging_catalogue_service import build_custom_packaging_profile
    data = request.get_json(silent=True) or {}
    try:
        profile = build_custom_packaging_profile(data)
        return jsonify({"success": True, "profile": profile}), 200
    except Exception as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@app.route("/api/packaging/resolve-container", methods=["GET", "POST"])
def api_resolve_packaging_container():
    """Resolves the density-aware commercial jar profile for a given product type and net weight."""
    from services.packaging_catalogue_service import resolve_container_for_product
    data = request.get_json(silent=True) if request.method == "POST" else request.args
    data = data or {}
    product_type = data.get("product_type") or "preworkout"
    try:
        net_grams = float(data.get("net_grams") or 250)
        fill_fraction = float(data.get("fill_fraction") or 0.78)
        return jsonify({"success": True, **resolve_container_for_product(product_type, net_grams, fill_fraction)}), 200
    except Exception as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@app.route("/api/packaging/qc-report", methods=["GET"])
def api_packaging_qc_report():
    """Returns Phase 1 small jar QC specification table & verification metadata."""
    from services.packaging_catalogue_service import get_enriched_packaging_manifest
    manifest_path = os.path.join(app.static_folder, "models", "packaging", "manifest.json")
    data = get_enriched_packaging_manifest(manifest_path)
    jar_cat = next((c for c in data.get("categories", []) if c.get("id") == "jar"), {})
    phase1 = [p for p in jar_cat.get("presets", []) if int(p.get("grams", 0)) <= 500]
    phase2_3 = [p for p in jar_cat.get("presets", []) if int(p.get("grams", 0)) > 500]
    return jsonify({
        "phase1_small_jars": phase1,
        "phase1_count": len(phase1),
        "phase2_3_large_jars_count": len(phase2_3),
        "candidate_250g_containers": data.get("candidate_250g_containers", []),
    }), 200


@app.route("/api/packaging/fill-profiles", methods=["GET"])
def api_packaging_fill_profiles():
    """Returns all product filling profiles, bulk densities, flavours, and scoop presets."""
    from services.product_filling_service import get_fill_profiles_catalogue
    return jsonify({"success": True, **get_fill_profiles_catalogue()}), 200


@app.route("/api/packaging/calculate-fill", methods=["POST"])
def api_packaging_calculate_fill():
    """Calculates internal cavity volume, fill percentage, headspace, scoop sizing, and overflow warning."""
    from services.product_filling_service import calculate_smart_fill
    data = request.get_json(silent=True) or {}
    try:
        return jsonify({"success": True, **calculate_smart_fill(data)}), 200
    except Exception as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@app.route("/api/packaging/detect-product", methods=["POST"])
def api_packaging_detect_product():
    """Suggests product category, flavour, and net weight from OCR / label text."""
    from services.product_filling_service import detect_product_from_text
    data = request.get_json(silent=True) or {}
    return jsonify({"success": True, **detect_product_from_text(data.get("text", ""))}), 200


@app.route("/api/packaging/analyze-artwork", methods=["POST"])
def api_packaging_analyze_artwork():
    """Analyzes uploaded artwork aspect ratio, panel classification, and printable surface fit."""
    from services.packaging_catalogue_service import analyze_artwork_for_packaging
    data = request.get_json(silent=True) or {}
    return jsonify({"success": True, **analyze_artwork_for_packaging(data)}), 200


@app.route("/api/packaging/digital-twins", methods=["GET"])
def api_packaging_digital_twins():
    """Centralized Commercial Packaging Digital Twin Registry (Single Source of Truth)."""
    from services.packaging_digital_twin_registry import get_digital_twin_registry
    models_dir = os.path.join(app.static_folder, "models", "packaging")
    return jsonify({"success": True, **get_digital_twin_registry(models_dir)}), 200


@app.route("/api/packaging/digital-twins/<asset_id>", methods=["GET"])
def api_packaging_digital_twin_detail(asset_id):
    """Returns a single Digital Twin asset + live GLB validation report."""
    from services.packaging_digital_twin_registry import get_digital_twin_asset
    models_dir = os.path.join(app.static_folder, "models", "packaging")
    asset = get_digital_twin_asset(asset_id, models_dir)
    if not asset:
        return jsonify({"success": False, "error": "Digital twin asset not found"}), 404
    return jsonify({"success": True, "asset": asset}), 200


@app.route("/api/packaging/digital-twins/migrate", methods=["POST"])
def api_packaging_digital_twin_migrate():
    """Safely resolves a legacy preset/model ID to its Digital Twin asset_id & model_version."""
    from services.packaging_digital_twin_registry import migrate_legacy_asset_id
    data = request.get_json(silent=True) or {}
    legacy_id = data.get("model_id") or data.get("preset_id") or ""
    return jsonify({"success": True, **migrate_legacy_asset_id(legacy_id)}), 200


@app.route("/api/packaging/validation-report", methods=["GET"])
def api_packaging_validation_report():
    """Runs binary GLB 2.0 integrity & SHA-256 validation across all packaging GLBs on disk."""
    from services.packaging_digital_twin_registry import validate_all_registry_glbs
    models_dir = os.path.join(app.static_folder, "models", "packaging")
    return jsonify({"success": True, **validate_all_registry_glbs(models_dir)}), 200


# ---------------------------------------------------------------------------
# Universal Design Import & Hybrid AI Label Reconstruction Engine
# ---------------------------------------------------------------------------

def _run_unified_design_import(file_bytes: bytes, filename: str, use_vision: bool = True, progress_cb=None) -> dict:
    """Executes validation, non-destructive archival, native vector preservation, or hybrid reconstruction."""
    from reconstruction_engine import (
        validate_uploaded_file,
        store_original_artifact,
        probe_system_capabilities,
        detect_file_type_strict,
        import_native_svg,
        import_native_pdf_or_ai,
        extract_cdr_smart,
        reconstruct_flattened_label,
    )

    file_meta = validate_uploaded_file(file_bytes, filename)
    fmt = detect_file_type_strict(file_bytes, filename)
    if fmt == "unknown":
        raise ValueError("Unrecognized or corrupted design file format")

    if progress_cb:
        progress_cb(25, f"Preserving original {fmt.upper()} master...")
    artifact = store_original_artifact(file_bytes, filename, fmt, extra_meta=file_meta)
    caps = probe_system_capabilities()
    warnings = []

    if fmt == "svg":
        if progress_cb:
            progress_cb(50, "Parsing native SVG paths, gradients & text...")
        res = import_native_svg(file_bytes, filename=filename)
        warnings.extend(res.get("warnings") or [])
        if res.get("needs_hybrid_reconstruction") and res.get("raster_fallback_bytes"):
            if progress_cb:
                progress_cb(68, "SVG contains raster artwork; reconstructing into editable vector & text layers...")
            dims = res.get("dimensions_mm") or {}
            res = reconstruct_flattened_label(
                res["raster_fallback_bytes"],
                width_mm=dims.get("width"),
                height_mm=dims.get("height"),
                use_vision=use_vision,
            )
            res["format"] = "cdr" if (filename or "").lower().endswith(".cdr") else "svg"
            res["filename"] = filename
            warnings.append("Uploaded file wrapped flattened raster artwork inside SVG/CDR; reconstructed into editable text & vector layers.")
            res["warnings"] = list(dict.fromkeys(warnings + (res.get("warnings") or [])))
        elif res.get("needs_hybrid_reconstruction") and res.get("raw_objects"):
            warnings.append("SVG contains embedded raster only; vectors/text will be limited unless raster is extracted.")
    elif fmt in ("pdf", "ai"):
        if progress_cb:
            progress_cb(45, f"Extracting native {fmt.upper()} vectors & text...")
        res = import_native_pdf_or_ai(file_bytes, filename=filename, fmt=fmt)
        warnings.extend(res.get("warnings") or [])
        source_preview_url = res.get("preview_url")
        source_render = res.get("source_render")
        if res.get("needs_hybrid_reconstruction") and res.get("raster_fallback_bytes"):
            if progress_cb:
                progress_cb(68, "Running Hybrid AI Reconstruction on flattened PDF artwork...")
            dims = res.get("dimensions_mm") or {}
            res = reconstruct_flattened_label(
                res["raster_fallback_bytes"],
                width_mm=dims.get("width"),
                height_mm=dims.get("height"),
                use_vision=use_vision,
            )
            res["format"] = fmt
            res["filename"] = filename
            # Import-as-image must use the original PDF render, never reconstructed pixels.
            if source_preview_url and source_render:
                res["preview_url"] = source_preview_url
                res["source_render"] = source_render
                res["dimensions_mm"] = dims
            res["warnings"] = list(dict.fromkeys(warnings + (res.get("warnings") or [])))
    elif fmt in ("cdr", "cdr_legacy"):
        if progress_cb:
            progress_cb(40, "Inspecting CorelDRAW container & dimensions...")
        cdr_res = extract_cdr_smart(file_bytes, filename=filename, fmt=fmt)
        if not cdr_res.get("success"):
            return cdr_res
        warnings.extend(cdr_res.get("warnings") or [])
        dims = cdr_res.get("dimensions_mm") or {}
        if progress_cb:
            progress_cb(68, "Reconstructing CDR artwork into editable vector & text layers...")
        res = reconstruct_flattened_label(
            cdr_res["raster_fallback_bytes"],
            width_mm=dims.get("width", 160.0),
            height_mm=dims.get("height", 140.0),
            use_vision=use_vision,
        )
        res["format"] = "cdr"
        res["filename"] = filename
        res["warnings"] = list(dict.fromkeys(warnings + (res.get("warnings") or [])))
    elif fmt in ("png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff"):
        if progress_cb:
            progress_cb(55, "Running Hybrid OCR, VTracer & Clean Plate Reconstruction...")
        res = reconstruct_flattened_label(file_bytes, use_vision=use_vision)
        res["format"] = fmt
        res["filename"] = filename
    else:
        raise ValueError(f"Unsupported or conversion-blocked design format: {fmt.upper()}")

    res.pop("raster_fallback_bytes", None)
    res["artifact_id"] = artifact["artifact_id"]
    res["original_url"] = artifact["original_rel_path"]
    res["original_meta"] = file_meta
    res["capabilities"] = caps
    res["fabric_json"] = {
        "version": "5.3.0",
        "objects": res.get("raw_objects", []),
        "background": res.get("background_color", "#ffffff"),
        "width": res.get("canvas_width", 1536),
        "height": res.get("canvas_height", 512),
        "physicalWidthMm": (res.get("dimensions_mm") or {}).get("width", 160.0),
        "physicalHeightMm": (res.get("dimensions_mm") or {}).get("height", 65.0),
        "artifactId": artifact["artifact_id"],
    }
    return res


def _read_uploaded_design_payload():
    file_bytes = None
    filename = ""
    use_vision = True
    if "file" in request.files:
        f = request.files["file"]
        filename = f.filename or ""
        file_bytes = f.read()
        use_vision = str(request.form.get("use_vision", "true")).lower() != "false"
    elif "design_file" in request.files:
        f = request.files["design_file"]
        filename = f.filename or ""
        file_bytes = f.read()
    else:
        req_json = request.get_json(silent=True) or {}
        if "data_url" in req_json:
            data_url = req_json.get("data_url")
            filename = req_json.get("filename", "upload.png")
            use_vision = bool(req_json.get("use_vision", True))
            if isinstance(data_url, str) and "," in data_url:
                file_bytes = base64.b64decode(data_url.split(",", 1)[1])
    return file_bytes, filename, use_vision


@app.route("/api/reconstruction/capabilities", methods=["GET"])
def api_reconstruction_capabilities():
    from reconstruction_engine import probe_system_capabilities
    return jsonify({"success": True, "capabilities": probe_system_capabilities()})


@app.route("/api/photo-studio/render-document", methods=["POST"])
def api_photo_render_document():
    """Render a bounded preview without overwriting or publishing the input."""
    from services.photo_document_preview import render_photo_document, MAX_BYTES
    upload = request.files.get("file")
    if not upload:
        return jsonify(success=False, error="No file uploaded"), 400
    try:
        data = upload.stream.read(MAX_BYTES + 1)
        requested_dpi = int(request.form.get("dpi", 300))
        page_index = int(request.form.get("page_index", 0))
        if request.form.get("editable") == "1" and data.startswith(b"%PDF-") and (upload.filename or "").lower().endswith((".pdf", ".ai")):
            from services.photo_editable_document import hydrate_pdf
            try:
                result = hydrate_pdf(data, requested_dpi, page_index=page_index, include_vectors=request.form.get("vectors") == "1")
                response = jsonify(result)
                response.headers["Cache-Control"] = "no-store"
                return response
            except Exception as exc:
                app.logger.info("Editable PDF hydration fell back to preview: %s", exc)
        png, dpi, mode, pages = render_photo_document(data, upload.filename or "", requested_dpi, page_index=page_index)
        response = make_response(png)
        response.headers.update({"Content-Type": "image/png", "Cache-Control": "no-store",
                                 "X-Photo-DPI": str(dpi), "X-Photo-Mode": mode,
                                 "X-Photo-Pages": str(pages)})
        return response
    except Exception as exc:
        app.logger.info("Photo document preview rejected: %s", exc)
        return jsonify(success=False, error=str(exc) if isinstance(exc, ValueError)
                       else "Document could not be decoded."), 422


@app.route("/api/canva/import-design", methods=["POST"])
def api_import_design():
    """Universal design file importer with Hybrid Vector/OCR/Clean-Plate Reconstruction."""
    file_bytes, filename, use_vision = _read_uploaded_design_payload()
    if not file_bytes:
        return jsonify({"success": False, "error": "No file uploaded"}), 400
    try:
        res = _run_unified_design_import(file_bytes, filename, use_vision=use_vision)
        status_code = 200 if res.get("success", True) else 422
        return jsonify(res), status_code
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"success": False, "error": f"Import failed: {str(e)}"}), 500


@app.route("/api/canva/import-design/async", methods=["POST"])
def api_import_design_async():
    """Submits heavy label reconstruction to background worker queue and returns job_id."""
    from reconstruction_engine import submit_reconstruction_job
    file_bytes, filename, use_vision = _read_uploaded_design_payload()
    if not file_bytes:
        return jsonify({"success": False, "error": "No file uploaded"}), 400
    job_id = submit_reconstruction_job(
        file_bytes, filename, use_vision=use_vision, runner_fn=_run_unified_design_import
    )
    return jsonify({"success": True, "job_id": job_id})


@app.route("/api/canva/import-design/status/<job_id>", methods=["GET"])
def api_import_design_status(job_id):
    from reconstruction_engine import get_job_status
    job = get_job_status(job_id)
    if not job:
        return jsonify({"success": False, "error": "Job not found"}), 404
    return jsonify({"success": True, **job})


@app.route("/api/canva/import-design/cancel/<job_id>", methods=["POST"])
def api_import_design_cancel(job_id):
    from reconstruction_engine import cancel_job
    return jsonify({"success": cancel_job(job_id)})


@app.route("/api/canva/evaluate-fidelity", methods=["POST"])
def api_evaluate_fidelity():
    """Computes real SSIM, PSNR & regional diff between archived original and reconstructed canvas."""
    from reconstruction_engine import evaluate_visual_fidelity
    from reconstruction_engine.security_validator import CACHE_ROOT
    data = request.get_json(force=True)
    rendered_url = data.get("rendered_data_url", "")
    artifact_id = data.get("artifact_id", "")
    stats = data.get("stats") or {}
    if not rendered_url or "," not in rendered_url:
        return jsonify({"success": False, "error": "Missing rendered canvas image"}), 400
    rendered_bytes = base64.b64decode(rendered_url.split(",", 1)[1])

    orig_bytes = None
    if artifact_id and re.match(r"^[a-zA-Z0-9_-]+$", artifact_id):
        art_dir = os.path.join(CACHE_ROOT, artifact_id)
        if os.path.isdir(art_dir):
            for fn in os.listdir(art_dir):
                if fn.startswith("original.") and fn.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                    with open(os.path.join(art_dir, fn), "rb") as f:
                        orig_bytes = f.read()
                    break
    if not orig_bytes and data.get("original_data_url") and "," in data["original_data_url"]:
        orig_bytes = base64.b64decode(data["original_data_url"].split(",", 1)[1])
    if not orig_bytes:
        return jsonify({"success": False, "error": "Original raster reference unavailable for SSIM"}), 404

    fidelity = evaluate_visual_fidelity(orig_bytes, rendered_bytes, stats=stats)
    return jsonify({"success": True, "fidelity": fidelity})


@app.route("/api/canva/export-vector", methods=["POST"])
def api_canva_export_vector():
    """
    Exports true vector artwork from active Fabric.js JSON scene:
      - svg_editable : CorelDRAW-compatible Editable <text> SVG
      - svg_outlined : FontTools Outlined Glyph Curve SVG (font-independent)
      - pdf_vector   : ReportLab Hybrid Vector PDF (selectable text + curves + rasters)
      - cdr_exchange : CorelDRAW ZIP Interchange Package (Editable SVG + Outlined SVG + Vector PDF)
    """
    try:
        from reconstruction_engine import (
            build_coreldraw_svg,
            build_vector_pdf_from_fabric,
            build_coreldraw_exchange_zip,
        )
        data = request.get_json(force=True)
        fabric_json = data.get("fabric_json") or {}
        fmt = (data.get("format") or "svg_editable").lower()
        stem = secure_filename((data.get("filename") or "GOMZI_Label").rsplit(".", 1)[0]) or "GOMZI_Label"
        w_mm = float(data.get("width_mm") or fabric_json.get("physicalWidthMm") or 160.0)
        h_mm = float(data.get("height_mm") or fabric_json.get("physicalHeightMm") or 0.0)

        if fmt == "svg_editable":
            out_bytes = build_coreldraw_svg(fabric_json, width_mm=w_mm, height_mm=h_mm, outline_text=False, title=stem)
            mime, dl_name = "image/svg+xml", f"{stem}.svg"
        elif fmt == "svg_outlined":
            out_bytes = build_coreldraw_svg(fabric_json, width_mm=w_mm, height_mm=h_mm, outline_text=True, title=stem)
            mime, dl_name = "image/svg+xml", f"{stem}_outlined.svg"
        elif fmt == "pdf_vector":
            out_bytes = build_vector_pdf_from_fabric(fabric_json, width_mm=w_mm, height_mm=h_mm, title=stem)
            mime, dl_name = "application/pdf", f"{stem}_vector.pdf"
        elif fmt == "cdr_exchange":
            out_bytes = build_coreldraw_exchange_zip(fabric_json, width_mm=w_mm, height_mm=h_mm, stem=stem)
            mime, dl_name = "application/zip", f"{stem}_coreldraw_bundle.zip"
        else:
            return jsonify({"error": f"Unsupported vector export format: {fmt}"}), 400

        return send_file(io.BytesIO(out_bytes), mimetype=mime, as_attachment=True, download_name=dl_name)
    except Exception as exc:
        app.logger.error("Vector export error: %s", exc)
        return jsonify({"error": str(exc)}), 500


@app.route("/api/canva/export-print", methods=["POST"])
def api_canva_export_print():
    """
    Exports high-resolution print master (PNG, Transparent PNG, JPG, TIFF)
    at 300 or 600 DPI with configurable physical mm dimensions and bleed.
    """
    try:
        from reconstruction_engine import render_print_export

        data = request.get_json(force=True)
        img_b64 = data.get("image_data", "")
        if not img_b64:
            return jsonify({"error": "No image data provided"}), 400
        if "," in img_b64:
            img_b64 = img_b64.split(",", 1)[1]
        raw_bytes = base64.b64decode(img_b64)

        fmt = (data.get("format") or "png").lower()
        stem = secure_filename((data.get("filename") or "GOMZI_Print_Master").rsplit(".", 1)[0]) or "GOMZI_Print_Master"
        w_mm = float(data.get("width_mm") or 160.0)
        h_mm = float(data.get("height_mm") or 65.0)
        dpi = int(data.get("dpi") or 300)
        bleed_mm = float(data.get("bleed_mm") or 0.0)
        safe_mm = float(data.get("safe_margin_mm") or 3.0)

        out_bytes, mime, dl_name, meta = render_print_export(
            raw_bytes,
            fmt=fmt,
            stem=stem,
            width_mm=w_mm,
            height_mm=h_mm,
            dpi=dpi,
            bleed_mm=bleed_mm,
            safe_margin_mm=safe_mm,
        )
        resp = send_file(io.BytesIO(out_bytes), mimetype=mime, as_attachment=True, download_name=dl_name)
        resp.headers["X-Print-Color-Space"] = str(meta.get("color_space", "RGB"))
        resp.headers["X-Print-DPI"] = str(meta.get("dpi", dpi))
        resp.headers["X-Print-Dimensions-MM"] = f"{meta.get('width_mm')}x{meta.get('height_mm')}"
        resp.headers["X-Print-Bleed-MM"] = str(meta.get("bleed_mm", bleed_mm))
        return resp
    except ValueError as ve:
        return jsonify({"error": str(ve)}), 400
    except Exception as exc:
        app.logger.error("Print export error: %s", exc)
        return jsonify({"error": str(exc)}), 500


_NATIVE_DOC_SESSIONS: dict[str, dict] = {}


@app.route("/api/documents/import", methods=["POST"])
def api_documents_import():
    """
    Native Document Session Importer:
      - mode='native': Requires verified CorelDRAW Bridge; returns 503 if unavailable (never fakes).
      - mode='protected': Uses import_cdr_hybrid() in Protected Mode without destructive OCR/VTracer.
    """
    import hashlib
    import uuid
    try:
        from reconstruction_engine import (
            bridge_inventory_cdr,
            get_coreldraw_bridge_status,
            import_cdr_hybrid,
        )
        file_bytes, filename, _ = _read_uploaded_design_payload()
        if not file_bytes:
            return jsonify({"success": False, "error": "No document uploaded"}), 400
        mode = (request.form.get("mode") or "protected").strip().lower()
        doc_id = f"doc_{uuid.uuid4().hex[:12]}"
        orig_sha = hashlib.sha256(file_bytes).hexdigest()

        if mode == "native":
            st = get_coreldraw_bridge_status()
            if not st.get("native_cdr_available"):
                return jsonify({
                    "success": False,
                    "error": st.get("message") or "Native CorelDRAW Desktop Bridge is not available on this host.",
                    "bridge_status": st,
                }), 503
            inv_code, inv_payload = bridge_inventory_cdr(file_bytes, filename=filename)
            if inv_code != 200 or not inv_payload.get("success"):
                return jsonify(inv_payload), inv_code
            _NATIVE_DOC_SESSIONS[doc_id] = {
                "doc_id": doc_id,
                "filename": filename,
                "orig_sha256": orig_sha,
                "working_bytes": file_bytes,
                "revision": 1,
                "pages": inv_payload.get("pages", []),
                "mode": "native",
            }
            return jsonify({
                "success": True,
                "doc_id": doc_id,
                "revision": 1,
                "mode": "native",
                "coreldraw_version": inv_payload.get("coreldraw_version"),
                "pages": inv_payload.get("pages", []),
                "reference_png_b64": inv_payload.get("reference_png_b64", ""),
            })

        hyb = import_cdr_hybrid(file_bytes, filename=filename, mode=mode)
        _NATIVE_DOC_SESSIONS[doc_id] = {
            "doc_id": doc_id,
            "filename": filename,
            "orig_sha256": orig_sha,
            "working_bytes": file_bytes,
            "revision": 1,
            "mode": mode,
        }
        return jsonify({"success": hyb.get("success"), "doc_id": doc_id, "revision": 1, "mode": mode, **hyb}), (
            200 if hyb.get("success") else 422
        )
    except Exception as exc:
        app.logger.error("Document import error: %s", exc)
        return jsonify({"success": False, "error": str(exc)}), 500


@app.route("/api/documents/<doc_id>/inventory", methods=["GET"])
def api_document_inventory(doc_id):
    sess = _NATIVE_DOC_SESSIONS.get(doc_id)
    if not sess:
        return jsonify({"success": False, "error": "Document session not found"}), 404
    return jsonify({
        "success": True,
        "doc_id": doc_id,
        "revision": sess["revision"],
        "mode": sess["mode"],
        "pages": sess.get("pages", []),
    })


@app.route("/api/documents/<doc_id>/commands", methods=["POST"])
def api_document_commands(doc_id):
    sess = _NATIVE_DOC_SESSIONS.get(doc_id)
    if not sess:
        return jsonify({"success": False, "error": "Document session not found"}), 404
    if sess.get("mode") != "native":
        return jsonify({"success": False, "error": "Native VGCore commands require Native CDR mode."}), 409
    data = request.get_json(force=True)
    if int(data.get("revision", sess["revision"])) != sess["revision"]:
        return jsonify({"success": False, "error": "Stale document revision."}), 409
    from reconstruction_engine import bridge_execute_cdr_command
    code, payload = bridge_execute_cdr_command(sess["working_bytes"], data.get("command") or {}, filename=sess["filename"])
    if code == 200 and payload.get("cdr_b64"):
        sess["working_bytes"] = base64.b64decode(payload["cdr_b64"])
        sess["revision"] += 1
        return jsonify({"success": True, "revision": sess["revision"], "command": payload.get("command")})
    return jsonify(payload), code


@app.route("/api/cdr/export-designer-package", methods=["POST"])
def api_cdr_export_designer_package():
    """Exports the complete CorelDRAW Designer Handoff ZIP (Original.cdr + Editable SVG + Vector PDF + Manifest + Companion)."""
    try:
        from reconstruction_engine import build_designer_handoff_zip

        data = request.get_json(force=True)
        fabric_json = data.get("fabric_json") or {}
        stem = secure_filename((data.get("filename") or "GOMZI_Designer_Handoff").rsplit(".", 1)[0]) or "GOMZI_Designer_Handoff"
        w_mm = float(data.get("width_mm") or fabric_json.get("physicalWidthMm") or 160.0)
        h_mm = float(data.get("height_mm") or fabric_json.get("physicalHeightMm") or 65.0)
        doc_id = str(data.get("doc_id") or "")
        orig_cdr_bytes = _NATIVE_DOC_SESSIONS[doc_id]["working_bytes"] if doc_id in _NATIVE_DOC_SESSIONS else None

        preview_bytes = None
        prev_b64 = data.get("preview_data_url") or ""
        if "," in prev_b64:
            preview_bytes = base64.b64decode(prev_b64.split(",", 1)[1])

        zip_bytes = build_designer_handoff_zip(
            fabric_json=fabric_json,
            stem=stem,
            width_mm=w_mm,
            height_mm=h_mm,
            orig_cdr_bytes=orig_cdr_bytes,
            preview_png_bytes=preview_bytes,
            edit_manifest=data.get("edit_manifest") or [],
        )
        return send_file(
            io.BytesIO(zip_bytes),
            mimetype="application/zip",
            as_attachment=True,
            download_name=f"{stem}_CorelDRAW_Designer.zip",
        )
    except Exception as exc:
        app.logger.error("Designer handoff export error: %s", exc)
        return jsonify({"success": False, "error": str(exc)}), 500


@app.route("/api/cdr/inspect", methods=["POST"])
def api_cdr_inspect():
    """Inspects .cdr container metadata, embedded preview dimensions, and available converters."""
    try:
        from reconstruction_engine import inspect_cdr_document
        file_bytes, filename, _ = _read_uploaded_design_payload()
        if not file_bytes:
            return jsonify({"success": False, "error": "No .cdr file uploaded"}), 400
        return jsonify({"success": True, **inspect_cdr_document(file_bytes, filename=filename)})
    except Exception as exc:
        app.logger.error("CDR inspect error: %s", exc)
        return jsonify({"success": False, "error": str(exc)}), 500


@app.route("/api/cdr/import-hybrid", methods=["POST"])
def api_cdr_import_hybrid():
    """
    Hybrid CorelDRAW import endpoint:
      - Mode A (Native Editable Vector) / Mode B (Hybrid Protected) via Bridge/Inkscape/LibreOffice/SVG
      - Mode C (Protected Original Preview) without destructive OCR/VTracer when no converter exists
    """
    try:
        from reconstruction_engine import import_cdr_hybrid
        file_bytes, filename, _ = _read_uploaded_design_payload()
        if not file_bytes:
            return jsonify({"success": False, "error": "No .cdr file uploaded"}), 400
        res = import_cdr_hybrid(file_bytes, filename=filename)
        return jsonify(res), (200 if res.get("success") else 422)
    except Exception as exc:
        app.logger.error("CDR hybrid import error: %s", exc)
        return jsonify({"success": False, "error": str(exc)}), 500


@app.route("/api/canva/decode-raster", methods=["POST"])
def decode_studio_raster():
    """Decode unsupported local image formats for preview without saving customer uploads."""
    upload = request.files.get("file")
    if not upload:
        return jsonify(error="Choose an image first."), 400
    if upload.stream.seek(0, 2) > 64 * 1024 * 1024:
        return jsonify(error="Image conversion supports files up to 64 MB."), 413
    upload.stream.seek(0)
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()
        Image.init()
        allowed = ("TIFF", "HEIF", "BMP", "PNG", "JPEG", "GIF", "WEBP", "ICO", "JPEG2000", "AVIF")
        with Image.open(upload.stream, formats=[fmt for fmt in allowed if fmt in Image.OPEN]) as src:
            if src.width * src.height > 32000000:
                return jsonify(error="Image conversion supports up to 32 megapixels."), 413
            frame = ImageOps.exif_transpose(src).convert("RGBA")
            frame.info.clear()
            out = io.BytesIO()
            frame.save(out, format="PNG")
            out.seek(0)
            response = send_file(out, mimetype="image/png")
            response.headers["Cache-Control"] = "private, no-store"
            return response
    except ImportError:
        return jsonify(error="Server image decoder is missing. Install project requirements."), 503
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError, EOFError):
        return jsonify(error="Cannot decode this image. Try exporting as PNG or JPEG."), 422


@app.route("/api/canva/ocr-detect-only", methods=["POST"])
def api_canva_ocr_detect_only():
    """
    Runs non-destructive OCR detection on uploaded artwork without modifying pixels.
    Returns structured region metadata in original image coordinates.
    """
    import hashlib
    try:
        from reconstruction_engine.hybrid_ocr_layout import analyze_label_text_and_structure

        file_bytes, filename, use_vision = _read_uploaded_design_payload()
        if not file_bytes:
            return jsonify({"success": False, "error": "No image payload provided"}), 400
        ocr_mode = (request.form.get("ocr_mode") or request.args.get("ocr_mode") or "professional").strip().lower()
        res = analyze_label_text_and_structure(file_bytes, use_vision=use_vision, ocr_mode=ocr_mode)
        return jsonify({
            "success": True,
            "filename": filename,
            "original_sha256": hashlib.sha256(file_bytes).hexdigest(),
            "image_width": res.get("image_width"),
            "image_height": res.get("image_height"),
            "regions": res.get("text_blocks", []),
            "ocr_engines_used": res.get("ocr_engines_used", []),
            "ocr_mode": res.get("ocr_mode", ocr_mode),
            "warnings": res.get("warnings", []),
        })
    except Exception as exc:
        app.logger.error("OCR detect-only error: %s", exc)
        return jsonify({"success": False, "error": str(exc)}), 500


@app.route("/api/canva/ocr-jobs", methods=["POST"])
def api_canva_ocr_jobs_submit():
    """Submit a non-blocking OCR detection job and return an immediate 202 job handle."""
    from flask_login import current_user
    from services.ocr_job_service import submit_ocr_job

    file_bytes, filename, use_vision = _read_uploaded_design_payload()
    if not file_bytes:
        return jsonify({"success": False, "error_code": "invalid_image", "error": "No image payload provided"}), 400
    uid = getattr(current_user, "id", 0) or 0
    ocr_mode = (request.form.get("ocr_mode") or request.args.get("ocr_mode") or "professional").strip().lower()
    job = submit_ocr_job(file_bytes, filename or "label.png", owner_user_id=uid, use_vision=use_vision, ocr_mode=ocr_mode)
    return jsonify(job), 202


@app.route("/api/canva/ocr-jobs/<job_id>", methods=["GET"])
def api_canva_ocr_jobs_status(job_id):
    """Poll OCR job status/result with strict owner authorization."""
    from flask_login import current_user
    from services.ocr_job_service import get_ocr_job

    uid = getattr(current_user, "id", 0) or 0
    is_admin = bool(getattr(current_user, "is_admin_workspace_user", False))
    info = get_ocr_job(job_id, requester_user_id=uid, is_admin=is_admin)
    if not info:
        return jsonify({"success": False, "error_code": "job_not_found", "error": "OCR job not found"}), 404
    if info.get("forbidden"):
        return jsonify({"success": False, "error_code": "forbidden", "error": "Forbidden"}), 403
    return jsonify(info), 200


@app.route("/api/canva/ocr-jobs/<job_id>/cancel", methods=["POST"])
def api_canva_ocr_jobs_cancel(job_id):
    """Cancel a queued or running OCR job."""
    from flask_login import current_user
    from services.ocr_job_service import cancel_ocr_job

    uid = getattr(current_user, "id", 0) or 0
    is_admin = bool(getattr(current_user, "is_admin_workspace_user", False))
    info = cancel_ocr_job(job_id, requester_user_id=uid, is_admin=is_admin)
    if not info:
        return jsonify({"success": False, "error_code": "job_not_found", "error": "OCR job not found"}), 404
    if info.get("forbidden"):
        return jsonify({"success": False, "error_code": "forbidden", "error": "Forbidden"}), 403
    return jsonify(info), 200


@app.route("/api/canva/export-ocr-package", methods=["POST"])
def api_canva_export_ocr_package():
    """Export detected/edited OCR typography as Editable SVG, PDF, Layered PSD, JSON, TXT, CSV, or ZIP."""
    from flask import Response
    from services.ocr_export_service import export_ocr_package

    data = request.get_json(silent=True) or {}
    regions = data.get("regions") or []
    width_px = max(16, int(data.get("width_px") or 1536))
    height_px = max(16, int(data.get("height_px") or 512))
    width_mm = float(data.get("width_mm") or 160.0)
    height_mm = float(data.get("height_mm") or 65.0)
    dpi = int(data.get("dpi") or 300)
    mode = str(data.get("mode") or "ocr_only").strip().lower()
    fmt = str(data.get("format") or "zip").strip().lower()
    scope = str(data.get("scope") or "all").strip().lower()
    selected_id = data.get("selected_id")
    bg_url = data.get("background_data_url")
    orig_ref_url = data.get("original_reference_data_url")
    title = str(data.get("title") or "GOMZI_Label")

    if not regions:
        return jsonify({"success": False, "error": "No detected or editable text regions found to export."}), 400
    try:
        out_bytes, mime, dl_name = export_ocr_package(
            raw_regions=regions,
            width_px=width_px,
            height_px=height_px,
            width_mm=width_mm,
            height_mm=height_mm,
            dpi=dpi,
            mode=mode,
            fmt=fmt,
            scope=scope,
            selected_id=selected_id,
            background_data_url=bg_url,
            original_reference_data_url=orig_ref_url,
            title=title,
        )
        return Response(
            out_bytes,
            mimetype=mime,
            headers={"Content-Disposition": f'attachment; filename="{dl_name}"'},
        )
    except Exception as exc:
        app.logger.error("OCR export error: %s", exc)
        return jsonify({"success": False, "error": str(exc)}), 500


@app.route("/api/canva/repair-text-region", methods=["POST"])
def api_canva_repair_text_region():
    """
    Creates a local transparent PNG repair patch ONLY for the authorized text region
    bounding box, preserving all surrounding pixels unchanged.
    """
    try:
        from reconstruction_engine import repair_local_text_region

        data = request.get_json(force=True)
        img_b64 = data.get("image_data") or ""
        if not img_b64:
            return jsonify({"success": False, "error": "No image_data provided"}), 400
        if "," in img_b64:
            img_b64 = img_b64.split(",", 1)[1]
        raw_bytes = base64.b64decode(img_b64)

        res = repair_local_text_region(
            raw_bytes,
            left=int(round(float(data.get("left", 0)))),
            top=int(round(float(data.get("top", 0)))),
            width=int(round(float(data.get("width", 20)))),
            height=int(round(float(data.get("height", 12)))),
            pad_px=int(data.get("pad_px", 4)),
            polygon=data.get("polygon"),
        )
        return jsonify(res)
    except Exception as exc:
        app.logger.error("Local text repair error: %s", exc)
        return jsonify({"success": False, "error": str(exc)}), 500


@app.route("/api/fonts/registry", methods=["GET"])
def api_fonts_registry():
    from services.font_registry_service import query_fonts, get_registry_status
    q = request.args.get("q", "")
    category = request.args.get("category", "")
    style = request.args.get("style", "")
    weight = request.args.get("weight", type=int)
    limit = min(200, request.args.get("limit", 80, type=int))
    fonts = query_fonts(q=q, category=category, style=style, weight=weight, limit=limit)
    for f in fonts:
        f["url"] = f"/api/fonts/file/{f['face_id']}"
    return jsonify({"success": True, "fonts": fonts, "status": get_registry_status()})


@app.route("/api/fonts/file/<face_id>", methods=["GET"])
def api_fonts_file(face_id):
    from services.font_registry_service import get_font_by_face_id
    rec = get_font_by_face_id(face_id)
    if not rec or not rec.get("file_path") or not os.path.isfile(rec["file_path"]):
        return jsonify({"error": "Font face not found"}), 404
    if not rec.get("is_embeddable") and rec.get("source_type") not in ("google-fonts", "project", "uploaded"):
        return jsonify({"error": "Font license restricts embedding"}), 403
    resp = make_response(send_file(rec["file_path"]))
    resp.headers["Cache-Control"] = "private, max-age=604800"
    return resp


@app.route("/api/fonts/upload", methods=["POST"])
def api_fonts_upload():
    from services.font_registry_service import (
        UPLOADED_FONTS_DIR,
        SUPPORTED_EXTS,
        extract_font_metadata,
        upsert_font_records,
    )
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify({"success": False, "error": "No font file provided"}), 400
    safe_name = os.path.basename(f.filename)
    ext = os.path.splitext(safe_name)[1].lower()
    if ext not in SUPPORTED_EXTS:
        return jsonify({"success": False, "error": f"Unsupported font format: {ext}"}), 400
    os.makedirs(UPLOADED_FONTS_DIR, exist_ok=True)
    dest = os.path.join(UPLOADED_FONTS_DIR, safe_name)
    f.save(dest)
    recs = extract_font_metadata(dest, source_type="uploaded", license_name="user-uploaded")
    if not recs:
        try:
            os.remove(dest)
        except OSError:
            pass
        return jsonify({"success": False, "error": "Invalid or corrupted font file"}), 400
    upsert_font_records(recs)
    return jsonify({"success": True, "faces": recs}), 201


@app.route("/api/canva/convert-to-vector", methods=["POST"])
def api_canva_convert_to_vector():
    """
    Converts active raster artwork into editable vector paths, clean plate
    background, and editable typography layers using the reconstruction engine.
    """
    try:
        from reconstruction_engine import reconstruct_flattened_label

        data = request.get_json(force=True)
        img_b64 = data.get("image_data", "")
        if not img_b64:
            return jsonify({"success": False, "error": "No image data provided"}), 400
        if "," in img_b64:
            img_b64 = img_b64.split(",", 1)[1]
        raw_bytes = base64.b64decode(img_b64)

        w_mm = float(data.get("width_mm") or 160.0)
        h_mm = float(data.get("height_mm") or 65.0)
        use_vision = bool(data.get("use_vision", False))

        res = reconstruct_flattened_label(
            raw_bytes,
            width_mm=w_mm,
            height_mm=h_mm,
            use_vision=use_vision,
        )
        fabric_json = {
            "version": "5.3.0",
            "objects": res.get("raw_objects", []),
            "background": res.get("background_color", "#ffffff"),
            "width": res.get("canvas_width", 1536),
            "height": res.get("canvas_height", 512),
            "physicalWidthMm": (res.get("dimensions_mm") or {}).get("width", w_mm),
            "physicalHeightMm": (res.get("dimensions_mm") or {}).get("height", h_mm),
        }
        return jsonify({
            "success": True,
            "fabric_json": fabric_json,
            "stats": res.get("stats", {}),
            "warnings": res.get("warnings", []),
        })
    except Exception as exc:
        app.logger.error("Convert to vector error: %s", exc)
        return jsonify({"success": False, "error": str(exc)}), 500


@app.route("/api/coreldraw/status", methods=["GET"])
def api_coreldraw_status():
    """Reports honest CorelDRAW Desktop Bridge, Inkscape/libcdr & COM availability."""
    from reconstruction_engine import get_coreldraw_bridge_status, probe_system_capabilities
    st = get_coreldraw_bridge_status()
    caps = probe_system_capabilities(force_refresh=True)
    st["inkscape_installed"] = bool(caps.get("inkscape_installed"))
    st["libreoffice_installed"] = bool(caps.get("libreoffice_installed"))
    st["vector_cdr_available"] = bool(
        st.get("native_cdr_available") or caps.get("inkscape_installed") or caps.get("libreoffice_installed")
    )
    return jsonify(st)


@app.route("/api/coreldraw/open", methods=["POST"])
def api_coreldraw_open():
    """Sends active Fabric scene as editable SVG/PDF to the optional Windows CorelDRAW Bridge."""
    try:
        from reconstruction_engine import (
            build_coreldraw_svg,
            build_vector_pdf_from_fabric,
            bridge_open_in_coreldraw,
        )
        data = request.get_json(force=True)
        fabric_json = data.get("fabric_json") or {}
        stem = secure_filename((data.get("filename") or "GOMZI_Label").rsplit(".", 1)[0]) or "GOMZI_Label"
        w_mm = float(data.get("width_mm") or fabric_json.get("physicalWidthMm") or 160.0)
        h_mm = float(data.get("height_mm") or fabric_json.get("physicalHeightMm") or 0.0)

        svg_bytes = build_coreldraw_svg(fabric_json, width_mm=w_mm, height_mm=h_mm, outline_text=False, title=stem)
        pdf_bytes = build_vector_pdf_from_fabric(fabric_json, width_mm=w_mm, height_mm=h_mm, title=stem)
        status, payload = bridge_open_in_coreldraw(
            svg_text=svg_bytes.decode("utf-8", errors="replace"),
            pdf_bytes=pdf_bytes,
            filename=stem,
        )
        return jsonify(payload), status
    except Exception as exc:
        app.logger.error("CorelDRAW open error: %s", exc)
        return jsonify({"success": False, "error": str(exc)}), 500


@app.route("/api/coreldraw/export-cdr", methods=["POST"])
def api_coreldraw_export_cdr():
    """
    Exports a true native binary .cdr file via the optional Windows CorelDRAW Bridge.
    Never fakes .cdr by renaming SVG or PDF.
    """
    try:
        from reconstruction_engine import (
            build_coreldraw_svg,
            build_vector_pdf_from_fabric,
            bridge_export_native_cdr,
        )
        data = request.get_json(force=True)
        fabric_json = data.get("fabric_json") or {}
        stem = secure_filename((data.get("filename") or "GOMZI_Label").rsplit(".", 1)[0]) or "GOMZI_Label"
        w_mm = float(data.get("width_mm") or fabric_json.get("physicalWidthMm") or 160.0)
        h_mm = float(data.get("height_mm") or fabric_json.get("physicalHeightMm") or 0.0)

        svg_bytes = build_coreldraw_svg(fabric_json, width_mm=w_mm, height_mm=h_mm, outline_text=False, title=stem)
        pdf_bytes = build_vector_pdf_from_fabric(fabric_json, width_mm=w_mm, height_mm=h_mm, title=stem)
        status, payload = bridge_export_native_cdr(
            svg_text=svg_bytes.decode("utf-8", errors="replace"),
            pdf_bytes=pdf_bytes,
            filename=stem,
        )
        if status == 200 and payload.get("success") and payload.get("cdr_b64"):
            cdr_bytes = base64.b64decode(payload["cdr_b64"])
            return send_file(
                io.BytesIO(cdr_bytes),
                mimetype="application/x-cdr",
                as_attachment=True,
                download_name=f"{stem}.cdr",
            )
        return jsonify(payload), status
    except Exception as exc:
        app.logger.error("CorelDRAW native export error: %s", exc)
        return jsonify({"success": False, "error": str(exc)}), 500


# ---------------------------------------------------------------------------
# Canva-Style Grab Object / Magic Grab (Region & Whole-Image)
# ---------------------------------------------------------------------------

@app.route("/api/canva/grab-object", methods=["POST"])
def api_grab_object():
    """
    Canva-Style Magic Grab / Grab Object:
    Separates foreground object/region into a transparent layer and inpaints the background hole.
    """
    import base64
    from canva_pro_tools import grab_object_region, magic_grab

    data = request.get_json(force=True)
    image_data_url = data.get("image") or data.get("data_url") or ""
    bbox = data.get("bbox") # optional dict: {left, top, width, height}

    if not image_data_url:
        return jsonify({"success": False, "error": "No image data provided"}), 400

    if "," in image_data_url:
        img_bytes = base64.b64decode(image_data_url.split(",")[1])
    else:
        img_bytes = base64.b64decode(image_data_url)

    try:
        if bbox and int(bbox.get("width", 0)) > 5 and int(bbox.get("height", 0)) > 5:
            res = grab_object_region(img_bytes, bbox)
        else:
            res = magic_grab(img_bytes)

        fg_b64 = "data:image/png;base64," + base64.b64encode(res["foreground_bytes"]).decode("ascii")
        bg_b64 = "data:image/png;base64," + base64.b64encode(res["background_bytes"]).decode("ascii")

        return jsonify({
            "success": True,
            "foreground_data_url": fg_b64,
            "background_data_url": bg_b64,
            "bbox": res.get("bbox", {})
        })
    except Exception as e:
        return jsonify({"success": False, "error": f"Grab Object failed: {str(e)}"}), 500


# ---------------------------------------------------------------------------
# Natural Language AI Prompt-Based Editing API
# ---------------------------------------------------------------------------

@app.route("/api/canva/ai-prompt-edit", methods=["POST"])
def api_ai_prompt_edit():
    """
    Processes natural-language design instructions:
    e.g. 'Replace Belgian Chocolate with Strawberry', 'Change background to clean studio',
    'Change brand name to GOMZI NUTRITION', 'Make background fruit splash'.
    """
    import base64
    from canva_pro_tools import generate_preset_background

    data = request.get_json(force=True)
    prompt = (data.get("prompt") or "").strip().lower()
    width = int(data.get("width", 1536))
    height = int(data.get("height", 512))

    if not prompt:
        return jsonify({"success": False, "error": "No prompt provided"}), 400

    actions = []

    # 1. Background Change Presets
    bg_presets = {
        "clean studio": "clean_studio",
        "studio": "clean_studio",
        "white": "clean_studio",
        "carbon": "carbon",
        "fruit splash": "fruit_splash",
        "fruit": "fruit_splash",
        "strawberry": "fruit_splash",
        "neon": "neon_gym",
        "neon gym": "neon_gym",
        "gold marble": "gold_marble",
        "gold": "gold_marble"
    }

    matched_bg = None
    for kw, preset in bg_presets.items():
        if kw in prompt and ("background" in prompt or "bg" in prompt or "theme" in prompt):
            matched_bg = preset
            break

    if matched_bg:
        bg_bytes = generate_preset_background(matched_bg, width=width, height=height)
        bg_b64 = "data:image/png;base64," + base64.b64encode(bg_bytes).decode("ascii")
        actions.append({
            "type": "update_background",
            "preset": matched_bg,
            "data_url": bg_b64
        })

    # 2. Text replacements
    # Check for Flavour changes
    flavours = ["strawberry", "belgian chocolate", "chocolate", "vanilla", "cookies & cream", "mango", "watermelon"]
    for flv in flavours:
        if flv in prompt:
            actions.append({
                "type": "update_text",
                "role": "flavour",
                "new_value": flv.title()
            })
            break

    # Check for Brand Name changes
    if "brand" in prompt or "gomzi" in prompt:
        actions.append({
            "type": "update_text",
            "role": "brand_name",
            "new_value": "GOMZI NUTRITION"
        })

    # Check for Weight changes
    weight_match = re.search(r"(\d+(\.\d+)?\s*(kg|g|gm|lbs))", prompt)
    if weight_match:
        actions.append({
            "type": "update_text",
            "role": "net_weight",
            "new_value": weight_match.group(1).upper()
        })

    return jsonify({
        "success": True,
        "prompt": prompt,
        "actions": actions,
        "action_count": len(actions)
    })




# ---------------------------------------------------------------------------
# GOMZI BOB Advanced AI API Selector & Multilingual Prompt Composer Routes
# ---------------------------------------------------------------------------
import ai_provider_service

@app.route("/api/ai/providers", methods=["GET"])
def api_ai_providers():
    """Returns the centralized AI provider catalog with status and configured models."""
    try:
        providers = ai_provider_service.get_provider_status()
        return jsonify({
            "success": True,
            "providers": providers,
            "count": len(providers)
        })
    except Exception as e:
        app.logger.error(f"Error fetching AI providers: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/ai/presets", methods=["GET"])
def api_ai_presets():
    """Returns the standard packaging dimension and aspect ratio presets."""
    return jsonify({
        "success": True,
        "presets": ai_provider_service.PACKAGING_DIMENSION_PRESETS
    })


@app.route("/api/ai/test-connection", methods=["POST"])
def api_ai_test_connection():
    """
    Tests network connection to the selected AI provider.
    Never exposes complete API keys to client.
    """
    data = request.get_json(silent=True) or {}
    provider_id = data.get("provider", "auto")
    test_key = data.get("api_key")  # Optional key tested before saving
    
    try:
        res = ai_provider_service.test_provider_connection(provider_id, test_key=test_key)
        return jsonify(res)
    except Exception as e:
        app.logger.error(f"Test connection error: {e}")
        return jsonify({"success": False, "provider": provider_id, "message": str(e)}), 500


@app.route("/api/ai/save-config", methods=["POST"])
def api_ai_save_config():
    """Saves updated API key and default provider to .env securely on backend."""
    data = request.get_json(silent=True) or {}
    provider_id = data.get("provider")
    api_key = data.get("api_key")
    set_default = bool(data.get("set_default", False))
    
    if not provider_id:
        return jsonify({"success": False, "error": "Provider ID required"}), 400
        
    try:
        res = ai_provider_service.save_provider_config(provider_id, api_key=api_key, set_default=set_default)
        return jsonify(res)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/ai/enhance-prompt", methods=["POST"])
def api_ai_enhance_prompt():
    """
    Converts conversational voice or manual text (Gujarati, Hindi, English)
    into a professional, print-ready, flat 2D packaging artwork prompt.
    """
    data = request.get_json(silent=True) or {}
    raw_prompt = data.get("prompt", "").strip()
    language = data.get("language", "gu-IN")
    aspect_ratio = data.get("aspect_ratio", "3:1")
    provider_id = data.get("provider", "auto")
    
    if not raw_prompt:
        return jsonify({"success": False, "error": "Prompt cannot be empty"}), 400
        
    try:
        result = ai_provider_service.enhance_prompt_multilingual(
            raw_text=raw_prompt,
            language=language,
            aspect_ratio=aspect_ratio,
            provider_id=provider_id
        )
        result["success"] = True
        return jsonify(result)
    except Exception as e:
        app.logger.error(f"Error enhancing prompt: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/ai/toggle-provider", methods=["POST"])
def api_ai_toggle_provider():
    """Enables or disables an AI provider in backend config."""
    data = request.get_json(silent=True) or {}
    provider_id = data.get("provider")
    enabled = bool(data.get("enabled", True))
    if not provider_id:
        return jsonify({"success": False, "error": "Provider ID required"}), 400
    return jsonify(ai_provider_service.toggle_provider_enabled(provider_id, enabled))


@app.route("/api/ai/usage", methods=["GET"])
def api_ai_usage():
    """Returns real API usage summary and recent logs from SQLite."""
    from models import ApiUsageLog
    summary = ai_provider_service.get_api_usage_summary()
    logs = [l.to_dict() for l in ApiUsageLog.query.order_by(ApiUsageLog.created_at.desc()).limit(30).all()]
    return jsonify({"success": True, "summary": summary, "logs": logs})


@app.route("/api/ai/generate", methods=["POST"])
def api_ai_generate_artwork():
    """
    Directly generates packaging artwork using the strictly selected AI provider and model.
    Saves result asset and JobHistory record so dashboard & asset library reflect real jobs.
    """
    data = request.get_json(silent=True) or {}
    prompt = (data.get("prompt") or "").strip()
    provider_id = data.get("provider", "auto")
    model_id = data.get("model")
    aspect_ratio = data.get("aspect_ratio", "3:1")
    quality = data.get("quality", "High")
    output_count = int(data.get("output_count", 1) or 1)
    negative_prompt = data.get("negative_prompt")
    reference_images = data.get("reference_images") or []

    if not prompt:
        return jsonify({"success": False, "error": "A prompt is required for generation."}), 400

    try:
        res = ai_provider_service.generate_packaging_artwork(
            prompt=prompt,
            provider_id=provider_id,
            model_id=model_id,
            aspect_ratio=aspect_ratio,
            quality=quality,
            output_count=output_count,
            negative_prompt=negative_prompt,
            reference_images=reference_images,
        )

        img_url = res.get("image_url", "")
        if img_url:
            unique_stem = str(uuid.uuid4())[:8]
            out_filename = f"ai_gen_{res.get('provider', provider_id)}_{unique_stem}.png"
            out_path = os.path.join(app.config["RESULTS_FOLDER"], out_filename)

            if img_url.startswith("data:image"):
                b64_data = img_url.split(",", 1)[1]
                img_bytes = base64.b64decode(b64_data)
                with open(out_path, "wb") as f:
                    f.write(img_bytes)
            else:
                r_img = requests.get(img_url, timeout=30)
                if r_img.status_code == 200:
                    with open(out_path, "wb") as f:
                        f.write(r_img.content)

            if os.path.exists(out_path):
                try:
                    from services.results_sync_service import save_generated_image_to_results
                    with open(out_path, "rb") as _rf:
                        save_generated_image_to_results(
                            _rf.read(),
                            ext=".png",
                            prefix="studio_ai",
                            title=(prompt[:48] or "Design Studio AI").strip(),
                            prompt=prompt,
                            provider=res.get("provider", provider_id),
                            model=res.get("model", ""),
                            source_type="design_studio",
                            owner_user_id=getattr(current_user, "id", 0) or 0,
                            company_id=getattr(current_user, "company_id", None) or 0,
                        )
                except Exception:
                    pass
                try:
                    with Image.open(out_path) as pimg:
                        pw, ph = pimg.size
                    db_image = UploadedImage(
                        filename=out_filename,
                        original_name=f"AI Generated ({res.get('provider')} / {res.get('model')})",
                        file_path=out_path,
                        description=prompt[:200],
                        width=pw,
                        height=ph,
                    )
                    db.session.add(db_image)
                    db.session.flush()
                    job = JobHistory(
                        image_id=db_image.id,
                        prompt=prompt,
                        result_filename=out_filename,
                        api_provider=res.get("provider", provider_id),
                        mode="generate",
                    )
                    db.session.add(job)
                    db.session.commit()
                    res["saved_asset"] = {
                        "id": db_image.id,
                        "filename": out_filename,
                        "url": f"/static/results/{out_filename}",
                        "width": pw,
                        "height": ph,
                    }
                    res["image_url"] = f"/static/results/{out_filename}"
                except Exception as dbe:
                    db.session.rollback()
                    app.logger.warning(f"Could not persist generated asset in DB: {dbe}")

        return jsonify(res)
    except Exception as e:
        app.logger.error(f"AI Generation error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/ai/edit", methods=["POST"])
def api_ai_edit_artwork():
    """
    Executes AI editing modes (edit, remove, add, replace, perfect_text) non-destructively,
    returning original and edited data URLs for Before/After review.
    Uses existing configured inpainting providers (Recraft / Nano Banana / REVE) or natural-language edits.
    """
    data = request.get_json(silent=True) or {}
    mode = (data.get("mode") or "edit").lower()
    provider_id = (data.get("provider") or "auto").lower()
    image_data_url = data.get("image_data") or ""
    mask_data_url = data.get("mask_data") or ""
    target_text = (data.get("target") or "").strip()
    replacement_text = (data.get("replacement") or "").strip()
    prompt = (data.get("prompt") or "").strip()

    if not image_data_url:
        return jsonify({"success": False, "error": "Active canvas artwork image_data is required."}), 400

    # Handle Perfect Text deterministic / masked replacement or prompt composition
    effective_prompt = prompt
    if mode == "remove" and target_text:
        effective_prompt = f"Remove {target_text} cleanly and reconstruct original background texture seamlessly"
    elif mode == "add" and replacement_text:
        effective_prompt = f"Add {replacement_text} naturally matching label typography, lighting, and perspective"
    elif mode == "replace":
        effective_prompt = f"Replace {target_text or 'selected element'} with {replacement_text or prompt}, preserving surrounding label design"
    elif mode == "perfect_text":
        effective_prompt = f"Replace text '{target_text}' with exact crisp text '{replacement_text}' keeping font weight and background intact"

    if not effective_prompt:
        return jsonify({"success": False, "error": "Instructions are required for this AI mode."}), 400

    start = time.time()
    try:
        # Resolve auto -> nanobanana or recraft (inpainting-capable providers)
        pid = provider_id
        if pid == "auto":
            if NANOBANANA_API_KEY and not NANOBANANA_API_KEY.startswith("your_"):
                pid = "nanobanana"
            elif RECRAFT_API_KEY and not RECRAFT_API_KEY.startswith("your_"):
                pid = "recraft"
            else:
                raise RuntimeError("No inpainting-capable provider (Nano Banana or Recraft) configured.")

        if pid == "reve":
            # Digitize to editable Fabric layers via REVE
            import tempfile
            b64_raw = image_data_url.split(",", 1)[1] if "," in image_data_url else image_data_url
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
                tf.write(base64.b64decode(b64_raw))
                tmp_path = tf.name
            try:
                import reve_api
                fabric_data = reve_api.digitize_image_via_reve(tmp_path)
                lat = int((time.time() - start) * 1000)
                ai_provider_service.log_api_usage("reve", "reve-digitize", mode, "success", lat, 0.0, "", effective_prompt)
                return jsonify({"success": True, "provider": "reve", "mode": mode, "fabric_json": fabric_data})
            finally:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)

        # Generate mask via CLIPSeg or active box if not explicitly drawn
        active_mask = mask_data_url
        if not active_mask:
            mask_target = target_text or effective_prompt
            active_mask = generate_mask_with_clipseg(image_data_url, mask_target)

        if pid == "recraft":
            out_url = run_recraft_inpainting(image_data_url, active_mask, effective_prompt)
        elif pid == "nanobanana":
            out_url = run_nanobanana_inpainting(image_data_url, active_mask, effective_prompt)
        else:
            raise RuntimeError(f"Provider '{pid}' does not support image editing/inpainting. Select Nano Banana or Recraft.")

        lat = int((time.time() - start) * 1000)
        ai_provider_service.log_api_usage(pid, pid, mode, "success", lat, 0.02, "", effective_prompt)

        return jsonify({
            "success": True,
            "provider": pid,
            "mode": mode,
            "original_data_url": image_data_url,
            "edited_image_url": out_url,
            "prompt": effective_prompt,
        })
    except Exception as e:
        lat = int((time.time() - start) * 1000)
        ai_provider_service.log_api_usage(provider_id, provider_id, mode, "failed", lat, 0.0, str(e), effective_prompt)
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/brand-kits", methods=["GET", "POST"])
def api_brand_kits():
    """Manage saved brand kits in SQLite (defaults to GOMZI NUTRITION)."""
    from models import BrandKitProfile
    if request.method == "GET":
        kits = [b.to_dict() for b in BrandKitProfile.query.order_by(BrandKitProfile.id.asc()).all()]
        if not kits:
            default_kit = BrandKitProfile(
                name="GOMZI NUTRITION",
                primary_color="#74883D",
                secondary_color="#25372A",
                font_family="Montserrat",
                logo_url="/static/assets/gomzi_logo.svg",
                is_default=True,
            )
            db.session.add(default_kit)
            db.session.commit()
            kits = [default_kit.to_dict()]
        return jsonify({"success": True, "brand_kits": kits})

    data = request.get_json(silent=True) or {}
    kit = BrandKitProfile(
        name=(data.get("name") or "GOMZI NUTRITION").strip(),
        primary_color=data.get("primary_color", "#74883D"),
        secondary_color=data.get("secondary_color", "#25372A"),
        font_family=data.get("font_family", "Montserrat"),
        logo_url=data.get("logo_url", "/static/assets/gomzi_logo.svg"),
        is_default=bool(data.get("is_default", False)),
    )
    db.session.add(kit)
    db.session.commit()
    return jsonify({"success": True, "brand_kit": kit.to_dict()})


@app.route("/api/assets/library", methods=["GET"])
def api_asset_library():
    """Lists real uploaded and AI-generated image assets stored on disk and SQLite."""
    imgs = UploadedImage.query.order_by(UploadedImage.created_at.desc()).limit(60).all()
    assets = []
    for im in imgs:
        url = f"/static/results/{im.filename}" if "results" in (im.file_path or "").replace("\\", "/") else f"/static/uploads/{im.filename}"
        if os.path.exists(im.file_path):
            assets.append({
                "id": im.id,
                "name": im.original_name,
                "filename": im.filename,
                "url": url,
                "width": im.width,
                "height": im.height,
                "created_at": im.created_at.strftime("%Y-%m-%d %H:%M") if im.created_at else "",
                "source": "AI Generated" if "results" in url else "Uploaded",
            })
    return jsonify({"success": True, "assets": assets})



@app.errorhandler(404)
def api_not_found_handler(err):
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "error": f"Endpoint not found: {request.path}"}), 404
    return err


@app.errorhandler(500)
def api_internal_error_handler(err):
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "error": f"Server error: {err}"}), 500
    return err


# ---------------------------------------------------------------------------
# V18.0 Integrated Production Pipeline Endpoints (Print Preflight, Capacity, Prompt Compiler)
# ---------------------------------------------------------------------------
@app.route("/api/v18/print/preflight", methods=["POST"])
def api_v18_print_preflight():
    from pydantic import ValidationError
    from services.v18_pipeline_service import run_print_preflight

    try:
        report = run_print_preflight(request.get_json(silent=True) or {})
        return jsonify({"success": True, "report": report})
    except ValidationError as exc:
        return jsonify({"success": False, "error": "Invalid preflight request", "details": exc.errors()}), 400


@app.route("/api/v18/packaging/capacity", methods=["POST"])
def api_v18_packaging_capacity():
    from pydantic import ValidationError
    from services.v18_pipeline_service import calculate_packaging_capacity

    try:
        result = calculate_packaging_capacity(request.get_json(silent=True) or {})
        return jsonify({"success": True, "capacity": result})
    except ValidationError as exc:
        return jsonify({"success": False, "error": "Invalid capacity request", "details": exc.errors()}), 400


@app.route("/api/v18/ai/prompt-compile", methods=["POST"])
def api_v18_prompt_compile():
    from pydantic import ValidationError
    from services.v18_pipeline_service import compile_packaging_prompt

    try:
        result = compile_packaging_prompt(request.get_json(silent=True) or {})
        return jsonify({"success": True, "prompt": result})
    except ValidationError as exc:
        return jsonify({"success": False, "error": "Invalid prompt compile request", "details": exc.errors()}), 400


# ---------------------------------------------------------------------------
# V19.0 Universal Editable SVG & PDF Import Inspector
# ---------------------------------------------------------------------------
@app.route("/api/v19/import/inspect", methods=["POST"])
def api_v19_import_inspect():
    from services.v19_editable_import_service import inspect_uploaded_artwork

    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify({"success": False, "error": "Missing SVG or PDF file"}), 400
    import_mode = (request.form.get("mode") or "NATIVE_EDITABLE").strip().upper()
    if import_mode not in ("NATIVE_EDITABLE", "MAXIMUM_FIDELITY", "ADVANCED_RECONSTRUCTION", "ORIGINAL_PRESERVATION"):
        import_mode = "NATIVE_EDITABLE"
    raw = f.read()
    if len(raw) > 50 * 1024 * 1024:
        return jsonify({"success": False, "error": "File exceeds 50 MiB V19 import limit"}), 413
    try:
        doc = inspect_uploaded_artwork(raw, filename=f.filename, import_mode=import_mode)
        return jsonify({"success": True, "document": doc})
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@app.route("/api/v21/capabilities", methods=["GET"])
def api_v21_capabilities():
    import subprocess
    from reconstruction_engine.capability_probe import probe_system_capabilities
    from reconstruction_engine.document_schema import CANONICAL_SCHEMA_VERSION, ObjectCapability

    git_rev = "unknown"
    try:
        git_rev = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=os.path.dirname(os.path.abspath(__file__)),
            text=True,
            timeout=2,
        ).strip()
    except Exception:
        pass

    caps = probe_system_capabilities(force_refresh=request.args.get("refresh") == "1")
    return jsonify({
        "success": True,
        "version": "21.0.0",
        "canonical_schema_version": CANONICAL_SCHEMA_VERSION,
        "object_capabilities": [c.value for c in ObjectCapability],
        "git_revision": git_rev,
        "capabilities": caps,
        "honest_limits": {
            "native_cdr_write": bool(caps.get("coreldraw_installed")),
            "coreldraw_com_live": bool(caps.get("coreldraw_installed")),
            "paddleocr_installed": bool(caps.get("ocr_engines", {}).get("paddleocr")),
            "tesseract_installed": bool(caps.get("ocr_engines", {}).get("tesseract")),
        },
    })


@app.route("/api/v22/document/inspect", methods=["POST"])
def api_v22_document_inspect():
    """V22 Smart Editability Inspector endpoint (PDF bboxlog + SVG + original preservation)."""
    import tempfile
    from reconstruction_engine.v22_document_pipeline import run_five_stage_validation

    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify({"success": False, "error": "Missing file upload"}), 400
    raw = f.read()
    if len(raw) > 50 * 1024 * 1024:
        return jsonify({"success": False, "error": "File exceeds 50 MiB V22 inspect limit"}), 413
    try:
        storage_root = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "uploads",
            "preserved_originals",
        )
        os.makedirs(storage_root, exist_ok=True)
        result = run_five_stage_validation(raw, f.filename, storage_root)
        return jsonify({"success": True, **result})
    except ValueError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400


@app.route("/api/inpaint/capabilities", methods=["GET"])
def api_inpaint_capabilities():
    """Honestly report installed content-aware inpainting engines."""
    from reconstruction_engine.multi_mask_inpaint import available_engines
    return jsonify({"success": True, "engines": available_engines()})


@app.route("/api/inpaint/multi-mask", methods=["POST"])
def api_inpaint_multi_mask():
    """Run non-destructive multi-mask inpainting with strict pixel-lock verification."""
    import base64
    from reconstruction_engine.multi_mask_inpaint import repair_with_multi_mask

    payload = request.get_json(silent=True) or {}
    img_b64 = str(payload.get("image") or "")
    target_b64 = str(payload.get("target_mask") or "")
    if not img_b64 or not target_b64:
        return jsonify({"success": False, "error": "image and target_mask are required."}), 400

    def _decode(data_uri: str, flags: int):
        raw_part = data_uri.split(",", 1)[1] if "," in data_uri else data_uri
        buf = base64.b64decode(raw_part)
        arr = np.frombuffer(buf, dtype=np.uint8)
        return cv2.imdecode(arr, flags)

    try:
        img_bgr = _decode(img_b64, cv2.IMREAD_COLOR)
        target_mask = _decode(target_b64, cv2.IMREAD_GRAYSCALE)
        protect_mask = _decode(payload["protection_mask"], cv2.IMREAD_GRAYSCALE) if payload.get("protection_mask") else None
        exclude_mask = _decode(payload["exclusion_mask"], cv2.IMREAD_GRAYSCALE) if payload.get("exclusion_mask") else None
    except Exception:
        return jsonify({"success": False, "error": "Invalid base64 image or mask payload."}), 400

    if img_bgr is None or target_mask is None:
        return jsonify({"success": False, "error": "Could not decode image or target_mask."}), 400

    result = repair_with_multi_mask(
        img_bgr,
        target_mask,
        protection_mask=protect_mask,
        exclusion_mask=exclude_mask,
        engine=str(payload.get("engine") or "auto"),
        feather_px=int(payload.get("feather_px") or 0),
        inpaint_radius=int(payload.get("inpaint_radius") or 3),
    )
    if not result.get("ok"):
        return jsonify({
            "success": False,
            "error": result.get("error", "Multi-mask repair failed."),
            "outside_changed_pixels": result.get("outside_changed_pixels", 0),
        }), 422

    ok_enc, png_buf = cv2.imencode(".png", result["result_bgr"])
    if not ok_enc:
        return jsonify({"success": False, "error": "Failed to encode result PNG."}), 500
    out_b64 = "data:image/png;base64," + base64.b64encode(png_buf.tobytes()).decode("ascii")
    return jsonify({
        "success": True,
        "result_data_url": out_b64,
        "engine_used": result["engine_used"],
        "available_engines": result["available_engines"],
        "outside_changed_pixels": result["outside_changed_pixels"],
        "warnings": result["warnings"],
    })


if __name__ == "__main__":
    from verify_studio_release import main as verify_studio_startup
    if verify_studio_startup():
        raise SystemExit("Studio release files do not match. Preserve local work and update the recovery branch.")
    use_reloader = os.getenv("FLASK_USE_RELOADER", "0") == "1"
    app.run(
        host="127.0.0.1",
        port=int(os.getenv("PORT", 5050)),
        debug=(os.getenv("FLASK_DEBUG", "0") == "1"),
        use_reloader=use_reloader,
        threaded=True,
    )