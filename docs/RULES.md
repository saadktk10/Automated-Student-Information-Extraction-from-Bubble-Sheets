# Rules

Short on purpose, because it loads in every session. Reasons and details are in `MASTER_PROMPT.md`.

## Data
1. Never guess. If a value is not reliably read, `value` is `null` and the status says why.
2. Roll and registration numbers are strings everywhere. Leading zeros survive.
3. Every record links to its image by filename and SHA-256.
4. Never modify an original image.
5. Never erase the machine's reading when a human corrects it.
6. Never autocorrect a name.
7. Never fill a missing bubble digit from the handwritten number. Show it to the reviewer as a suggestion.

## Scope
8. Never read, grade or count MCQ answers.
9. No model training. Pretrained OCR only.
10. No backend, login or cloud deployment unless the user asks for Phase 9.

## Privacy
11. Student data stays on this machine. No cloud OCR and no LLM call at runtime.
12. No names or ID numbers in logs, error messages or commit messages.
13. Never commit real sheets, crops, databases or `.env`.

## Honest measurement
14. Do not open `data/test_locked/` or run the final evaluation until the user creates `.final_eval_approved`. Never create that file yourself.
15. Do not use the word lists in `make_dataset.py` to help recognition.
16. Never special-case a sheet, delete a test or lower a target to improve a number.
17. Report only numbers that a command produced. Show counts beside percentages.

## Code
18. No fixed pixel positions for finding fields.
19. Thresholds, label words and format rules live in `config/`, not in code.
20. The app and CLI call only `ExtractionService`.
21. Pipeline stages take typed input and return typed output. They do not read or write the database.
22. A new dependency needs a line in `docs/DECISIONS.md`.
23. Every bug fix starts with a failing test.

## Working with the user
24. One phase at a time. Stop at the end and wait for "continue".
25. Ask before anything that deletes the user's files, costs money, changes scope or sends data off the machine.
26. After each phase is committed, push it to GitHub (`origin`, as `saadktk10`), then report. This is the user's standing approval for pushing code, not for sending sheets or student data anywhere (rules 11 and 13 still apply).
