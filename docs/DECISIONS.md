# Decisions

One row per decision. Do not delete old rows. If a decision changes, add a new row that names the old one.

| No. | Phase | Decision | Reason | Alternative |
|---|---|---|---|---|
| 1 | Plan | Bubbles are the main source for the roll number | More reliable than reading handwriting | OCR on the written digits |
| 2 | Plan | Find fields by label words | Works across layouts without fixed positions | One template per form |
| 3 | Plan | EasyOCR, Tesseract and TrOCR compared, then chosen per field type | The brief asks for a comparison | One engine for everything |
| 4 | Plan | A blank or double-marked column makes the whole roll number `null` | The brief says not to guess | Fill the gap from the written number |
| 5 | Plan | SQLite for storage | One file, no server | CSV only, PostgreSQL |
| 6 | Plan | Streamlit app, no FastAPI for now | Enough for the demo. The user will ask if the lead wants a backend | FastAPI with a separate frontend |
| 7 | Plan | PDF pages get a sheet ID from the file hash and page number | All pages of a PDF share one file hash | Hash the rendered image |
| 8 | Plan | Human corrections survive reprocessing | A person's check outranks a new machine reading | Overwrite everything |
| 9 | 0 | Python 3.12 (managed by uv), not the installed 3.13 | Every pinned package, including torch and EasyOCR, ships Windows wheels for 3.12 | Python 3.13 |
| 10 | 0 | `uv` for the environment, `uv.lock` as the lock file | Exact versions for all 102 packages in one file, fast installs, already on this laptop | pip-tools, Poetry |
| 11 | 0 | Dependencies: opencv-python-headless (<5), numpy, easyocr 1.7.2, pytesseract, transformers, torch, rapidfuzz, pydantic, pandas, pyyaml, pypdfium2, openpyxl, pillow, streamlit, typer; dev: pytest, ruff | The tool table in `MASTER_PROMPT.md` §4. EasyOCR itself depends on the headless OpenCV, so only one OpenCV package is installed | opencv-python, OpenCV 5.x |
| 12 | 0 | CPU only (`ocr.device: cpu`), batch workers 1 | Demo laptop: Ryzen 5 7430U, 7.4 GB RAM, no GPU. Each worker loads its own models | GPU, several workers |
| 13 | 0 | Tesseract 5.4 (UB Mannheim build) installed with winget; path kept in `config/default.yaml`, env `TESSERACT_CMD` overrides | The installer does not add it to PATH | Add to PATH by hand |
| 14 | 0 | GNU Make 4.4 installed with winget (`ezwinports.make`) | The Makefile works as written on Windows | A PowerShell task script |
| 15 | 0 | Guard hook matches `Read\|Edit\|Write\|Bash\|PowerShell\|Grep\|Glob\|NotebookEdit` | On Windows the shell tool is PowerShell, so `Bash` alone would miss every command | Only the tools named in the spec |
| 16 | 0 | Guard also blocks a Grep whose search folder contains `data/test_locked` | A search from the repo root reads the test labels without naming the folder | Rely on deny rules alone |
| 17 | 0 | Hook runs with the system `python` (stdlib only), exec form, without `onFailure: block` | Works before the venv exists; a broken hook should not lock out every tool. The deny rules are a second layer | Fail closed |
| 18 | 0 | Deny rules also stop Claude writing `.final_eval_approved` | Only the user may create the approval file | Trust alone |
| 19 | 0 | `make test` skips tests marked `slow` (pytest `addopts`); `make test-all` runs them | The fast suite stays short | Separate test folders only |
| 20 | 0 | OCR models are downloaded once during setup (EasyOCR with resumable `curl` into `~/.EasyOCR/model`, TrOCR into `models/trocr-base-handwritten/`, both with resumable `curl` in `scripts/download_models.ps1`) and are then used offline | EasyOCR's and huggingface_hub's downloaders both hung on this laptop's unstable connection | Let each library download on first use |
| 21 | 0 | `make_dataset.py` is excluded from ruff and left unchanged | It is the supplied generator; editing it would change the dataset's origin | Reformat it |
| 22 | 0 | `data/test_locked/` is git-ignored (changes ARCHITECTURE §6, which said it goes in git) | `git grep` or `git show` could read test answers without naming the folder, past the guard. Also keeps test answers off GitHub if the repo is ever pushed | Commit it, as first planned |
| 23 | 1 | A roll number on a sheet with a blank or double-marked column is scored as "refuse": `refused` is right, any value is `wrong_value` | The bubbles cannot give the true number, so a value there was guessed (`MASTER_PROMPT.md` §3) | Count a value equal to the true number as correct |
| 24 | 1 | Silent error = a sheet marked review not required with a `wrong_value`, `invented` or `missed` field, or a field with something to read left out of the record (`not_reported`; added after the Phase 1 review) | Each puts a wrong value into a record nobody will check. `empty` versus `absent` is counted separately as `wrong_status` | Count only `wrong_value` |
| 25 | 1 | Correct refusal needs the roll number `refused` and the record flagged or failed | "Returned null and asked for review" (`MASTER_PROMPT.md` §7). A field that is simply missing from the record is not a refusal | Accept any null roll number |
| 26 | 1 | Field detection maps both boxes with the label's homography and compares quadrilaterals in the original image (OpenCV `intersectConvexConvex`) | As the spec says; it measures location apart from rectify errors. After a homography the boxes are no longer rectangles, and bounding rectangles would inflate the overlap on skewed sheets | Map the detected box with the record's own `flat_to_image`; bounding rectangles |
| 27 | 1 | Two stand-in pipelines, `nothing` and `oracle` (dev labels only) | Shows the evaluator gives the worst and best scores before any stage exists | Only the dummy that returns nothing |
| 28 | 1 | `make eval` runs `python -m bubblesheet.cli` instead of the `bubblesheet.exe` launcher | Windows Application Control blocked the launcher after uv rebuilt it (os error 4551) | Ask the user to allow the file |
| 29 | 1 | Ruff treats `typer.Option` as safe in argument defaults (`extend-immutable-calls`) | That is how Typer declares options | Typer's `Annotated` style |
| 30 | 1 | No new dependency in Phase 1. Levenshtein distance from RapidFuzz, image size from Pillow, both already locked | Rule 22 | `python-Levenshtein`, `jiwer` |
