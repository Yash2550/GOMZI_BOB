"""
GOMZI BOB PRO V18.0 — Integrated Production Pipeline Service
Provides Pydantic-validated, deterministic engines for:
  1. Commercial Print Preflight (dimensions, effective DPI, bleed, raw RGBA buffer, aspect ratio)
  2. Physical Packaging Capacity (bulk density, headspace, scoop displacement, Berlin Packaging reference matching)
  3. Structured Packaging Prompt Compiler (flat-label exclusions, panel config, blank logo preservation)
"""
from __future__ import annotations

from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator


# Verified reference container volumes from Berlin Packaging Sports Nutrition catalogue (ml, dia_mm, height_mm)
SUPPLIER_REFERENCE_CONTAINERS = [
    {"sku": "BP-1000862", "supplier": "Berlin Packaging", "volume_ml": 237, "dia_mm": 73.03, "body_h_mm": 66.33, "type": "HDPE wide-mouth"},
    {"sku": "BP-1000866", "supplier": "Berlin Packaging", "volume_ml": 473, "dia_mm": 93.73, "body_h_mm": 90.17, "type": "HDPE wide-mouth"},
    {"sku": "BP-1015877", "supplier": "Berlin Packaging", "volume_ml": 500, "dia_mm": 91.40, "body_h_mm": 95.80, "type": "HDPE wide-mouth"},
    {"sku": "BP-1000865", "supplier": "Berlin Packaging", "volume_ml": 562, "dia_mm": 93.73, "body_h_mm": 100.33, "type": "HDPE wide-mouth"},
    {"sku": "BP-1000864", "supplier": "Berlin Packaging", "volume_ml": 739, "dia_mm": 93.73, "body_h_mm": 143.26, "type": "HDPE wide-mouth"},
    {"sku": "BP-1000230", "supplier": "Berlin Packaging", "volume_ml": 950, "dia_mm": 93.00, "body_h_mm": 168.60, "type": "HDPE wide-mouth"},
    {"sku": "BP-PET-1000", "supplier": "Berlin Packaging", "volume_ml": 1000, "dia_mm": 120.0, "body_h_mm": 131.87, "type": "PET canister"},
    {"sku": "BP-PET-1500", "supplier": "Berlin Packaging", "volume_ml": 1500, "dia_mm": 120.0, "body_h_mm": 163.10, "type": "PET canister"},
    {"sku": "BP-PET-2000", "supplier": "Berlin Packaging", "volume_ml": 2000, "dia_mm": 117.0, "body_h_mm": 210.50, "type": "PET canister"},
    {"sku": "BP-PET-3000", "supplier": "Berlin Packaging", "volume_ml": 3000, "dia_mm": 147.0, "body_h_mm": 219.0, "type": "PET canister"},
    {"sku": "BP-PET-4000", "supplier": "Berlin Packaging", "volume_ml": 4000, "dia_mm": 157.0, "body_h_mm": 257.60, "type": "PET canister"},
    {"sku": "BP-PET-6000", "supplier": "Berlin Packaging", "volume_ml": 6000, "dia_mm": 181.0, "body_h_mm": 286.50, "type": "PET canister"},
    {"sku": "BP-PET-8000", "supplier": "Berlin Packaging", "volume_ml": 8000, "dia_mm": 195.0, "body_h_mm": 327.0, "type": "PET canister"},
]

# Typical powder bulk density estimates (g/ml) — explicitly marked ESTIMATED unless measured sample supplied
DEFAULT_BULK_DENSITY_G_ML = {
    "creatine": 0.62,
    "preworkout": 0.55,
    "whey": 0.43,
    "whey_protein": 0.43,
    "mass_gainer": 0.48,
    "bcaa": 0.45,
    "eaa": 0.45,
    "glutamine": 0.58,
    "general": 0.48,
}


class PrintPreflightRequest(BaseModel):
    width_mm: float = Field(..., gt=0, le=2000)
    height_mm: float = Field(..., gt=0, le=2000)
    dpi: Literal[150, 300, 600, 1200] = 300
    bleed_mm: float = Field(default=3.0, ge=0, le=25)
    safe_margin_mm: float = Field(default=3.0, ge=0, le=25)
    image_width_px: Optional[int] = Field(default=None, gt=0, le=60000)
    image_height_px: Optional[int] = Field(default=None, gt=0, le=60000)
    icc_profile_embedded: bool = False
    fonts_embedded: bool = True


