"""
GOMZI BOB PRO V25.0 — Universal Template Instantiation & Isolation Engine.

Guarantees that selecting `Use Template` creates an independent working project
copy whose edits can never mutate the master template or sibling customer projects.
"""

from __future__ import annotations

import copy
from datetime import datetime, timezone
from typing import Any, Dict, Optional


def instantiate_template(
    master_template: Dict[str, Any],
    new_project_id: str,
    owner_id: str,
    variable_overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Deep-copy a published master template into an independent customer project
    record, preserving immutable template provenance and SHA-256 reference.
    """
    if not master_template.get("template_id"):
        raise ValueError("master_template must define template_id")
    if not new_project_id:
        raise ValueError("new_project_id is required")

    doc_copy = copy.deepcopy(master_template.get("document") or {})
    vars_copy = copy.deepcopy(master_template.get("variables") or {})
    if variable_overrides:
        for k, v in variable_overrides.items():
            vars_copy[k] = copy.deepcopy(v)

    return {
        "project_id": new_project_id,
        "owner_id": owner_id,
        "source_template_id": master_template["template_id"],
        "source_template_version": master_template.get("template_version", "1.0.0"),
        "original_sha256": master_template.get("original_sha256"),
        "is_master_template": False,
        "revision": 1,
        "variables": vars_copy,
        "document": doc_copy,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
    }
