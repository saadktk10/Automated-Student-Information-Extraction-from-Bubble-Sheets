# Testing

## Levels

| Level | Checks | Speed | Runs |
|---|---|---|---|
| Unit | One function, small drawn images or plain values | Fast | Every change |
| Integration | Whole pipeline on a dev sheet | Slow | End of each phase |
| Evaluation | Accuracy on all dev sheets | Slow | When a stage changes |

Mark tests that load OCR models with `@pytest.mark.slow`. `make test` skips them. Use a fake OCR engine that returns set words to test locating and validation quickly.

## Cases that must exist

**Intake and page**
- [x] JPG, PNG, TIFF, and a two-page PDF that gives two different sheet IDs
- [x] File with the wrong extension, corrupt file, oversized file
- [x] EXIF-rotated photo
- [x] Clipped markers, upside down, 90 degrees, no markers
- [x] Blank page and unrelated photo give a clear result and no invented fields

**ID bubbles** (draw small test grids in code)
- [x] Every digit 0 to 9, and a leading zero
- [x] Blank, double and faint columns
- [x] Some circles missing from detection
- [x] A grid with a different number of columns
- [x] An MCQ block is rejected

**Labels**
- [x] `Subject` and `Subject Code` on the same page
- [x] `Father / Guardian Name` is not taken as the student name
- [x] `S/O, D/O:` is matched
- [x] The signature is ignored
- [x] A label and value in one OCR box are split

**Validation**
- [ ] Each format rule: one valid case and two invalid
- [ ] 31/02/2026 is rejected, 29/02/2024 is accepted
- [ ] `O` to `0` only where a digit is required
- [x] A value with any status other than `ok` raises an error

**Storage and export**
- [ ] `06613186` survives CSV, XLSX and JSON, and reading back
- [ ] The same file twice gives one record
- [ ] Reprocessing a reviewed sheet keeps the corrections and their history
- [ ] A cell starting with `=` does not run as a formula
- [ ] Deleting a sheet removes rows, crops and files

**Batch and evaluation**
- [ ] One bad file does not stop the batch
- [ ] Resume skips finished files
- [x] Metrics match hand-worked examples
- [x] The guard blocks a test read and allows a dev read

## Test data
Use only synthetic sheets. Never copy real student data into `tests/`. Never use files from `data/test_locked/`.
