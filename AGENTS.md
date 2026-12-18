# Pinned decision tests — agent guide

Agent-neutral rules for working in a project that uses `decisions/` and `pdt`. Wire this file into your agent however that tool loads project instructions. Format details: [docs/design.md](docs/design.md).

Portable Agent Skill (installable with standard skill installers; self-contained): [skills/pinned-decisions/SKILL.md](skills/pinned-decisions/SKILL.md). Prefer `npx skills add justengel/pinned-decision-tests --skill pinned-decisions` (or a local checkout) so the skill lands in your agent’s skills folder.

**Adopting this repo’s tool in another project:** copy this file to the other repo’s root and/or install the skill (`pdt init --with-agents --with-skill`, or the skills CLI).

---

## What counts as a decision

A **decision** is a fork you would have stopped to ask the person about. Record it as a plain-language **rule**, what was **rejected**, and (when ready) a check or test that fails if that option is swapped in.

- Prefer **`[[constraint]]`** (alias `[[boundary]]`) for plain facts and hard boundaries with no real alternative.
- Use **`[[decision]]`** only for real forks that have ≥1 `[[decision.rejected]]`.
- Names, helper structure, and loop style are never decisions.
- A decision changes something a user, caller, or operator can see: output, data format, storage, limits, API shape, security, cost.
- The rejected option must be one a sensible person could pick. No straw alternatives.
- Feature files: `decisions/<feature>.toml` (many nodes per file). Never one file per decision. Never `intent` / `question` / `chose`.
- Stay inside `budget` in `decisions/config.toml`. Rank decisions; list minor choices in the PR description instead.

---

## Statuses

| Status | Meaning |
| --- | --- |
| **PLANNED** | `test =` file is not in the tree yet |
| **BLOCKED** | File exists, but no `[runner.*]` matches, or a required bin/file/env is missing |
| **SKIPPED** | Optional `skip = "platform:…"` matched on this host |
| **AGENT-PROPOSED** | Unconfirmed; `decided_by` names an agent (`agent:…` or `… agent`) |
| **GUESSED** | Unconfirmed (human/unknown author, or confirmation reset after a meaning edit) |
| **STALE** | Confirmed meaning still matches, but covers/deps changed |
| **CONFIRMED** | Person accepted this meaning (ledger fingerprint matches) |
| **proposal** | `status = proposal`: spoken/captured; patch and test optional |
| **retired** | Tombstone: rule kept, checks skipped, do not delete the row |

- `pdt check` (normal): PLANNED / BLOCKED / SKIPPED are exit 0; unpinned / check fails / forbid hits / assert mismatches / ledger orphans / fingerprint drift are errors. Missing `decided_by`/`author` is a **warning**, not a failure. Agent-authored decisions missing `explain` or a review/executable example warn (`decision.no-explain` / `decision.no-example`) — still exit 0.
- `pdt check --gate`: also fails PLANNED, BLOCKED, guessed/agent-proposed/stale, budget overruns, and (when `watch` or `--uncovered` is set) watched files with no covering decision. SKIPPED does not fail the gate for the skip itself. Explain/example gaps stay warnings. `covers.missing` fails check and is listed on `--gate`.
- A check that cannot fail is not a pin. If `pdt check` says unpinned, fix the test, not the alternative. Exit non-zero rather than fake success.

---

## Runners (fully user-defined)

pdt has **no built-in language or engine runners**. For `test = "…"`, configure `[runner.*]` in `decisions/config.toml`:

```toml
[runner.pytest]
match = "tests/**/*.py"
command = "{bin} -m pytest {ref} -p pdt.plugins.pytest_plugin -q --tb=line"
bin = "python3"
bin_env = "PYTHON_BIN"
# optional: project, need_files, need_env, pass_exit, fail_pattern, pass_pattern
```

Placeholders: `{bin}`, `{file}`, `{test_id}`, `{ref}`, `{project}`, `{root}`, `{decision}`.  
Requirements: `bin` from `bin_env` then PATH; `need_files` / `need_env`. Per-decision: `requires = ["path", "env:NAME", "bin:name"]` or `skip = "…"`.  
Pass/fail: exit code (`pass_exit`, default 0) plus optional output patterns.  
Level-2 alternative: `check = "bash…"` from the project root (no runner needed).

---

## Before editing

1. `pdt brief` — open (guessed / agent-proposed) decisions one screen: id, picked, rejected. Read-only; never runs tests. Filters: `--agent-only`, `--by <author>`, `--unconfirmed`. Or `pdt summary` for everything.
2. `pdt check` — trust confirmed / agent-proposed / guessed / stale / planned / blocked / skipped.
3. If changing an existing id: `pdt impact <id>` (also noted from `pdt check` when a record changed vs HEAD / `--base`).

---

## Brainstorm capture

During a brainstorm, capture proposals immediately — do not wait for a patch:

```
pdt capture notes.md --source standup
```

- Writes `status = proposal` rows (default file `decisions/captured.toml`).
- Sets `decided_by` only when the notes or `--decided-by` name someone. Never auto-mark a person as the decider.
- Skips ids that already exist; flags contradictions with active rules / rejected options.
- After the person decides, fill rejected/check/test and drop `status = proposal`.

## When the work makes a new fork

Record only if a sensible person might have chosen the other way, and only if it changes something a user, caller, or operator can see.

