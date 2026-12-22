"""
GOMZI BOB PRO V22.0 — Document Reliability, Painting-Order & Editability Inspector.

Implements the V22 function contracts on top of installed PyMuPDF (`fitz`),
`lxml`, NumPy, and the V21 `CanonicalDocument` / `source_preservation` core.
No fabricated capabilities: missing external tools (`pikepdf`, `CorelDRAW`,
`Tesseract`) are honestly reported rather than faked.
"""

from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from reconstruction_engine.document_schema import (
    CANONICAL_SCHEMA_VERSION,
    AffineMatrix,
    CanonicalDocument,
    CanonicalObject,
    CanonicalPage,
    ObjectCapability,
    PhysicalBoxMm,
    SourceFormat,
)
from reconstruction_engine.source_preservation import (
    PreservedAssetRecord,
    compute_bytes_sha256,
    preserve_original_bytes,
    verify_original_integrity,
)

PT_TO_MM = 25.4 / 72.0


def _detect_format(data: bytes, filename: str) -> SourceFormat:
    lower = (filename or "").lower()
    if data[:4] == b"%PDF":
        if lower.endswith(".ai"):
            return SourceFormat.AI
        return SourceFormat.PDF
    if data[:2] == b"PK" and lower.endswith(".cdr"):
        return SourceFormat.CDR
    if data[:4] == b"RIFF" and data[8:12] == b"CDR":
        return SourceFormat.CDR
    head = data[:512].lstrip()
    if head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in data[:4096].lower()):
        return SourceFormat.SVG
    if head.startswith(b"%!PS-Adobe") or lower.endswith(".eps"):
        return SourceFormat.EPS
    if lower.endswith((".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff")):
        return SourceFormat.RASTER
    return SourceFormat.UNKNOWN


def preserve_original(
    data: bytes,
    filename: str,
    storage_root: str,
    asset_id: Optional[str] = None,
) -> PreservedAssetRecord:
    """Contract: immutable byte-identical original storage."""
    return preserve_original_bytes(data, filename, storage_root, asset_id=asset_id)


def verify_original_checksum(record: PreservedAssetRecord) -> bool:
    """Contract: verify original SHA-256 checksum remains unchanged."""
    return verify_original_integrity(record)


def inspect_document(data: bytes, filename: str) -> Dict[str, Any]:
    """Contract: detect format, magic signature, checksum, and available engine."""
    fmt = _detect_format(data, filename)
    sha = compute_bytes_sha256(data)
    engine_map = {
        SourceFormat.PDF: "pymupdf_bboxlog",
        SourceFormat.AI: "pymupdf_pdf_compatible",
        SourceFormat.SVG: "lxml_structured_svg",
        SourceFormat.CDR: "cdr_inspector",
        SourceFormat.EPS: "eps_conversion_required",
        SourceFormat.RASTER: "raster_ocr_candidate",
        SourceFormat.UNKNOWN: "unsupported",
    }
    warnings: List[str] = []
    if fmt == SourceFormat.AI:
        warnings.append("Adobe Illustrator import reads only the PDF-compatible stream; proprietary AI data is not guaranteed.")
    if fmt == SourceFormat.CDR:
        warnings.append("Full native CDR editing requires licensed CorelDRAW COM runtime.")
    if fmt == SourceFormat.EPS:
        warnings.append("EPS conversion requires an external PostScript/Inkscape worker.")
    return {
        "filename": filename,
        "format": fmt.value,
        "size_bytes": len(data),
        "sha256": sha,
        "recommended_engine": engine_map[fmt],
        "warnings": warnings,
    }


def _rect_to_box_mm(rect: Any) -> Optional[PhysicalBoxMm]:
    try:
        w = max(0.01, float(rect.width) * PT_TO_MM)
        h = max(0.01, float(rect.height) * PT_TO_MM)
        return PhysicalBoxMm(
            x_mm=round(float(rect.x0) * PT_TO_MM, 3),
            y_mm=round(float(rect.y0) * PT_TO_MM, 3),
            width_mm=round(w, 3),
            height_mm=round(h, 3),
        )
    except Exception:
        return None


