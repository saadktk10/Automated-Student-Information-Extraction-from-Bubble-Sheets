# Progress

**Current phase:** 8, done (Docker image built and tested 2026-12-24), waiting for the user
**Last updated:** 2026-12-29 (Makefile fixed for Application Control; audit of 2026-12-28 below)

| Phase | Status | Key result | Commit |
|---|---|---|---|
| 0 Harness and setup | Done | `make check` 20/20 fast tests pass; guard blocks test reads and allows dev reads; Tesseract and EasyOCR read a dev crop correctly; TrOCR runs | see `git log` |
| 1 Contracts and evaluation | Done | `make check` 91/91 fast tests pass. The evaluator scores the `nothing` stand-in at 0/19 roll, 0/5 refusals, 0/216 boxes, and the `oracle` stand-in at 19/19 roll, 5/5 refusals, 216/216 boxes, 0/24 silent errors | see `git log` |
| 2 Flat page | Done | 24/24 dev pages flat and upright; corner error median 0.69 px, max 2.14 px (limit 8); 2.0 s per sheet | see `git log` |
| 3 Roll number demo | Done | Roll number 19/19 on single-mark sheets, 5/5 blank or double refused; the ID grid found on all 24 is the real one (IoU 0.72 to 0.74 with the labelled box) | see `git log` |
| 4 Find the fields | Done | Field detection 213/216 (98.6%, target 95%): A 72/72, B 72/72, C 69/72; the 3 misses are flagged, not silent. Layout test: C 16/64 without its label words, 69/72 with them, A and B unchanged | see `git log` |
| 5 Read the text | Done | Engine comparison in REPORT section 6; engines chosen per field type. Dev: student name 16/24, father 11/23, CER printed 14.8%, handwritten 32.8%, silent errors 0/24 (records still held for review) | see `git log` |
| 6 Complete product | Done | Validation, SQLite with corrections, CSV/JSON/XLSX, batch, app. Dev: silent errors 0/24 (0/1 of unflagged), review rate 23/24. Done-when walked through: batch of 24, a flagged sheet fixed, audit rows, 06613186 kept in all three formats | see `git log` |
| 7 Final evaluation | Done | Test (12, run once on tag `v0.1.0-final-eval`): silent errors 0/12, review 11/12, pages 11/12, detection 96/108, roll single-mark 9/11, refusal 1/1. REPORT and DEMO complete | see `git log` |
| 8 Hardening | Done | Bad-input batch: 24 dev sheets stored, corrupt file, non-sheet photo and blank page failed with clear advice, duplicate kept once with a note. Time limits, crash handling, JSON logs without values, delete/purge, monitoring, corrections export. Docker image 3.53 GB, offline extraction identical to Windows on 10/10 fields, peak 2.07 GB | see `git log` |
| 9 Backend | Not now (user, 2026-12-22) | | |

## Phase 0 measurements
Rerun with `make check` and `uv run python scripts/smoke_ocr.py --engines <name> [--sheet <sheet>] [--field <field>]`.
Laptop: AMD Ryzen 5 7430U, 7.4 GB RAM, no GPU, Windows 11. Times include loading the model.

| Engine | Crop (dev, student_name unless stated) | Read | Engine score | Time |
|---|---|---|---|---|
| Tesseract 5.4.0 | `sheet_A_01` (printed) | `Muhammad Ali` (matches label) | 0.96 | 1.5 s |
| Tesseract 5.4.0 | `sheet_A_01` exam_date (printed) | `08/11/2024` (matches label) | 0.96 | 0.6 s |
| EasyOCR 1.7.2 | `sheet_A_01` (printed) | `Muhammad Ali` (matches label) | 0.90 | 7.6 s |
| TrOCR base handwritten | `sheet_A_01` (printed) | `Muhammad Ali 1882 1882`: name right, digits made up after it | 0.58 | 14.8 s |
| TrOCR base handwritten | `sheet_A_03` (handwritten) | `Hamza Tariq 2002`: name right, digits made up after it | 0.75 | 14.7 s |

Environment: Python 3.12.14, opencv-python-headless 4.14.0 (only OpenCV package), torch 2.16.0+cpu, transformers 4.57.6, numpy 2.5.5. EasyOCR runs with OpenCV 4.14; torch prints two deprecation warnings, nothing fails. TrOCR weights checked against the published SHA-256.