1. **Boundary** → `[[constraint]]` with `id` / `rule`. **Fork** → `[[decision]]` with `id`, `rule`, `decided_by` (alias `author`), optional `why` / `covers` / `depends` / `assumes` / `status` / `supersedes` / `docs` / `forbid`, and ≥1 `[[decision.rejected]]` (optional while `status = proposal`).
2. Agents set `decided_by = "agent:<name>"` (e.g. `agent:Visual Docs`). That surfaces as **agent-proposed** until a person confirms. Do not put authorship only in `why`.
3. For every agent-proposed fork, also set:
   - `explain = "…"` — 1–2 sentences of what changes for the person (shown first in HTML / walk).
   - `examples = [{ chosen = "…", alt = "…", lang = "…" }]` (or `before`/`after` / a string) — short snippets for phone review. Distinct from executable `[[decision.example]]` given/expect rows (those also satisfy the example lint).
   - Optional `impact = "high"|"medium"|"low"` so walk/HTML sort high first; batch or skip low with `--skip-low` / `--impact low`.
4. Verification: words only; or `check`; or `test` matched by a configured runner.
5. Record rejected code with `pdt alt <id> <value> --why "…"`. Never write a patch by hand. Optional `decided_by` on a rejected row.
6. Named rejection without a patch → `rejected.no-patch` once verification can run (not while PLANNED/BLOCKED).
7. Keep it small: only forks the person would have been asked about. Most facts are a one-line `[[constraint]]`. Budget default remains **5** per change (`decisions/config.toml`).

---

## Confirmations and human review (person-owned)

Ledger: `decisions/confirmed.jsonl`. Each line stores a **meaning fingerprint** (normalized rule / why / rejected; whitespace ignored) plus a content hash for covers/deps.

- Meaning edit → automatically **guessed** or **agent-proposed** (`confirmation reset since last edit`) **and** `pdt check` fails until a person reconfirms.
- Cover/dep drift alone → **STALE**.
- Constraints can be confirmed. Rewording a confirmed constraint fails check until reconfirm.
- Review queue: `pdt review --agent-only` / `--unconfirmed` / `--by <author>`; `pdt review --interactive --by <person>` (confirm / reject / defer). Reject writes `decisions/pending-flips.jsonl` (a flip request with a note — **no** immediate code change). HTML: `pdt review --html out.html` (phone layout + groups by optional `impact`, filters `tags`; low-impact confirm-all copies a `pdt confirm --impact low --by …` command; `explain` + examples first).
- Optional review fields on `[[decision]]`: `explain`, `examples` (review snippets), `impact = "high"|"medium"|"low"`, `tags = ["…"]`. Budget gate default remains 5.
- Legacy `why` lines that start with `Decided by: X`: load lifts them into `decided_by` (stops at end of line / first period / spaced em-dash — not hyphens); `… agent` → `agent:…`; `pdt migrate` rewrites the feature files.

```
pdt confirm <id> [<id> ...] --by <person> [--via <agent>] [--note "…"]
pdt confirm --all --by <person> [--via <agent>]
pdt reject <id> --by <person> --note "…"
pdt confirm --impact low --by <person> [--via <agent>]
pdt flip <id> <value> --rule "…" --why "…" --by <person>
pdt review --interactive --by <person> [--agent-only]
pdt review --html out.html
pdt walk --unconfirmed --json
pdt next --json
pdt migrate [--dry-run]
```

- **Do not** invent a confirmation. **Do not** edit `confirmed.jsonl` by hand. **Do not** run `pdt flip` unless the person asked.
- An agent may run `pdt confirm` **only** after the person explicitly said yes, and **must** pass `--via <agent-id>` (person is `--by`; agent is `--via`). Confirm without `--via` is for the person running the CLI themselves.

---

## Agent walkthrough review

When many agent-proposed decisions need a person (phone or chat), walk one at a time:

1. `pdt walk --unconfirmed --json` — full queue sorted **high → medium → low → unset**. Filters: `--agent-only`, `--by`, `--impact`, `--min-impact`, `--skip-low`, `--skip <id>…`.
2. `pdt next --json` — same filters; returns **one** decision with `question`, `choice`, `alternatives`, `explain`, `examples`, `references`, and confirm/reject/defer action strings.
3. In chat: explain conversationally, show the example, ask the person. Record only their answer:
   - yes → `pdt confirm <id> --by <person> --via <agent>`
   - no → `pdt reject <id> --by <person> --note "…"` (pending flip only)
   - later → defer (`pdt next --skip <id> …`)
4. Batch low-impact: `pdt walk --impact low --json`, then confirm the ids the person accepts in one go. Person-owned confirm/reject stays with the human.

Skill detail: [skills/pinned-decisions/references/walkthrough.md](skills/pinned-decisions/references/walkthrough.md).

---

## When a patch no longer applies

`pdt check` says `the patch for '<value>' no longer applies`. Run `pdt alt <id> <value> --refresh` (stage or commit first). If it reports a conflict, edit the code to the rejected option by hand and run `pdt alt <id> <value>`; it saves the patch and restores the chosen code. Then `pdt check`.

---

## Before finishing

Run `pdt check` and fix failures / unpinned results before stopping. Guessed, planned, or blocked may finish on a normal check; clearing them for ship is `--gate` / the person's concern. Prefer `pdt diff --against main` when comparing branches, and retire rather than delete.
