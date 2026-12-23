# Technical report

Bubble sheet student information extraction. Every number here comes from a command in section 11, run on the laptop described there. Counts are shown beside percentages; with 12 test sheets, one sheet is about 8 percentage points.

## 1. Summary
Exam offices type student details from bubble sheets by hand, which is slow and error-prone. This system takes a scanned or photographed sheet, makes the page flat and upright from its corner squares, reads the roll number from the ID bubbles, finds every other field from its printed label, reads it with pretrained OCR (EasyOCR, Tesseract, TrOCR), checks it against format rules, and sends anything doubtful to a person in a review app. On the 12 locked test sheets, run once on frozen code, it made **no silent errors (0/12)**: every wrong or doubtful value was sent to review. The main weakness is the other side of that choice: **11 of 12 test sheets needed a person**, mostly because handwriting and look-alike characters are read unreliably. The next steps are real hand-filled sheets to measure on, and using reviewers' corrections to improve reading (section 10).

## 2. Problem and scope
- **Fields:** student name, father's name, roll number (from bubbles), registration number, class or semester, section, subject name, subject code, exam date. Output: one record per sheet, with a status per field (`ok`, `empty`, `absent`, `unreadable`, `ambiguous`); only `ok` carries a value.
- **Handled:** clean and skewed scans, photos with perspective and uneven light, dark photos, upside-down and sideways pages, clipped corner squares, printed and handwritten text, blank and double-marked ID columns, empty fields, three layouts, CSV/JSON/XLSX export, human review with an audit trail.
- **Left out, on purpose:** reading or grading MCQ answers (the answer bubbles are found only to be rejected), training or fine-tuning any model (pretrained only), cloud services, a backend or login (Phase 9, only on request).

## 3. Dataset
36 synthetic sheets from the supplied generator (`make_dataset.py`); all students are fictional. Labels come with the generator: field values, value boxes, bubble marks and the clean-to-image matrix. They were not re-checked by hand.

| | Dev (24) | Test (12, locked until one final run) |
|---|---|---|
| Layouts A / B / C | 8 / 8 / 8 | 4 / 4 / 4 |
| Capture: scan clean / scan skewed / photo / photo dark | 6 / 6 / 6 / 6 | 3 / 3 / 3 / 3 |
| Writing: printed / handwritten | 9 / 15 sheets | 3 / 9 sheets |
| ID columns blank or double-marked | 5 | 1 |
| Empty fields | 3 (all found empty) | 3 (2 found empty; the third is on C_10, section 8) |

The "handwriting" is computer fonts, not pens. No real sheets have been processed: `data/real/` is empty, and real sheets need the institution's permission (docs/SECURITY.md).

## 4. Method
One function per stage, typed input and output, no database access (docs/ARCHITECTURE.md, docs/DESIGN.md).
1. **Intake and quality:** file type from its content, EXIF rotation, one page per PDF page, SHA-256 of the bytes as the link to the original; blur, paper brightness and size warnings.
2. **Flat page:** the four solid corner squares are found as large, solid, square dark shapes (whole ones preferred over shapes cut by the image border); the corner of each that points to the page centre is mapped to where it sits on the form. Fallbacks: page outline, straightening only, then a clear failure. Which way is up: count label words from the config at 0 and 180 degrees. Dev: 24/24 pages within 2.14 px. ![dev pages](images/dev_contact_sheet.png)
3. **ID bubbles:** circles found at several darkness levels, grouped into blocks; only an evenly spaced block of exactly 10 rows with a roll label next to it is the ID grid, so answer blocks are never read. Fill = darkness inside each bubble minus the empty-bubble level of that sheet; a blank or double column gives no value and a sentence. ![read and refused](images/dev_roll_read_and_refused.png)
4. **Field location:** ruled lines, boxes, cells and underlines; text lines read in one stacked Tesseract call; labels matched against the synonyms in `config/fields.yaml` (specific ones first); the value is in the cell below the label, the box or underline to its right. Adding layout C was a config change: detection on C went from 16/64 without its label words to 69/72 with them. ![three layouts](images/dev_three_layouts.png)
5. **Reading:** box lines erased, blank boxes found by ink, crops trimmed and enlarged; one engine per kind of field (section 6), names read twice. The handwritten roll digits are read only to cross-check the bubbles, never to fill them.
6. **Validation:** format rules from config; look-alike characters swapped only where the format fixes the character type; calendar dates; confidence thresholds chosen on dev; plain-sentence review reasons.
7. **Review and storage:** SQLite with the machine's reading and the final value side by side, corrections with who, when and why; Streamlit app with Extract, Review queue and Records pages.

