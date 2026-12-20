# Changelog

## Unreleased

- Standalone single-file CLI binaries for Windows x64 (`pdt-windows-x64.exe`) and Linux x64 (`pdt-linux-x64`), built with PyInstaller. GitHub Releases publish those assets plus `SHA256SUMS` on `v*` tags. Frozen builds resolve bundled `pdt/share/` data (`AGENTS.md`, skill, templates) from `sys._MEIPASS` so `pdt init --with-agents --with-skill` works without a Python install or a repo checkout.
- Release publish job checks out the repository so `gh release create --generate-notes` can run, and `workflow_dispatch` can publish an existing `v*` tag from `main`.

## 0.7.0

Dogfooding cleanup: fewer files, patches opt-in, flexible notes, file-scoped brief.

- Default enforcement is a normal unit test (`test` / `check`) plus `forbid` and `[[assert]]`. A rejected option no longer requires a `.patch`. Existing patches still pin when present.
- Optional `mutate = { file, replace, with }` on `[[decision.rejected]]`: unique string replace, language-agnostic, no line numbers. Ambiguous or missing matches fail the pin proof.
- `pdt init` and `pdt capture` default to `decisions/decisions.toml`. A top-level `decisions.toml` also loads. Multi-file layouts stay supported; docs no longer encourage one TOML per feature.
- `[[flexible]]` (alias `[[note]]`) and `binding = "flexible"` are non-blocking prose. Only **decided** items fail `pdt check --gate`. `pdt brief` lists load-bearing decided items first, then flexible notes.
- File-scoped `pdt brief <files...>` / `--files` returns the decided rules (and flexible notes) whose `covers` match those paths.
- Agent docs (`AGENTS.md`, skill) lead with a 3-step workflow: file-scoped brief, never contradict decided without asking (Regret Test), `pdt check` before commit.

## 0.6.0

Gate coverage, first-class lifecycle, and brainstorm capture (TOML additions are backward-compatible; budget default remains 5).

- `pdt brief` / `pdt walk` / `pdt next` are read-only and never run tests, so a slow check cannot hang the review list.
- `pdt check --gate --uncovered <glob>` plus `watch = […]` in `decisions/config.toml`: a changed/new file under watched paths with no covering decision fails the gate. `covers.missing` still fails check and is listed on `--gate`. `pdt init --with-pre-commit` installs a hook that runs `pdt check --gate`.
- Lifecycle field `status = proposal | agent | confirmed | retired` and `supersedes = [ids]`. Retired records stay as tombstones (rule kept). Ledger rows are deduped; `pdt check` fails when a confirmation id is gone or the meaning fingerprint no longer matches. Rewording a confirmed constraint also needs reconfirm (`pdt confirm` accepts constraint ids). `status = proposal` may omit patch/test so spoken decisions can be captured immediately.
- `forbid = [{ pattern = "…", paths = ["glob"] }]` on decisions, constraints, and rejected options: plain substring search, no runner.
- `[[assert]]` tables compare a JSON/TOML dotted path to a value or require that text appears in a file. No runner.
- `docs = ["DESIGN.md#section"]`; `pdt check --docs`; `pdt render` rewrites `<!-- pdt:begin id=... -->` blocks; `pdt diff --against <branch>`.
- `pdt capture <notes>` appends `status = proposal` rows, never invents a person as `decided_by`, skips existing ids, and flags contradictions.
- `status = "confirmed"` in TOML is advisory. The ledger remains the source of truth for confirmation.

## 0.5.0

Walkthrough review + plain-language explain/examples (backward-compatible TOML; budget default remains 5).

- Optional decision fields: `explain` (1–2 sentence summary for the person), `examples` (review snippets: chosen/alt, before/after, text, optional `lang`), `impact` (`high` / `medium` / `low`; with `tags` from 0.4.1). Distinct from executable `[[decision.example]]`.
- `pdt review --html`: phone layout (stacked cards, large taps, no horizontal scroll) on top of 0.4.1 impact groups/tags/confirm-all; `explain` and examples rendered prominently.
- `pdt walk` / `pdt next`: agent walkthrough queue (high impact first). `--json` returns question, choice, alternatives, explain, examples, references, and confirm/reject/defer action strings. Filters: `--unconfirmed`, `--agent-only`, `--by`, `--impact`, `--min-impact`, `--skip-low`, `--skip`.
- `pdt reject <id> --by <person> --note "…"`: machine-friendly pending flip (same ledger as interactive reject).
- `pdt check` warnings (not errors): `decision.no-explain` / `decision.no-example` when an agent-authored decision lacks them.
- Docs: `AGENTS.md` walkthrough section; skill `references/walkthrough.md`; design/format updates.
## 0.4.1

Migrate author parse fix + HTML review grouping (backward-compatible TOML; budget default remains 5).

- `pdt migrate` / load: leading `Decided by:` in `why` no longer truncates the author at hyphens inside the line (e.g. `P1-01`). Author text stops at end of line, the first sentence period, or a spaced em/en dash. Names like `Visual Docs agent` normalize to `agent:Visual Docs`; a trailing `(note)` moves into `why`.
- Optional decision fields: `impact` (`high` / `medium` / `low`) and `tags` (string list). Existing files without them keep working.
- `pdt review --html`: groups and sorts by impact; filter by impact/tag; low-impact groups get a **Confirm all in this group** control that copies `pdt confirm --impact low --by <reviewer>` (browser does not write the ledger).
- `pdt confirm --impact <level>` confirms every decision with that impact; `pdt confirm` also accepts multiple ids. Markdown review prints impact/tags when set.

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
