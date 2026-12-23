# MASTER PROMPT: Student Information Extraction from Bubble Sheets

You are the lead engineer on this project. Design, build, test and document a complete system that takes a scanned or photographed bubble sheet and returns a structured student record. Work in this repository, in phases, and prove each phase works by measuring it before you start the next.

I am a student building this for my lead, who will ask me to demonstrate and explain it. Keep the code readable, and at the end of each phase explain in plain language what you built and why.

---

## 1. How to work

1. **Set up the harness first (Phase 0).** This file, `MASTER_PROMPT.md`, stays in the repository root as the specification. Re-read the relevant section at the start of every phase.
2. **One phase at a time.** At the end of each phase: run the checks, show me the measured numbers and one or two example images, update `docs/PROGRESS.md` and `docs/HANDOVER.md`, commit, then stop and wait for me to say "continue".
3. **Report only what you measured.** Every accuracy or speed number must come from a command I can rerun. If a target is missed, say so, show the failing sheets and propose a fix. Never lower a target, delete a test or special-case a sheet to make a number look better.
4. **Decide small things yourself** and record them in `docs/DECISIONS.md` (one line: choice, reason, alternative). Ask me only when a choice changes scope, costs money, sends data outside this machine, or deletes my files.
5. **Look at the images.** When a stage fails, save and view its intermediate image before changing code.
6. **Check current documentation** for library APIs and versions instead of relying on memory.
7. **Do not over-build.** Prefer plain functions and small modules. Add an abstraction only where this spec asks for one.
8. **Use the starter documents.** `AGENTS.md` lists the design files already in `docs/`. They add detail to this prompt. Extend them as you build and never replace them with empty versions. If one disagrees with this prompt, this prompt wins: tell me and fix the document.

---

## 2. What the system must do

### Fields

| Key | Notes |
|---|---|
| `student_name`, `father_name` | Printed or handwritten |
| `roll_number` | String, 8 digits in the starter dataset. Leading zeros must survive everywhere |
| `registration_number` | String, for example `2026-GCU-26434` |
| `class`, `semester` | A sheet normally has one or the other |
| `section` | Usually one letter |
| `subject_name`, `subject_code` | For example `Chemistry`, `CHM-110` |
| `exam_date` | Keep the raw text, and also store ISO `YYYY-MM-DD` |
| `other_fields` | Any other labelled identification field, as key and value |

### In scope
Scans and photos, printed and handwritten text, uneven light, rotation (including upside down), perspective, several layouts, ID bubble decoding, validation, human review, CSV and JSON export, evaluation, a demo app.

### Out of scope. Do not build these
- Detecting or grading MCQ answers, matching answer keys, or calculating marks. MCQ bubbles are on the sheets and must be ignored. Only identification bubbles may be decoded.
- Training or fine-tuning a model. Use pretrained OCR and report its limits.
- A FastAPI backend, login system or cloud deployment. These are Phase 9, and only if I ask.

### Rules that are never broken
1. **Never guess.** An absent, empty, unreadable or ambiguous field has `value: null` and a status that says why.
2. **IDs are strings** in code, JSON, CSV, the database and the UI. Read CSVs with `dtype=str`.
3. **Every record links back to its original image** by filename and SHA-256 hash.
4. **No fixed absolute pixel coordinates** for finding fields. Find them from labels, lines and bubble patterns.
5. **Everything runs locally.** Student data never goes to a cloud API. No LLM is called at runtime.
6. **Originals are never modified.**

---

## 3. The dataset

I will place `bubble_sheet_dataset.zip` in the repository root. If it is missing, stop and ask me for it. It contains:

- `dataset/images/`: 36 captured sheets. **This is the only valid pipeline input.**
- `dataset/clean/`: the same sheets before capture, flat and straight. For debugging only.
- `dataset/labels/*.json`: per sheet, `ground_truth`, `field_modes`, `omr` (marks per column, `condition`), `expected_review`, `empty_fields`, `field_boxes_clean`, `ignore_regions_clean`, `clean_to_image_homography`.
- `dataset/ground_truth.csv`, and `dataset/splits.csv` with 24 dev and 12 test sheets.
- `make_dataset.py`: the generator.

All students are fictional. Clean sheets are 1240 x 1754 px (A4 at 150 DPI).

### Three layouts

