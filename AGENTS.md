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
| **GUESSED** | Not confirmed (or confirmation reset after a meaning edit) |
| **STALE** | Confirmed meaning still matches, but covers/deps changed |
| **CONFIRMED** | Person accepted this meaning (ledger fingerprint matches) |

- `pdt check` (normal): PLANNED / BLOCKED / SKIPPED are exit 0; unpinned / check fails are errors.
- `pdt check --gate`: also fails PLANNED, BLOCKED, guessed/stale, and budget overruns. SKIPPED does not fail the gate for the skip itself.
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

1. `pdt brief` — open (guessed) decisions one screen: id, picked, rejected. Or `pdt summary` for everything.
2. `pdt check` — trust confirmed / guessed / stale / planned / blocked / skipped.
3. If changing an existing id: `pdt impact <id>` (also noted from `pdt check` when a record changed vs HEAD / `--base`).

---

## When the work makes a new fork

Record only if a sensible person might have chosen the other way, and only if it changes something a user, caller, or operator can see.

1. **Boundary** → `[[constraint]]` with `id` / `rule`. **Fork** → `[[decision]]` with `id`, `rule`, optional `why` / `covers` / `depends` / `assumes`, and ≥1 `[[decision.rejected]]`.
2. Verification: words only; or `check`; or `test` matched by a configured runner.
3. Record rejected code with `pdt alt <id> <value> --why "…"`. Never write a patch by hand.
4. Named rejection without a patch → `rejected.no-patch` once verification can run (not while PLANNED/BLOCKED).
5. Keep it small: only forks the person would have been asked about. Most facts are a one-line `[[constraint]]`.

---

## Confirmations (person-owned)

Ledger: `decisions/confirmed.jsonl`. Each line stores a **meaning fingerprint** (normalized rule / why / rejected; whitespace ignored) plus a content hash for covers/deps.

- Meaning edit → automatically **guessed** (`confirmation reset since last edit`).
- Cover/dep drift alone → **STALE**.
- Constraints are not confirmed.

```
pdt confirm <id> --by <person> [--via <agent>] [--note "…"]
pdt confirm --all --by <person> [--via <agent>]
pdt flip <id> <value> --rule "…" --why "…" --by <person>
```

- **Do not** invent a confirmation. **Do not** edit `confirmed.jsonl` by hand. **Do not** run `pdt flip` unless the person asked.
- An agent may run `pdt confirm` **only** after the person explicitly said yes, and **must** pass `--via <agent-id>` (person is `--by`; agent is `--via`). Confirm without `--via` is for the person running the CLI themselves.

---

## When a patch no longer applies

`pdt check` says `the patch for '<value>' no longer applies`. Run `pdt alt <id> <value> --refresh` (stage or commit first). If it reports a conflict, edit the code to the rejected option by hand and run `pdt alt <id> <value>`; it saves the patch and restores the chosen code. Then `pdt check`.

---

## Before finishing

Run `pdt check` and fix failures / unpinned results before stopping. Guessed, planned, or blocked may finish on a normal check; clearing them for ship is `--gate` / the person's concern.
