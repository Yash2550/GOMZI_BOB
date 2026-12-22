"""
GOMZI BOB PRO V21.0 — Canonical Document Schema & Object Capability Model.

Single versioned representation shared across CDR, SVG, PDF, AI, and OCR
import/edit/export pipelines (Prompt Sections 13 & 14).
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


CANONICAL_SCHEMA_VERSION = "21.0.0"


class ObjectCapability(str, Enum):
    """Explicit, honest editability capability flags for every scene object."""

    NATIVE_EDITABLE = "NATIVE_EDITABLE"
    TEXT_EDITABLE = "TEXT_EDITABLE"
    PATH_EDITABLE = "PATH_EDITABLE"
    IMAGE_EDITABLE = "IMAGE_EDITABLE"
    TRANSFORM_EDITABLE = "TRANSFORM_EDITABLE"
    PROTECTED_COMPLEX_OBJECT = "PROTECTED_COMPLEX_OBJECT"
    OCR_RECONSTRUCTED = "OCR_RECONSTRUCTED"
    VECTOR_TRACED = "VECTOR_TRACED"
    UNSUPPORTED = "UNSUPPORTED"


class SourceFormat(str, Enum):
    CDR = "cdr"
    SVG = "svg"
    PDF = "pdf"
    AI = "ai"
    EPS = "eps"
    RASTER = "raster"
    UNKNOWN = "unknown"


class AffineMatrix(BaseModel):
    """2D affine transform matrix [a, b, c, d, e, f]."""

    model_config = ConfigDict(extra="forbid")

    a: float = 1.0
    b: float = 0.0
    c: float = 0.0
    d: float = 1.0
    e: float = 0.0
    f: float = 0.0

    def as_tuple(self) -> tuple[float, float, float, float, float, float]:
        return (self.a, self.b, self.c, self.d, self.e, self.f)


class PhysicalBoxMm(BaseModel):
    """Page box in millimetres (MediaBox/CropBox/TrimBox/BleedBox/ArtBox)."""

    model_config = ConfigDict(extra="forbid")

    x_mm: float = 0.0
    y_mm: float = 0.0
    width_mm: float = Field(gt=0)
    height_mm: float = Field(gt=0)


class CanonicalObject(BaseModel):
    """Single element in the authoritative scene graph, ordered by paint_order."""

    model_config = ConfigDict(extra="allow")

    object_id: str
    object_type: str
    paint_order: int = 0
    layer_id: Optional[str] = None
    group_id: Optional[str] = None
    transform: AffineMatrix = Field(default_factory=AffineMatrix)
    opacity: float = Field(default=1.0, ge=0.0, le=1.0)
    visible: bool = True
    locked: bool = False
    capabilities: List[ObjectCapability] = Field(default_factory=list)
    native_ref: Optional[str] = None
    color_space: Optional[str] = None
    spot_color: Optional[str] = None
    font_name: Optional[str] = None
    font_size_pt: Optional[float] = None
    text: Optional[str] = None
    unsupported_features: List[str] = Field(default_factory=list)


class CanonicalPage(BaseModel):
    model_config = ConfigDict(extra="allow")

    page_index: int = Field(ge=0)
    width_mm: float = Field(gt=0)
    height_mm: float = Field(gt=0)
    rotation_deg: int = 0
    user_unit: float = Field(default=1.0, gt=0)
    media_box: Optional[PhysicalBoxMm] = None
    crop_box: Optional[PhysicalBoxMm] = None
    trim_box: Optional[PhysicalBoxMm] = None
    bleed_box: Optional[PhysicalBoxMm] = None
    art_box: Optional[PhysicalBoxMm] = None
    layers: List[str] = Field(default_factory=list)
    objects: List[CanonicalObject] = Field(default_factory=list)


class CanonicalDocument(BaseModel):
    """Authoritative versioned document record for GOMZI BOB PRO V21.0."""

    model_config = ConfigDict(extra="allow")

    schema_version: str = CANONICAL_SCHEMA_VERSION
    document_id: str
    owner_id: Optional[str] = None
    project_id: Optional[str] = None
    original_asset_id: Optional[str] = None
    original_filename: Optional[str] = None
    original_sha256: Optional[str] = None
    source_format: SourceFormat = SourceFormat.UNKNOWN
    revision: int = Field(default=1, ge=1)
    physical_unit: str = "mm"
    pages: List[CanonicalPage] = Field(default_factory=list)
    font_resources: List[str] = Field(default_factory=list)
    icc_profiles: List[str] = Field(default_factory=list)
    dieline_layers: List[str] = Field(default_factory=list)
    unsupported_features: List[str] = Field(default_factory=list)
    import_warnings: List[str] = Field(default_factory=list)
    created_at_utc: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    metadata: Dict[str, Any] = Field(default_factory=dict)

    def capability_summary(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for page in self.pages:
            for obj in page.objects:
                for cap in obj.capabilities:
                    counts[cap.value] = counts.get(cap.value, 0) + 1
        return counts
