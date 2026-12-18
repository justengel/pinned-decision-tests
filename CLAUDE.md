# pinned-decision-tests

Thin loader for Claude Code. **Source of truth for agent rules:** [AGENTS.md](AGENTS.md).

- Package / CLI: `pdt/` (Python ≥3.11, stdlib). Install and usage: [README.md](README.md).
- Portable skill: [skills/pinned-decisions/](skills/pinned-decisions/).
- Format contract: [docs/design.md](docs/design.md).

Do not contradict `AGENTS.md`. Before editing, run file-scoped `pdt brief <files>`. Prefer `[[constraint]]` for plain facts; use `[[decision]]` only for real forks; use `[[flexible]]` for non-binding notes. Never invent confirmations.
