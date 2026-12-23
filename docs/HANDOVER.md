# Handover

For the next person or Claude session. Keep it short enough to read in two minutes, and rewrite the first three sections at the end of every session.

## Current state
- **Phase:** 0 built. Waiting for the user's "continue" to start Phase 1.
- **Works:** `make check` (ruff + 20 fast tests), `make unpack`, `make models`, `make smoke`. Git repository, local only (no GitHub remote).
- **Ready:** environment from `uv.lock` (Python 3.12), dataset split into `data/dev/` (24) and `data/test_locked/` (12), guard hook and deny rules in `.claude/`.
- **Measured so far:** Tesseract and EasyOCR read dev `sheet_A_01` crops correctly (see `PROGRESS.md`). ID bubble fill scores from the starter notes: empty at most 0.19, filled at least 0.81, faint 0.32 to 0.38.

## Next action
If the TrOCR smoke row in `PROGRESS.md` still says pending, run `make models` then `uv run python scripts/smoke_ocr.py --engines trocr`. Then Phase 1: Pydantic models, config loading, metrics with hand-worked tests, evaluator on a dummy pipeline.

## Open questions

| Question | Who decides | Needed by |
|---|---|---|
| Does the lead want a FastAPI backend? | User said not now (2026-12-22) | Phase 9 |
| Can we collect about 6 real, hand-filled sheets with invented details? | User | Phase 5 |
| Move `dataset/` and `bubble_sheet_dataset.zip` out of the repository? | User | Before Phase 1 |
| Push to GitHub? If so, private, and with or without the test split? | User | Any time |

Answered: the demo runs on the user's laptop, AMD Ryzen 5 7430U, 7.4 GB RAM, no GPU (2026-12-22).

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
