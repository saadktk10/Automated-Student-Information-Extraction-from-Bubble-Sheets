# Phase task list

The order and the "done when" test for each phase are in `MASTER_PROMPT.md` section 8. This is the working checklist. Tick a box only after checking the result.

## Phase 0: Harness and setup
- [x] Read all documents in this starter pack and report any conflict
- [x] Repository, environment, lock file, Makefile, `.gitignore`
- [x] Confirm that EasyOCR works with the chosen OpenCV version (4.14.0, headless)
- [x] Unpack and split the dataset, then ask the user to move the zip away (moved by 2026-12-23)
- [x] Guard hook, deny rules, and a demonstration of both
- [x] Each OCR engine reads one dev crop (TrOCR runs, but adds made-up digits after the name; see `PROGRESS.md`)

## Phase 1: Contracts and evaluation
- [x] Types, including the rule that only `ok` has a value
- [x] Config loading with clear errors
- [x] Metrics and hand-worked tests
- [x] Evaluator on a dummy pipeline

## Phase 2: Flat page
- [x] Intake and quality
- [x] Markers, page outline, deskew, clear failure
- [x] Orientation
- [x] Contact sheet of 24 pages, corner error table

## Phase 3: Roll number demo
- [x] Grid detection that rejects MCQ blocks
- [x] Fill scores and decoding
- [x] `extract` command and annotated image
- [x] 19 of 19 single-mark sheets correct, 5 of 5 others refused
- [ ] Write-in digit cross-check (spec 6.5 step 7): needs field OCR, moved to Phase 5

## Phase 4: Find the fields
- [x] Synonyms and label matching
- [x] Value regions for the three styles
- [x] Annotated images for all dev sheets
- [x] Layout test: third layout through config only

## Phase 5: Read the text
- [x] Write-in digit cross-check for the roll number (moved from Phase 3, DECISIONS 47): flag a confident disagreement, offer the reading as a suggestion, never fill a digit
- [x] Engine adapters and fake engine
- [x] Line removal and blank detection
- [x] Engine comparison table
- [x] Engine choice per field type

## Phase 6: Complete product
- [x] Validation and review reasons
- [x] SQLite, corrections, reprocessing
- [x] CSV, JSON and XLSX export
- [x] Batch mode
- [x] App: Extract, Review queue, Records

## Phase 7: Final evaluation and submission
- [x] Freeze, tag, get approval, run test once (tag `v0.1.0-final-eval`, run `20261223-154253-test`)
- [x] `REPORT.md`, `DEMO.md`, `README.md`
- [x] Every item in `MASTER_PROMPT.md` section 10 (checklist in `PROGRESS.md`)
- [ ] Full rehearsal of the demo: the user, on the demo laptop

## Phase 8: Real-world hardening
- [x] Resume, timeouts, structured logs
- [x] Retention, delete and purge commands
- [x] Checks in `SECURITY.md`
- [x] Docker image tested without network (2026-12-24: 3.53 GB, peak 2.07 GB, same result as Windows)
- [x] Monitoring page and corrections export
- [x] Bad-input batch

## Phase 9: Backend, only on request
- [ ] Agree the open questions in `API.md` first (hosting answered 2026-12-29: free Hugging Face Space; start not before 2027-01-01)
