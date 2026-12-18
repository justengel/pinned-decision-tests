# Format and runner specification

Pinned decision tests should replace ADRs and spec-kit prose for the choices that matter: each record is human-readable in one glance, and the project's tests hold the chosen behavior. Drift is a failing check, not a stale document.

This document is the format and runner contract that `pdt` implements.

## Goals

- **Very human readable.** A product person can skim a feature file and know what is true, why, and what was turned down.
- **Runs.** Words alone are allowed; anything with a check, a test, or examples is enforced in CI.
- **One default record file.** `decisions/decisions.toml` (or optional 3–5 area files). Multi-file layouts still load. No one-file-per-decision.
- **Per-decision confirm / stale / budget.** Hashing, depends, assumes, and the PR budget are per `id`, not per file.
- **Any consumer:** any repo that wants pinned decisions. Adopting projects define their own `[runner.*]` entries; pdt ships none for a specific language or engine.

## Non-goals

- Replacing the project's own test framework. pdt drives it; it does not become it.
- Auto-generating rule prose from code.
- A hosted confirmation/merge-gate app (separate product).

---

## Feature file layout

Default: `decisions/decisions.toml` holds assumptions, constraints, decisions, and flexible notes. Optional area files (`security.toml`, `ui.toml`, `architecture.toml`) are fine. A top-level `decisions.toml` also loads. Older multi-file trees keep working.

```toml
[[assumption]]
id = "screen-rows"
text = "The list is read on a screen at least 16 rows tall."

[[constraint]]
id = "prices-are-integer-cents"
rule = "Catalog prices are stored as integer cents."
why = "A hard project boundary, not a fork among equals."

[[decision]]
id = "list-shows-ten"
rule = "A list page shows 10 tasks."
why = "Fits a short screen with room for the header and prompt."
explain = "People see ten tasks per screen instead of scrolling a long list."
impact = "high"
examples = [{ chosen = "PAGE = 10", alt = "PAGE = 25", lang = "rust" }]
check = "cargo test --quiet --test decisions page_holds_ten"
covers = ["src/lib.rs"]
assumes = ["screen-rows"]

[[decision.rejected]]
value = "25"
why = "Fewer pages, but it scrolls off a short screen."
# optional: mutate = { file = "src/lib.rs", replace = "PAGE: usize = 10", with = "PAGE: usize = 25" }

[[decision.example]]
given = { rows = 30 }
expect = { len = 10 }
```

There is **no `intent`**. Prefer one `decisions.toml`; area file names are optional grouping.

- **`[[decision]]`** — a real fork. Must have ≥1 `[[decision.rejected]]`.
- **`[[constraint]]`** (alias **`[[boundary]]`**) — hard boundary, not a fork. No rejected required.
- **`[[flexible]]`** (alias **`[[note]]`**) — non-blocking prose. Never fails `--gate`.
- **`[[assumption]]`** — something decisions rest on; optional `check`.
- **`binding`** — `decided` (default) or `flexible` on a decision/constraint.

### Decision fields

| Field | Required | Meaning |
| --- | --- | --- |
| `id` | yes | Stable, descriptive id (used by commands, ledger, depends). |
| `rule` | yes | One plain sentence of what is true. |
| `why` | no | One line: why this rule, not a rejected option. |
| `explain` | no (warned if agent + missing) | 1–2 sentence plain-language summary of what changes for the person. |
| `impact` | no | `high` / `medium` / `low` — walk + HTML sort order. |
| `examples` | no (warned if agent + missing and no `[[decision.example]]`) | Review snippets: string, or array of `{ chosen, alt, before, after, text, lang }`. |
| `decided_by` | no (warned if missing) | Who chose: person name, or `agent:…`. Read alias: `author`. |
| `impact` | no | Optional review priority: `high` / `medium` / `low`. |
| `tags` | no | Optional string labels for HTML/review filtering. |
| `covers` | no | Paths or globs (project-relative) this rule lives in. Missing paths are `covers.missing`. |
| `depends` | no | Other decision ids this only makes sense after. |
| `assumes` | no | Assumption ids this rests on. |
| `docs` | no | Markdown links such as `DESIGN.md#section`. |
| `forbid` | no | `[{ pattern, paths }]` plain-text bans (no runner). |
| `status` | no | `proposal` \| `agent` \| `confirmed` \| `retired`. Ledger still owns confirmation. |
| `binding` | no | `decided` (default, load-bearing) \| `flexible` (non-blocking note). |
| `supersedes` | no | Ids this record replaces; those ids must be `retired`. |
| `check` | no | Bash command (verification level 2). |
| `test` | no | `path::name` into the project's runner (level 3). |
| `[[decision.rejected]]` | **required (≥1)** except `status = proposal` | What we decided against. |
| `[[decision.example]]` | no | Executable examples (especially for level 3). |
| `[[assert]]` | no | Cross-file constant check (JSON/TOML dotted path or file contains). |

