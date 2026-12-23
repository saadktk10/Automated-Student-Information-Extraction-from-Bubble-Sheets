# Project instructions for Claude Code

@AGENTS.md
@docs/RULES.md

## Claude Code notes
- `.claude/settings.json` and `.claude/hooks/guard_test_split.py` are created in Phase 0. Do not weaken or bypass them.
- After a phase is built and before you report it, run the `phase-reviewer` subagent in `.claude/agents/` and fix what it finds.
- Long documents are listed in `AGENTS.md`. Open them when the task needs them. Do not import them here, because every import loads in every session.
