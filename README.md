# Bubble Sheet Student Information Extraction

Reads student details from scanned or photographed bubble sheets and returns one structured record per sheet. Doubtful values go to a person for review. MCQ answers are never read or graded.

**Status:** Phases 0 to 7 done. Final results on the 12 locked test sheets, run once on frozen code: **no silent errors (0/12)**, 11/12 sheets sent to a person for review. Full results and limitations: `docs/REPORT.md`. Demo script: `docs/DEMO.md`.

Samples from the 24 synthetic dev sheets: annotated pages in `docs/images/`, exported records in `docs/samples/` (CSV, JSON, XLSX).

## Build it with Claude Code
1. Put `bubble_sheet_dataset.zip` in this folder, if it is not here already.
2. Open Claude Code in this folder and type:

   `Read MASTER_PROMPT.md and follow it. Start with Phase 0 only.`

3. Check the results after each phase, then type `continue`.
4. Before the final test in Phase 7, create an empty file named `.final_eval_approved` yourself.

In a new session, type: `Read docs/HANDOVER.md and continue from there.`

## Documents

| File | Contents |
|---|---|
| `MASTER_PROMPT.md` | Full specification and build phases |
| `AGENTS.md`, `CLAUDE.md` | Instructions that Claude loads |
| `docs/RULES.md` | Rules that are never broken |
| `docs/ARCHITECTURE.md`, `docs/DESIGN.md`, `docs/UI.md` | How it is built |
| `docs/DATA.md`, `docs/EVALUATION.md`, `docs/TESTING.md` | Data, scoring, tests |
| `docs/SECURITY.md`, `docs/OPERATIONS.md` | Safe and daily use |
| `docs/PHASES.md`, `docs/PROGRESS.md`, `docs/DECISIONS.md`, `docs/HANDOVER.md` | Project tracking |
| `docs/REPORT.md`, `docs/DEMO.md` | Submission, filled in during Phase 7 |
| `docs/API.md` | Later backend, on hold |
| `docs/GLOSSARY.md` | Terms in plain language |

## Install and run
Claude completes this section as the phases are built.

### One-time setup (Windows)
0. Get the code: `git clone git@github.com:saadktk10/Automated-Student-Information-Extraction-from-Bubble-Sheets.git` and open that folder.
1. Install the tools: `winget install Git.Git UB-Mannheim.TesseractOCR ezwinports.make astral-sh.uv`
2. Install the Python packages at the locked versions: `make setup` (or `uv sync --frozen`). uv downloads Python 3.12 if needed.
3. Download the OCR models once (about 1.4 GB, resumes after a dropped connection): `make models`
4. The 24 dev sheets and their labels are included in `data/dev/`. Only with `bubble_sheet_dataset.zip` in this folder: `make unpack` also creates the locked test split (not in git).
5. Check that everything works: `make check` (lint and fast tests) and `make smoke` (each OCR engine reads one dev crop, offline).

Tesseract's location is set in `config/default.yaml` (`ocr.tesseract_cmd`). Set the `TESSERACT_CMD` environment variable to override it.

### Read a sheet
```
uv run python -m bubblesheet.cli extract data/dev/images/sheet_A_01.jpg --json out.json --annotate out.png
```
Prints the roll number, or `none` with the reason when a column is blank or double-marked. `--debug` saves the image from every stage and the bubble score table under `outputs/debug/<sheet_id>/`.

(`uv run python -m bubblesheet.cli` is used instead of `uv run bubblesheet` because Windows Application Control can block the generated launcher. For the same reason the Makefile runs `python -m pytest` and `python -m streamlit`.)

### Process a folder, review, export
```
uv run python -m bubblesheet.cli batch data/dev/images        # add --resume to skip finished files
uv run python -m bubblesheet.cli review-list
uv run python -m bubblesheet.cli export --format xlsx --out records.xlsx   # or csv, json
make app                                                       # the review app, on http://localhost:8501
```
Records, crops and the database live in `outputs/` on this computer (git-ignored). The app has three pages: Extract (upload and process), Review queue (fix flagged fields, with your name in the audit trail) and Records (search, export, delete).

### Day-to-day commands (Phase 8)
```
uv run python -m bubblesheet.cli stats                          # review rate, failures, common reasons, time
uv run python -m bubblesheet.cli delete --roll 06613186         # one student's sheets, crops and image copies
uv run python -m bubblesheet.cli purge                          # sheets older than storage.retention_days
uv run python -m bubblesheet.cli export-corrections --out corrections.csv   # labelled set from reviews
```
The app also has a Monitoring page. Logs are JSON lines in `outputs/logs/bubblesheet.log`, with sheet ids, stages, timings and error types only.

### Who can see the data
Everything the system stores is in the `outputs/` folder on this computer: the database (names, roll numbers and corrections), a copy of every sheet image, field crops, exports and logs. Nothing is sent anywhere: OCR runs locally, and the app listens on `localhost` only, without a login.
- Only the people named by the institution for this work should be able to open `outputs/`. Use a computer account with a password and disk encryption, and do not share the folder.
- Before processing real sheets, get the institution's written permission and agree a retention period (`storage.retention_days` in `config/default.yaml`), then run `purge` regularly. See `docs/SECURITY.md`.
- Deleting a sheet or a student removes the database rows, crops and image copies. It does not reach exported files or backups: delete those separately.

### Docker
A `Dockerfile` is included: it runs as a non-root user, downloads the OCR models at build time and then works without a network. Build and run commands are at the top of the file. Measured on the demo laptop (2026-12-24): image 3.53 GB unpacked (1.5 GB to download), one dev sheet read with `--network none` in 32 s with a peak of 2.07 GB memory, identical to the Windows result on all 10 fields; the idle app uses about 70 MB. Give Docker Desktop at least 3 GB of memory. (`docker image ls` in Docker Desktop shows about 5 GB because it counts the compressed copy too; the layers in `docker history` add up to 3.53 GB.)

### Measure it
`make eval` scores the pipeline on the 24 dev sheets and writes `outputs/eval/<run>/summary.md`.

### Status by phase
- Phase 0: environment, dataset split, test-split guard, OCR smoke test.
- Phase 1: record format, settings, evaluator.
- Phase 2: intake, quality check, flat and upright page (24/24 dev).
- Phase 3: roll number from the ID bubbles (19/19 read, 5/5 refused on dev).
- Phase 4: fields found from their labels (213/216 on dev).
- Phase 5: text read by EasyOCR, Tesseract and TrOCR, chosen per field type (comparison in `docs/REPORT.md`).
- Phase 6: format checks and review reasons, SQLite with corrections, CSV/JSON/XLSX export, batch mode, review app.
- Phase 7: code frozen at tag `v0.1.0-final-eval`; one final run on the 12 test sheets; report and demo guide.
