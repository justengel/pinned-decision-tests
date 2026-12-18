---
name: pinned-decisions
description: >-
  Read and update a project's decisions/ folder of pinned decision tests.
  Use when a repo has decisions/ or decisions.toml, when the user mentions pdt,
  pinned decisions, or a choice an agent would have stopped to ask about, and
  before changing behavior a user, caller, or operator can see.
---

# Pinned decisions

Record forks an agent would have asked a person about as plain-language **rules**, with what was **rejected**, held by a unit test, `forbid`, or `[[assert]]`. Prefer **`[[constraint]]`** for plain facts; use **`[[decision]]`** only for real forks; use **`[[flexible]]`** for non-blocking notes.

This skill directory is **self-contained** (safe to install with `npx skills add`). Deep detail: [`references/format.md`](references/format.md), [`references/runners.md`](references/runners.md), [`references/confirmations.md`](references/confirmations.md), [`references/walkthrough.md`](references/walkthrough.md).

In the pinned-decision-tests repository, the same rules also live in root `AGENTS.md` for agents that load project instruction files.

## Core workflow

1. **Before editing:** file-scoped `pdt brief <files>` (or `--files`). Read covering **decided** rules first.
2. **Never contradict decided** without asking. **Regret Test:** pin only load-bearing forks; put non-binding notes in `[[flexible]]`.
3. **Before committing:** `pdt check`. Fix failures. Do not invent confirmations.

Default file: `decisions/decisions.toml`. Optional 3–5 area files (`security.toml`, `ui.toml`, `architecture.toml`). Multi-file still loads. A `.patch` is opt-in mutation proof, never required.

## Other steps

1. **Orient (no files yet):** `pdt brief` (open decided items, then flexible notes; read-only) or `pdt summary`. Then `pdt check`. On id changes: `pdt impact <id>`. Compare branches with `pdt diff --against main`.
2. **Brainstorm:** `pdt capture notes.md` writes `status = proposal` into `decisions/decisions.toml`. Set `decided_by` only when the person (or you as `agent:…`) actually decided. Never mark a person as decider unless they said so.
3. **New boundary:** `[[constraint]]` with `id` / `rule`.
4. **New fork:** `[[decision]]` with `id`, `rule`, `decided_by = "agent:<name>"` (or a person), ≥1 `[[decision.rejected]]` (optional while `status = proposal`). Add `explain`, `examples`, `covers`. Verify with words, `check = "…"`, or `test = "…"` matched by a user-defined `[runner.*]`.
5. **Optional pin proof:** `mutate = { file, replace, with }` or `pdt alt <id> <value> --why "…"`. Never write patches by hand. Stale patch: `pdt alt <id> <value> --refresh`.
6. **Human review:** `pdt review --agent-only` / `--interactive --by <person>` / `--html out.html`. Walkthrough: `pdt next --json` / `pdt walk --unconfirmed --json` — see [`walkthrough.md`](references/walkthrough.md). Reject = `pdt reject <id> --by <person> --note "…"` (pending flip only).
7. **Finish:** run `pdt check`; fix failures/unpinned. Agent missing `explain`/`examples` is a warning. Do not invent confirmations. Retire with `status = retired` instead of deleting.

## Statuses (short)

| Status | Meaning |
| --- | --- |
| PLANNED | test file missing |
| BLOCKED | no matching runner, or bin/file/env missing |
| SKIPPED | `skip` matched |
| AGENT-PROPOSED | unconfirmed agent `decided_by` |
| GUESSED / STALE / CONFIRMED | confirmation ledger |
| FLEXIBLE | non-blocking note |
| proposal / retired | `status` field: capture now / tombstone |

`pdt check --gate` fails **decided** items that are PLANNED, BLOCKED, guessed/agent-proposed/stale, over budget, or uncovered watched files. Flexible notes do not fail the gate. Missing author, explain, or example on an agent decision is a warning only. Fingerprint drift and orphan ledger ids fail normal `pdt check`.

## Confirmations

Person-owned. Agents may run `pdt confirm` **only** after an explicit yes, with `--by <person> --via <agent>`. Never edit `confirmed.jsonl` by hand. Never `pdt flip` unless asked. Meaning edits reset confirmation — see [`references/confirmations.md`](references/confirmations.md).

## Scripts

- [`scripts/pdt-check`](scripts/pdt-check) — run `pdt check` at the nearest project root that has `decisions/` or `decisions.toml`.
