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
