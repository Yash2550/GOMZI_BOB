"""
GOMZI BOB PRO V24.0 — Controlled Feature Flag Engine.

Allows safe, reversible rollout of V21–V24 engines without removing or
overwriting existing working implementations. Feature flags must never bypass
authentication, RBAC, CSRF, or original-artwork integrity checks.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Dict


@dataclass(frozen=True)
class FeatureFlag:
    name: str
    default: bool
    description: str


V24_FEATURE_FLAGS: Dict[str, FeatureFlag] = {
    "ENABLE_NATIVE_CDR_V2": FeatureFlag(
        name="ENABLE_NATIVE_CDR_V2",
        default=False,
        description="Enable Windows CorelDRAW COM bridge v2 commands (requires licensed CorelDRAW).",
    ),
    "ENABLE_ADVANCED_PDF_IMPORT": FeatureFlag(
        name="ENABLE_ADVANCED_PDF_IMPORT",
        default=True,
        description="Use V22 PyMuPDF bboxlog/texttrace painting-order PDF inspector.",
    ),
    "ENABLE_ADVANCED_SVG_IMPORT": FeatureFlag(
        name="ENABLE_ADVANCED_SVG_IMPORT",
        default=True,
        description="Use V19 hardened lxml structured SVG parser with physical unit preservation.",
    ),
    "ENABLE_MULTILINGUAL_OCR_V2": FeatureFlag(
        name="ENABLE_MULTILINGUAL_OCR_V2",
        default=True,
        description="Enable multi-engine OCR routing with sequential fallback.",
    ),
    "ENABLE_SOURCE_PRESERVING_EXPORT": FeatureFlag(
        name="ENABLE_SOURCE_PRESERVING_EXPORT",
        default=True,
        description="Enable V21/V22 immutable SHA-256 original preservation & Copy-on-Write tracker.",
    ),
    "ENABLE_ADVANCED_PRINT_ENGINE": FeatureFlag(
        name="ENABLE_ADVANCED_PRINT_ENGINE",
        default=True,
        description="Enable V18 print preflight validation API (/api/v18/print/preflight).",
    ),
    "ENABLE_PACKAGING_RENDERER_V2": FeatureFlag(
        name="ENABLE_PACKAGING_RENDERER_V2",
        default=True,
        description="Use unified Gomzi3DCore v16.0 PBR studio environment & resource disposal.",
    ),
    "ENABLE_WORKSPACE_ARCHITECTURE_V2": FeatureFlag(
        name="ENABLE_WORKSPACE_ARCHITECTURE_V2",
        default=True,
        description="Enable V22.1/V23 toolbar isolation & GomziWorkspaceManager lifecycle.",
    ),
}

_TRUTHY = {"1", "true", "yes", "on"}
_FALSY = {"0", "false", "no", "off"}


def is_enabled(flag_name: str) -> bool:
    """Resolve a known feature flag from environment variable or safe default."""
    if flag_name not in V24_FEATURE_FLAGS:
        raise KeyError(f"Unknown feature flag: {flag_name}")
    raw = os.getenv(flag_name)
    if raw is None:
        return V24_FEATURE_FLAGS[flag_name].default
    norm = raw.strip().lower()
    if norm in _TRUTHY:
        return True
    if norm in _FALSY:
        return False
    return V24_FEATURE_FLAGS[flag_name].default


def get_all_flags() -> Dict[str, Dict[str, object]]:
    """Return current resolved state of all registered V24 feature flags."""
    return {
        name: {
            "enabled": is_enabled(name),
            "default": flag.default,
            "description": flag.description,
            "source": "env" if os.getenv(name) is not None else "default",
        }
        for name, flag in V24_FEATURE_FLAGS.items()
    }
