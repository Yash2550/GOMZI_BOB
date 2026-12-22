# GOMZI BOB PRO V24.0 — Feature Flag Register

Module: `services/feature_flags.py` (`is_enabled(flag_name)`, `get_all_flags()`).
All flags can be toggled via environment variables without removing existing working features or bypassing auth/RBAC/CSRF/checksum checks.

| Flag | Default | Purpose |
|---|---|---|
| `ENABLE_NATIVE_CDR_V2` | `false` | Windows CorelDRAW COM bridge v2 commands (requires licensed CorelDRAW) |
| `ENABLE_ADVANCED_PDF_IMPORT` | `true` | V22 PyMuPDF `bboxlog`/`texttrace` painting-order PDF inspector |
| `ENABLE_ADVANCED_SVG_IMPORT` | `true` | V19 hardened `lxml` structured SVG parser |
| `ENABLE_MULTILINGUAL_OCR_V2` | `true` | Multi-engine OCR routing with sequential fallback |
| `ENABLE_SOURCE_PRESERVING_EXPORT` | `true` | V21/V22 SHA-256 original preservation & Copy-on-Write tracker |
| `ENABLE_ADVANCED_PRINT_ENGINE` | `true` | V18 print preflight validation API (`/api/v18/print/preflight`) |
| `ENABLE_PACKAGING_RENDERER_V2` | `true` | Unified `Gomzi3DCore` v16.0 PBR studio environment & disposal |
| `ENABLE_WORKSPACE_ARCHITECTURE_V2` | `true` | V22.1/V23 toolbar isolation & `GomziWorkspaceManager` lifecycle |
