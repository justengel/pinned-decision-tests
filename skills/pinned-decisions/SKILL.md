---
name: pinned-decisions
description: >-
  Read and update a project's decisions/ folder of pinned decision tests.
  Use when a repo has decisions/, when the user mentions pdt, pinned decisions,
  or a choice an agent would have stopped to ask about, and before changing
  behavior a user, caller, or operator can see.
---

# Pinned decisions

Record forks an agent would have asked a person about as plain-language **rules**, with what was **rejected**, held by a check or test. Prefer **`[[constraint]]`** for plain facts; use **`[[decision]]`** only for real forks.

This skill directory is **self-contained** (safe to install with `npx skills add`). Deep detail: [`references/format.md`](references/format.md), [`references/runners.md`](references/runners.md), [`references/confirmations.md`](references/confirmations.md), [`references/walkthrough.md`](references/walkthrough.md).

In the pinned-decision-tests repository, the same rules also live in root `AGENTS.md` for agents that load project instruction files.

## Quick workflow

1. **Orient:** `pdt brief` (open guessed / agent-proposed; read-only, never runs tests; filters `--agent-only` / `--by`) or `pdt summary`. Then `pdt check`. On id changes: `pdt impact <id>`. Compare branches with `pdt diff --against main`.
2. **Brainstorm:** `pdt capture notes.md` writes `status = proposal` immediately. Set `decided_by` only when the person (or you as `agent:…`) actually decided. Never mark a person as decider unless they said so. Run the contradiction notes `capture` prints.
3. **New boundary:** `[[constraint]]` with `id` / `rule` in `decisions/<feature>.toml`.
4. **New fork:** `[[decision]]` with `id`, `rule`, `decided_by = "agent:<name>"` (or a person), ≥1 `[[decision.rejected]]` (optional while `status = proposal`). Add `explain` (1–2 sentences for the person) and `examples` (chosen/alt or before/after snippets); optional `impact` / `tags` / `docs` / `forbid` / `covers`. Verify with words, `check = "…"`, or `test = "…"` matched by a user-defined `[runner.*]` (no built-in languages/engines).
5. **Rejected code:** `pdt alt <id> <value> --why "…"`. Never write patches by hand.
   Stale patch ("no longer applies"): `pdt alt <id> <value> --refresh`; on conflict, edit the code to the rejected option and run `pdt alt <id> <value>`.
6. **Human review:** `pdt review --agent-only` / `--interactive --by <person>` / `--html out.html` (phone layout + impact groups; low-impact confirm-all copies `pdt confirm --impact low --by …`). Or agent walkthrough: `pdt next --json` / `pdt walk --unconfirmed --json` — see [`walkthrough.md`](references/walkthrough.md). Reject = `pdt reject <id> --by <person> --note "…"` (pending flip only).
7. **Finish:** run `pdt check`; fix failures/unpinned. Agent missing `explain`/`examples` is a warning. Do not invent confirmations. Retire with `status = retired` instead of deleting.

## Statuses (short)

| Status | Meaning |
| --- | --- |
| PLANNED | test file missing |
| BLOCKED | no matching runner, or bin/file/env missing |
| SKIPPED | `skip` matched |
| AGENT-PROPOSED | unconfirmed agent `decided_by` |
| GUESSED / STALE / CONFIRMED | confirmation ledger |
| proposal / retired | `status` field: capture now / tombstone |

`pdt check --gate` fails PLANNED, BLOCKED, guessed/agent-proposed/stale, budget overruns, and uncovered watched files. Missing author, explain, or example on an agent decision is a warning only. Fingerprint drift and orphan ledger ids fail normal `pdt check`.

## Confirmations

Person-owned. Agents may run `pdt confirm` **only** after an explicit yes, with `--by <person> --via <agent>`. Never edit `confirmed.jsonl` by hand. Never `pdt flip` unless asked. Meaning edits reset confirmation — see [`references/confirmations.md`](references/confirmations.md).

## Scripts

- [`scripts/pdt-check`](scripts/pdt-check) — run `pdt check` at the nearest project root that has `decisions/`.
