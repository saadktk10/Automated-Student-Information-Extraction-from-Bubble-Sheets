# Data

What the starter dataset contains is described in `MASTER_PROMPT.md` section 3. This file covers how to use it and how to add real sheets.

## Folders after Phase 0

```
data/
  dev/            24 sheets: images/ clean/ labels/ ground_truth.csv splits.csv
  test_locked/    12 sheets, same structure. Not opened before Phase 7
  real/           your own sheets, git-ignored
```

## Dev set at a glance

| Condition | Sheets |
|---|---|
| Clipped corner markers | `sheet_A_02` (4 clipped), `sheet_B_06` (2 clipped) |
| Upside down | `sheet_A_06` |
| Faint mark | `sheet_A_04`, `sheet_B_02`, `sheet_C_02` |
| Double mark | `sheet_A_05`, `sheet_B_08`, `sheet_C_05` |
| Blank column | `sheet_A_07`, `sheet_B_07` |
| Empty field | `sheet_A_05` and `sheet_B_05` (section), `sheet_C_05` (father's name) |

So 19 dev sheets have exactly one mark per column, and 5 should be refused.

## Label rules
- Type exactly what is written, including spelling mistakes.
- Printed on the form but left blank: `null`, and list the field in `empty_fields`.
- Not on this form: `null`, with no box.
- A box or digit that you cannot read yourself: do not guess. Leave the sheet out, or note it.
- Two people check each real label, or one person checks twice on different days.

## Adding real sheets
1. Print blank forms and ask classmates to fill them with **invented** details. About 6 sheets is a useful start.
2. Use different pens, both scans and phone photos, and different lighting.
3. Include some deliberate mistakes: a double bubble, a blank column, an empty field.
4. Save images in `data/real/images/` and labels in `data/real/labels/`, using a dev label as the template.
5. `clean_to_image_homography` and `field_boxes_clean` do not exist for real photos. Draw the value boxes directly on the original image under `field_boxes_image`. The evaluator uses these when they are present.
6. Evaluate them separately and state the number of sheets.

Never use genuine student records without written permission from the institution. See `SECURITY.md`.

## Known limits of the synthetic set
- Handwriting comes from a few computer fonts, some of which appear in both dev and test.
- There are no creases, stains, staples, crossed-out text or writing outside the boxes.
- It has only three layouts and one ID length.
- Good results here show that the method works. They do not prove real-world accuracy.
