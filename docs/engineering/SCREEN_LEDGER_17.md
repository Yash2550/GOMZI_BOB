# GOMZI BOB PRO — 17-Screen Issue Ledger

**Date:** 2026-12-25  
**Attached reference screenshots seen in this turn (13/17):** `01`, `02`, `03`, `04`, `05`, `06`, `07`, `08`, `09`, `10`, `11`, `12`, `13`.  
**Unseen in this turn (4/17):** `14-customer-home.png`, `15-recovery.png`, `16-image-upload.png`, `17-recording-evidence.png`.

| ID | Screen | Primary Route / Entry | Source Branch / Owner | Status | Notes |
|---|---|---|---|---|---|
| 01 | Open a Photoshop working copy | `/design-studio` → Import → Photoshop | PR #3 (`origin/feature/studio-photoshop-exchange`) | `NOT MERGED LOCALLY` | Fetched remote branch; not yet integrated |
| 02 | Edit inside Design Studio | `/design-studio` (Photoshop tab) | PR #3 (`photoshop_workspace.*`) | `NOT MERGED LOCALLY` | Needs PR #3 reconciliation |
| 03 | Change a native text layer | `/design-studio` (Photoshop inspector) | PR #3 (`photoshop_session.*`) | `NOT MERGED LOCALLY` | Needs PR #3 reconciliation |
| 04 | Save the copy and return | `/design-studio` | PR #3 (`photoshop_studio.js`) | `NOT MERGED LOCALLY` | Needs PR #3 reconciliation |
| 05 | Customer PSD and PSB exchange | `/customer/studio` | PR #3 (`photoshop_worker.js`) | `NOT MERGED LOCALLY` | Hosted browser exchange only |
| 06 | Protect the center and edit side text | `/customer/studio`, `/design-studio` | `studio_core.js`, `local_text_repair.py` | `PARTIALLY FIXED` | Layer 1 protection + empty-text Apply disabled + popover clamped (`v=23.3`); full Protected Artwork Engine pending |
| 07 | Import PDF, SVG and Corel artwork | `/design-studio`, `/customer/studio` | `services/cdr_scene_parser.py` | `PARTIALLY FIXED` | CDR scene parser added (`13/13` unit tests); Fabric.js scene mapping pending |
| 08 | Compare jars at a common scale | `/customer/mockups`, `/design-studio` | `studio_3d.js`, `parametric_jar_engine.js` | `EXISTING — AUDIT PENDING` | Needs lineup + 9th option verification |
| 09 | Sachet and pouch faces | `/customer/mockups` | `flexible_packaging_engine.js` | `EXISTING — AUDIT PENDING` | Verify `70×110 mm` sachet & `160×240 mm` pouch independent faces |
| 10 | Create a flat label with AI | `/ai-design-generator` | `ai_generator_routes.py`, `templates/ai_generator.html` | `UI AUDITED` | Reference layout clean; prompt/dictation E2E audit pending |
| 11 | Print preview and preflight | `/design-studio` → Export | `production_export.js`, `export_routes.py` | `EXISTING — AUDIT PENDING` | Verify effective PPI & bleed box export |
| 12 | Choose a template | `/customer/templates` | `template_library_routes.py` | `EXISTING — AUDIT PENDING` | Needs two-customer isolation test |
| 13 | Review an exact revision | Admin → Approvals | `admin_platform_routes.py` | `EXISTING — AUDIT PENDING` | Needs stale-approval & tenant-scope check |
| 14 | Resume a customer project | `/customer/dashboard` | `customer_routes.py` | `UNSEEN REF — AUDIT PENDING` | Screenshot not attached in this turn |
| 15 | Recover interrupted work | `/design-studio`, `/customer/studio` | `studio_core.js`, PR #3 | `UNSEEN REF — AUDIT PENDING` | Screenshot not attached in this turn |
| 16 | Accept valid images at normal sizes | `/api/canva/upload-image`, `studio_core.js` | `resolution_policy.py` | `VERIFIED LOCALLY` | Warn-first HTTP `200` (`13/13` tests); PR #2 (`origin/fix/studio-image-uploads`) also fetched |
| 17 | Recording evidence only | N/A (bug evidence) | `docs/engineering/VIDEO_ANALYSIS_20261223.md` | `TRACKED` | Screenshot not attached in this turn |