| | A | B | C |
|---|---|---|---|
| Style | Label left, boxed value right | Two-column grid, small label above the value inside the cell | Inline label, then an underline |
| Labels | Student Name, Father's Name, Registration No., Semester, Section, Subject, Subject Code, Exam Date | Name of Candidate, Father / Guardian Name, Registration #, Roll # (in words/digits), Semester, Section, Paper / Subject, Paper Code, Date of Exam | Candidate:, S/O, D/O:, Class:, Sec:, Reg. No:, Subject:, Code:, Date: |
| ID bubbles | Right, "ROLL NUMBER" | Left, "ROLL NO. (fill bubbles)" | Left, "Seat / Roll No." |
| Watch out for | | Candidate Signature cell, which is not a name field | Has class, not semester |

The ID grid has 8 columns, digits 0 to 9 from top to bottom, and a row of write-in boxes above it.

### Facts and traps already checked in this data
- **Corner markers can be cut off.** Each sheet has four solid black corner squares, but on some skewed scans the image border clips them. In the dev set, `sheet_A_02` has all four clipped and `sheet_B_06` has two. A clipped square's centroid is wrong. On the skewed dev scans the *inner* corner of every marker (the one nearest the page centre) stays visible, so use inner corners.
- **The markers look the same at 0 and 180 degrees**, so they cannot tell you which way is up. `sheet_A_06` is upside down. Use text to decide.
- **ID bubble darkness separates cleanly once the page is flat.** I define fill as `1 - mean(bubble interior) / local paper brightness`. On the dev set, using the labelled geometry, empty bubbles scored at most 0.19, normal filled bubbles at least 0.81, and deliberately faint marks 0.32 to 0.38. Your detected geometry will be a little noisier. Use this as the starting point and confirm it.
- **Blank and double-marked columns:** `ground_truth.roll_number` still holds the full true number, while `omr.decoded` has `?` in that position. The right output is `null` plus review, not the true number.
- **`null` in `ground_truth` has two meanings.** If the field is in `empty_fields`, it is printed on the sheet but blank (`empty`). If it has no box in `field_boxes_clean`, the layout does not have it (`absent`).
- **`expected_review` is true for every `photo_dark` sheet**, even when it can be read correctly. Report review agreement with and without `photo_dark`, and do not tune the system just to match that label.
- **Faint single marks** should decode normally when the margin is clear. A faint mark alone does not need review.
- **The handwriting is computer fonts**, not real pens. Results on real handwriting will probably be worse. Say this in the report.

### Preventing data leaks
- Tune only on dev. The 12 test sheets are for one final run in Phase 7.
- Do not use the name, father, subject or code lists in `make_dataset.py` as a dictionary, correction list or prior. That would be cheating.
- An institution's own subject catalogue may be supplied as optional config. It is off by default and off during evaluation.
- I may add real sheets in `data/real/` with the same label format. Evaluate them separately and never mix their numbers with the synthetic ones.

---

## 4. Architecture

### Data flow

```
image or folder
  -> 1 Intake          validate file, EXIF rotate, hash, assign sheet_id
  -> 2 Quality check   blur, brightness, resolution
  -> 3 Rectify         find page, fix perspective, fix rotation -> flat 1240x1754
  -> 4 Enhance         a gray version for OCR, a normalised one for OMR
  -> 5 Locate          OCR words -> match labels -> value regions; find ID grid
  -> 6 Recognise       text by OCR, ID bubbles by OMR
  -> 7 Validate        normalise, check format, cross-check, set status
  -> 8 Store           SQLite record + crops + annotated image
  -> 9 Review          human fixes flagged fields; audit trail kept
  -> 10 Export         CSV and JSON
```

### Layers. Dependencies point downward only

1. **Interfaces:** CLI and Streamlit app. No business logic here.
2. **Service:** `ExtractionService` with `process_image`, `process_batch`, `get_record`, `list_review_queue`, `apply_correction`, `export`. The interfaces call only this, so a FastAPI layer can be added later without touching the pipeline.
3. **Pipeline:** the stages above, each a function with typed input and output.
4. **Engines and storage:** OCR adapters, SQLite repository, file store.

### Repository