Not part of the format: `intent`, `question`, `chose`, `[[decision.alt]]` (use `rejected`).

Missing `decided_by`/`author` emits warning `decision.no-author` on `pdt check` (exit 0 unless something else fails). Prefer `decided_by = "agent:Visual Docs"` over stuffing authorship into `why`. Agent authors without `explain` warn `decision.no-explain`; without review `examples` and without `[[decision.example]]` warn `decision.no-example`. `explain` / `examples` / `impact` are **not** part of the meaning fingerprint (edits do not reset confirmation).

**Migration:** a leading `Decided by: X` in `why` is lifted into `decided_by` on load; `pdt migrate` rewrites the feature file (`--dry-run` lists ids). Author text stops at end of line, the first sentence period, or a spaced em/en dash — **not** at hyphens inside the line. `Visual Docs agent` (optional trailing `(note)`) becomes `agent:Visual Docs`.

### Rejected options

```toml
[[decision.rejected]]
value = "25"                          # required: the option we turned down
why = "Scrolls off a short screen."   # optional
mutate = { file = "src/lib.rs", replace = "…", with = "…" }  # optional unique replace
patch = "page-size.25.patch"          # optional; written by `pdt alt`
decided_by = "agent:Visual Docs"      # optional
```

A `[[decision]]` without `[[decision.rejected]]` is an error — use `[[constraint]]` for non-forks. A rejected value may omit `patch` and `mutate`. Default enforcement is the unit test / `check` on the chosen code, plus `forbid` and `[[assert]]`. If `patch =` names a file, that file must exist (`rejected.no-patch`).

### Examples

```toml
[[decision.example]]
given = { line = "|1|10" }
error = "title is required"

[[decision.example]]
given = { minutes = 30 }
expect = { hours = 1 }

[[decision.example]]
given = { minutes = 90 }
expect = { hours = 2 }
```

- `given` — input map (TOML table). Required unless the example is pure error-shape documentation with an empty given.
- `expect` — output map. Values may be literals or simple comparator strings: `"> 0"`, `">= 1"`, `"< 10"`, `"<= 9"`, `"!= 0"`. Anything else is exact equality.
- `error` — substring or message that must appear when the call fails. Do not set both a full success `expect` and `error` on the same example; `error` means the call is expected to fail.

Many examples per decision are encouraged. They are the readable pin when a `test` plugin runs them as parameterized cases.

### Assumption fields

```toml
[[assumption]]
id = "screen-rows"
text = "The list is read on a screen at least 16 rows tall."
check = ""   # optional bash; if set, must pass
```

---

## Verification levels

1. **Words only** — `rule` (+ optional `why` / covers). No `check`, no `test`. Listed as unchecked / words. Useful while discussing; not a pin.
2. **`check`** — one bash command from the project root. Universal fallback (the Rust `todo-list` example uses `cargo test` this way). Must pass on the chosen code.
3. **`test = "..."`** — a path (optional `::` name) matched by a user-defined `[runner.*]` in `decisions/config.toml`. pdt has **no built-in language runners**.