## 5. Preprocessing comparison
Measured on the 24 dev sheets while building Phases 3 to 5. Counts, not tuned beyond what is listed in `DECISIONS.md`.

| Method | OCR effect on dev | OMR effect on dev | Used |
|---|---|---|---|
| Divide the flat page by its local paper brightness (grey closing) | Labels on dark photos readable once line crops are used (below) | Bubble outlines found on dark photos; fill score relative to paper | Yes, for OMR, locating and reading |
| Bubble outlines at one darkness level (0.6) | | 80/80 ID bubbles on 13 of 24 sheets (dark photos as low as 8/80) | No |
| Bubble outlines at four levels (0.6 to 0.85), merged | | 80/80 on 24 of 24 | Yes |
| Raw fill score (spec definition) with the 0.25 rule | | 23/24 roll readings match the labels (C_07: empty bubbles up to 0.264) | No |
| Fill score minus the grid's median, 0.10 rule | | 24/24 match; empty at most 0.041, faint marks from 0.177 | Yes |
| Whole-page Tesseract for labels (psm 3 / 11 / both / page at 2x) | 179 / 140 / 190 / 186 of 200 labels found | | No |
| Text lines cut out, enlarged 2x, stacked, one Tesseract call | 192 of 200 labels; 197/200 value boxes located | | Yes |
| Per-line contrast stretching before OCR | Value boxes located fell from 195 to 181 of 200 | | No |
| Erase box borders and underlines in value crops (runs of half the crop width) | Underline pieces on photos read as dashes | | Replaced |
| ... with runs of 15% of the crop width | Section CER 122.7% to 90.9%; other fields within one sheet | | Yes |
| Keep gray levels in crops, no binarisation | Engines compared on gray crops (section 6) | | Yes |

## 6. OCR engine comparison
Same crops for every engine: cut from the labelled value boxes on each flat dev page, borders erased, trimmed and enlarged (`scripts/compare_engines.py`, Phase 5). CER is on the raw engine text (names and free text ignore case and extra spaces; codes, digits and dates exact). Exact = whole value right. Laptop CPU, models loaded once.

| Field type | Writing | Crops | EasyOCR CER (exact) | Tesseract CER (exact) | TrOCR CER (exact) | Chosen |
|---|---|---|---|---|---|---|
| name | printed | 18 | 8.4% (12/18) | 3.4% (13/18) | 13.3% (13/18) | EasyOCR, with TrOCR as a second reading |
| name | handwritten | 29 | 12.0% (22/29) | 14.7% (9/29) | 13.5% (21/29) | (same) |
| digits | printed | 3 | 0.0% (3/3) | 4.2% (2/3) | 0.0% (3/3) | EasyOCR |
| digits | handwritten | 5 | 5.0% (3/5) | 42.5% (1/5) | 0.0% (5/5) | (same) |
| code | printed | 25 | 8.9% (18/25) | 3.0% (20/25) | 37.6% (2/25) | EasyOCR |
| code | handwritten | 23 | 20.9% (9/23) | 21.3% (2/23) | 27.8% (7/23) | (same) |
| date | printed | 16 | 5.0% (15/16) | 4.4% (15/16) | 30.0% (0/16) | EasyOCR |
| date | handwritten | 8 | 6.2% (6/8) | 8.8% (3/8) | 43.8% (0/8) | (same) |
| text | printed | 34 | 21.6% (26/34) | 11.3% (28/34) | 23.9% (25/34) | Tesseract |
| text | handwritten | 36 | 49.6% (23/36) | 52.5% (21/36) | 47.5% (23/36) | (same) |

Mean time per crop: EasyOCR 34 ms, Tesseract 158 ms, TrOCR 1741 ms.

Character limits: EasyOCR and Tesseract get each kind of field's allowed characters (`ocr.charset`). Tesseract gets none for names, because a space cannot be passed to it on Windows and without the space it joins words; free text has no limit for any engine.

Why each choice. The system cannot tell printed from handwritten before reading, so one engine is chosen per kind of field, from both rows together:
- **Names:** EasyOCR and TrOCR tie on exact readings (34/47 each) and are strong on different sheets, so EasyOCR reads and TrOCR reads again. When they disagree, both readings are kept and the name goes to review (spec 6.6). Tesseract is weak on handwriting (9/29).
- **Codes and dates:** EasyOCR has the most exact readings over both rows (codes 27/48 against Tesseract 22/48, dates 21/24 against 18/24). TrOCR, a handwriting model with no character limit, often writes codes in lower case and misreads dates.
- **Free text** (subject, semester, class, section): Tesseract and EasyOCR tie on exact readings (49/70); Tesseract has the lower CER over both rows (printed 11.3% against 21.6%).
- **Digits** (only the written roll number, a cross-check): EasyOCR. TrOCR was better (8/8 against 6/8) but 50 times slower, and the cross-check can only flag a sheet, never change a roll number.

