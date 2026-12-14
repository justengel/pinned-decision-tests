# Changelog

## Unreleased

## 0.4.0

Agent author / human review flow (backward-compatible TOML; budget default remains 5).

- `decided_by` on each `[[decision]]` (read alias `author`); optional on `[[decision.rejected]]`. Prefer `decided_by = "agent:…"` for agents.
- Review status **agent-proposed** (unconfirmed agent author), distinct from **guessed**.
- `pdt brief` / `pdt review` filters: `--unconfirmed`, `--by <author>`, `--agent-only`.
- `pdt review --interactive --by <person>`: confirm, reject, or defer. Reject records a pending flip note in `decisions/pending-flips.jsonl` (no immediate code change).
- `pdt review --html out.html`: self-contained HTML with decision, author, why, rejected options and patches side by side (client-side agent/unconfirmed filters).
- `pdt check` warns (does not fail) when a decision has no author (`decision.no-author`).
- `pdt migrate`: lift leading `Decided by: X` from `why` into `decided_by` and rewrite feature files (`--dry-run` supported). Load already applies the lift in memory.

Also from the 0.3.x line (were Unreleased):

- `pdt alt ID VALUE --refresh` re-cuts a stale rejected-option patch against the current code (git 3-way merge); on conflict it changes nothing and explains the hand-edit fallback. `pdt check` now prints the refresh command.
- `pdt init --with-skill` installs to `.agents/skills/` by default; `--skill-dir` picks another folder (e.g. `.claude/skills`).
- One copy of `AGENTS.md`, the skill, and the pre-commit template: the wheel bundles them at build time (hatchling) instead of keeping duplicates under `pdt/share/`.
- README: minimal path, local-branch-only workflow, stale patches. SECURITY: `pdt check` runs the project's commands.
- Tests pass on Windows; CI runs a Windows job.
- Not published to PyPI: install from GitHub with pipx or uv. Removed the PyPI release workflow and badges.

## 0.3.1

Initial public release.

- `pdt` CLI (Python ≥ 3.11, stdlib only): `init`, `summary`, `brief`, `check` (`--gate`), `impact`, `review`, `alt`, `confirm`, `flip`.
- Feature-grouped TOML records: `[[decision]]` (with `[[decision.rejected]]`), `[[constraint]]`, `[[assumption]]`.
- Pins: with a rejected option applied as a patch, the check or test must fail. User-defined `[runner.*]` entries; no built-in language or engine runners.
- Person-owned confirmations with meaning fingerprints; agents may confirm only with `--via` after an explicit person yes.
- Portable Agent Skill at `skills/pinned-decisions/` and agent-neutral `AGENTS.md`.
- Optional pre-commit hook and optional Cursor hooks (`contrib/cursor-hooks/`).
- Examples: `todo-list` (Rust + `check`), `pytest-shortener` (pytest + `test`), `design-only` (constraints + planned).
- GitHub Actions CI (Python 3.11–3.13).
- MIT license.