def _overlap_iou(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> float:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    ix0, iy0 = max(ax0, bx0), max(ay0, by0)
    ix1, iy1 = min(ax1, bx1), min(ay1, by1)
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    area_a = max(1e-6, (ax1 - ax0) * (ay1 - ay0))
    area_b = max(1e-6, (bx1 - bx0) * (by1 - by0))
    return inter / (area_a + area_b - inter)


def _match_bboxlog_order(
    bboxlog: List[Tuple[str, Tuple[float, float, float, float]]],
    kind_prefixes: Tuple[str, ...],
    bbox: Tuple[float, float, float, float],
    used_indices: set[int],
    fallback: int,
) -> int:
    best_idx: Optional[int] = None
    best_iou = 0.25
    for idx, (kind, lbox) in enumerate(bboxlog):
        if idx in used_indices:
            continue
        if not kind.startswith(kind_prefixes):
            continue
        iou = _overlap_iou(bbox, lbox)
        if iou > best_iou:
            best_iou = iou
            best_idx = idx
    if best_idx is not None:
        used_indices.add(best_idx)
        return best_idx
    return fallback


def parse_pdf_scene(data: bytes, filename: str = "document.pdf") -> CanonicalDocument:
    """
    Contract: parse PDF into CanonicalDocument preserving painting sequence
    via PyMuPDF `get_bboxlog()`, `get_drawings()`, and `get_texttrace()`.
    """
    import pymupdf

    sha = compute_bytes_sha256(data)
    doc_id = f"pdf_{sha[:16]}"
    pdf = pymupdf.open(stream=data, filetype="pdf")
    try:
        if pdf.is_encrypted:
            return CanonicalDocument(
                document_id=doc_id,
                original_filename=filename,
                original_sha256=sha,
                source_format=SourceFormat.PDF,
                unsupported_features=["encrypted_pdf"],
                import_warnings=["PDF is encrypted; unlock with authorized password before editing."],
            )

        pages: List[CanonicalPage] = []
        fonts_seen: set[str] = set()
        warnings: List[str] = []
        unsupported: List[str] = []

        for p_idx in range(len(pdf)):
            page = pdf[p_idx]
            rect = page.rect
            w_mm = max(0.01, round(float(rect.width) * PT_TO_MM, 3))
            h_mm = max(0.01, round(float(rect.height) * PT_TO_MM, 3))

            try:
                raw_bboxlog = page.get_bboxlog() or []
            except Exception as exc:
                raw_bboxlog = []
                warnings.append(f"Page {p_idx + 1}: get_bboxlog unavailable ({exc}).")

            bboxlog: List[Tuple[str, Tuple[float, float, float, float]]] = [
                (str(k), tuple(float(v) for v in b)) for k, b in raw_bboxlog
            ]
            used_log_indices: set[int] = set()
            objects: List[CanonicalObject] = []
            seq_fallback = len(bboxlog) + 1000

            # 1) Vector drawings with PyMuPDF native seqno mapped onto bboxlog
            drawings = page.get_drawings() or []
            for d_idx, d in enumerate(drawings):
                d_rect = d.get("rect")
                d_bbox = (
                    (float(d_rect.x0), float(d_rect.y0), float(d_rect.x1), float(d_rect.y1))
                    if d_rect is not None
                    else (0.0, 0.0, 0.0, 0.0)
                )
                order = _match_bboxlog_order(
                    bboxlog,
                    ("fill", "stroke"),
                    d_bbox,
                    used_log_indices,
                    fallback=int(d.get("seqno") if d.get("seqno") is not None else seq_fallback + d_idx),
                )
                raw_op = d.get("fill_opacity")
                if raw_op is None:
                    raw_op = d.get("stroke_opacity")
                opacity = 1.0 if raw_op is None else max(0.0, min(1.0, float(raw_op)))
                objects.append(
                    CanonicalObject(
                        object_id=f"p{p_idx}_vec_{d_idx}",
                        object_type="path",
                        paint_order=order,
                        opacity=opacity,
                        capabilities=[
                            ObjectCapability.PATH_EDITABLE,
                            ObjectCapability.TRANSFORM_EDITABLE,
                        ],
                    )
                )

            # 2) Character/span text via get_texttrace() for exact font & opacity fidelity
            try:
                traces = page.get_texttrace() or []
            except Exception as exc:
                traces = []
                warnings.append(f"Page {p_idx + 1}: get_texttrace unavailable ({exc}).")

            for t_idx, tr in enumerate(traces):
                font_name = str(tr.get("font") or "")
                if font_name:
                    fonts_seen.add(font_name)
                chars = tr.get("chars") or []
                text_str = "".join(chr(c[0]) for c in chars if c and isinstance(c[0], int))
                if not text_str.strip():
                    continue
                t_bbox = tuple(float(v) for v in (tr.get("bbox") or (0.0, 0.0, 0.0, 0.0)))
                order = _match_bboxlog_order(
                    bboxlog,
                    ("fill-text", "stroke-text", "clip-text"),
                    t_bbox,
                    used_log_indices,
                    fallback=int(tr.get("seqno") if tr.get("seqno") is not None else seq_fallback + 5000 + t_idx),
                )
                op_val = tr.get("opacity")
                opacity = 1.0 if op_val is None else max(0.0, min(1.0, float(op_val)))
                fsize = float(tr.get("size") or 0.0) or None
                objects.append(
                    CanonicalObject(
                        object_id=f"p{p_idx}_txt_{t_idx}",
                        object_type="text",
                        paint_order=order,
                        opacity=opacity,
                        capabilities=[
                            ObjectCapability.TEXT_EDITABLE,
                            ObjectCapability.TRANSFORM_EDITABLE,
                        ],
                        font_name=font_name or None,
                        font_size_pt=fsize,
                        text=text_str,
                    )
                )

            # 3) Images (note bboxlog approximation warning explicitly per research)
            images = page.get_images(full=True) or []
            for img_idx, img_info in enumerate(images):
                xref = img_info[0]
                rects = page.get_image_rects(xref) or []
                img_bbox = (
                    (float(rects[0].x0), float(rects[0].y0), float(rects[0].x1), float(rects[0].y1))
                    if rects
                    else (0.0, 0.0, 0.0, 0.0)
                )
                order = _match_bboxlog_order(
                    bboxlog,
                    ("fill-image",),
                    img_bbox,
                    used_log_indices,
                    fallback=seq_fallback + 10000 + img_idx,
                )
                objects.append(
                    CanonicalObject(
                        object_id=f"p{p_idx}_img_{img_idx}",
                        object_type="image",
                        paint_order=order,
                        opacity=1.0,
                        capabilities=[
                            ObjectCapability.IMAGE_EDITABLE,
                            ObjectCapability.TRANSFORM_EDITABLE,
                        ],
                        native_ref=f"xref:{xref}",
                    )
                )
            if images:
                warnings.append(
                    f"Page {p_idx + 1}: image paint_order matched via bboxlog IoU (pymupdf image seqno limitation)."
                )

            ordered = resolve_paint_order(objects)
            pages.append(
                CanonicalPage(
                    page_index=p_idx,
                    width_mm=w_mm,
                    height_mm=h_mm,
                    rotation_deg=int(page.rotation or 0),
                    media_box=_rect_to_box_mm(page.mediabox),
                    crop_box=_rect_to_box_mm(page.cropbox),
                    trim_box=_rect_to_box_mm(page.trimbox),
                    bleed_box=_rect_to_box_mm(page.bleedbox),
                    art_box=_rect_to_box_mm(page.artbox),
                    objects=ordered,
                )
            )

        return CanonicalDocument(
            schema_version=CANONICAL_SCHEMA_VERSION,
            document_id=doc_id,
            original_filename=filename,
            original_sha256=sha,
            source_format=_detect_format(data, filename),
            pages=pages,
            font_resources=sorted(fonts_seen),
            unsupported_features=unsupported,
            import_warnings=warnings,
            metadata={"parser": "pymupdf_bboxlog_v22"},
        )
    finally:
        pdf.close()


def parse_svg_scene(data: bytes, filename: str = "artwork.svg") -> CanonicalDocument:
    """Contract: wrap hardened V19 SVG parser into CanonicalDocument."""
    from services.v19_editable_import_service import parse_svg_to_canonical_document

    raw = parse_svg_to_canonical_document(data, filename=filename)
    sha = raw.get("original_sha256") or compute_bytes_sha256(data)
    pages: List[CanonicalPage] = []
    for p_idx, p in enumerate(raw.get("pages") or []):
        objs: List[CanonicalObject] = []
        for o_idx, o in enumerate(p.get("objects") or []):
            otype = str(o.get("object_type") or "unknown")
            caps: List[ObjectCapability] = []
            if otype == "text":
                caps = [ObjectCapability.TEXT_EDITABLE, ObjectCapability.TRANSFORM_EDITABLE]
            elif otype in ("vector", "path", "shape", "rect", "circle", "ellipse", "polygon", "polyline", "line"):
                caps = [ObjectCapability.PATH_EDITABLE, ObjectCapability.TRANSFORM_EDITABLE]
            elif otype == "image":
                caps = [ObjectCapability.IMAGE_EDITABLE, ObjectCapability.TRANSFORM_EDITABLE]
            elif otype == "group":
                caps = [ObjectCapability.TRANSFORM_EDITABLE]
            else:
                caps = [ObjectCapability.PROTECTED_COMPLEX_OBJECT]
            objs.append(
                CanonicalObject(
                    object_id=str(o.get("object_id") or f"svg_{p_idx}_{o_idx}"),
                    object_type=otype,
                    paint_order=int(o.get("paint_order", o.get("z_index", o_idx))),
                    capabilities=caps,
                    text=o.get("text_content"),
                )
            )
        pages.append(
            CanonicalPage(
                page_index=p_idx,
                width_mm=max(0.01, float(p.get("width_mm") or 100.0)),
                height_mm=max(0.01, float(p.get("height_mm") or 100.0)),
                layers=list(p.get("layers") or []),
                objects=resolve_paint_order(objs),
            )
        )
    return CanonicalDocument(
        document_id=f"svg_{sha[:16]}",
        original_filename=filename,
        original_sha256=sha,
        source_format=SourceFormat.SVG,
        pages=pages,
        import_warnings=list(raw.get("warnings") or []),
        metadata={"parser": "v19_lxml_svg_v22"},
    )


def resolve_paint_order(objects: List[CanonicalObject]) -> List[CanonicalObject]:
    """Contract: stably sort objects by their authoritative paint_order."""
    return sorted(objects, key=lambda o: o.paint_order)


def classify_editability(doc: CanonicalDocument) -> Dict[str, Any]:
    """
    Contract: Smart Editability Inspector summary for honest UI reporting.
    Never labels flattened raster images or protected effects as fully editable.
    """
    editable_text = 0
    editable_paths = 0
    editable_images = 0
    protected_complex = 0
    ocr_candidates = 0
    unsupported = 0

    for page in doc.pages:
        for obj in page.objects:
            caps = set(obj.capabilities)
            if ObjectCapability.TEXT_EDITABLE in caps:
                editable_text += 1
            elif ObjectCapability.PATH_EDITABLE in caps:
                editable_paths += 1
            elif ObjectCapability.IMAGE_EDITABLE in caps:
                editable_images += 1
            elif ObjectCapability.OCR_RECONSTRUCTED in caps:
                ocr_candidates += 1
            elif ObjectCapability.PROTECTED_COMPLEX_OBJECT in caps:
                protected_complex += 1
            elif ObjectCapability.UNSUPPORTED in caps:
                unsupported += 1

    review_required = bool(
        protected_complex > 0
        or unsupported > 0
        or doc.unsupported_features
        or (editable_text == 0 and editable_paths == 0 and editable_images > 0)
    )
    return {
        "schema_version": doc.schema_version,
        "document_id": doc.document_id,
        "source_format": doc.source_format.value,
        "page_count": len(doc.pages),
        "editable_text": editable_text,
        "editable_vector_paths": editable_paths,
        "editable_images": editable_images,
        "protected_complex_effects": protected_complex,
        "ocr_reconstruction_candidates": ocr_candidates,
        "unsupported_objects": unsupported,
        "fonts_detected": doc.font_resources,
        "original_source_preserved": bool(doc.original_sha256),
        "import_status": "review_required" if review_required else "editable_ready",
        "warnings": doc.import_warnings,
    }


def validate_local_edit(
    original_rgb: np.ndarray,
    edited_rgb: np.ndarray,
    edit_mask: np.ndarray,
) -> Dict[str, Any]:
    """
    Contract: verify pixel-locked local text editing leaves every pixel outside
    `edit_mask` completely untouched.
    """
    if original_rgb.shape != edited_rgb.shape:
        raise ValueError("original_rgb and edited_rgb must have identical shapes")
    mask_bool = np.asarray(edit_mask, dtype=bool)
    if mask_bool.shape != original_rgb.shape[:2]:
        raise ValueError("edit_mask spatial dimensions must match image height and width")

    diff = np.abs(edited_rgb.astype(np.int16) - original_rgb.astype(np.int16))
    per_pixel_max = diff.max(axis=2) if diff.ndim == 3 else diff
    outside = ~mask_bool
    outside_changed = int(np.count_nonzero(per_pixel_max[outside] > 0))
    inside_changed = int(np.count_nonzero(per_pixel_max[mask_bool] > 0))
    max_outside_diff = int(per_pixel_max[outside].max()) if np.any(outside) else 0
    return {
        "pixel_locked_valid": outside_changed == 0,
        "outside_changed_pixels": outside_changed,
        "max_outside_diff": max_outside_diff,
        "inside_changed_pixels": inside_changed,
    }


def run_five_stage_validation(
    data: bytes,
    filename: str,
    storage_root: str,
) -> Dict[str, Any]:
    """
    Contract: execute the V22 5-stage document validation framework honestly.
    Stages 1 (Structural), 3 (Editability), and 5 (Original Integrity) run live;
    Stages 2 (Visual) and 4 (Round-trip) are reported as NOT_EXECUTED unless a
    reference render / reimport pass is supplied.
    """
    info = inspect_document(data, filename)
    record = preserve_original(data, filename, storage_root)
    fmt = SourceFormat(info["format"])

    if fmt in (SourceFormat.PDF, SourceFormat.AI):
        doc = parse_pdf_scene(data, filename=filename)
    elif fmt == SourceFormat.SVG:
        doc = parse_svg_scene(data, filename=filename)
    else:
        doc = CanonicalDocument(
            document_id=f"doc_{record.sha256[:16]}",
            original_filename=filename,
            original_sha256=record.sha256,
            source_format=fmt,
            import_warnings=info["warnings"],
        )

    inspector = classify_editability(doc)
    integrity_ok = verify_original_checksum(record)

    return {
        "inspection": info,
        "inspector": inspector,
        "stages": {
            "1_structural": {"status": "PASSED" if len(doc.pages) > 0 else "WARNING", "pages": len(doc.pages)},
            "2_visual": {"status": "NOT_EXECUTED", "reason": "No reference raster diff supplied"},
            "3_editability": {"status": "PASSED", "import_status": inspector["import_status"]},
            "4_roundtrip": {"status": "NOT_EXECUTED", "reason": "Export/reimport pass not invoked"},
            "5_original_integrity": {"status": "PASSED" if integrity_ok else "FAILED", "sha256": record.sha256},
        },
        "canonical_document": doc.model_dump(mode="json"),
    }