```
MASTER_PROMPT.md                 this specification
CLAUDE.md  AGENTS.md  README.md
pyproject.toml
Makefile
Dockerfile
.claude/settings.json
.claude/hooks/guard_test_split.py
.claude/agents/phase-reviewer.md
config/default.yaml              thresholds, paths, engine choices
config/fields.yaml               label synonyms, validators, required flags
docs/  RULES.md  ARCHITECTURE.md  DESIGN.md  UI.md  DATA.md
       EVALUATION.md  TESTING.md  SECURITY.md  OPERATIONS.md  API.md
       PHASES.md  PROGRESS.md  DECISIONS.md  HANDOVER.md
       REPORT.md  DEMO.md  GLOSSARY.md
data/  dev/  test_locked/  real/
src/bubblesheet/
  models.py  config.py  service.py  cli.py
  pipeline/  intake.py quality.py rectify.py enhance.py locate.py
             omr.py recognise.py validate.py annotate.py run.py
  ocr/       base.py easyocr_engine.py tesseract_engine.py trocr_engine.py
  storage/   db.py files.py export.py
  evaluation/ metrics.py evaluate.py failures.py
app/streamlit_app.py
tests/  unit/  integration/
outputs/                         git-ignored
```

### Tools

| Need | Use |
|---|---|
| Language | Python 3.11 or newer, whichever version all pinned packages support |
| Vision | OpenCV (`opencv-python-headless`), NumPy |
| Main OCR | EasyOCR |
| Second OCR | Tesseract through `pytesseract`, limited to the right characters for IDs and dates |
| Handwriting comparison | TrOCR `microsoft/trocr-base-handwritten`, on single-line crops |
| Label matching | RapidFuzz |
| Data, config | Pydantic v2, pandas, PyYAML |
| PDF input, XLSX output | `pypdfium2`, `openpyxl` |
| Storage | SQLite |
| App, CLI | Streamlit, Typer |
| Quality | pytest, ruff |

Pin exact versions in a lock file. EasyOCR's last release (1.7.2) dates from 2024 and OpenCV now has a 5.x line, so test that they work together in Phase 0 and pin OpenCV 4.x if they do not. Install only one OpenCV package. The system must run on CPU; use a GPU only if one is present. Load each OCR model once per process.

---

## 5. Data contract

```json
{
  "schema_version": "1.0",
  "sheet_id": "9f2c1ab04d11",
  "source": {"filename": "sheet_A_01.jpg", "sha256": "...", "width": 1240, "height": 1754},
  "processed_at": "2026-01-01T10:00:00Z",
  "pipeline_version": "0.1.0",
  "status": "review_not_required",
  "review_reasons": [],
  "quality": {"blur": 0.0, "brightness": 0.0, "warnings": []},
  "rectification": {"method": "markers", "rotation_deg": 0, "confidence": 0.0},
  "fields": {
    "roll_number": {
      "value": "06613186",
      "raw": "06613186",
      "status": "ok",
      "confidence": 0.0,
      "method": "omr",
      "box": [0, 0, 0, 0],
      "crop_path": "crops/9f2c1ab04d11/roll_number.png",
      "alternatives": [],
      "issues": [],
      "corrected_by_human": false
    }
  },
  "timings_ms": {"total": 0}
}
```

**Field status** is exactly one of:
- `ok`: read, and passed its checks
- `empty`: the label is there but nothing is written
- `absent`: this layout does not have the field
- `unreadable`: there is writing but it cannot be read reliably
- `ambiguous`: conflicting evidence, such as two bubbles filled in one column

Only `ok` carries a value. Other readings go in `raw` and `alternatives` for the reviewer.

**Record status** is `review_not_required`, `review_required`, `reviewed` or `failed`. In the UI, show the first as "Review not required".

`sheet_id` is the first 12 characters of the image's SHA-256, so processing the same file twice updates one record instead of creating two. For a PDF, hash the file bytes plus the page number, because all its pages share one file.

The CSV has one row per sheet: `sheet_id`, `filename`, every field value, `status`, `review_reasons`. Excel removes leading zeros when it opens a CSV, so also offer an `.xlsx` export with ID columns stored as text. Prevent formula injection: text cells that start with `=`, `+`, `-` or `@` must not run as formulas.

**SQLite tables:** `sheets`, `fields`, `corrections` (old value, new value, who, when, reason) and `runs` (config hash, version, counts). A correction never erases the machine's original reading.

---

## 6. How each stage should work

These are recommended starting points. If measurement shows something better, use it and record why.

### 6.1 Intake and quality
- Accept JPG, PNG, TIFF and PDF (one sheet per page). Check the real file type, not just the extension. Set limits on file size and pixel count.
- Apply EXIF orientation. Hash the original bytes.
- Measure blur (variance of the Laplacian), brightness and resolution. Poor quality adds a warning. Reject only when the page cannot be found or read at all, with a message that tells the user what to do, such as "Retake the photo with all four corners visible".

