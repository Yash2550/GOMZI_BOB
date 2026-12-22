"""
GOMZI BOB PRO V25.0 — Universal Text Editing Router, Pixel-Lock & Template Isolation Tests.
"""

import numpy as np

from reconstruction_engine.v22_document_pipeline import validate_local_edit
from services.editing.text_edit_router import (
    build_pixel_locked_glyph_mask,
    check_old_text_residue,
    restore_local_background,
    route_text_edit,
)
from services.templates.template_instantiator import instantiate_template


def test_universal_text_edit_router_never_inpaints_vectors():
    assert route_text_edit("NATIVE_EDITABLE")["uses_inpainting"] is False
    assert route_text_edit("SVG_LIVE_TEXT")["strategy"] == "native_vector_text_patch"
    assert route_text_edit("PDF_LIVE_TEXT")["uses_inpainting"] is False
    assert route_text_edit("OUTLINED_TEXT")["uses_inpainting"] is False
    assert route_text_edit("RASTER_TEXT")["uses_inpainting"] is True
    assert route_text_edit("PROTECTED_COMPLEX_OBJECT")["strategy"] == "protected_read_only"


def test_pixel_locked_glyph_mask_restoration_and_residue_check():
    # Solid light-lime-neutral card background with dark text stroke inside ROI
    img = np.full((80, 120, 3), (245, 247, 242), dtype=np.uint8)
    # Simulated glyph pixels inside bbox (20, 20, 90, 50)
    img[30:38, 30:80] = (20, 28, 22)
    # Unrelated surrounding border line outside bbox that MUST stay untouched
    img[10, :] = (155, 192, 40)

    mask = build_pixel_locked_glyph_mask(img, (20, 20, 90, 50), pad_px=2)
    assert mask[10, 50] == False  # Outside artwork protected
    assert np.any(mask)

    # Restore background deterministically
    res = restore_local_background(img, mask)
    assert res["background_type"] == "solid_color"
    assert res["method"] == "deterministic_solid_fill"

    # Zero pixels changed outside mask
    lock_check = validate_local_edit(img, res["restored_rgb"], mask)
    assert lock_check["pixel_locked_valid"] is True
    assert lock_check["outside_changed_pixels"] == 0

    # Residue check passes on cleanly restored image and catches un-erased old text
    assert check_old_text_residue(img, res["restored_rgb"], mask)["residue_detected"] is False
    assert check_old_text_residue(img, img, mask)["residue_detected"] is True


def test_template_instantiation_isolates_master_and_sibling_projects():
    master = {
        "template_id": "tpl_supplement_base",
        "template_version": "2.0.0",
        "original_sha256": "abc123",
        "variables": {"product_name": "MASTER PRODUCT", "net_weight": "1 kg"},
        "document": {"objects": [{"id": "title_1", "text": "MASTER PRODUCT"}]},
    }

    proj_a = instantiate_template(master, "proj_a", "cust_1", {"product_name": "CREATINE"})
    proj_b = instantiate_template(master, "proj_b", "cust_2")

    # Mutate Project A deeply
    proj_a["document"]["objects"][0]["text"] = "CREATINE MONOHYDRATE"
    proj_a["variables"]["net_weight"] = "250 g"

    # Master template and Project B MUST remain completely untouched
    assert master["document"]["objects"][0]["text"] == "MASTER PRODUCT"
    assert master["variables"]["product_name"] == "MASTER PRODUCT"
    assert master["variables"]["net_weight"] == "1 kg"
    assert proj_b["document"]["objects"][0]["text"] == "MASTER PRODUCT"
    assert proj_b["variables"]["net_weight"] == "1 kg"
    assert proj_a["is_master_template"] is False
    assert proj_a["source_template_id"] == "tpl_supplement_base"