`check` and `test` must not both be set. If neither is set, the record is words-only (level 1).

### PLANNED vs BLOCKED vs SKIPPED

| Status | Meaning |
| --- | --- |
| **PLANNED** | The test file is not in the tree yet. |
| **BLOCKED** | The file exists, but no runner matches, or a requirement is missing (bin / file / env). |
| **SKIPPED** | Optional `skip = "platform:linux"` (etc.) matched on this host. |

- `pdt check` (normal): PLANNED / BLOCKED / SKIPPED are **exit 0**.
- `pdt check --gate`: **fails** PLANNED and BLOCKED. SKIPPED does not fail the gate for the skip itself (guessed/stale still can).

A test that exists and fails is still CHECK FAILS (exit 1) even without `--gate`.

### Runner config

Optional watch list for the uncovered gate:

```toml
watch = ["src/**", "lib/**"]
```

`pdt check --gate` (and `--uncovered`) fails when a changed/new file matching those globs is not listed in any active `covers`. Without `--base`, every matching file in the tree is considered.

Every level-3 project declares runners explicitly:

```toml
[runner.pytest]
match = "tests/**/*.py"            # recursive **
command = "{bin} -m pytest {ref} -p pdt.plugins.pytest_plugin -q --tb=line"
bin = "python3"
bin_env = "PYTHON_BIN"             # optional: env before PATH

[runner.cargo]
match = "tests/**/*.rs"
command = "cargo test --quiet {test_id}"
bin = "cargo"

[runner.node]
match = "**/*.test.js"
project = ""                       # optional working directory
command = "{bin} {file}"
bin = "node"
bin_env = "NODE_BIN"
pass_exit = 0
# fail_pattern = "FAIL"            # optional regex on combined output
# pass_pattern = "ok"              # optional; must match when set
# need_files = ["package.json"]
# need_env = ["CI"]
```

**Placeholders:** `{bin}`, `{file}`, `{test_id}`, `{ref}`, `{project}`, `{root}`, `{decision}`.

**Requirements:** `bin` from `bin_env` then `PATH`; `need_files` (relative to `project`); `need_env`. Per-decision `requires` may add `path`, `env:NAME`, or `bin:name`. Missing → **BLOCKED**.

**Pass/fail:** exit code equals `pass_exit` (default 0). If `fail_pattern` matches output → fail. If `pass_pattern` is set, it must match and the exit code must still be `pass_exit`.

Docs-only example for an external tool (user config, not a pdt builtin):

```toml
[runner.external]
match = "integration/**/*.spec"
project = "integration/"
command = "{bin} run --project {project} {file}"
bin = "my-test-runner"
bin_env = "MY_TEST_RUNNER_BIN"
need_files = ["integration/config.json"]
```

---

## Pin proof

Default enforcement: the decision's `check` or `test` must **pass** on the chosen code. `forbid` and `[[assert]]` run with no runner. A rejected option is documentation unless a mutation proof is present.

Optional mutation proof (rare):

- If the rejected row has **`mutate`**: copy the project, replace `replace` with `with` in `file` (must match exactly once), then run `check` or `test`. The run must fail.
- If the rejected row has a **`patch`**: apply it on a project copy, then run the decision's `check` or `test`. The run must fail. Prefer failure of at least one **example** when examples exist under a pytest runner; a failing suite is enough for `check`.
- If both are set, `mutate` is used.
- Level 1 (words only) does not run a pin proof.
- Flexible notes are never pin-proved and never fail `--gate`.

**Unpinned stays an error** when a mutation proof is present: if the mutated tree still passes, pdt fails the decision.

---

## Invoking `test =`

pdt expands the matched runner's `command` and runs it with `cwd = project` (or repo root). Environment always includes:

- `PDT_ROOT` — repo root (folder that holds `decisions/`)
- `PDT_PROJECT` — runner project directory
- `PDT_DECISION` — decision id

