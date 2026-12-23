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

## Accountability
Every correction records who, when, the old value and the new value. The typed reviewer name is not proof of identity. Real logins come with Phase 9.