## Phase 1 measurements
Rerun with `make eval` (stand-in `nothing`) and `uv run python -m bubblesheet.cli evaluate --pipeline oracle`. These check the evaluator, not the system: no stage is built yet.

| Metric | `nothing` | `oracle` | Why the oracle is not 100% |
|---|---|---|---|
| Roll number, all sheets (a) | 0/24 | 19/24 | 5 sheets have a blank or double column; refusing is right but not "correct" |
| Roll number, one mark per column (b) | 0/19 | 19/19 | |
| Correct refusal | 0/5 | 5/5 | |
| Field detection | 0/216 | 216/216 | |
| Complete record | 0/24 | 19/24 | The same 5 refusals |
| Silent errors, of unflagged / of all | not applicable / 0/24 | 0/18 / 0/24 | |
| Review rate | 24/24 | 6/24 | 5 refusals and 1 empty section |
| Agrees with expected_review: all / without dark photos | 11/24 / 5/18 | 19/24 / 18/18 | The labels ask for review on every dark photo |
| CER printed / handwritten | 822/822 / 816/816 chars | 0/822 / 0/816 chars | |

## Phase 2 measurements
Rerun with `make eval` and `uv run python scripts/contact_sheet.py` (writes `outputs/phase2/contact_sheet.png` and `corner_errors.md`). Corner error is the largest distance, in original-image pixels, between where our matrix and the label's put the four page corners.

| Capture | Sheets | Method | Corner error (px) |
|---|---|---|---|
| scan_clean | 6/6 | markers | 0.69 each |
| scan_skewed | 6/6 | markers (A_02 all four clipped, B_06 two) | 0.68 to 0.79; A_06 upside down, turned 180: 2.14 |
| photo | 6/6 | markers | 0.46 to 0.83 |
| photo_dark | 6/6 | markers | 0.49 to 0.90 |

Orientation: the right rotation showed 6 to 15 label words, the wrong one 0, on every dev sheet.
Time per sheet (mean / median / p95): 2035 / 1996 / 2439 ms, almost all of it the two Tesseract passes for orientation.
Quality on dev: blur 58 to 3406 (no warning at 50); paper brightness dark photos 0.44 to 0.56, other photos 0.69 to 0.86, scans 1.0 (warning below 0.6, so the 6 dark photos warn).

## Phase 3 measurements
Rerun with `make eval`; one sheet with `uv run python -m bubblesheet.cli extract <image> --debug`.