Optional pytest helper: `pdt.plugins.pytest_plugin` parametrizes the `pdt_example` fixture from `[[decision.example]]` when the command loads `-p pdt.plugins.pytest_plugin`. Shared helper: `pdt.examples.load_examples(root, decision_id)`.

### Comparator evaluation

For `expect` maps, each key's value is checked against the actual output map the test produces (or against a single returned value when the plugin convention says so). Comparator strings are only recognized when the entire value is a string matching `^(>=|<=|!=|>|<)\s*.+`.

### pytest convention (when you configure a pytest runner)

```python
# tests/test_codes.py
import pytest

@pytest.mark.pdt_decision  # optional marker; PDT_DECISION is set by pdt
def test_short_codes_are_seven(pdt_example):
    code = code_for(pdt_example.given["url"])
    if pdt_example.error:
        ...
    assert_expect({"length": len(code)}, pdt_example.expect)
```

`test = "tests/test_codes.py::test_short_codes_are_seven"` on the decision. With the sample `[runner.pytest]` above, pdt runs roughly:

```bash
PDT_ROOT=... PDT_DECISION=short-codes-are-seven python3 -m pytest tests/test_codes.py::test_short_codes_are_seven -p pdt.plugins.pytest_plugin -q
```

---

## Commands (behavior changes)

```
pdt init
pdt check [--gate] [--base REF] [--only ID ...] [--no-pins] [--docs] [--uncovered GLOB ...]
pdt review [--base REF] [--unconfirmed] [--by AUTHOR] [--agent-only]
           [--interactive] [--html OUT]
pdt walk [--unconfirmed] [--agent-only] [--by AUTHOR] [--json]
         [--impact LEVEL] [--min-impact LEVEL] [--skip-low] [--skip ID ...]
pdt next                               # one walk card; same filters as walk
pdt summary                            # all decisions/constraints + rejected
pdt brief [FILE ...] [--files FILE ...] [--unconfirmed] [--by AUTHOR] [--agent-only]
pdt impact ID                          # docs/tests that still reference id / key terms
pdt migrate [--dry-run]                # persist decided_by lifted from why
pdt alt ID VALUE --why "..."           # record working-tree edit as rejected patch
pdt alt ID VALUE --refresh            # re-cut a stale patch against current code (3-way); code unchanged
pdt confirm ID [ID ...]|--all|--impact LEVEL --by NAME [--via AGENT] [--note "..."]
pdt reject ID --by NAME --note "..."   # pending flip note; no code change
pdt flip ID VALUE --rule "..." --why "..." --by NAME
pdt capture NOTES [--feature NAME] [--decided-by WHO]   # default file decisions.toml
pdt render [PATH ...]
pdt diff --against REF
```

- **`summary`**: compact alignment list from the TOML. Decisions with rejected; constraints; assumptions.
- **`brief`**: with no files, guessed / agent-proposed / reset **decided** items first, then flexible notes. With `FILE` / `--files`, only records whose `covers` match those paths (decided first). Read-only; never runs tests. Filters: `--agent-only`, `--by`, `--unconfirmed`.
- **`impact`**: lists docs and tests that still mention the id (also noted from `pdt check` when a record changed vs HEAD/`--base`).
- **`alt` / `confirm` / `reject` / `flip`**: decision ids only. `confirm` accepts one or more ids; `confirm --all` confirms every decision; `confirm --impact low` confirms every decision with that impact (HTML review “confirm all in group”); `--via` records an agent that relayed the person's yes. `reject` writes a pending flip note only.
- **`check`**: PLANNED/BLOCKED/SKIPPED are exit 0; missing author / agent explain / agent example are warnings; fingerprint drift, orphan ledger ids, `forbid` hits, and `[[assert]]` mismatches fail. `--gate` fails **decided** planned + blocked + guessed/agent-proposed/stale + budget (default budget still 5) + uncovered watched files when `watch` / `--uncovered` is set. Flexible notes never fail the gate. `--docs` flags missing linked sections and retired ids left in Markdown.
- **`review`**: markdown of decisions for a PR; lists constraints when not `--base`. Same filters as brief. Sorted by impact then status. `--interactive --by <person>`: confirm, reject (pending flip note in `pending-flips.jsonl`, no code change), or defer. `--html out.html`: phone-readable HTML grouped/sorted by `impact`, filterable by tag, with `explain` + examples first and low-impact confirm-all (copies `pdt confirm --impact low --by …`).
- **`walk` / `next`**: agent walkthrough queue (high impact first). `--json` for machine-readable cards with question, choice, alternatives, explain, examples, references, and action strings.