Two bugs were found and fixed test-first before this table: the name character set lacked the space, so EasyOCR joined every name (0/18 exact printed names); and Tesseract's limits were quoted, which pytesseract on Windows passes on as an unknown setting, so Tesseract had no limits at all (found by the Phase 5 review). The table above is the third run, with both fixed.

Short fields (section is one letter) make CER swing: one wrong character is 100%. Handwriting here is computer fonts; real pen writing will probably score worse (section 9).

## 7. Results
Dev: `make eval` on the tagged code (run `20261223-155500-dev`, recorded as `v0.1.0-final-eval-dirty`: the code is the tag's, only documents were uncommitted; its per-sheet results are identical to the earlier run `20261223-150035-dev`). Test: one run of the final evaluation on commit `v0.1.0-final-eval` after the user's approval (run `20261223-154253-test`), not repeated, nothing tuned afterwards. Both full summaries, with every section 7 metric and every breakdown, are in `docs/results/dev_summary.md` and `docs/results/test_summary.md`.

| Metric | Dev (24) | Test (12) |
|---|---|---|
| Pages flat and upright | 24/24 (100%) | 11/12 (91.7%) |
| Field detection (IoU 0.5 or more) | 213/216 (98.6%) | 96/108 (88.9%) |
| Value area fully covered | 122/216 (56.5%) | 51/108 (47.2%) |
| Student name exact | 16/24 (66.7%) | 7/12 (58.3%) |
| Father's name exact | 11/23 (47.8%) | 5/9 (55.6%) |
| Exact roll number, all sheets | 19/24 (79.2%) | 9/12 (75.0%) |
| Exact roll number, one mark per column | 19/19 (100%) | 9/11 (81.8%) |
| Correct refusals (blank or double column) | 5/5 (100%) | 1/1 (100%) |
| CER printed (final values) | 30.3% (249/822 chars) | 22.8% (66/289 chars) |
| CER handwritten (final values) | 52.8% (431/816 chars) | 46.8% (234/500 chars) |
| CER all fields (final values) | 39.3% (720/1830 chars) | 36.6% (324/885 chars) |
| Complete-record accuracy | 2/24 (8.3%) | 3/12 (25.0%) |
| Silent error rate, of sheets marked review not required | 0/1 | 0/1 |
| Silent error rate, of all sheets | **0/24** | **0/12** |
| Review rate | 23/24 (95.8%) | 11/12 (91.7%) |
| Agrees with the labels' `expected_review` (all / without dark photos) | 12/24 / 6/18 | 8/12 / 5/9 |
| Time per sheet, mean / median / p95 | 7.6 / 7.2 / 10.6 s | 7.8 / 7.4 / 11.7 s |

Hardware: AMD Ryzen 5 7430U (12 threads), 8.0 GB installed RAM as recorded in the run files (about 7.4 GB usable), no GPU, Windows 11. Times exclude model loading. TrOCR's second reading of names takes about 3.5 s of each sheet.

CER here is on final values: a value held for review counts as fully missing, so refusing never improves CER. On the engines' raw text, test CER was 17.1% for student names, 20.2% for father's names and 8.0% for subject names (per-field table in `outputs/eval/20261223-154253-test/summary.md`).

**By layout (test):** field detection A 36/36, B 36/36, C 24/36; review rate A 3/4, B 4/4, C 4/4; silent errors 0 in every layout. **By capture (test):** detection photo 26/27, photo dark 25/27, scan clean 27/27, scan skewed 18/27. **By writing (test):** detection handwritten 78/81, printed 18/27. One sheet, C_10 (section 8), accounts for all the misses in scan skewed and printed, and 9 of layout C's 12; the other 3 C misses are father's names on C_11 and C_12 and the section on C_12, where no label was found.

**Dev against test.** Test is lower on page orientation (11/12), field detection (88.9% against 98.6%) and single-mark roll numbers (9/11 against 19/19). One sheet (C_10, upside down and not turned) accounts for 1 page, 9 of the 12 missed fields and 1 of the 2 roll numbers. Without it, test detection would be 96/99 (97.0%) and close to dev, but that sheet is a real failure, not an exception to remove. The other roll number (B_12) was read correctly from the bubbles and then held for review (section 8). With 12 sheets these gaps are 1 to 2 sheets each, so they show how the system fails rather than measure a rate precisely; they do not suggest the dev thresholds were tuned too closely, since silent errors stayed at 0 on both.

## 8. Failure cases
Test sheets are described from the saved evaluation output only (`per_sheet.csv`, `failures.csv`); no test image was opened for this report and nothing was changed after the run. Dev examples have images.

1. **Test C_10: page placed wrongly, every field sent to review.** Measured: corner error 1,723 px and all ten fields `unreadable`; only one field was located, in the wrong place (section, IoU 0, read as noise), and the sheet went to review with nothing invented. Inferred, not checked on the image: a corner error that large usually means the page came out turned 180 degrees, as the corner squares look the same both ways; the likely cause is too few label words read on this printed, skewed scan (on dev the right rotation always won by 6 to 15 words). Fix: section 10, item 2.
2. **Test B_12: roll number read correctly but held for review.** The bubbles gave the true number (raw `88710370`), yet the field is `ambiguous`, and the saved alternative is `38710370`: the handwritten cross-check read the first written 8 as a 3, confidently enough (0.9 or more) to flag the sheet. This costs a review, not a wrong value: the bubble reading is kept as the raw reading. On dev, the write-in band was read right on only 13 of 24 sheets (Phase 5), so false alarms were expected to be rare but possible.
3. **Test C_09 and C_11: wrong values that pass their format.** `CHH-110` for `CHM-110` and `Phusics` for `Physics` were accepted as valid; both sheets went to review for other reasons, so neither was silent. A misread letter that still fits the format cannot be caught by format rules; only confidence thresholds or a second engine can.
4. **Dev C_08: dark photo.** Faint grey text on a dark photo: the class and section labels returned no words and several values came out as noise, all flagged. ![dev C_08](images/dev_failure_C_08_dark_photo.png)
5. **Dev, names: the two engines disagree.** On dev, 19 names went to review because EasyOCR and TrOCR read them differently (plus 1 father's name that could not be read). These reviews were mostly needed: EasyOCR's reading was right on only 3 of the 19, and one of the two engines was right on 9. The largest single cause of the high review rate, and mostly real reading errors caught, not false alarms.
6. **Dev, handwritten roll boxes.** Small boxed handwritten digits read badly: 0/24 at first (box edges read as digits), 13/24 after the edges were erased. ![write-in digits](images/dev_A_02_writein_digits.png)

## 9. Limitations
- **Computer-font handwriting.** Real pen writing will probably read worse; nothing has been measured on real sheets.
- **Three layouts, one ID length, 36 sheets.** The test set has 12 sheets: one sheet moves a rate by about 8 points.
- **Depends on readable labels.** A field is found from its printed label; a smudged or unreadable label sends the field to review (C_10, dev C_06 and C_08).
- **Orientation relies on OCR of label words**, which failed once on test (C_10).
- **High review rate (11/12 on test).** The system prefers asking to guessing; an office would review almost every sheet today, though each review is quick because only flagged fields are shown first.
- **Wrong values can pass format checks** (C_09, C_11). They were caught only because the same sheets had other problems.
- **Speed:** about 7 to 8 s per sheet on this laptop, mostly the second name reading.
- **No access control** beyond the computer's own login; single-user SQLite.

## 10. Improvements
In order of expected benefit, with the evidence:
1. **Real hand-filled sheets** with invented details (about 6 to start, docs/DATA.md), to measure real handwriting before any other tuning. Every number here is on computer fonts.
2. **Orientation fallback when OCR is unsure:** if the 0 and 180 degree counts are both low, try the ID grid's printed row digits (0 at the top) or a full-size page read before deciding (C_10).
3. **Learn from corrections:** export reviewers' corrections as a labelled set (Phase 8) and use it to choose thresholds and, later, fine-tune a handwriting model; fine-tuning is out of scope now.
4. **Better name reading:** when the engines disagree, one of them is right in 9 of 19 dev cases; a third reading or better crops for TrOCR could turn some of these into confident values. Most disagreements are real errors, so the gain is better reading, not fewer checks.
5. **Cross-check codes against an institution's subject catalogue** (optional config, off during evaluation), which would catch `CHH-110` (C_09).
6. **Speed:** run TrOCR only when EasyOCR's confidence is low.

## 11. How to reproduce
- Code: tag `v0.1.0-final-eval` (commit `c6b7800`), config hash `2712afb8ed8a`.
- Environment: `make setup` (uv, Python 3.12, `uv.lock`), Tesseract 5.4, `make models`. Details in README.md.
- Dev results: `make eval`. Engine table: `uv run python scripts/compare_engines.py`. Thresholds: `uv run python scripts/choose_thresholds.py outputs/eval/<run>/per_sheet.csv`. Pages: `scripts/contact_sheet.py`. Annotated pages: `scripts/annotate_dev.py`. Layout test: `scripts/layout_test.py`.
- Test results: the final evaluation command in docs/EVALUATION.md, with the user's `.final_eval_approved`. It was run once.
