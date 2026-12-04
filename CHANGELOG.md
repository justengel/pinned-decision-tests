# Changelog

## 0.3.1

Initial public release.

- `pdt` CLI (Python ≥ 3.11, stdlib only): `init`, `summary`, `brief`, `check` (`--gate`), `impact`, `review`, `alt`, `confirm`, `flip`.
- Feature-grouped TOML records: `[[decision]]` (with `[[decision.rejected]]`), `[[constraint]]`, `[[assumption]]`.
- Pins: with a rejected option applied as a patch, the check or test must fail. User-defined `[runner.*]` entries; no built-in language or engine runners.
- Person-owned confirmations with meaning fingerprints; agents may confirm only with `--via` after an explicit person yes.
- Portable Agent Skill at `skills/pinned-decisions/` and agent-neutral `AGENTS.md`.
- Optional pre-commit hook and optional Cursor hooks (`contrib/cursor-hooks/`).
- Examples: `todo-list` (Rust + `check`), `pytest-shortener` (pytest + `test`), `design-only` (constraints + planned).
- GitHub Actions CI (Python 3.11–3.13) and PyPI trusted-publishing release workflow.
- MIT license.