### Confirmations and fingerprints

Each ledger line stores a **meaning fingerprint** (normalized rule, why, rejected values/whys; whitespace ignored) plus a content hash for covers/patches/depends. Duplicate ledger rows are compacted to the latest per id. If meaning changes → **guessed** or **agent-proposed** with `confirmation reset since last edit`, and `pdt check` fails until reconfirm. Cover-only or dependency drift → **STALE**. Unconfirmed with an agent `decided_by` → **agent-proposed** (separate from guessed). Constraints use the same ledger; rewording a confirmed constraint also fails check. `status = confirmed` in TOML is advisory.

**Legacy migration:** entries without `fp: true` are **lazy-rehashed** the first time they are read — bound to the current meaning/content and rewritten into the ledger. No one-time `pdt confirm --rehash` command. Author workaround text in `why` → see `decided_by` / `pdt migrate` above.

### Constraints as the easy default

Authoring, templates, and docs push plain facts into `[[constraint]]`. A `[[decision]]` with no real alternative is an error (`decision.no-alternative`); placeholder rejected rows (`none` / `n/a` without why) emit a warning suggesting conversion to a constraint.

---

## Loader validation (high level)

- Unique ids across record files.
- Decision must have `rule` and ≥1 `[[decision.rejected]]`, except `status = proposal` (rejected optional; warning if missing). Constraints have `rule` and no rejected. Flexible notes need `id` and `rule`/`text`. Retired records skip pin/check.
- Not both `check` and `test`.
- A rejected option does **not** need a `patch`. If `patch =` is set, the file must exist.
- `depends` → decision or constraint ids; `assumes` → assumption ids.
- Example: not both success-only and `error` conflicting shapes; comparator strings parse.
- Legacy fields (`kind` single-node file, top-level `intent`/`question`/`chose`, `[[decision.alt]]`) → `record.format` with a migration hint to this document.

---

## Legacy field mapping

| Legacy | Current |
| --- | --- |
| `[[intent]]` | delete; fold wording into feature file / PR text if still needed |
| `question` + `chose` | one `rule` sentence that states the chosen truth |
| `[[decision.alt]]` | `[[decision.rejected]]` (same value/why/patch) |
| `intent = "..."` | remove |
| `check = "..."` | keep as level 2 |

---

## Design rules

1. **Every field is checked or not required.** Nothing advisory.
2. **No new language, VCS, or platform.** Checks are commands; optional alternatives are `mutate` or patches; the graph is a few files in the repo.
3. **A decision must hold.** The chosen code's test/check must pass. If an optional mutation is present and the check still passes with it applied, report unpinned (error).
4. **A decision is something the AI would have asked about.** Names, helpers, and loop style never count.
5. **The alternative must be one a sensible person could pick.** No straw alternatives.
6. **Budget per PR:** a few pinned decisions at most; list the rest as minor choices.
7. **Confirmation lives outside the agent's editable ledger path** (person-owned `confirm` / merge gate).
8. **Staleness spreads** when covers or depends change.
9. **Words-only records are allowed, and the report says so.**
10. **Scale ceremony to the change.** Most PRs add zero or one decision.
11. **The AI writes; the person decides.**
12. **Exit non-zero rather than fake success.**

`examples/todo-list` is a Rust example verified with level-2 `check` and legacy patches. `examples/pytest-shortener` proves level 3 via a configured runner and optional `mutate`. `examples/design-only` uses `decisions.toml`.