class PreflightFinding(BaseModel):
    severity: Literal["ERROR", "WARNING", "INFO"]
    rule_id: str
    description: str
    measured_value: str
    required_value: str
    recommended_action: str


class PrintPreflightReport(BaseModel):
    print_ready: bool
    trim_width_mm: float
    trim_height_mm: float
    bleed_width_mm: float
    bleed_height_mm: float
    dpi: int
    required_trim_px: List[int]
    required_bleed_px: List[int]
    raw_rgba_buffer_mib: float
    effective_dpi: Optional[float] = None
    findings: List[PreflightFinding]


def mm_to_px(mm: float, dpi: int) -> int:
    return int(round((float(mm) * float(dpi)) / 25.4))


def run_print_preflight(payload: dict) -> dict:
    req = PrintPreflightRequest.model_validate(payload)
    findings: List[PreflightFinding] = []

    bleed_w_mm = round(req.width_mm + req.bleed_mm * 2.0, 2)
    bleed_h_mm = round(req.height_mm + req.bleed_mm * 2.0, 2)
    req_trim_w_px = mm_to_px(req.width_mm, req.dpi)
    req_trim_h_px = mm_to_px(req.height_mm, req.dpi)
    req_bleed_w_px = mm_to_px(bleed_w_mm, req.dpi)
    req_bleed_h_px = mm_to_px(bleed_h_mm, req.dpi)
    raw_rgba_mib = round((req_bleed_w_px * req_bleed_h_px * 4) / (1024 * 1024), 2)

    if req.bleed_mm < 2.0:
        findings.append(PreflightFinding(
            severity="WARNING",
            rule_id="PRINT_BLEED_LOW",
            description="Bleed margin is below standard 2.0–3.0 mm commercial print allowance.",
            measured_value=f"{req.bleed_mm:.1f} mm",
            required_value=">= 2.0 mm (recommended 3.0 mm)",
            recommended_action="Increase bleed margin to 3.0 mm to prevent white edge slivers after trimming.",
        ))

    if raw_rgba_mib > 256.0:
        findings.append(PreflightFinding(
            severity="WARNING",
            rule_id="PRINT_MEMORY_HIGH",
            description="Single raw RGBA export buffer exceeds 256 MiB.",
            measured_value=f"{raw_rgba_mib:.2f} MiB",
            required_value="<= 256 MiB for single-buffer export",
            recommended_action="Use tiled/streaming export or 300 DPI for large-format artwork.",
        ))

    effective_dpi: Optional[float] = None
    if req.image_width_px is not None and req.image_height_px is not None:
        eff_x = req.image_width_px / (req.width_mm / 25.4)
        eff_y = req.image_height_px / (req.height_mm / 25.4)
        effective_dpi = round(min(eff_x, eff_y), 1)
        if effective_dpi < 150.0:
            findings.append(PreflightFinding(
                severity="ERROR",
                rule_id="PRINT_DPI_TOO_LOW",
                description="Source raster effective resolution is below minimum commercial threshold (150 DPI).",
                measured_value=f"{effective_dpi} DPI ({req.image_width_px}x{req.image_height_px} px)",
                required_value=f">= 150 DPI (target {req.dpi} DPI)",
                recommended_action="Supply higher-resolution artwork or vector export; upscaling does not add real detail.",
            ))
        elif effective_dpi < req.dpi:
            findings.append(PreflightFinding(
                severity="WARNING",
                rule_id="PRINT_DPI_BELOW_TARGET",
                description="Source raster resolution is below requested export DPI.",
                measured_value=f"{effective_dpi} DPI",
                required_value=f"{req.dpi} DPI",
                recommended_action="Use higher-resolution source artwork to achieve native target DPI.",
            ))

        src_ratio = req.image_width_px / float(req.image_height_px)
        tgt_ratio = req.width_mm / float(req.height_mm)
        mismatch = max(src_ratio / tgt_ratio, tgt_ratio / src_ratio)
        if mismatch > 1.15:
            findings.append(PreflightFinding(
                severity="WARNING",
                rule_id="ARTWORK_ASPECT_MISMATCH",
                description="Source artwork aspect ratio does not match target printable dimensions.",
                measured_value=f"{src_ratio:.2f}:1",
                required_value=f"{tgt_ratio:.2f}:1",
                recommended_action="Use nondestructive Fit or explicit Crop; never silently stretch artwork.",
            ))

    if not req.icc_profile_embedded:
        findings.append(PreflightFinding(
            severity="INFO",
            rule_id="PRINT_ICC_MISSING",
            description="No printer-specific ICC output profile is marked as embedded.",
            measured_value="Not embedded",
            required_value="Printer-specific CMYK ICC profile recommended",
            recommended_action="Request target ICC profile from print vendor before final CMYK press proof.",
        ))

    if not req.fonts_embedded:
        findings.append(PreflightFinding(
            severity="ERROR",
            rule_id="PRINT_FONTS_NOT_EMBEDDED",
            description="Referenced fonts are not embedded or converted to outlines.",
            measured_value="Not embedded",
            required_value="Embedded (permitted license) or outlined",
            recommended_action="Embed licensed fonts or convert text to outlines in vector PDF export.",
        ))

    has_error = any(f.severity == "ERROR" for f in findings)
    return PrintPreflightReport(
        print_ready=not has_error,
        trim_width_mm=req.width_mm,
        trim_height_mm=req.height_mm,
        bleed_width_mm=bleed_w_mm,
        bleed_height_mm=bleed_h_mm,
        dpi=req.dpi,
        required_trim_px=[req_trim_w_px, req_trim_h_px],
        required_bleed_px=[req_bleed_w_px, req_bleed_h_px],
        raw_rgba_buffer_mib=raw_rgba_mib,
        effective_dpi=effective_dpi,
        findings=findings,
    ).model_dump()


