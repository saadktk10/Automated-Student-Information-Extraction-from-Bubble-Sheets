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

| Method | OCR effect on dev | OMR effect on dev | Used |
|---|---|---|---|

## 6. OCR engine comparison
*Table from `EVALUATION.md`, with the reason for each choice.*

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
