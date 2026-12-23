# Progress

**Current phase:** 0, built, waiting for the user's "continue"
**Last updated:** 2026-12-23

| Phase | Status | Key result | Commit |
|---|---|---|---|
| 0 Harness and setup | Done | `make check` 20/20 fast tests pass; guard blocks test reads and allows dev reads; Tesseract and EasyOCR read a dev crop correctly | see `git log` |
| 1 Contracts and evaluation | Not started | | |
| 2 Flat page | Not started | | |
| 3 Roll number demo | Not started | | |
| 4 Find the fields | Not started | | |
| 5 Read the text | Not started | | |
| 6 Complete product | Not started | | |
| 7 Final evaluation | Not started | | |
| 8 Hardening | Not started | | |
| 9 Backend | Not now (user, 2026-12-22) | | |

## Phase 0 measurements
Rerun with `make check` and `uv run python scripts/smoke_ocr.py --engines <name> [--field <field>]`.
Laptop: AMD Ryzen 5 7430U, 7.4 GB RAM, no GPU, Windows 11. Times include loading the model.

| Engine | Crop (dev `sheet_A_01`, printed) | Read | Engine score | Time |
|---|---|---|---|---|
| Tesseract 5.4.0 | student_name | `Muhammad Ali` (matches label) | 0.96 | 1.5 s |
| Tesseract 5.4.0 | exam_date | `08/11/2024` (matches label) | 0.96 | 0.6 s |
| EasyOCR 1.7.2 | student_name | `Muhammad Ali` (matches label) | 0.90 | 7.6 s |
| TrOCR base handwritten | student_name | pending: model still downloading | | |

Environment: Python 3.12.14, opencv-python-headless 4.14.0 (only OpenCV package), torch 2.16.0+cpu, transformers 4.57.6, numpy 2.5.5. EasyOCR runs with OpenCV 4.14; torch prints two deprecation warnings, nothing fails.

## Dev metrics over time
Add a row after each `make eval`. Use counts, such as 19/19.

| Date | Commit | Pages upright | Roll (single mark) | Refusals | Field detection | CER printed | CER handwritten | Silent errors |
|---|---|---|---|---|---|---|---|---|

## Known problems

| Problem | Sheets | Plan |
|---|---|---|
| Unstable internet: Python downloaders hang | n/a | Models fetched with resumable curl (`make models`), then used offline |
| Original `dataset/` folder and `bubble_sheet_dataset.zip` still hold the test labels outside `data/test_locked/` | test split | User to move both out of the repository (asked 2026-12-23) |