### 6.2 Rectify
Try in order and record which method worked:
1. **Corner markers.** Threshold adaptively, find dark, solid, roughly square shapes near the page corners, take their inner corners and compute the homography. Check that the result is a sensible convex quadrilateral.
2. **Page outline.** Largest four-sided contour that is lighter than its surroundings.
3. **Deskew only.** Estimate the angle from long lines and text baselines.
4. **Fail clearly.** Record status `failed`. Never continue with a bad warp.

Then find the upright direction: test 0 and 180 degrees (and 90 and 270 if the page is landscape) with a quick OCR pass and keep the one that matches the most known labels.

### 6.3 Enhance
Compare grayscale, denoising, CLAHE, background division (image divided by a heavily blurred copy, for shadows) and adaptive thresholding. Keep a small table of which helped OCR and OMR on dev, for the report. OCR models often do better on clean grayscale than on hard black and white, so measure before you binarise.

### 6.4 Locate fields
1. Run OCR on the flattened page to get words with boxes. Mask or ignore the MCQ area.
2. Join neighbouring words into label candidates and match them against the synonyms in `config/fields.yaml` with RapidFuzz. Matching must handle `Father's Name`, `S/O, D/O:` and `Reg. No:`. Prefer the longest specific match, so `Subject Code` never matches `Subject` and `Father / Guardian Name` never matches a student name.
3. For each label, look for its value region in this order: the box or cell containing or next to it, the area above an underline to its right, the space to the right, the space below. Detect lines and boxes with morphology. Stop at the next label or line.
4. Choose the best one-to-one assignment of labels to regions over the whole page, using size, alignment and distance.
5. Remove printed lines and the label's own text from the crop before recognition.
6. Ignore `signature`.

`fields.yaml` holds words, validators and relative hints, never pixel positions. **Adding a layout should mean adding synonyms, not writing code.**

### 6.5 Decode ID bubbles (OMR)
1. Find circles or round contours of similar size and group them into a regular grid.
2. The ID grid has **10 rows** with digits 0 to 9, equal row and column spacing, and a roll or seat label nearby. The MCQ blocks have 4 options per row and more rows. Reject anything that does not fit the ID pattern.
3. Fit the full grid from the circles you found, so missing circles are filled in. Get the column count from the image, not from a constant.
4. Score each bubble's fill inside a circle smaller than its outline, relative to the local paper brightness.
5. For each column, sort the scores. Starting rule:
   - highest below 0.25: blank, so `?`
   - second highest at 0.25 or more: double mark, so `?`
   - otherwise: that digit, with confidence from the gap between the top two
6. Any `?` makes the whole roll number `ambiguous` with `value: null`. Keep `raw` as, for example, `0661?186`.
7. Read the write-in digits, and layout B's written roll number, as a **cross-check only**. If a confident reading disagrees with the bubbles, flag for review. Never use it to fill in a missing digit automatically. Offer it to the reviewer as a suggestion.

### 6.6 Recognise text
- Put every engine behind one interface: `recognise(crop, hint) -> text, confidence`.
- Before running OCR, measure the ink in the cleaned crop. Practically no ink means `empty`. OCR on a blank box tends to invent text.
- Compare EasyOCR, Tesseract and TrOCR on dev, split into printed and handwritten and by field type. Then choose an engine per field type using those numbers.
- When two engines agree, raise confidence. When they disagree on a name, flag it and store both.
- Engine confidence scores are not probabilities and do not compare across engines. Set each threshold from dev results.

### 6.7 Validate
Rules live in config so another institution can change them:
- `roll_number`: digits only, expected length 8
- `registration_number`: `^\d{4}-[A-Z]{2,5}-\d{5}$`
- `subject_code`: `^[A-Z]{2,4}-\d{3}$`
- `exam_date`: `DD/MM/YYYY`, a real calendar date
- `semester`: 1st to 8th. `class`: 9th to 12th. `section`: one letter
- names: letters, spaces, dots, hyphens and apostrophes, at least 2 characters

Swapping look-alikes such as `O` and `0` is allowed only where the format fixes the character type at that position. Log it in `issues` and keep the raw text. **Never autocorrect names.**

A record needs review if any expected field is `empty`, `unreadable` or `ambiguous`, any format check fails, confidence is under its threshold, sources disagree, the image has a serious quality warning, or two different sheets in one batch have the same roll number. Every reason must be a sentence a person can understand.

