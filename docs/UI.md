# Review app design

Streamlit, three pages, for someone who is not technical. The method and page list come from `MASTER_PROMPT.md` section 6.8.

## Extract

```
+--------------------------------------------------------------+
| Upload sheets  [ drop files here ]              [ Process ]  |
| 12 of 30 done   |  9 not required   2 review   1 failed      |
+------------------------------+-------------------------------+
| Original  |  Annotated       | Student name    Muhammad Ali  |
|                              | Roll number     06613186      |
|   [ image with boxes ]       | Semester        7th           |
|                              | Status  Review not required   |
|                              | [ Download JSON ]             |
+------------------------------+-------------------------------+
```

## Review queue

```
+--------------------------------------------------------------+
| 3 sheets need review              < previous  1/3  next >    |
| Why: Two bubbles are filled in column 5 of the roll number.  |
+------------------------------+-------------------------------+
| [ crop of ID bubbles ]       | Roll number  [            ]   |
|                              | Bubbles read 0661?186         |
|                              | Written: 06613186   [ Use ]   |
|                              | ( ) Unreadable  ( ) Empty     |
+------------------------------+-------------------------------+
| Your name [          ]            [ Save and go to next ]    |
+--------------------------------------------------------------+
```

- Flagged fields come first. Fields that are fine are collapsed below.
- A suggestion is never typed in automatically. The reviewer chooses it.
- The reviewer's name is needed before saving, because it goes in the audit trail.
- If a value fails its format check, show the reason and ask for confirmation.

## Records
Table with search by name or roll number, a status filter, a detail view with correction history, export buttons, and delete with confirmation.

## States and wording

| State | Colour | Text |
|---|---|---|
| `review_not_required` | Green | Review not required |
| `review_required` | Amber | Needs review |
| `reviewed` | Blue | Reviewed |
| `failed` | Red | Could not be processed |
| `empty`, `absent` | Grey | Left blank, Not on this form |

Always show the text with the colour. Give every page a useful empty state, such as "Nothing to review". Write reasons for people: "The exam date could not be read", not `date_regex_fail`.

Cache the loaded OCR models with `st.cache_resource`, so they do not reload on every click.
