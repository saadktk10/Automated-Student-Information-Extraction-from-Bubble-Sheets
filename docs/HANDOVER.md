# Handover

For the next person or Claude session. Keep it short enough to read in two minutes, and rewrite the first three sections at the end of every session.

## Current state
- **Phase:** 8 done, including the Docker image (built and tested offline 2026-12-24). The assignment (Phases 0 to 7) is complete.
- **Works:** `make check` (ruff + 256 fast tests), slow tests (`uv run python -m pytest -m slow`, 22), `make eval`, `make app` (Extract, Review queue, Records, Monitoring), CLI `extract`, `batch [--resume] [--workers N]`, `review-list`, `export`, `stats`, `delete [SHEET_ID | --roll R]`, `purge`, `export-corrections`, scripts in `scripts/`.
- **Phase 8:** batches run in worker processes with a 120 s per-sheet limit; crashes and timeouts are recorded per sheet; JSON logs in `outputs/logs/` hold ids and timings only; sheet folders accept only real sheet ids.
- **Docker:** `docker build -t bubblesheet .` (about 25 min, give Docker 3 GB of memory); image 3.53 GB; one sheet offline in 32 s, peak 2.07 GB, same result as Windows. Linux uses CPU-only torch and torchvision (DECISIONS 102).
- **Built:** the whole pipeline (`src/bubblesheet/pipeline/`), OCR engines, validation, SQLite storage with corrections, exports, service, CLI and the Streamlit review app. Data lives in `outputs/` (`bubblesheet.db`, `sheets/<id>/`).
- **Git:** commits as `saadktk10`, no AI co-author lines; every finished phase is pushed over SSH (RULES.md rule 26). Frozen code for the test run: tag `v0.1.0-final-eval`.
- **Final results:** test (12, run once): silent errors 0/12, review 11/12, pages 11/12, detection 96/108. Dev: silent errors 0/24, review 23/24. See `REPORT.md` sections 7 and 8.
- **The final test run is spent.** Do not run it again or tune on it. If a real bug forces a rerun, report both runs.

## Next action
**Phase 9 is requested, but on hold until 2027-01-01** (user, 2026-12-29). Do no Phase 9 work before that date. The user wants a website link where other people upload real sheets. Hosting: a free Hugging Face Space, most likely the existing Docker image running the Streamlit app. Other options offered and declined: same-Wi-Fi only; a tunnel to the laptop.

When Phase 9 starts:
1. Agree the five questions in `API.md` ("Agree first"). Number 3 is answered: a free Hugging Face Space, managed by the user.
2. Update `RULES.md` rules 10 and 11 with the user, because real sheets will leave the laptop.
3. Add a login before any upload is possible. Today every page shows every record to anyone who can open the app.
4. Check what the free Hugging Face tier gives before building on it: memory and CPU (one sheet peaks at 2.07 GB), whether the disk keeps the SQLite database and sheets after a restart, whether the Space can be private, and whether it sleeps when idle.
5. No real sheet is uploaded until the institution has finished the "Before using real sheets" list in `SECURITY.md`. Ask again before any cost (rule 25).

Also open: the user rehearses the demo (`docs/DEMO.md`). Possible improvement, measured on dev only: the orientation fallback for C_10-like pages (REPORT section 10, item 2).

## Open questions

| Question | Who decides | Needed by |
|---|---|---|
| Website for real sheets: who uses it, how many sheets a day, how people log in | User | Start of Phase 9 (not before 2027-01-01) |
| Written permission to store real student data on Hugging Face | User, with the institution | Before the first real sheet is uploaded |
| Can we collect about 6 real, hand-filled sheets with invented details? | User | Phase 5 |

Answered: Phase 9 hosting is a free Hugging Face Space (user, 2026-12-29); the earlier "not now" for a backend (2026-12-22) is replaced. The demo runs on the user's laptop, AMD Ryzen 5 7430U, 7.4 GB RAM, no GPU (2026-12-22). The dataset zip and folder are out of the repository (2026-12-23). Code is on GitHub, public, without the test split (2026-12-23).

## What to know before touching the code
- The test split is locked until Phase 7. See `RULES.md`, rule 14.
- Corner markers can be clipped, and one dev sheet is upside down. See `DATA.md`.
- `expected_review` is true for every dark photo, so it is not a pure accuracy label.
- Computer-font handwriting is easier than real handwriting.

## Handing over to a person at the end
- [ ] They can go from clone to first result using only `README.md`
- [ ] They have processed a batch and cleared a review queue themselves
- [ ] They know where the data is, who may see it, and how to delete it
- [ ] They have read the limitations in `REPORT.md`
- [ ] They know how to add a form layout, from `OPERATIONS.md`
- [ ] Someone is named as the owner for questions

## Session log
Newest first. Three to five lines each.

### 2026-12-24, Phase 8 (Docker)
Done: user installed Docker Desktop; Linux torch and torchvision from the CPU-only index, re-locked (Windows unchanged); models downloaded before packages in the Dockerfile; image built and tested.
Measured: image 3.53 GB (1.5 GB compressed); `--network none` extraction of sheet_A_01 in 32 s, peak 2.07 GB, 10/10 fields same as Windows; app health ok on 127.0.0.1, non-root; make check 254 passed.
Problems: first image mixed CPU torch with PyPI torchvision, EasyOCR failed on all text fields (fixed test-first, `test_lock_file.py`); one rebuild stopped by low laptop memory, rerun after the user freed memory.
Next: demo rehearsal.

