# Agent guide

Bubble sheet student information extraction. Input: a scanned or photographed sheet. Output: a structured student record, or a clear request for human review.

## Start of every session
1. Read `docs/HANDOVER.md` for the current state and next action.
2. Read `docs/PROGRESS.md` for the current phase, then that phase in `docs/PHASES.md`.
3. Read the matching part of `MASTER_PROMPT.md`. It is the specification.
4. Work on the current phase only.

## End of every phase or session
1. Run `make check` and, from Phase 1 on, `make eval`.
2. Update `docs/PROGRESS.md`, `docs/DECISIONS.md` and `docs/HANDOVER.md`.
3. Commit. Show the user measured numbers and example images, explain in plain language, then stop and wait for "continue".

## If documents disagree
`MASTER_PROMPT.md` wins, then `docs/RULES.md`, then the other documents. Tell the user about the conflict and fix the lower document.

## Where to look

| Question | File |
|---|---|
| What must it do, and when is a phase done? | `MASTER_PROMPT.md` |
| What must I never do? | `docs/RULES.md` |
| How do the parts fit together? | `docs/ARCHITECTURE.md` |
| What exactly does each module do? | `docs/DESIGN.md` |
| Screens and wording | `docs/UI.md` |
| Dataset and labels | `docs/DATA.md` |
| How are results measured? | `docs/EVALUATION.md` |
| What must be tested? | `docs/TESTING.md` |
| Personal data and safety | `docs/SECURITY.md` |
| Running it and fixing problems | `docs/OPERATIONS.md` |
| Task list per phase | `docs/PHASES.md` |
| Later backend, only if requested | `docs/API.md` |
| Plain-language terms | `docs/GLOSSARY.md` |

## Commands (created in Phase 0)

| Command | Purpose |
|---|---|
| `make setup` | Install locked dependencies |
| `make test` | Fast tests |
| `make lint` | Ruff |
| `make check` | Lint and fast tests |
| `make eval` | Evaluate on the dev split |
| `make app` | Start the Streamlit app |

If `make` is not available (common on Windows), run the command inside the Makefile target directly.

## The user
A student who will demonstrate and explain this work to their lead. Use short, plain explanations, and define a technical term the first time you use it.

## Git
- Commit as `saadktk10` (set in this repo's local git config). Do not change it.
- Never add Claude or any AI tool as author, co-author or contributor. No `Co-Authored-By` lines in commits or PR descriptions.
- Push over SSH to `git@github.com:saadktk10/Automated-Student-Information-Extraction-from-Bubble-Sheets.git` (remote `origin`). Push every finished phase right after its commit (RULES.md rule 26).