class CapacityCalcRequest(BaseModel):
    product_category: str = Field(default="whey")
    net_mass_g: float = Field(..., gt=0, le=20000)
    bulk_density_g_ml: Optional[float] = Field(default=None, gt=0.05, le=3.0)
    headspace_fraction: float = Field(default=0.18, ge=0.0, le=0.60)
    scoop_displacement_ml: float = Field(default=0.0, ge=0.0, le=500.0)


def calculate_packaging_capacity(payload: dict) -> dict:
    req = CapacityCalcRequest.model_validate(payload)
    cat_key = req.product_category.strip().lower().replace("-", "_").replace(" ", "_")
    is_measured = req.bulk_density_g_ml is not None
    density = float(req.bulk_density_g_ml) if is_measured else DEFAULT_BULK_DENSITY_G_ML.get(cat_key, DEFAULT_BULK_DENSITY_G_ML["general"])

    powder_volume_ml = req.net_mass_g / density
    required_volume_ml = (powder_volume_ml + req.scoop_displacement_ml) / max(0.2, 1.0 - req.headspace_fraction)

    recommended = None
    for c in SUPPLIER_REFERENCE_CONTAINERS:
        if c["volume_ml"] >= required_volume_ml:
            recommended = dict(c)
            break
    if recommended is None:
        recommended = dict(SUPPLIER_REFERENCE_CONTAINERS[-1])

    return {
        "product_category": cat_key,
        "net_mass_g": req.net_mass_g,
        "bulk_density_g_ml": round(density, 3),
        "density_source": "MEASURED_SAMPLE" if is_measured else "ESTIMATED_DEFAULT",
        "powder_volume_ml": round(powder_volume_ml, 1),
        "scoop_displacement_ml": round(req.scoop_displacement_ml, 1),
        "headspace_fraction": req.headspace_fraction,
        "required_container_volume_ml": round(required_volume_ml, 1),
        "recommended_container": recommended,
        "verification_status": "MANUFACTURER_VERIFIED_REFERENCE" if recommended["volume_ml"] >= required_volume_ml else "OVERSIZE_CUSTOM_REQUIRED",
        "note": "Grams are never assumed equal to millilitres; verify final assembled height and fill capacity with supplier drawing.",
    }


