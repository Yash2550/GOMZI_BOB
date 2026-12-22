# GOMZI BOB PRO V22.0 — Document Reliability & Smart Editability Inspector Checkpoint

## Implemented Source Contracts (`reconstruction_engine/v22_document_pipeline.py`)
- `inspect_document(data, filename)` — magic-signature format detection, SHA-256, recommended engine, honest warnings.
- `preserve_original(data, filename, storage_root)` / `verify_original_checksum(record)` — delegates to immutable `source_preservation.py`.
- `parse_pdf_scene(data, filename)` — uses PyMuPDF `get_bboxlog()`, `get_drawings()`, `get_texttrace()`, and physical boxes (`MediaBox`/`CropBox`/`TrimBox`/`BleedBox`/`ArtBox`), preserving zero opacity and explicitly warning about bboxlog IoU approximation for images.
- `parse_svg_scene(data, filename)` — wraps hardened V19 `lxml` SVG parser into `CanonicalDocument` (mapping `"vector"` and `"z_index"` accurately).
- `resolve_paint_order(objects)` — stable painting-order sort.
- `classify_editability(doc)` — Smart Editability Inspector counts & honest `review_required` vs `editable_ready` status.
- `validate_local_edit(original_rgb, edited_rgb, edit_mask)` — verifies zero pixel drift outside the approved edit mask.
- `run_five_stage_validation(data, filename, storage_root)` — runs Structural, Editability, and Original Integrity live; honestly reports Visual and Round-trip as `NOT_EXECUTED` when no reference/reimport pass is supplied.

## API Route Added (`app.py`)
- `POST /api/v22/document/inspect` — allowlisted via `"/api/v22/"` in `shared_customer_paths` (50 MiB limit; unauthenticated `401`/`403`, authenticated customer `200`).

## Verified Test Evidence
- `tests/test_v22_document_pipeline.py` — **4 passed in 5.17s** (plus V18–V21: **21/21 passed**).
- Note: fixed `parse_svg_scene()` mapping (`"vector"` object type & `"z_index"` ordering) after catching a real integration mismatch with `v19_editable_import_service.py`.

## Honest Remaining External Dependencies
- `pikepdf` / `QPDF` / `PDFium` (`pypdfium2`) not installed in local `venv`.
- `CorelDRAW` COM runtime, `Tesseract` (`guj`/`hin`), `PaddleOCR`, `HarfBuzz`, `LibreOffice`, and `node` CLI are not installed locally.

## Source-Preserving Core Added (`V22.0` Batch 2)
- `reconstruction_engine/object_dependency_graph.py` — `ObjectDependencyGraph`, `ResourceNode`, transitive impact analysis (`get_affected_objects`), cycle detection (`detect_cycles`), and Copy-on-Write cloning (`clone_resource_for_instance`).
- `reconstruction_engine/dirty_object_tracker.py` — `DirtyObjectTracker`, `ObjectDirtyState` (`CLEAN`/`MODIFIED`/`CREATED`/`DELETED`/`PROTECTED`/`CONFLICTED`), `ChangeJournalEntry`, `RevisionConflictError`, `ProtectedObjectError`, and atomic `begin_transaction()`/`commit()`/`rollback()`.
- `tests/test_v22_source_preserving_engine.py` — verified shared resource Copy-on-Write, cycle detection, protected object rejection, revision conflict detection, journal tracking, and rollback.