### 6.8 Review app (Streamlit)
- **Extract:** upload one or many sheets, watch progress, see the original beside the annotated sheet and the record.
- **Review queue:** flagged sheets first. Show each field's crop next to an editable value, the reason it was flagged and any suggestions. Save, or mark as unreadable.
- **Records:** search, filter by status, export CSV, JSON or XLSX.
- Colours: green for ok, amber for review, grey for empty or absent. Always add a text label as well.

### 6.9 CLI

```
bubblesheet extract IMAGE [--json out.json] [--annotate out.png] [--debug]
bubblesheet batch FOLDER [--workers N] [--resume]
bubblesheet review-list
bubblesheet export --format csv|json|xlsx --out FILE
bubblesheet evaluate --split dev
bubblesheet evaluate --split test --final
```

`--debug` saves the image from every stage. One bad file must never stop a batch.

---

## 7. Evaluation

Build this **before** tuning. One command writes `outputs/eval/<run>/` with `summary.json`, `per_sheet.csv`, `failures/` and a readable `summary.md`.

| Metric | Definition |
|---|---|
| Field detection accuracy | Detected value box overlaps the labelled box at IoU 0.5 or more. Map both into the original image with the label's homography before comparing. Also report whether the value area is fully covered, because tight boxes can fail IoU but still read correctly |
| Name recognition accuracy | Exact match after trimming and collapsing spaces, ignoring case. Student and father separately |
| Exact roll number accuracy | (a) on all sheets, (b) only on sheets where every column has exactly one mark |
| Correct refusal rate | On blank or double-marked sheets, how often the system returned `null` and asked for review |
| Character Error Rate | Total edit distance divided by total true characters, per field and overall |
| Complete-record accuracy | Every field right, including correct `empty` and `absent` |
| Silent error rate | Records marked "review not required" that contain any wrong value. **This matters most in real use** |
| Review rate | Share of sheets sent to a human |
| Time per sheet | Mean, median and 95th percentile, without model loading, with the hardware stated |

Break results down by layout, capture type and printed versus handwritten. With 12 test sheets, one sheet is worth about 8 percentage points, so always show counts such as `11/12` beside percentages.

### Targets on dev. These are goals, not promises

| Metric | Target |
|---|---|
| Pages rectified and upright | 24/24 |
| Roll number on sheets with one mark per column | 100% |
| Correct refusal on blank or double marks | 100% |
| Field detection | 95% or more |
| Printed text CER | 5% or less |
| Handwritten text CER | Measure and report. No target until there is a baseline |
| Silent error rate | As close to 0 as possible, even if the review rate rises |

---

## 8. Build phases

**Phase 0. Harness and setup**
- Read the starter documents and report any conflict. Create the repository, environment, lock file, Makefile (`setup`, `test`, `lint`, `check`, `eval`, `app`) and `git init`. Git-ignore `outputs/`, `data/real/`, `.env` and databases.
- `CLAUDE.md` loads `AGENTS.md` and `docs/RULES.md` in every session. Keep the three together under 150 lines, and put detail in the other documents.
- Unpack the dataset with a script that puts dev files in `data/dev/` and test files in `data/test_locked/`. Split `ground_truth.csv` and `splits.csv` too, so no test answers sit in a dev file. Then ask me to move the original zip out of the repository.
- Add a `PreToolUse` hook in `.claude/settings.json` for `Read|Edit|Write|Bash|Grep|Glob` that blocks any call mentioning `test_locked`, or running `evaluate` with `--final`, unless a file named `.final_eval_approved` exists. The hook reads the tool call as JSON on stdin and exits with code 2, with a message on stderr, to block. Write it in Python so it also works on Windows, and check the current Claude Code hooks documentation first. Check only the path, pattern and command fields, not the text being written into a file, so that source code may mention the folder name. Add the hook after the unpacking script has run. Also add matching deny rules under `permissions` for reading that folder. I create the approval file myself; you never do. A hook catches accidents, not every possible route, so also follow the rule in spirit.
- Smoke test: each OCR engine reads one dev crop.
- **Done when:** `make check` passes, and the hook is shown blocking a test read and allowing a dev read.

**Phase 1. Contracts and evaluation**
- Pydantic models, config loading, metrics with unit tests on small hand-worked examples, and an evaluator that runs on a dummy pipeline returning nothing.
- **Done when:** the dummy scores as expected, and metric tests cover leading zeros, `empty` versus `absent`, and `?` columns.

