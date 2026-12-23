# Demo guide

A 5-minute demonstration for your lead, with the measured numbers. Rehearse it once on the laptop you will use.

## Before you start
- [ ] `make app`, then open http://localhost:8501. Process one sheet first so the OCR models are loaded (the first sheet takes about 30 s longer).
- [ ] Turn the network off to show that it works offline (nothing leaves the laptop).
- [ ] Dev sheets ready in a folder: `data/dev/images/sheet_A_01.jpg` (clean scan), `sheet_A_06.jpg` (upside-down scan), `sheet_A_05.jpg` (double mark in the roll number), and `sheet_B_07.jpg` (blank column, with the handwritten number offered as a suggestion).
- [ ] Open `docs/REPORT.md` section 7 and `docs/images/dev_contact_sheet.png` in another window, in case something fails.

## Five minutes

| Time | Show | Say |
|---|---|---|
| 0:00 | A sheet image | Typing these details by hand is slow and causes mistakes. This reads them, and asks a person when it is not sure. |
| 0:30 | Extract page: upload `sheet_A_01`, Process | One image in, one checked record out. Each field has a status; only a field marked as read carries a value. Even on this clean sheet it asks a person to confirm the registration number, because it was read with low confidence: it would rather ask than guess. |
| 1:15 | `sheet_A_06`: original beside annotated | This scan was upside down. It finds the four corner squares, flattens the page and turns it the right way up by reading the printed labels. On the 24 dev sheets every page came out within 2.1 pixels. |
| 2:00 | The annotated page | It finds each field from its printed label, not from fixed positions. A new layout is a config change: adding layout C's label words took it from 16 of 64 to 69 of 72 fields found. |
| 2:45 | `sheet_A_05` in the Review queue | Column 3 has two filled bubbles, so it gives no roll number and says why. It never fills a digit from the handwritten number; when it can read the handwriting confidently it shows it as a suggestion (on `sheet_B_07` it offers `40487295`). |
| 3:30 | Type the fix, your name, Save; then Records: correction history, Export XLSX | The correction is recorded with who and when; the machine's reading is kept. The roll number 06613186 keeps its zero in CSV, JSON and Excel. |
| 4:15 | `docs/REPORT.md` section 7 | On 12 test sheets kept locked until one final run: no silent errors (0/12). The cost is that 11 of 12 sheets needed a person. |

## Questions your lead may ask

**How accurate is it?** On the 12 locked test sheets, run once on frozen code: 0 of 12 sheets had a wrong value that was not flagged. Roll numbers were exact on 9 of 11 single-mark sheets (the other 2 were held for review, not wrong), and the one double-marked sheet was refused correctly. Student names were exact on 7 of 12; the rest went to review. With 12 sheets, one sheet is about 8 percentage points.

**Why does almost every sheet need review?** It is built to ask rather than guess (11 of 12 test sheets). The main causes: the two name readers disagree on handwriting, look-alike characters make codes fail their format, and dark photos always get a look. Each review shows the flagged fields first, beside their crops. Loosening it would mean wrong values reaching records unseen.

**What happens when it is wrong?** Doubtful values go to a person with a plain reason. On test, two wrong values passed their format check (`CHH-110` for `CHM-110`, `Phusics` for `Physics`); both sheets were flagged for other reasons, so neither was silent. That is the main risk, and the report says so.

**What failed on the test set?** One skewed scan (C_10) was placed wrongly, most likely turned upside down; every field on it was marked unreadable and sent to review, with nothing invented. A fix is in the report (section 10, item 2).

**Why not train your own model?** The task asks for pretrained OCR first, and training needs many real labelled sheets. The review page records every correction, which can become that training data later.

**How does it handle a new form?** By adding the form's label words to `config/fields.yaml`. Measured: layout C went from 16 of 64 fields found without its words to 69 of 72 with them, with no code change.

**Why is the roll number empty when the student also wrote it?** The bubbles and the writing can disagree. The written number is only a cross-check: it can flag the sheet or appear as a suggestion, and a person decides.

**How good is it on real handwriting?** Not measured. The dataset's handwriting is computer fonts; real pens will probably read worse. The next step is about 6 real sheets with invented details.

**Which OCR engine did you use?** All three were compared on the same crops (report section 6). EasyOCR for names, codes and dates; Tesseract for short free text; TrOCR as a second reader for names.

**Why Streamlit and not FastAPI?** Enough for one office. All logic sits in one service class, so an API can be added later without changing the pipeline.

**Is student data safe?** It stays on this laptop: no cloud OCR, no AI service at runtime, the app listens on localhost only, review reasons and logs carry no names or roll numbers, and a record can be deleted with its images. Access control is the laptop's own login.

**How did you avoid cheating on the test?** The 12 test sheets were locked by a guard until the code was frozen and tagged, and they were run once after your approval. Nothing was tuned afterwards.