| Check | Result |
|---|---|
| Roll number, one mark per column (b) | 19/19 |
| Correct refusal, blank or double | 5/5 (A_05, A_07, B_07, B_08, C_05) |
| Roll number, all sheets (a) | 19/24 (the 5 refusals count as not correct) |
| ID grid found, 10 x 8, on the labelled roll box | 24/24, IoU 0.717 to 0.738; no answer block chosen |
| Roll label next to the grid | 23/24 in the quick page words; B_04 found by the full-size local read |
| Fill scores (raw, spec's definition) | empty up to 0.264, faint marks from 0.321, normal from 0.816 |
| Fill scores minus the grid's median | empty up to 0.041, faint marks from 0.177, normal from 0.628; rule at 0.10 |
| Empty-bubble level per sheet | 0.11 to 0.22 (refuse above 0.3) |
| Time per sheet | 1.5 to 3.5 s across runs (orientation Tesseract varies with laptop load; OMR about 0.16 s) |

## Phase 4 measurements
Rerun with `make eval`, `uv run python scripts/annotate_dev.py` (annotated pages in `outputs/phase4/annotated/`) and `uv run python scripts/layout_test.py`.

| Check | Result |
|---|---|
| Field detection, IoU 0.5 or more | 213/216 (98.6%); 24/24 roll grids plus 189/192 text fields |
| By layout | A 72/72, B 72/72, C 69/72 |
| By capture | scan_clean 54/54, scan_skewed 53/54, photo 54/54, photo_dark 52/54 |
| Misses | C_06 father name (label read as "sjo, pio:"), C_08 class and section (faint text on a dark photo, no words returned). All `unreadable` with a sentence |
| Box overlap with the labelled box (IoU) | A 0.88 to 0.90, B 0.89 to 0.93, C 0.94 |
| Value area fully covered | 122/216: A boxes are the inside of the drawn rectangle; the labelled box includes the border. No text is cut |
| Layout test (same code, config only) | without C's label words: A 72/72, B 72/72, C 16/64; with them: C 69/72 |
| Doubtful placements on dev | 0 |
| Time per sheet | about 2.3 s (locate about 0.7 s, orientation the rest) |

Label reading tried on dev (labels found of 200): page OCR psm 3 179, psm 11 140, both merged 190, page at 2x 186; stacked text lines 192, and 197/200 value boxes once matched.

## Phase 5 measurements
Rerun with `uv run python scripts/compare_engines.py` (table in `docs/REPORT.md` section 6) and `make eval`.

| Check | Result |
|---|---|
| Engines chosen | name EasyOCR + TrOCR second reading, code EasyOCR, date EasyOCR, text Tesseract, digits EasyOCR |
| Student name / father name exact | 16/24 / 11/23; every other name refused (engines disagreed), none wrong |
| Roll number / refusals | 19/19 / 5/5 |
| CER printed / handwritten (final values) | 14.8% (122/822) / 32.8% (268/816) |
| Wrong values still marked `ok` | registration 11, subject code 9, subject 6, semester 5, section 5, class 3, date 1: Phase 6 format checks must catch them |
| Empty boxes | 3 dev boxes: ink 0.0 after rules are erased; smallest writing 0.002; threshold 0.0005 |
| Written roll (write-in band) | 13/24 read right; used only at confidence 0.9 or more (wrong readings reached 0.87); no false flags on dev |
| Silent errors | 0/24, because every record still says "not checked yet" |
| Time per sheet | mean 6.4 s with models preloaded (TrOCR's second reading of names is about 3.5 s) |

## Phase 6 measurements
Rerun with `make eval`, `uv run python scripts/choose_thresholds.py outputs/eval/<run>/per_sheet.csv`, and the CLI walk-through below.

| Check | Result |
|---|---|
| Silent errors: of unflagged / of all | 0/1 / 0/24 |
| Review rate | 23/24. Main causes: name engines disagree (8 student, 12 father), values that fail their format, the confidence thresholds, dark photos |
| Wrong values still marked `ok` | subject code 1, exam date 1, both on sheets flagged for other reasons |
| Complete records | 2/24 |
| CER on final values, printed / handwritten | 30.3% / 52.8%: values held for review count as fully missing, so refusing never improves CER |
| Thresholds (dev) | registration 0.9, subject code 0.7, subject name 0.7 (`outputs/phase6/thresholds.md`) |
| CLI walk-through | `batch data/dev/images`: 24 sheets, 23 need review, 0 failed. sheet_A_01 fixed (registration confirmed) and review finished: 2 audit rows; roll 06613186 kept in CSV, JSON and XLSX |
| App | launches on localhost (health ok); AppTest: fix a flagged sheet, choose a suggestion, audit rows |
| Time per sheet | about 7 s on this laptop, models preloaded |

## Phase 7: final test run
Run once, `outputs/eval/20261223-154253-test/`, on commit `c6b7800` (tag `v0.1.0-final-eval`, config `2712afb8ed8a`) after the user created `.final_eval_approved`. Not repeated; nothing tuned afterwards. Full table and failure cases in `docs/REPORT.md` sections 7 and 8.

| Metric | Dev (24) | Test (12) |
|---|---|---|
| Pages flat and upright | 24/24 | 11/12 (C_10 placed wrongly, probably upside down) |
| Field detection | 213/216 | 96/108 (9 of the 12 misses on C_10; 96/99 without it) |
| Roll number, one mark per column / refusals | 19/19 / 5/5 | 9/11 (2 held for review, none wrong) / 1/1 |
| Student / father name exact | 16/24 / 11/23 | 7/12 / 5/9 |
| Silent errors | 0/24 | 0/12 |
| Review rate | 23/24 | 11/12 |

## Phase 8 measurements
Rerun with `uv run python scripts/bad_input_batch.py` (writes `outputs/phase8/bad_input_batch.md`) and `uv run python -m pytest -m slow`.

| Input | Result | Reason given |
|---|---|---|
| 24 dev sheets | 24 stored, 0 failed | (as in the dev evaluation) |
| Corrupt file | failed | "The image file is damaged and cannot be opened. Scan or photograph it again." |
| Photo that is not a sheet | failed | "The page could not be found in the image. Retake the photo or scan with the whole sheet and all four corner squares visible." |
| Duplicate of a dev sheet | not processed again | "The same file as sheet_A_01.jpg; one record is kept." |
| Blank page | failed | page not found, plus "The image is almost white. Check that it is not blank or overexposed." (added after the run) |

Batch time 2.6 minutes for 28 files with one worker process. Slow tests: a sheet past the time limit is stopped and the batch goes on; a crashed worker is reported as a crash; the same file twice gives one record; logs hold ids and timings, not values or file names. Docker (2026-12-24, Docker Desktop 4.103 with 3.5 GB for its Linux VM):

| Measure | Result |
|---|---|
| Image size | 3.53 GB unpacked (`docker image ls` shows 5.03 GB: unpacked plus compressed), 1.5 GB compressed (Python packages 1.80 GB, OCR models 1.43 GB, system and base 0.29 GB) |
| `sheet_A_01.jpg` with `--network none` | read in 32 s; all 10 fields have the same value and status as the Windows run |
| Peak memory, one sheet | 2.07 GB = 1.93 GiB (2,068,230,144 bytes, `memory.peak` of the container: EasyOCR, Tesseract and TrOCR loaded) |
| App | health check `ok`, page HTTP 200, user `app` (not root), published on 127.0.0.1 only; idle 71 MiB |
| Build time | about 25 minutes on this connection (downloads about 2 GB) |

The first build mixed CPU torch with the PyPI torchvision, and EasyOCR failed on every text field (the sheet was sent to review with those fields empty, nothing guessed). Fixed test-first (`tests/unit/test_lock_file.py`, DECISIONS 102).

## Final deliverables (MASTER_PROMPT section 10)

| Deliverable | Where |
|---|---|
| Source code, README from clone to first result | `src/`, `app/`, `README.md` |
| Sample dataset, labels, annotated field-detection images | `data/dev/` (24 sheets, labels), `docs/images/` |
| Extracted CSV and JSON records | `docs/samples/dev_records.{csv,json,xlsx}` |
| Evaluation results with all section 7 metrics | `docs/REPORT.md` section 7, full summaries in `docs/results/{dev,test}_summary.md` |
| Technical report: methods, limitations, improvements | `docs/REPORT.md` |
| Streamlit demo, demo script, questions and answers | `app/streamlit_app.py` (`make app`), `docs/DEMO.md` |
| DECISIONS, HANDOVER, architecture diagrams that match the code | `docs/DECISIONS.md`, `docs/HANDOVER.md`, `docs/ARCHITECTURE.md` |

Still with the user: a full rehearsal of the demo on the demo laptop.

## Audit 2026-12-28: code compared with PHASES.md
Commands run today: `uv run ruff check .` (all checks passed), `uv run python -m pytest -q` (254 passed, 22 deselected), `uv run python -m pytest -q -m slow` (22 passed). `make eval` was not rerun; the dev numbers above are from the Phase 6 to 8 runs.

**Done, and the code is there:** every ticked box in Phases 0 to 8. The Phase 3 write-in cross-check box is unticked on purpose: it moved to Phase 5 (DECISIONS 47) and is built in `pipeline/recognise.py`, with 4 tests in `test_recognise.py`.

**Not done:**

| Item | Why |
|---|---|
| Full demo rehearsal on the demo laptop (Phase 7) | The user has to do it |
| Phase 9 backend | Not requested (user, 2026-12-22) |
| `SECURITY.md` "Before using real sheets" list (permission, named owner, retention period, encrypted disk, access list, legal check) | For the institution, before any real sheet is used. None of it is ticked |

**Built but never tested automatically** (checked by hand once, or not at all):

| Item | What exists | Gap |
|---|---|---|
| CLI commands `batch`, `review-list`, `export`, `delete`, `purge`, `stats`, `export-corrections`, `evaluate` | The service functions behind them have tests (`test_storage.py`, `test_evaluate.py`) | Only `extract` is run through the CLI in a test (`test_extract.py`). The option parsing and printed output of the other commands are untested |
| `batch --workers N` with N > 1 | Worker pool in `service.py` | The slow tests use one worker with a time limit. No test runs two or more workers |
| App pages Extract and Records (upload, run, search, download) | `app/streamlit_app.py` | App tests cover only Review queue and Monitoring. Extract was checked by hand in Phase 6 |
| Docker image, offline run | `Dockerfile` | Manual run on 2026-12-24 only. No automated test, and nothing reruns it after code changes |
| No network at runtime | EasyOCR `download_enabled=False`, models checked by SHA-256 | Shown only by the manual Docker `--network none` run. No test blocks the network |
| `.streamlit/config.toml` (localhost only, usage statistics off, 25 MB upload limit) | Config file | Read by hand. No test checks the values |
| SQL parameters only, `yaml.safe_load` | `storage/db.py`, `config.py` | Checked by reading the code. No test |
| Layout test, engine comparison, contact sheet, annotated images, threshold choice, bad-input batch | `scripts/*.py` | Each ran once and its numbers are recorded above. The scripts have no tests of their own |
| `make models` download scripts | `scripts/download_models.{ps1,sh}` | Run by hand at setup. No test |

**Found that day:** `make test` and `make check` failed on this laptop because Windows Application Control blocked `pytest.exe`; `streamlit.exe` was blocked too, so `make app` failed as well. **Fixed 2026-12-29** (DECISIONS 104): the Makefile now runs `uv run python -m pytest` and `uv run python -m streamlit`, kept so by `tests/unit/test_makefile.py` (written first, failed 2/2, then passed). Measured after the fix: `make check` 256 passed, 22 deselected; the app started through the `make app` command answered health `ok` and page HTTP 200.

## Dev metrics over time
Add a row after each `make eval` of the real pipeline. Use counts, such as 19/19.

| Date | Commit | Pages upright | Roll (single mark) | Refusals | Field detection | CER printed | CER handwritten | Silent errors |
|---|---|---|---|---|---|---|---|---|
| 2026-12-23 | Phase 2 | 24/24 | 0/19 (not built) | 0/5 (not built) | 0/216 (not built) | n/a | n/a | 0/24 (all flagged) |
| 2026-12-23 | Phase 3 | 24/24 | 19/19 | 5/5 | 24/216 (roll grid only) | n/a | n/a | 0/24 (all flagged) |
| 2026-12-23 | Phase 4 | 24/24 | 19/19 | 5/5 | 213/216 | n/a | n/a | 0/24 (all flagged) |
| 2026-12-23 | Phase 5 | 24/24 | 19/19 | 5/5 | 213/216 | 14.8% (122/822) | 32.8% (268/816) | 0/24 (all flagged) |
| 2026-12-23 | Phase 6 | 24/24 | 19/19 | 5/5 | 213/216 | 30.3% (249/822) final | 52.8% (431/816) final | 0/1 unflagged, 0/24 all |

## Known problems

| Problem | Sheets | Plan |
|---|---|---|
| Unstable internet: Python downloaders hang | n/a | Models fetched with resumable curl (`make models`), then used offline; weights checked by SHA-256 (Phase 8) |
| TrOCR adds made-up digits after a name, probably from the empty space right of the writing | A_01, A_03 smoke crops | Phase 5: trim crops to the ink before TrOCR, then measure |
| Windows Application Control blocks the `bubblesheet.exe` launcher each time uv rebuilds it | n/a | Run `uv run python -m bubblesheet.cli ...`; the Makefile does |
| The same block hit `pytest.exe` and `streamlit.exe` on 2026-12-28, so `make test`, `make check` and `make app` failed | n/a | Fixed 2026-12-29: the Makefile uses `python -m` (DECISIONS 104) |
| Look-alike characters in codes (`I`/`1`, `O`/`0`, `S`/`5`) and junk on dark C photos | registration, subject code | Phase 6: format checks, swaps only where the format fixes the character type |
| Handwritten free text (semester, class, section) is weak for every engine: CER about 50% | short fields | Phase 6 one_of lists and patterns turn these into review, not wrong values |
