# Demo guide

Draft. Update it in Phase 7 with real numbers, and rehearse on the computer you will use.

## Before you start
- [ ] App open, one sheet already processed so that the models are loaded
- [ ] Network off, to show that it works offline
- [ ] Three dev sheets ready: `sheet_A_01` (clean), `sheet_A_06` (upside down), `sheet_A_05` (double mark)
- [ ] Screenshots of each step, in case something fails

## Five minutes

| Time | Show | Say |
|---|---|---|
| 0:00 | A paper sheet or photo | Typing these details by hand is slow and causes errors |
| 0:30 | `sheet_A_01` processed | One image in, one structured record out |
| 1:15 | `sheet_A_06` and its flat version | It finds the page, flattens it and turns it the right way up |
| 2:00 | Annotated fields and ID grid | It finds fields by their labels, not by fixed positions |
| 2:45 | `sheet_A_05` in the review queue | Two bubbles are filled, so it asks a person and does not guess |
| 3:30 | Correct it, then export to XLSX | The correction is recorded, and leading zeros survive |
| 4:15 | Results table | The measured results, and the main weakness |

## Questions your lead may ask

**Why not train your own model?** The task asks for a pretrained baseline first. Training needs many labelled real sheets. Corrections from the review page can become that data.

**How does it handle a new form?** By adding the form's label words to a config file. *Add the measured result of the Phase 4 layout test.*

**What happens when it is wrong?** *Give the silent error rate and one example.* Doubtful fields go to a person, and every value can be checked against its crop.

**Why is the roll number null when the student also wrote it by hand?** The bubbles and the writing could disagree. The written number is shown as a suggestion, and a person decides.

**How good is it on real handwriting?** *Give the result on real sheets, or say it has not been measured.* The starter handwriting is computer fonts.

**Why Streamlit and not FastAPI?** Streamlit is enough for one office. All logic is in a service layer, so an API can be added without changing the pipeline.

**Is student data safe?** It stays on this computer, logs contain no names, and records can be deleted. Access control currently depends on the computer's own login.

**How did you avoid cheating on the test?** The 12 test sheets were locked until one final run after the code was frozen.
