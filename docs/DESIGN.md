# Design

Detailed design for each module. `MASTER_PROMPT.md` section 6 gives the method for each stage; this file gives the interfaces, order of steps, storage and error handling. Signatures are a starting point. If you change one, update it here.

## 1. Core types (`models.py`)

```python
from enum import StrEnum
from pydantic import BaseModel, Field


class FieldStatus(StrEnum):
    OK = "ok"
    EMPTY = "empty"
    ABSENT = "absent"
    UNREADABLE = "unreadable"
    AMBIGUOUS = "ambiguous"


class RecordStatus(StrEnum):
    REVIEW_NOT_REQUIRED = "review_not_required"
    REVIEW_REQUIRED = "review_required"
    REVIEWED = "reviewed"
    FAILED = "failed"


class FieldResult(BaseModel):
    value: str | None = None
    raw: str | None = None
    status: FieldStatus
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    method: str | None = None
    box: tuple[int, int, int, int] | None = None
    crop_path: str | None = None
    alternatives: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    corrected_by_human: bool = False
```

Add a validator to `FieldResult`: `value` is set if, and only if, `status` is `ok`. This makes the "never guess" rule impossible to break by accident. `SheetRecord` follows the JSON in `MASTER_PROMPT.md` section 5.

`exam_date` stores the ISO date in `value` and the text as written in `raw`.

Boxes are `x0, y0, x1, y1` on the flat 1240 x 1754 page. The record also keeps the 3 x 3 matrix from flat page to original image inside `rectification` (as `flat_to_image`), so boxes can be drawn on the original.

Built in Phase 1 (`src/bubblesheet/models.py`). Two more checks beyond the one above: an `ok` value may not be an empty string, and `SheetRecord` refuses `review_required` or `failed` without a reason, and `review_not_required` with one. All models reject unknown keys.

## 2. Stage interfaces

| Module | Function | Returns |
|---|---|---|
| `intake` | `load(path, limits)` | `list[LoadedPage]`: image, filename, hash, page number, sheet_id |
| `quality` | `assess(image, cfg)` | `Quality`: numbers and warnings |
| `rectify` | `rectify(image, page, cfg)` | `Rectified`: flat image, matrix, method, confidence, rotation, issues |
| `rectify` | `make_upright(rect, read_words, fields, page, cfg)` | (`Rectified` with the right rotation, label-word counts per rotation) |
| `enhance` | `for_ocr(flat, cfg)`, `for_omr(flat, cfg)` | Gray images |
| `locate` | `find_fields(words, lines, fields_cfg)` | `dict[str, Region]`: label box, value box, score |
| `omr` | `find_id_grid(gray, words, cfg)` | `Grid` or `None` |
| `omr` | `decode(gray, grid, cfg)` | `OmrResult`: digits, scores per column, issues |
| `recognise` | `prepare(norm, box, cfg)`, then `read(crop, hint, primary, second, agree_bonus)` | `Prepared` (clean crop, ink, empty); `Reading`: text, confidence, engine, alternatives, agreed |
| `validate` | `check_field(name, reading, cfg)` | `FieldResult` |
| `validate` | `review_reasons(record, cfg)` | `list[str]` |
| `annotate` | `draw(flat, record)` | Annotated image |
| `run` | `run(path, cfg, engines)` | `list[PipelineOutput]`: record and images |

A PDF can hold several sheets, which is why `load` and `run` return lists.

**Sheet identity:** `sheet_id` is the first 12 characters of the SHA-256 of the file bytes. All pages of a PDF share those bytes, so for PDFs hash the bytes followed by `:page:<number>`.

## 3. Stage details that are easy to get wrong

### Rectify
- Order the four corners by position before computing the homography. A wrong order gives a mirrored page.
- Map each marker's inner corner to where that corner sits on the flat page, not to the page edge. The marker inset is a property of the sheet design, so keep it in config (as built: flat-page pixels of the design, `page.marker`; see DECISIONS row 31).
- Reject a result with crossed corners, an area too small to be a page, or an extreme aspect ratio.
- Sheets without markers fall through to the page outline method.

