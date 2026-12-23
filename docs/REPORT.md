# Technical report

Template. Filled in during Phases 5 and 7 with measured results only. Remove the notes in italics when done.

## 1. Summary
*Five sentences: the problem, the method, the main result, the main weakness, the next step.*

## 2. Problem and scope
*Fields extracted, conditions handled, what was left out (MCQ grading, model training).*

## 3. Dataset
*Sheet counts by layout, capture and writing. How labels were made and checked. State clearly that the data is synthetic. Report real sheets separately.*

## 4. Method
*One short paragraph and one image per stage: flat page, field location, ID bubbles, text recognition, validation, review.*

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

| Metric | Dev (24) | Test (12) |
|---|---|---|
| Field detection accuracy | | |
| Student name accuracy | | |
| Father's name accuracy | | |
| Exact roll number, all sheets | | |
| Exact roll number, one mark per column | | |
| Correct refusals | | |
| CER, printed | | |
| CER, handwritten | | |
| Complete-record accuracy | | |
| Silent error rate | | |
| Review rate | | |
| Mean time per sheet, and hardware | | |

*Then results by layout, capture type and writing. Explain any gap between dev and test.*

## 8. Failure cases
*At least four, each with its image: what happened, why, and whether the system flagged it.*

## 9. Limitations
*Include: computer-font handwriting, three layouts, a small test set, dependence on readable labels.*

## 10. Improvements
*In order of expected benefit, with evidence from section 8.*

## 11. How to reproduce
*Commit, commands, environment.*
