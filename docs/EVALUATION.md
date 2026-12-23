# Evaluation

Metric definitions and targets are in `MASTER_PROMPT.md` section 7. This file explains how to compute them consistently.

## Scoring one field

| Truth | System says | Counted as |
|---|---|---|
| Has a value | `ok`, same value | Correct |
| Has a value | `ok`, different value | **Wrong value**. The worst case |
| Has a value | `unreadable` or `ambiguous` | Refused. Not correct, not silent |
| Has a value | `empty` or `absent` | Missed |
| Empty | `empty` | Correct |
| Empty | any value | Invented value. The worst case |
| Absent | `absent` | Correct |

Roll number on a sheet with a blank or double-marked column: `null` plus review is correct behaviour, counted under correct refusal. It still counts as not correct in roll accuracy (a) and in complete-record accuracy. Say this beside the numbers.

## Comparing values
- Names and subjects: trim, collapse spaces, ignore case.
- IDs and codes: exact string, no changes.
- Dates: compare ISO dates.
- CER uses the final value. If the system gave no value, compare with an empty string, so refusing cannot make CER look better. Also report CER on the raw engine text, which is the fair way to compare engines.

## Silent error rate
Two versions, both reported:
- of the sheets marked "review not required", the share with a wrong value
- of all sheets, the share that are silently wrong

If no sheet was marked "review not required", the first has no value. Report it as "not applicable", not 0%.

A "wrong value" here means a field whose outcome is wrong value, invented or missed (a value read as empty or absent), or a field left out of the record where there was something to read. Confusing `empty` with `absent` is counted as `wrong_status`, which is a mistake but not a wrong value.

## Outcome names in the code
`src/bubblesheet/evaluation/metrics.py` gives each expected field one outcome:

| Outcome | Meaning |
|---|---|
| `correct` | As in the table above |
| `wrong_value` | An `ok` value that does not match, or any value on a roll number that should have been refused |
| `refused` | `unreadable` or `ambiguous`. The right answer on a blank or double-marked roll number |
| `missed` | Said `empty` or `absent` where there was a value |
| `invented` | A value where the box is blank or the layout has no such field |
| `wrong_status` | `empty` and `absent` confused, or a blank box called unreadable |
| `not_reported` | The record has no entry for the field |

**Correct refusal** counts a sheet with a blank or double-marked column when the roll number is `refused` **and** the record needs review (`review_required` or `failed`).

**Field detection** maps both the labelled box and the detected box (both on the flat page) into the original image with the label's homography, as the spec says, and compares them as quadrilaterals. This measures field location apart from rectification errors, which Phase 2 measures on their own (corner error). Fields that the layout does not have are skipped; empty boxes are included. Thresholds are in `config/default.yaml` under `evaluation`.

**CER for printed and handwritten text** uses the OCR fields only (`source: ocr`), split by each field's `field_modes` entry. The roll number comes from bubbles, so it is reported on its own row.

## Stand-in pipelines
`bubblesheet evaluate` scores the real pipeline (`--pipeline full`, the default). `--pipeline nothing|oracle` checks the evaluator itself. `nothing` reads nothing, so every score is at its worst. `oracle` answers from the dev labels the way a perfect system should. On dev it gives 19/19 roll numbers, 5/5 refusals, 19/24 complete records, 0/24 silent errors and 0% printed and handwritten CER. Not every number reaches 100%, and that is right: the 5 refusals count as not correct in roll accuracy (a), in complete records and in roll number CER (each costs 8 characters, 40/192). Review agreement is 19/24 because the labels ask for review on every dark photo. `oracle` only runs on dev.

## Output of one run

```
outputs/eval/<timestamp>-<split>/
  summary.json     all metrics, config hash, git commit, hardware
  summary.md       tables for people
  per_sheet.csv    one row per sheet and field: truth, reading, result
  failures/        crop and annotated image for each mistake
```

## Engine comparison table for the report

| Field type | Writing | EasyOCR CER | Tesseract CER | TrOCR CER | Chosen |
|---|---|---|---|---|---|
| name | printed | | | | |
| name | handwritten | | | | |
| digits | printed | | | | |
| digits | handwritten | | | | |
| code | printed | | | | |
| code | handwritten | | | | |
| date | printed | | | | |
| date | handwritten | | | | |

Use the same crops for every engine, cut from the labelled boxes, so location errors do not affect the comparison.

## Choosing thresholds
1. Use dev only.
2. For each confidence threshold, plot silent errors against review rate.
3. Choose the lowest review rate among the points with the fewest silent errors.
4. Record the choice in `DECISIONS.md` with both numbers.
5. 24 sheets is a small sample. Prefer round, conservative thresholds to finely tuned ones.

## The final test run
1. Commit and tag the code.
2. The user creates `.final_eval_approved`.
3. Run `bubblesheet evaluate --split test --final` once.
4. Copy `summary.md` into `docs/REPORT.md`, whatever it says.
5. Compare dev with test. A large gap suggests tuning too closely to dev.
