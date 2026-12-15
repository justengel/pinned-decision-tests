# Agent walkthrough review

Use this when a person has many unconfirmed / agent-proposed decisions and needs a conversational, one-at-a-time review (chat or phone).

## Commands

```
pdt walk --unconfirmed [--agent-only] [--by AUTHOR] [--json]
         [--impact high|medium|low] [--min-impact LEVEL] [--skip-low]
         [--skip ID ...]

pdt next  # same flags; returns one decision
```

- Default queue: guessed / agent-proposed / stale, sorted **high impact first**.
- `--skip-low` / `--min-impact medium` omits low-impact items so the person can batch them later.
- `--json` is the machine-readable card for agents.

## One card (`pdt next --json`)

Fields include: `id`, `status`, `impact`, `question`, `choice` / `rule`, `why`, `explain`, `decided_by`, `alternatives`, `examples` (review snippets), `executable_examples`, `references` (docs/tests that mention the id), and `actions` for confirm / reject / defer.

## Agent script

1. Call `pdt next --json` (or `pdt walk --unconfirmed --json` once to plan).
2. Explain the fork in plain language; lead with `explain` and show `examples`.
3. Ask the person. Record **only** their answer:
   - Confirm: `pdt confirm <id> --by <person> --via <agent>`
   - Reject: `pdt reject <id> --by <person> --note "…"` (pending flip; no code change)
   - Defer: call `pdt next --skip <id> …` again
4. Repeat until `done: true`.
5. Low-impact batch: `pdt walk --impact low --json`, then confirm the ids they accept.

Do **not** invent confirmations. Do **not** edit `confirmed.jsonl`. Budget stays 5 decisions per change.