As built in Phase 2 (`pipeline/rectify.py`):
- **Dark shapes:** grey closing with a kernel of `background_kernel` x the image's longer side estimates the paper (or table), and a pixel counts as dark below `dark_ratio` of it. This evens out shadows and dark photos.
- **Marker candidates:** size within `marker_area_min..max` of the image; *dark pixels* (not the outline's area, or hollow boxes pass) fill at least `marker_fill_min` of the rotated bounding rectangle (`marker_fill_min_clipped` when the shape touches the image border). Whole shapes are ranked by area, because filled bubbles in blurry photos can look nearly as square as a marker but are about a quarter of its size. Clipped shapes are ranked in a separate list.
- **Choosing four:** every group of four candidates is tried. Unclipped markers must agree in size (`marker_size_spread`), a clipped one may not be bigger than a whole one, the inner corners must form a convex quadrilateral covering `min_page_area` with a width-to-height ratio within `side_ratio_tolerance` of the design. Among the survivors, fewest clipped shapes wins (a clipped shape can be a dark patch of table), then the closest shape, then the largest area.
- **Inner corner:** the contour point nearest the centre of the four markers, refined with `cornerSubPix`. Marker margin and size are in `config/default.yaml` under `page.marker` as flat-page pixels of the design (40 and 40), so the inner corners are (80, 80), (1160, 80), (1160, 1674), (80, 1674).
- **Turned 90 degrees:** if the found quadrilateral is wider than tall, the corner order is shifted by one so the page comes out portrait; the 0 or 180 test then settles it.
- **Page outline:** also needs the bright region to fill its outline (`outline_fill_min`) and to be `outline_contrast_min` gray levels lighter than a band around it. Without these, a random picture passed.
- **Deskew:** only for an image that is itself page-shaped (within `side_ratio_tolerance`), such as a scan. Median angle of long Hough lines within `deskew_max_deg`, then rotate and scale by one factor in both directions, so the page is never stretched. Confidence `deskew_confidence` and a review sentence. Every size here is a share of the image, set under `rectify` in config.
- **Rotation reported:** `rotation_deg` is 90 when the found page was sideways, plus 180 when `make_upright` turned it.
- **OCR failure** during orientation (`EngineError`) keeps the page as found and adds a review sentence, so one sheet cannot stop a batch.

### Orientation
- Run label matching on a reduced image at each candidate rotation and compare the number of labels found.
- If the best two are close, repeat at full size. If they are still close, add a review reason.

As built in Phase 2: Tesseract (`--psm 11`) reads the page at `orientation.work_width`. The score is the number of different label words (from `fields.yaml`, at least `word_min_len` letters) matched by an OCR word at RapidFuzz ratio `word_similarity` or more. Rotating the flat page by 180 degrees multiplies `flat_to_image` by `[[-1, 0, W-1], [0, -1, H-1], [0, 0, 1]]`. On dev, the right rotation scored 6 to 15 words and the wrong one 0.

### Quality
As built in Phase 2: images are resized to `quality.work_width`. Blur is the Laplacian variance. Brightness is the 90th percentile of gray, which follows the light on the paper rather than the table around a photo (mean gray mixed the two). "Almost white" uses the mean (`blank_mean_min`).

### Locate
- Compare labels in lower case with punctuation removed, but keep the original text for display.
- One printed label can be split into several OCR words, and one OCR box can hold a label and its value (`Class: 9th`). Handle both.
- Score = text similarity, then specificity of the synonym, then distance and alignment to the value region. (As built: within strong matches, a box, cell or underline comes first, then specificity, then similarity, then distance; see below.)
- A field with no label found is `absent`. If a label should be there but was only weakly matched, mark the field `unreadable`, because `absent` would hide a detection failure.

As built in Phase 4 (`pipeline/locate.py`, settings under `locate:`):
- **Layout:** on the darkness-normalised page, bubble blocks of `bubble_block_min` circles or more are painted white (a lone round letter such as O or D is not), ink is below `ink_level`, horizontal and vertical rules come from morphological opening (`h_line_min`, `v_line_min`), boxes and cells are white regions closed in by rules, underlines are horizontal rules that are not box edges, and text lines are the remaining ink joined sideways (`word_join`), outside bubble blocks.
- **Reading:** Tesseract's own page layout analysis dropped whole label blocks, differently on each sheet (179 to 190 of 200 labels on dev, whatever mode or scale). Instead every text line is cropped, enlarged (`line_scale`) and stacked into one tall image, read in one call (`--psm 6`), and words are mapped back to the page.
- **Rows:** words on one line are gathered by vertical overlap first, then sorted left to right and split at gaps over `row_gap` line heights. (Gathering in reading order broke "Date of Exam" when "of" sat a pixel higher; fixed test-first.)
- **Labels:** runs of words against every synonym (normalised, RapidFuzz ratio). Strong at `label_similarity`, weak from `weak_similarity`. Specific first: more words, longer synonym, then score; overlapping words are used once. `ignore_labels` take part, so "Candidate Signature" consumes its words. A word like `Class:11th` is split at the colon first.
- **Regions, best first:** the cell holding the label (value below it, `cell_label_share`), a box to its right, an underline to its right (writing area `underline_value_h` above it), the space to its right. All within `right_reach`.
- **Assignment:** labels to ignore reserve their cell or box first. Options are sorted: a box, cell or underline before free space, then more words in the synonym, then the label score, then distance. Each field and each region is used once (`region_iou_max`). Free space never wins while the field has a box, cell or underline. A placement in free space, or one with a rival strong match that has its own box, is `doubtful`: the field gets a review sentence and must never be read as `ok`. (Added after the Phase 4 review, which showed the header word "Candidate" in layout A, or the signature cell's "Candidate" in B, taking the student name when the real label was misread.)
- **Not built from spec 6.4 step 3:** "the space below" a label, and free space that stops at the next label. Free space is always doubtful, so neither can place a value silently.
- **Record:** a found field is `unreadable` with its box and "not read yet" until Phase 5, with confidence 0 (the label score is not a reading confidence). A weakly matched label gives `unreadable`. A missing label gives `absent` only for `required: false` fields or when the other field of its `exactly_one_of` group was found; otherwise `unreadable` with a sentence.

### OMR
- Hough circles tend to miss dark filled bubbles or find false ones on text. Combine with contour detection, then fit the grid by row and column spacing.
- Measure paper brightness near each bubble but outside its outline.
- Bubbles have a digit printed inside, which is why empty ones do not score 0.
- Save the 10 x N score table with `--debug`. It explains almost every decoding mistake.

As built in Phase 3 (`pipeline/omr.py`, `pipeline/enhance.py`):
- `enhance.for_omr` divides the flat page by its local paper brightness (grey closing over `omr.paper_kernel` of the width), so 1 is paper and 0 is black.
- **Circles:** contours at each of `omr.dark_levels`, kept when bubble-sized (`radius_min..max` of the width), round (`circle_aspect_max`, `circle_fill_min`), and not already found at an earlier level. One level cannot serve all sheets: on clean scans loose levels merge neighbours into blobs, and on dark photos strict levels lose the faint outlines.
- **Blocks and grids:** circles closer than `link_factor` radii form a block. Rows and columns are clustered and must sit on even spacing (`spacing_tolerance`), with row and column spacing about equal (`pitch_ratio_tolerance`); gaps are filled in, and at least `min_found_share` of the grid must be seen. A block is an ID grid only with exactly `expected_rows` rows. With several, the one nearest a roll label word (orientation's OCR words, within `label_max_distance` of the page height) wins; with none near, `GridNotFound` rather than a guess.
- **Scores:** `1 - mean` inside `inner_radius` of the bubble radius, then **minus the grid's median score**, which is the empty-bubble level on that sheet. The printed digit inside each bubble looks darker on blurry photos (raw empty scores reached 0.26), so the rules apply to this adjusted score, with `filled_min` and `second_mark_max` at 0.10 (DECISIONS row 42).
- **Trust checks** (added after the Phase 3 review): the reading is `unreadable` (kept in `raw`) when the empty-bubble level is above `baseline_max` (the grid looks shaded all over, so subtracting it could hide marks), or when no roll label is within `label_max_distance` of the grid. The label is looked for first among orientation's page words, then by reading the area around the grid again at full size, because the quick page pass misses it on some dark photos (dev B_04).
- `run.read_roll` turns the result into the roll field: complete and matching the `fields.yaml` pattern gives `ok`; a `?` gives `ambiguous` with the raw reading; the wrong digit count gives `unreadable`; no grid gives `unreadable`. Each problem adds a plain sentence to the review reasons, without the number itself.
- `annotate.draw_roll` circles counted marks (green, or amber in a problem column), boxes problem columns, and writes the result in words above the grid.
- `ExtractionService.process_image(path, debug_dir)` (`service.py`) runs the pipeline; with `--debug` it saves `flat.png`, `omr.png`, `annotated.png`, `omr_scores.csv` and `record.json` per sheet.

### Recognise
- Measure ink after removing the box border and underline. A leftover line looks like writing.
- Add a small white margin around crops and scale up small text before OCR.
- Tesseract character limits: digits for roll numbers, digits and `/` for dates, capitals with digits and `-` for codes.

As built in Phase 5 (`pipeline/recognise.py`, `ocr/*_engine.py`, settings under `ocr` and `recognise`):
- **Engines:** `EasyOcrEngine` (recognition only, the whole crop as one line, downloads off), `TesseractEngine.recognise` (`--psm 7`), `TrOcrEngine` (local copy in `models/`), and `ocr/fake.py` for tests. Each kind of field has a character set (`ocr.charset`) given to Tesseract (whitelist, unquoted and without the space, because pytesseract on Windows keeps quotes inside the option) and EasyOCR (allowlist, with the space); TrOCR cannot be limited. `Engines.preload()` loads the configured engines before timing. `Engines.get(name)` loads each once per process.
- **Crop:** cut from the darkness-normalised page; ink is below `ink_level`; horizontal runs of `rule_min_w` and vertical runs of `rule_min_h` of the crop are rules and are erased, but only at the crop's edge (`rule_edge` of its height) or, for horizontal runs, spanning `rule_span` of its width, so a tall "1" or a dash inside the crop stays (Phase 5 review); ink blobs under `speck_max` pixels are noise (removed by size, because removing by thickness erased one-pixel pen strokes; found by a test). Ink share at or below `ink_empty_max` is `empty`. Otherwise the crop is trimmed to the ink, kept in gray, enlarged to `text_height` and given a white `margin`.
- **Statuses:** empty box gives `empty` and a sentence; no text from the engine gives `unreadable`; a doubtful location (Phase 4) keeps the reading in `raw` but stays `unreadable`; two engines that disagree (`second_for`), or a second engine that reads nothing, give `ambiguous` with both readings; agreement adds `agree_bonus` to the confidence; dates are passed on as read; validation (Phase 6) stores them as ISO and makes an impossible date `unreadable`. Names are only trimmed, never corrected.
- **Written roll cross-check (`run.cross_check_roll`):** reads the band `writein_from..writein_to` bubble-row spacings above row 0 (box separators erased with `writein_rule_min_h`) and layout B's written-roll field, with the digits engine. Only a reading of the right length at `writein_min_conf` or more counts. If the bubbles gave a number and a written reading differs, the roll number becomes `ambiguous` with the written reading as an alternative. If a column was blank or double, the written reading is offered as a suggestion only. A digit is never filled from it (rule 7).

### Validate
- Order: trim, normalise, allowed look-alike swaps, format check, cross-check, confidence.
- A failed format check gives `unreadable` with the text kept in `raw`.
- A cross-check conflict gives `ambiguous` with both readings in `alternatives`.
- A low-confidence reading that passes its format check also becomes `ambiguous`, with the text offered as an alternative.

As built in Phase 6 (`pipeline/validate.py`, settings `lookalike` and `review`):
- **Parts:** a field's pattern is split at `-` or `/` outside character classes (`[A-Z]` contains a `-`); a date's parts come from its `date_format`. A part starting `\d` is digits, `[A-Z]` letters; only those parts get look-alike swaps (`lookalike.to_digit`, `to_letter`) and letters are upper-cased. Each swap adds an issue naming the part, not the value. Names are never changed.
- **Normalise:** codes, digits and dates lose spaces and stray end punctuation; free text loses end punctuation; `one_of` values match ignoring case and return the listed spelling.
- **Record:** every expected field that is `empty`, `unreadable` or `ambiguous` adds a sentence if none names it yet; both class and semester filled adds one; quality warnings count when `review.quality_warnings_need_review`. No sentence means `review_not_required`.
- **Corrections (service):** a person's value goes through the same checks and is saved in its checked form (trimmed, look-alikes fixed where the format allows, dates as ISO; a date may be typed as on the sheet or in ISO as the app shows it). A value that fails is saved as typed only after the reasons are shown and the reviewer confirms.
- **Reprocessing a reviewed sheet:** it stays `reviewed` only if no uncorrected field changed; otherwise it goes back to review with a sentence saying so.
- **Thresholds:** `review.min_confidence` per field, chosen on dev with `scripts/choose_thresholds.py` (registration 0.9, subject code 0.7, subject name 0.7).

## 4. OCR engines (`ocr/base.py`)

```python
from typing import Protocol
import numpy as np


class OcrEngine(Protocol):
    name: str

    def recognise(self, crop: np.ndarray, hint: str) -> tuple[str, float]: ...

    def read_page(self, image: np.ndarray) -> list["Word"]: ...
```

`hint` is one of `name`, `digits`, `code`, `date`, `text`. An engine without page reading (TrOCR) raises `NotImplementedError` in `read_page`. Engines load on first use and stay loaded.

## 5. Config

`config/default.yaml`, first version:

```yaml
page:
  width: 1240
  height: 1754
intake:
  max_file_mb: 25
  max_megapixels: 60
omr:
  filled_min: 0.25          # below this the column counts as blank
  second_mark_max: 0.25     # second-highest at or above this means a double mark
  expected_rows: 10
recognise:
  ink_empty_max: null       # set from dev data in Phase 5
  engine_for:
    name: easyocr
    digits: tesseract
    code: easyocr
    date: tesseract
    text: easyocr
review:
  min_confidence: {}        # set per field and engine from dev data in Phase 6
batch:
  workers: 1
  sheet_timeout_s: 120
storage:
  root: outputs
  retention_days: null      # null keeps records until deleted
```

As built in Phase 1, `config/default.yaml` also has an `ocr` section (device, Tesseract path, TrOCR folder, EasyOCR languages) and an `evaluation` section (`iou_min`, `cover_min`, `output_dir`). `src/bubblesheet/config.py` loads both files into Pydantic models. An unknown key, a wrong type or a broken regular expression stops loading with `<file>: <setting>: <problem>`. `BUBBLESHEET_CONFIG_DIR` points to another config folder.

`config/fields.yaml` puts the entries under `fields:`, and adds `exactly_one_of` (groups such as class and semester) and `ignore_labels` (signature). A field with `cross_check_of` (layout B's written roll number) is read only to check another field and is not a record field. One entry as the pattern:

```yaml
father_name:
  labels: ["Father's Name", "Father / Guardian Name", "S/O, D/O"]
  hint: name
  pattern: "^[A-Za-z .'-]{2,}$"
  required: true
roll_number:
  labels: ["ROLL NUMBER", "ROLL NO.", "Seat / Roll No."]
  hint: digits
  pattern: "^\\d{8}$"
  source: omr
  required: true
class:
  labels: ["Class"]
  hint: text
  one_of: ["9th", "10th", "11th", "12th"]
  required: false
```

`required: false` means that a sheet without the field is normal. If its label is present but the box is blank, it is still `empty` and still needs review. Exactly one of `class` or `semester` is expected.

## 6. Database (`storage/db.py`)

```sql
CREATE TABLE runs (
    run_id           TEXT PRIMARY KEY,
    started_at       TEXT NOT NULL,
    finished_at      TEXT,
    config_hash      TEXT NOT NULL,
    pipeline_version TEXT NOT NULL,
    total            INTEGER NOT NULL DEFAULT 0,
    needs_review     INTEGER NOT NULL DEFAULT 0,
    failed           INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE sheets (
    sheet_id         TEXT PRIMARY KEY,
    filename         TEXT NOT NULL,
    page_number      INTEGER NOT NULL DEFAULT 1,
    sha256           TEXT NOT NULL,
    status           TEXT NOT NULL CHECK (status IN
        ('review_not_required', 'review_required', 'reviewed', 'failed')),
    review_reasons   TEXT NOT NULL DEFAULT '[]',
    details          TEXT NOT NULL DEFAULT '{}',
    run_id           TEXT REFERENCES runs(run_id),
    processed_at     TEXT NOT NULL
);

CREATE TABLE fields (
    sheet_id         TEXT NOT NULL REFERENCES sheets(sheet_id) ON DELETE CASCADE,
    name             TEXT NOT NULL,
    machine_value    TEXT,
    machine_raw      TEXT,
    machine_status   TEXT NOT NULL,
    final_value      TEXT,
    final_status     TEXT NOT NULL,
    confidence       REAL NOT NULL DEFAULT 0,
    method           TEXT,
    details          TEXT NOT NULL DEFAULT '{}',
    corrected        INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (sheet_id, name)
);

CREATE TABLE corrections (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    sheet_id         TEXT NOT NULL REFERENCES sheets(sheet_id) ON DELETE CASCADE,
    field_name       TEXT NOT NULL,
    old_value        TEXT,
    new_value        TEXT,
    old_status       TEXT NOT NULL,
    new_status       TEXT NOT NULL,
    corrected_by     TEXT NOT NULL,
    corrected_at     TEXT NOT NULL,
    reason           TEXT
);

CREATE INDEX idx_sheets_status ON sheets(status);
CREATE INDEX idx_fields_value ON fields(name, final_value);
```

- Run `PRAGMA foreign_keys = ON` on every connection, or the cascades do nothing.
- `details` holds JSON: box, crop path, alternatives and issues for fields; quality, rectification and timings for sheets.
- Exports use `final_value`. The JSON `value` is `final_value`, and `raw` is `machine_raw`.
- Reprocess with an upsert that updates the machine columns, and the final columns only where `corrected = 0`. Do not use `INSERT OR REPLACE`: it deletes the old row first, and the cascade would remove the corrections.

## 7. Service (`service.py`)

```python
class ExtractionService:
    def process_image(self, path, run_id=None): ...
    def process_batch(self, folder, workers=1, resume=False, on_progress=None): ...
    def get_record(self, sheet_id): ...
    def list_records(self, status=None, search=None): ...
    def list_review_queue(self): ...
    def apply_correction(self, sheet_id, field, value, status, user, reason=None): ...
    def finish_review(self, sheet_id, user): ...
    def export(self, fmt, path, statuses=None): ...
    def delete_sheet(self, sheet_id): ...
```

- Batch workers return records. Only the main process writes to SQLite.
- Each worker loads its own OCR models, so memory grows with the number of workers. The default is 1.
- `resume` skips files whose sheet_id is already stored with the same pipeline version and config hash.
- A human correction goes through the same format checks. If it fails, warn and let the user confirm, because real forms contain odd values.
- `delete_sheet` removes the rows, crops, annotated image and stored copy of the original.
- After a batch, look for the same roll number on different sheets and flag every sheet involved.

## 8. Errors

| Error | When | Result |
|---|---|---|
| `UnsupportedFile` | Wrong type, corrupt, too large | Sheet reported as failed, batch continues |
| `PageNotFound` | No usable page | `failed`, with advice to retake the photo |
| `GridNotFound` | Roll label present, no ID grid | Roll number `unreadable`, sheet needs review |
| `EngineError` | An OCR engine crashes | Try the next engine, log it, flag the field |
| `SheetTimeout` | Over the time limit | `failed`, batch continues |

A file that cannot be decoded still gets a record: its hash comes from its bytes, so it is traceable. Messages shown to users say what happened and what to do next. Stack traces go to the log only.

## 9. Export
- CSV: UTF-8 with BOM so Excel shows names correctly, one row per sheet, reasons joined with `; `.
- XLSX: ID columns have text format.
- Formula protection: in CSV, put an apostrophe before a cell that starts with `=`, `+`, `-` or `@`. In XLSX, write it as a string cell.
- JSON: a list of full records.
- By default, export everything and include the status column, so unreviewed rows are visible.