### 2026-12-23, Phase 8
Done: worker pool with per-sheet time limit and crash detection, duplicate files, JSON logs, delete/purge/stats/export-corrections commands, Monitoring page, name escaping, Streamlit config, SHA-256 model check, Dockerfile (not built), bad-input batch.
Measured: bad-input batch: 24 dev sheets stored, 3 bad files failed with advice, duplicate kept once; make check 252 passed, slow 22.
Problems: review found `delete` could reach folders outside the data folder (fixed; the first test attempt would itself have deleted real folders and was blocked), `--roll` missing unread rolls, review rate falling as the queue cleared, crashes shown as timeouts. All fixed.
Next: Docker on the user's decision.

### 2026-12-23, Phase 7
Done: code frozen and tagged `v0.1.0-final-eval`; the user created the approval file; the final test evaluation ran once; REPORT, DEMO, README, architecture diagram completed; dev images and sample exports in `docs/`.
Measured (test, 12): silent errors 0/12, review 11/12, pages 11/12 (C_10 placed wrongly, probably upside down), detection 96/108, roll single-mark 9/11 (2 held, none wrong), refusal 1/1.
Problems: a follow-up script opening the locked test images was blocked by the permission system, so test failure cases come from saved outputs only (REPORT section 8).
Next: user's demo rehearsal; Phase 8 only on "continue".

### 2026-12-23, Phase 6
Done: validation with look-alike swaps per format part, review reasons, thresholds from dev, SQLite with corrections and audit, file store, CSV/JSON/XLSX export, batch (resume, duplicates, process pool), CLI commands, Streamlit app; 40 new tests.
Measured: silent errors 0/24, review 23/24; batch of 24 dev sheets, a fix and its audit rows, 06613186 kept in all three formats.
Problems: pattern split broke on `[A-Z]`; SQLite across Streamlit threads; review found the app dropping chosen values, corrections saved unchecked, and reviewed sheets changing silently. All fixed test-first.
Next: Phase 7 on "continue" (needs the user's approval file).

### 2026-12-23, Phase 5
Done: EasyOCR, Tesseract, TrOCR and fake engines; crop cleaning and blank detection; engine comparison (REPORT section 6) and choice; reading in the pipeline; written-roll cross-check; 27 new tests.
Measured: names 16/24 and 11/23, CER printed 14.8%, handwritten 32.8%, silent 0/24; make check 192 passed, slow 14.
Problems: name charset lacked the space; quoted Tesseract limits were ignored on Windows; line erasing could erase a tall "1"; thin strokes vanished in speck removal. All fixed test-first.
Next: Phase 6 on "continue".

### 2026-12-23, Phase 4
Done: locate stage (layout from rules, stacked text-line OCR, label matching, regions, assignment), annotated images, layout test; 20 new tests.
Measured: field detection 213/216; layout test C 16/64 to 69/72 by config only; make check 166 passed.
Problems: page OCR dropped label blocks, so lines are read stacked; masking all circles erased "S/O, D/O"; a row-grouping bug (found by the layout test) and wrong-region risks (found by review) fixed test-first.
Next: Phase 5 on "continue".

### 2026-12-23, Phase 3
Done: ID grid detection (circles at several darkness levels, 10-row evenly spaced blocks, label check), fill scores, decoding, `extract` with annotated and debug images, `ExtractionService.process_image`; 18 new unit tests, 3 slow.
Measured: roll 19/19, refusals 5/5, grid on the labelled roll box on 24/24; make check 146 passed; slow 12 passed.
Problems: C_07's empty bubbles scored up to 0.26 raw, so scores now subtract the grid median (rule 0.10). Review found a lone unlabelled grid and a shaded grid could read `ok`; both fixed test-first.
Next: Phase 4 on "continue".

### 2026-12-23, Phase 2
Done: intake (type by content, EXIF, PDF pages, limits), quality, rectify (markers, outline, deskew, clear failure), orientation by label words, contact sheet; 37 new tests.
Measured: 24/24 upright, corner error median 0.69 px, max 2.14 px; make check 128 passed; slow 6 passed.
Problems: marker choice failed on A_02, A_04, B_03, B_07, C_04 until dark pixels were counted, candidates ranked by size and clipped shapes deprioritised. Review found stretching deskew and thresholds in code; fixed test-first.
Next: Phase 3 on "continue".

### 2026-12-23, Phase 1
Done: record types, config loading, metrics, evaluator with `nothing` and `oracle` stand-ins, 71 new tests; TrOCR smoke finished; repo pushed to GitHub as saadktk10.
Measured: make check 91 passed; oracle 19/19 roll, 5/5 refusals, 216/216 boxes, 0/24 silent; nothing all zeros.
Problems: phase-reviewer found silent errors missed omitted fields, and detection used the record's matrix instead of the label's (spec); both fixed test-first. Windows blocks uv's exe launcher, so `python -m bubblesheet.cli`.
Next: Phase 2 on "continue".

### 2026-12-23, Phase 0
Done: installed Git, Tesseract 5.4, GNU Make, Python 3.12 env (uv.lock); dataset split; guard hook + deny rules; OCR smoke script.
Measured: make check 20 passed; guard blocked a test Read, a Grep over data/, and `evaluate --final`, and allowed dev reads; Tesseract and EasyOCR read the A_01 crop correctly.
Problems: unstable internet, so Python model downloads hang; switched to resumable curl. `phase-reviewer` listed only Bash; PowerShell added.
Next: TrOCR smoke once its 1.3 GB download finishes, then Phase 1 on "continue".

```
### (date), Phase N
Done:
Measured:
Problems:
Next:
```
