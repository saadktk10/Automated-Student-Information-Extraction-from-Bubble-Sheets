# Operations

How to run the system and what to do when something goes wrong. Commands work once their phase is complete.

## Normal use
1. Scan at 150 DPI or more (300 is better), or photograph the full sheet with all four corners visible in even light.
2. Process the folder: `bubblesheet batch FOLDER`, or upload it in the app.
3. Clear the review queue.
4. Look again at any sheet marked failed, and rescan it if needed.
5. Export, and check that the number of rows equals the number of sheets.

## Adding a new form layout
1. Collect about 5 filled sheets of the new form, with labels.
2. Add its label words to `config/fields.yaml`.
3. Adjust format rules if IDs differ, for example the roll number length.
4. Evaluate the new sheets, and run `make eval` to confirm that the old layouts did not get worse.
5. If words alone are not enough, record why in `DECISIONS.md` before changing code.

## Problems

| Symptom | Likely cause | Try |
|---|---|---|
| Page not found | Corner cut off, or paper and table look alike | Retake on a darker surface with all corners visible |
| Everything is upside down or mirrored | Orientation or corner order | `extract --debug`, look at the rectified image |
| All roll numbers need review | Grid not found or shifted | Check the grid overlay and score table in debug output |
| Labels are not found | New wording or blur | Add the words to `fields.yaml`, check the quality warnings |
| Text in a blank field | A printed line was read as writing | Check line removal and the ink threshold |
| Zeros missing in Excel | CSV opened directly | Use the XLSX export |
| Docker build stops or is killed | Docker Desktop or the laptop is short of memory | Close other programs and give Docker Desktop at least 3 GB, then build again (finished steps are reused) |
| First sheet is slow | OCR models are loading | Normal. Later sheets are faster |
| Out of memory in a batch | Too many workers | Lower `--workers` |
| `database is locked` | Two processes writing | Close the other one |

## Commands for daily use
- `stats`, or the app's Monitoring page: review rate, failures, common reasons, time per sheet.
- `batch FOLDER --resume` after an interruption: finished files are skipped, failed ones are retried.
- A sheet that takes longer than `batch.sheet_timeout_s` (120 s) is stopped and recorded as failed; the batch goes on.
- `delete SHEET_ID`, `delete --roll ROLL`, `purge`: removes rows, crops and image copies (not exports or backups).
- `export-corrections --out FILE`: every correction beside the machine's reading, for later improvement.
- Logs: `outputs/logs/bubblesheet.log`, one JSON object per line.

## Watch over time

| Signal | What a sudden change may mean |
|---|---|
| Review rate | New form, scanner fault, poor photos |
| Failure rate | Damaged files, wrong documents uploaded |
| One common review reason | A specific stage or form needs attention |
| Time per sheet | Larger images, or less memory available |

Once a week, check about 20 records marked "review not required" against their images. It is the only way to find silent errors in real use.

## Backup
Stop the app, then copy the whole `outputs/` folder to encrypted storage. Test a restore once. Delete old backups according to the retention period.
