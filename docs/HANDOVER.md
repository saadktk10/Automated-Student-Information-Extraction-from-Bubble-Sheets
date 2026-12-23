# Handover

For the next person or Claude session. Keep it short enough to read in two minutes, and rewrite the first three sections at the end of every session.

## Current state
- **Phase:** 6 built. Waiting for the user's "continue" to start Phase 7 (the one final test run).
- **Works:** `make check` (ruff + 232 fast tests), slow tests (`uv run pytest -m slow`, 17), `make eval`, `make app`, CLI `extract`, `batch [--resume] [--workers N]`, `review-list`, `export --format csv|json|xlsx --out FILE`, scripts in `scripts/`.
- **Built:** Phases 1 to 3 (evaluator, flat page, roll number) and Phase 4 `pipeline/locate.py`: text lines read in one stacked Tesseract call, label matching, value regions, one-to-one assignment. Phase 5 reads every field and cross-checks the handwritten roll. Phase 6: `pipeline/validate.py`, `storage/{db,files,export}.py`, `service.py` (all methods), `app/streamlit_app.py`. Data lives in `outputs/` (`bubblesheet.db`, `sheets/<id>/`).
- **Git:** commits as `saadktk10`, no AI co-author lines; pushed over SSH to `github.com:saadktk10/...` (public). Push only when the user asks.
- **Measured so far (dev):** pages 24/24; roll 19/19, refusals 5/5; detection 213/216; silent errors 0/24; review rate 23/24; about 7 s per sheet. See `PROGRESS.md`.
- **Watch:** OMR rules use the fill score minus the grid median, at 0.10 (not the spec's raw 0.25; DECISIONS 42). A roll reading is trusted only with a roll label beside the grid (DECISIONS 49). A `doubtful` field location (DECISIONS 60) must never be read as `ok` in Phase 5.

## Next action
Phase 7: freeze code and config, tag the commit, and ask the user to create `.final_eval_approved` (never create it yourself). Then run the final test evaluation once (EVALUATION.md, "The final test run"), report the numbers as they are, and complete `REPORT.md` (results, failure cases with images, limitations, improvements) and `DEMO.md`. Do not tune after the test run.

## Open questions

| Question | Who decides | Needed by |
|---|---|---|
| Does the lead want a FastAPI backend? | User said not now (2026-12-22) | Phase 9 |
| Can we collect about 6 real, hand-filled sheets with invented details? | User | Phase 5 |

Answered: the demo runs on the user's laptop, AMD Ryzen 5 7430U, 7.4 GB RAM, no GPU (2026-12-22). The dataset zip and folder are out of the repository (2026-12-23). Code is on GitHub, public, without the test split (2026-12-23).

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