**Phase 2. Rectify**
- Intake, quality, rectify and orientation.
- **Done when:** a contact sheet shows all 24 dev pages flat and upright, with corner error measured against the label homography.

**Phase 3. ID bubbles. First working demo**
- Grid detection, decoding and the `extract` command returning a roll number.
- **Done when:** the roll number and refusal targets are met on dev, and no MCQ bubble is ever read as an ID.

**Phase 4. Field location**
- Label matching, value regions and annotated images.
- **Done when:** the detection target is met. Also run a layout test: tune with only two layouts' synonyms, then add the third's through config alone, and report what happened.

**Phase 5. Recognition**
- Engine adapters, blank detection, engine comparison and choice per field type.
- **Done when:** the comparison table is in the report, with CER for printed and handwritten text.

**Phase 6. Validation, storage and app**
- Validation, review reasons, SQLite, exports, batch mode and Streamlit.
- **Done when:** I can upload a folder, fix a flagged sheet, export it and see the audit entry, and `06613186` keeps its zero in all three formats.

**Phase 7. Final evaluation and submission**
- Freeze code and config, tag the commit and ask me to approve the final run. Run the test split **once**. Report the numbers as they are. Do not tune afterwards. If a real bug forces a rerun, report both runs.
- Complete `docs/REPORT.md`: problem, methods, engine comparison, results, failure cases with images, limitations and proposed improvements. Complete `docs/DEMO.md`: a 5-minute script plus likely questions from my lead, with answers.
- **Done when:** every item in section 10 exists.

**Phase 8. Real-world hardening**
- **Reliability:** resume interrupted batches, per-sheet timeouts, clear errors, structured logs with `sheet_id` and stage timings.
- **Privacy:** no names or IDs in logs, a configurable retention period, a command that deletes one student's record with its crops, and a README section on who can access the data folder. Real sheets hold personal data, so I need the institution's permission before processing them.
- **Safety:** upload limits, safe filenames, no path traversal, parameterised SQL.
- **Packaging:** a Dockerfile that runs as a non-root user with models downloaded at build time, so it works offline. State the image size and memory use you measured.
- **Monitoring:** a page showing review rate, common review reasons, failures and time per sheet. A sudden rise usually means a new form or a scanner problem.
- **Improvement loop:** export human corrections as a labelled set. They become the test bed for any later model training.
- **Done when:** a batch of all dev sheets plus a corrupt file, a non-sheet photo, a duplicate and a blank page finishes, and each bad input gets a clear result.

**Phase 9. FastAPI backend. Only when I ask**
- A thin layer over `ExtractionService`: `POST /v1/sheets`, `POST /v1/batches`, `GET /v1/jobs/{id}`, `GET /v1/records/{id}`, `PATCH /v1/records/{id}`, `GET /v1/export`, `GET /health`. Background jobs, authentication, rate limits, OpenAPI docs, and PostgreSQL if several people use it at once.

If time is short, Phases 0 to 7 meet the assignment. Phase 8 makes it fit for daily use.

---

## 9. Tests

- **Unit:** grid fitting with missing circles, blank, double and faint columns, label matching (`Subject` against `Subject Code`), every validator, date edge cases, CER, export round trips.
- **Integration:** one dev sheet per layout and one per capture type, end to end.
- **Robustness:** upside down, rotated 90 degrees, clipped markers, very dark, blank page, unrelated photo, corrupt file.
- **Regression:** save dev metrics as a baseline. `make eval` warns when any metric drops.

Keep the fast suite short enough to run on every change, and mark tests that load OCR models as `slow`. Fix a bug by first writing a test that fails because of it.

---

## 10. Final deliverables

- [ ] Python source code, with a README that gets a new person from clone to first result
- [ ] Sample dataset, ground-truth labels and annotated field-detection images
- [ ] Extracted CSV and JSON records
- [ ] Evaluation results with all metrics from section 7
- [ ] Technical report: methods, limitations, proposed improvements
- [ ] Working Streamlit demo, demo script and question-and-answer notes
- [ ] `docs/DECISIONS.md`, `docs/HANDOVER.md`, and diagrams in `docs/ARCHITECTURE.md` that match the code

---

## 11. Start now

1. Read this whole prompt and look at the repository.
2. Tell me, in under 200 words, your understanding of the goal and the biggest risk you see. Raise any contradiction or missing file.
3. Then carry out **Phase 0 only**, show me the results, and stop.
