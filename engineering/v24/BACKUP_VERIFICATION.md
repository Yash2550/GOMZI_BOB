# GOMZI BOB PRO V24.0 — SQLite Backup Verification

- **Source DB:** `instance/app.db` (untouched)
- **Backup Path:** `backups/v24_pre_upgrade/app_backup_20261221_040011.db` *(do NOT commit to Git)*
- **Method:** `sqlite3.Connection.backup()` (WAL-safe, consistent snapshot)
- **Script:** `scripts/v24_backup_verify.py`
- **Size:** `14,774,272` bytes
- **SHA-256:** `b9cead6d9b99553d94ca70ee311537f814bd30c731388d7b8a6360311b29db63`
- **`PRAGMA integrity_check`:** `ok`
- **Tables:** `30`

## Key Verified Row Counts
| Table | Rows |
|---|---|
| `saved_projects` | `249` |
| `design_versions` | `373` |
| `document_registry` | `280` |
| `templates` | `76` |
| `uploaded_images` | `250` |
| `brand_kits` | `33` |
| `font_faces` | `350` |
| `users` | `36` |
| `companies` | `109` |
| `approvals` | `49` |
| `audit_logs` | `2521` |
| `job_history` | `292` |
| `ai_gen_sessions` | `82` |
| `results_gallery_items` | `80` |