class PromptCompileRequest(BaseModel):
    product_name: str = Field(..., min_length=1, max_length=160)
    brand_name: str = Field(default="", max_length=120)
    product_category: str = Field(default="Dietary Supplement", max_length=100)
    flavour: str = Field(default="", max_length=80)
    net_weight: str = Field(default="", max_length=60)
    packaging_type: str = Field(default="jar", max_length=60)
    width_mm: float = Field(default=300.0, gt=0, le=2000)
    height_mm: float = Field(default=100.0, gt=0, le=2000)
    panel_configuration: str = Field(default="full_wrap", max_length=60)
    design_style: str = Field(default="Modern commercial premium supplement design", max_length=240)
    primary_colour: str = Field(default="#111827", max_length=40)
    accent_colour: str = Field(default="#9BC028", max_length=40)
    approved_text: List[str] = Field(default_factory=list)
    leave_logo_area_blank: bool = False
    flat_label_mode: bool = True

    @field_validator("approved_text")
    @classmethod
    def _clean_text(cls, v: List[str]) -> List[str]:
        return [s.strip() for s in v if isinstance(s, str) and s.strip()][:20]


def compile_packaging_prompt(payload: dict) -> dict:
    req = PromptCompileRequest.model_validate(payload)
    aspect_ratio = round(req.width_mm / max(1.0, req.height_mm), 2)

    lines = [
        "Generate professional commercial packaging artwork.",
        f"Product: {req.product_name}",
        f"Category: {req.product_category}",
        f"Packaging Type: {req.packaging_type}",
        f"Artwork Size: {req.width_mm:g} x {req.height_mm:g} mm ({aspect_ratio}:1)",
        f"Panel Configuration: {req.panel_configuration}",
        f"Design Style: {req.design_style}",
        f"Palette: primary {req.primary_colour}, accent {req.accent_colour}",
    ]
    if req.flavour:
        lines.append(f"Flavour: {req.flavour}")
    if req.net_weight:
        lines.append(f"Net Weight: {req.net_weight}")
    if req.leave_logo_area_blank:
        lines.append("Brand/Logo Area: Leave clean blank space reserved for deterministic logo placement.")
    elif req.brand_name:
        lines.append(f"Brand: {req.brand_name}")
    if req.approved_text:
        lines.append("Approved Text ONLY (do not invent nutrition facts, ingredients, or claims): " + " | ".join(req.approved_text))
    else:
        lines.append("Do not invent nutrition facts, ingredient lists, regulatory approvals, or unsupported claims.")

    exclusions: List[str] = []
    if req.flat_label_mode:
        exclusions = [
            "no physical jar",
            "no bottle",
            "no container",
            "no perspective",
            "no curved label edges",
            "no mockup shadows",
            "no scratches",
            "no rough borders",
            "no unintended folds",
            "straight bottom panels",
            "full rectangular flat artwork",
        ]
        lines.append("Flat Label Constraints: " + ", ".join(exclusions) + ".")

    return {
        "compiled_prompt": "\n".join(lines),
        "aspect_ratio": f"{aspect_ratio}:1",
        "exclusions": exclusions,
        "flat_label_mode": req.flat_label_mode,
        "schema_version": "v18.0",
    }


def validate_image_bytes_for_print(
    raw_bytes: bytes,
    width_mm: float,
    height_mm: float,
    dpi: int = 300,
    bleed_mm: float = 3.0,
) -> dict:
    """Inspect real image bytes via Pillow (integrity, actual dims, alpha) and run print preflight."""
    import io
    from PIL import Image

    if not raw_bytes:
        raise ValueError("Empty image payload")

    with Image.open(io.BytesIO(raw_bytes)) as img:
        img.load()
        fmt = img.format or "UNKNOWN"
        mode = img.mode
        w_px, h_px = img.size
        has_alpha = mode in ("RGBA", "LA") or ("transparency" in img.info)

    report = run_print_preflight({
        "width_mm": width_mm,
        "height_mm": height_mm,
        "dpi": dpi,
        "bleed_mm": bleed_mm,
        "image_width_px": w_px,
        "image_height_px": h_px,
        "icc_profile_embedded": False,
        "fonts_embedded": True,
    })
    report["image_format"] = fmt
    report["image_mode"] = mode
    report["image_has_alpha"] = has_alpha
    report["image_size_px"] = [w_px, h_px]
    return report
