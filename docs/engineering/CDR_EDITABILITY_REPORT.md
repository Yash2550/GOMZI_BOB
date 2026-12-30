# CorelDRAW (.cdr) Editability Report — GOMZI BOB PRO

Converter: libcdr `cdr2raw` (libcdr 0.1.7) via `services/cdr_scene_parser.py`.
All 18 unique files converted without error. Two uploads are byte-identical copies (`Gultathione_-_Copy.cdr`, `multivitamins_-_Copy.cdr`).

## Summary by class
- **mixed**: 11 file(s)
- **raster**: 5 file(s)
- **vector**: 2 file(s)

## Key Findings
- Every uploaded file yields real vector geometry, embedded images, and page size.
- Live editable text exists in only a few files (`mass_gainer_*`, `mass_Gainer_1kg_mawa_kulfi`, `Backup_of_tsa_tekk_*`). Most product copy is outlined and requires OCR-assisted reconstruction.
- Raster-only files (`Belgium_Chocolate_cleanX_1kg`, `Blegium_chocolste_cleanX_2kg`, `Coconut_Venila_CleanX_1kg`, `Coconut_Venila_CleanX_2kg`, `Coffee_CleanX_1kg`) are a single embedded bitmap.
- Required live-text fonts: `Arial`, `Oswald`, `Blockletter`, `Bebas Neue Pro Exp Eb`, `Gilroy-Bold`, `Swis721 Cn BT`.
- Native `.cdr` writing requires a licensed CorelDRAW runtime on Windows; supported exports are SVG, PDF, and layered package.

## Next Tasks
- Map scene objects into the Fabric.js editor (paths, text, image layers).
- Font matching and licensed-font upload for `Oswald`, `Blockletter`, `Bebas Neue Pro Exp Eb`, `Gilroy-Bold`, `Swis721 Cn BT`.
- Multi-language OCR (Gujarati/Hindi) benchmarked reader integration.
