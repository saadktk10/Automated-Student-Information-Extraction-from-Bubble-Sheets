# Security and privacy

Real sheets contain names and ID numbers, possibly of minors. The synthetic dataset does not, so finish building with that.

## Before using real sheets
- [ ] Written permission from the institution, stating the purpose
- [ ] A named person responsible for the data
- [ ] An agreed retention period, set in `storage.retention_days`
- [ ] A computer with a login password and disk encryption
- [ ] A list of the people who may open the `outputs/` folder
- [ ] A check of local data protection rules with the institution. This file is not legal advice

## How data is protected

| Risk | Protection |
|---|---|
| Data leaves the machine | No network calls at runtime. Models are downloaded during setup |
| Usage statistics | Turn off Streamlit's usage statistics in its config |
| App opened by others on the network | Bind Streamlit to `localhost`. It has no login |
| Names in logs | Log only `sheet_id`, stage, time and error type |
| Real data in git | `.gitignore` covers `data/real/`, `outputs/`, `*.db`, `.env` |
| Data kept too long | `purge` command that uses the retention period |
| Someone asks for deletion | `delete` command that removes rows, crops and image copies |

Deletion does not reach exported files or backups. Tell the user this when they delete.

## Untrusted files
- Check the file's real type and set limits on file size and pixels before decoding.
- Build storage names from `sheet_id`, never from the uploaded filename.
- Resolve paths and confirm that they stay inside the storage folder.
- Use SQL parameters only.
- Escape names and filenames before showing them as HTML.
- Protect spreadsheet exports from formulas, as in `DESIGN.md` section 9.
- Load YAML with `yaml.safe_load`.

## Checked in Phase 8

| Check | Where |
|---|---|
| No network at runtime; models downloaded at setup and checked by SHA-256 | `scripts/download_models.*`, EasyOCR `download_enabled=False` |
| Streamlit usage statistics off, bound to localhost, uploads capped at 25 MB | `.streamlit/config.toml` |
| Logs hold sheet id, stage, timings, status and error type only; no names, IDs or file names; traces without error messages | `src/bubblesheet/logs.py`, test `test_logs_hold_ids_and_timings_but_no_values_or_file_names` |
| Review reasons never contain a value | tests in `test_validate.py` |
| Purge by retention period; delete one sheet or one student | `purge`, `delete [--roll]` commands, tests in `test_storage.py` |
| File type from content; size and pixel limits before decoding | `pipeline/intake.py` |
| Storage names from `sheet_id`; uploads renamed and kept in a temporary folder; stored paths must stay inside the storage folder | `storage/files.py`, `app/streamlit_app.py` |
| SQL parameters only | `storage/db.py` |
| File names escaped before display | `md()` in `app/streamlit_app.py`, app test |
| Spreadsheet exports protected from formulas | `storage/export.py`, tests |
| YAML loaded with `yaml.safe_load` | `config.py` |

## Accountability
Every correction records who, when, the old value and the new value. The typed reviewer name is not proof of identity. Real logins come with Phase 9.
