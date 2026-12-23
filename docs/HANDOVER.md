# Handover

For the next person or Claude session. Keep it short enough to read in two minutes, and rewrite the first three sections at the end of every session.

## Current state
- **Phase:** 2 built. Waiting for the user's "continue" to start Phase 3.
- **Works:** `make check` (ruff + 128 fast tests), slow tests (`uv run pytest -m slow`), `make eval` (real pipeline: intake, quality, rectify, upright), `scripts/contact_sheet.py`, `--pipeline oracle|nothing`.
- **Built:** Phase 1 contracts, config and evaluator. Phase 2 `pipeline/{intake,quality,rectify,run,errors}.py` and `ocr/{base,tesseract_engine}.py`. Records have no fields yet and always say "Fields are not read yet".
- **Git:** commits as `saadktk10`, no AI co-author lines; pushed over SSH to `github.com:saadktk10/...` (public). Push only when the user asks.
- **Measured so far:** 24/24 dev pages flat and upright, corner error median 0.69 px, max 2.14 px, 2.0 s per sheet. See `PROGRESS.md`.

## Next action
Phase 3: find the ID grid (circles grouped into a 10-row grid near a roll label, MCQ blocks rejected), score fills against local paper brightness, decode with the 0.25 rules, and an `extract` command that returns the roll number. Done when roll 19/19 and refusals 5/5 on dev, and no MCQ bubble is read as an ID. Orientation's Tesseract words could be reused for the roll label.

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
