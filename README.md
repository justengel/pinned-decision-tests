# Pinned decision tests

[![CI](https://github.com/justengel/pinned-decision-tests/actions/workflows/ci.yml/badge.svg)](https://github.com/justengel/pinned-decision-tests/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Record the choices an agent would have asked about — then pin them so they can’t silently drift.**

`pdt` is a small, language-agnostic CLI: agents write plain-language rules with rejected alternatives; unit tests, `forbid`, and `[[assert]]` hold those choices in place; a person confirms meaning; CI fails when a **decided** rule drifts.

```text
✓ short-codes-are-seven  Short codes are 7 characters long.  pinned (5 fails)
                         rejected: '5'
                         GUESSED: needs a person
○ isbn-required-on-create Creating a book requires an ISBN.  PLANNED
                         rejected: 'allow-missing-isbn'
                         GUESSED: needs a person
· constraint prices-are-integer-cents Catalog prices are stored as integer cents.  WORDS ONLY
```

<!-- toc -->
- [Why](#why)
- [Minimal path](#minimal-path)
- [How it fits together](#how-it-fits-together)
- [60-second quickstart](#60-second-quickstart)
- [Core concepts](#core-concepts)
- [Runner config](#runner-config)
- [Optional mutation proofs](#optional-mutation-proofs)
- [Agent integration](#agent-integration)
- [CI and pre-commit](#ci-and-pre-commit)
- [FAQ](#faq)
- [Status](#status)
- [Contributing](#contributing)
<!-- tocstop -->

## Why

AI agents (and busy teammates) make product choices while building: page size, error shape, storage format, security boundaries. Most of the time you would have said “use your best guess” — but those guesses pile up into the product, and nothing stops the next edit from undoing a choice you already confirmed.

ADRs document intent; they drift. Unit tests lock behavior; they don’t say what was rejected or that a person accepted the meaning. **Pinned decision tests** sit in between: a short, reviewable list of load-bearing forks, each held by the project's own tests (and optionally `forbid` / `[[assert]]`).

## Minimal path

You don't write these by hand. The agent records the decisions and writes the tests; you answer the questions it would otherwise have interrupted you with, in one batch, when it suits you.

1. **Install once:** download a standalone binary, or `pipx install "git+https://github.com/justengel/pinned-decision-tests.git"`
2. **Set up the project:** `pdt init --with-agents --with-skill` (adds `decisions/decisions.toml`, `AGENTS.md`, and the agent skill).
3. **Work as usual.** Before editing files, the agent runs `pdt brief <files>`. When it makes a choice you would have been asked about (page size, error shape, a limit), it writes a one-line rule, the option it rejected, and a unit test that holds the chosen behavior. Non-binding notes go in `[[flexible]]`.
4. **Review:** `pdt brief` (or `pdt review --agent-only` / `--interactive --by <you>` / `--html out.html`) lists open choices. On phone or in chat, `pdt next --json` / `pdt walk --unconfirmed --json` walks one decision at a time (high impact first) with `explain` + examples. Agents set `decided_by = "agent:…"`, optional `impact` / `tags` for HTML grouping. Say yes and confirm (`pdt confirm --impact low --by <you>` for a low-impact batch); reject (`pdt reject`) records a pending flip note without changing code; or flip when you want the other option applied.
5. **Before merge:** `pdt check` proves every **decided** choice is still held. Flexible notes do not fail the gate.

That is the whole loop. Everything below (statuses, runners, `--gate`, `impact`, `flip`, review filters) is there when you need it.

**Keep it small.** A decision is only a fork you would have stopped to be asked about; names, helper structure, and loop style never are. Plain facts go in a one-line `[[constraint]]` with no test. `budget` in `decisions/config.toml` (5 from `pdt init`) caps how many decisions one change may add or edit; `pdt check --gate` fails past it, so the list stays short enough to read.

### Local branches only (nothing committed)

The decisions can live on your machine for the length of a ticket and never reach the main branch:

```bash
echo "decisions/" >> .git/info/exclude   # untracked, local to this clone
pdt init
# … work, let the agent record and pin, review with pdt brief / pdt check …
# merge the ticket as usual; decisions/ was never committed
```

The tests the agent wrote to pin a choice live in your normal test folders, so the behaviour stays protected after `decisions/` is gone. Delete `decisions/` (or keep it locally) when the ticket is done. To share decisions with a reviewer instead, commit `decisions/` on the branch and `git rm -r --cached decisions/` before you merge.

## How it fits together

```mermaid
flowchart LR
  A[Discuss / build] --> B["Record [[decision]] or [[constraint]]"]
  B --> C["Pin with check / test / forbid / assert"]
  C --> D["Person: pdt confirm"]
  D --> E["CI: pdt check --gate"]
  E -->|unpinned / planned / stale| C
  E -->|ok| F[Merge]
```

![Sample `pdt check` output](docs/pdt-check.svg)

## 60-second quickstart

Standalone binaries need no Python install. The `pipx` / `uv` path requires **Python ≥ 3.11** (stdlib only). `pdt` is not published to PyPI.

**Windows (PowerShell)** — saves `pdt.exe` and puts it on your user PATH for this session:

```powershell
$dir = "$env:LOCALAPPDATA\pdt"; New-Item -ItemType Directory -Force -Path $dir | Out-Null; Invoke-WebRequest -Uri "https://github.com/justengel/pinned-decision-tests/releases/latest/download/pdt-windows-x64.exe" -OutFile "$dir\pdt.exe"; $env:Path = "$dir;$env:Path"
```

**Linux (x64)**:

```bash
mkdir -p "$HOME/.local/bin" && curl -fsSL -o "$HOME/.local/bin/pdt" "https://github.com/justengel/pinned-decision-tests/releases/latest/download/pdt-linux-x64" && chmod +x "$HOME/.local/bin/pdt"
```

Put `$HOME/.local/bin` on `PATH` if it is not already. Checksums: `SHA256SUMS` on the same release.

**From GitHub with Python** (`pipx` or `uv`):

```bash
pipx install "git+https://github.com/justengel/pinned-decision-tests.git"
# or: uv tool install "git+https://github.com/justengel/pinned-decision-tests.git"
# upgrade later: pipx upgrade pinned-decision-tests
```

Then, in your project:

```bash
cd your-project
pdt init --with-agents --with-skill
```

Edit `decisions/decisions.toml` (or a few area files such as `security.toml`):

```toml
[[constraint]]
id = "prices-are-integer-cents"
rule = "Catalog prices are stored as integer cents."

[[decision]]
id = "isbn-required-on-create"
rule = "Creating a book requires an ISBN."
why = "Every sellable title needs a stable product identifier."
test = "tests/test_catalog.py::test_isbn_required"

[[decision.rejected]]
value = "allow-missing-isbn"
why = "Lets draft rows through that cannot be fulfilled later."
```

```bash
pdt brief src/catalog.py   # decided rules covering those files
pdt brief                  # open (guessed) decisions, then flexible notes
pdt check                  # tests / planned / blocked
pdt check --gate           # also fail planned, blocked, guessed/stale (decided only)
pdt confirm isbn-required-on-create --by you
```

Real output from the shipped `examples/design-only` fixture:

```text
○ isbn-required-on-create Creating a book requires an ISBN.  PLANNED
                         rejected: 'allow-missing-isbn'
                         GUESSED: needs a person
    tests/test_catalog.py is not in the tree
· constraint prices-are-integer-cents Catalog prices are stored as integer cents.  WORDS ONLY
· constraint catalog-reads-are-public Catalog read endpoints do not require authentication.  WORDS ONLY

OK
```

Real output from `examples/pytest-shortener` (level-3 pin via pytest):

```text
✓ short-codes-are-seven  Short codes are 7 characters long.  pinned (5 fails)
                         rejected: '5'
                         GUESSED: needs a person

OK
```

<details>
<summary>Commands cheat sheet</summary>

```
pdt init [--with-agents] [--with-skill] [--with-pre-commit] [--force]
pdt summary | pdt brief [FILE ...] [--files FILE ...]
pdt check [--gate] [--base REF] [--only ID ...] [--no-pins] [--docs] [--uncovered GLOB ...]
pdt capture NOTES
pdt render [PATH ...]
pdt diff --against REF
pdt impact ID
pdt review [--base REF] [--html OUT] [--interactive --by NAME]
pdt walk | pdt next [--json] [--unconfirmed] [--skip-low]
pdt alt ID VALUE --why "..."
pdt alt ID VALUE --refresh
pdt confirm ID|--all --by NAME [--via AGENT]
pdt reject ID --by NAME --note "..."
pdt flip ID VALUE --rule "..." --why "..." --by NAME
```

</details>

## Core concepts

| Idea | Meaning |
| --- | --- |
| **`[[constraint]]`** | Hard boundary / plain fact. No rejected alternative. Easy default. |
| **`[[decision]]`** | Real fork. Needs ≥1 `[[decision.rejected]]`. |
| **Pin** | Default: the unit test / `check` holds the chosen behavior; `forbid` and `[[assert]]` catch banned text. Optional: apply a `.patch` or `mutate` and the check must **fail**. |
| **Flexible** | `[[flexible]]` / `binding = "flexible"` notes. Listed separately; they do not fail `--gate`. |
| **Confirmation** | Person-owned ledger (`pdt confirm`). Stores a **meaning fingerprint**; editing rule/why/rejected resets to guessed. |
| **`--via`** | Agents may confirm only after an explicit person yes, with `--by <person> --via <agent>`. |

Statuses you will see:

| Status | Meaning | `pdt check` | `pdt check --gate` |
| --- | --- | --- | --- |
| **pinned** | Rejected option fails the check | ok | ok (still needs confirm if guessed) |
| **PLANNED** | `test =` file missing | exit 0 | **fails** |
| **BLOCKED** | No matching runner / missing bin/file/env | exit 0 | **fails** |
| **SKIPPED** | Optional `skip` matched | exit 0 | skip itself ok |
| **GUESSED / STALE** | Needs person / covers drifted | noted | **fails** |
| **Unpinned / CHECK FAILS** | Always an error | **fails** | **fails** |

Format contract: [docs/design.md](docs/design.md). Agent rules: [AGENTS.md](AGENTS.md).

## Runner config

pdt has **no built-in language runners**. Level-3 `test = "…"` needs a user-defined `[runner.*]` in `decisions/config.toml`:

```toml
[runner.pytest]
match = "tests/**/*.py"
command = "{bin} -m pytest {ref} -p pdt.plugins.pytest_plugin -q --tb=line"
bin = "python3"
bin_env = "PYTHON_BIN"
```

Shell / any toolchain works the same way — `match` a path glob, set `command` with `{bin}`, `{file}`, `{ref}`, `{test_id}`:

```toml
[runner.script]
match = "scripts/check-*.sh"
command = "{bin} {file}"
bin = "bash"
```

See [docs/design.md](docs/design.md) for placeholders, `need_files` / `need_env`, and pass/fail patterns.

Checks and runner commands run through your shell, like Makefile targets. Only run `pdt check` in a repository whose `decisions/` you trust (see [SECURITY.md](SECURITY.md)).

## Optional mutation proofs

Default pins do **not** need a patch. The unit test (or `check`) runs on the chosen code. Use a mutation proof only when you want `pdt check` to apply the rejected option and require the test to fail.

**`mutate`** (preferred when a unique string replace is enough):

```toml
[[decision.rejected]]
value = "5"
why = "Shorter codes collide sooner."
mutate = { file = "shortener.py", replace = "CODE_LEN = 7", with = "CODE_LEN = 5" }
```

`replace` must match exactly once. This is language-agnostic text and does not depend on line numbers.

**`.patch`** (legacy / rare): `pdt alt <id> <value>` still records `decisions/<id>.<value>.patch`. When the surrounding code changes, the patch can stop applying:

```text
list-shows-ten: the patch for '25' no longer applies; run: pdt alt list-shows-ten 25 --refresh
```

1. **Refresh:** `pdt alt <id> <value> --refresh` re-applies the old patch with a git 3-way merge. Commit or stage first.
2. **If the code was rewritten**, edit to the rejected option by hand, then `pdt alt <id> <value>`.
3. Or drop `patch =` and keep the unit test — patches are never required.

## Agent integration

Two standard, agent-neutral ways; use either or both:

1. **[AGENTS.md](AGENTS.md)** in the project root (`pdt init --with-agents`). Codex, Cursor, GitHub Copilot and others read it. Claude Code reads `CLAUDE.md`; add the line `@AGENTS.md` to it.
2. **The Agent Skill** ([agentskills.io](https://agentskills.io/specification) layout, source in [`skills/pinned-decisions/`](skills/pinned-decisions/)):

```bash
npx skills add justengel/pinned-decision-tests --skill pinned-decisions   # picks the folder per agent
pdt init --with-skill                              # copies to .agents/skills/ (Codex, Cursor, Copilot, Gemini CLI)
pdt init --with-skill --skill-dir .claude/skills   # Claude Code
```

<details>
<summary>Per-agent skill folders (verified docs only)</summary>

| Agent | Project path | Global path | Source |
| --- | --- | --- | --- |
| Claude Code | `.claude/skills/` | `~/.claude/skills/` | [Claude Code docs](https://code.claude.com/docs/en/skills) |
| Cursor | `.agents/skills/` and `.cursor/skills/` | `~/.agents/skills/` and `~/.cursor/skills/` | [Cursor docs](https://cursor.com/docs/context/skills) |
| Codex | `.agents/skills/` | `~/.agents/skills/` | [Codex docs](https://developers.openai.com/codex/skills) |
| Gemini CLI | `.gemini/skills/` or `.agents/skills/` | `~/.gemini/skills/` or `~/.agents/skills/` | [Gemini CLI docs](https://geminicli.com/docs/cli/skills/) |
| GitHub Copilot | `.github/skills/`, `.claude/skills/`, or `.agents/skills/` | `~/.copilot/skills/` or `~/.agents/skills/` | [GitHub Copilot docs](https://docs.github.com/en/copilot/concepts/agents/about-agent-skills) |
| Grok | `.grok/skills/` | `~/.grok/skills/` | [xAI docs](https://docs.x.ai/build/features/skills-plugins-marketplaces) |

Installer targets: [vercel-labs/skills agents.md](https://github.com/vercel-labs/skills/blob/main/docs/agents.md). No per-agent installers ship here.

</details>

## CI and pre-commit

```bash
# Local / any CI
python scripts/ci.py          # this repo
pdt check --gate --base origin/main   # adopting repos after confirmations exist
```

GitHub Actions workflow in this repo: [`.github/workflows/ci.yml`](.github/workflows/ci.yml) (Python 3.11–3.13 on Linux, plus Windows). Standalone Windows and Linux binaries are built and smoke-tested by [`.github/workflows/release.yml`](.github/workflows/release.yml); a `v*` tag publishes `pdt-windows-x64.exe`, `pdt-linux-x64`, and `SHA256SUMS` to GitHub Releases.

Optional pre-commit hook: [templates/pre-commit-pdt-check](templates/pre-commit-pdt-check) (`pdt init --with-pre-commit` runs `pdt check --gate`). Set `watch = ["src/**"]` in `decisions/config.toml` so `--gate` fails when a watched file has no covering decision.

## FAQ

<details>
<summary>How is this different from an ADR?</summary>

ADRs are prose. They don’t fail CI when the code drifts. A pinned decision carries the rejected option and a check that still rejects it.

</details>

<details>
<summary>How is this different from a normal unit test?</summary>

A unit test holds the chosen behavior. The decision record names the rejected option so the next edit does not silently undo it. Optional `mutate` / `.patch` proofs still require that swapping the rejected option in makes the check fail. Confirmations record that a person accepted the meaning (fingerprint).

</details>

<details>
<summary>Do I need a new language or framework?</summary>

No. Records are TOML; checks are shell commands or your existing test runner via `[runner.*]`.

</details>

<details>
<summary>What if the test file isn’t written yet?</summary>

That’s **PLANNED** (exit 0 on `pdt check`, fails `--gate`). Ship the record early; add the test before merging under gate.

</details>

## Status

- **Experimental (0.x).** The record format may still change before 1.0; [CHANGELOG.md](CHANGELOG.md) will say how to migrate.
- Package: `pinned-decision-tests` (CLI: `pdt`) · version see [CHANGELOG.md](CHANGELOG.md)
- Install: standalone Windows/Linux binaries from GitHub Releases, or `pipx` / `uv` from this repository
- Tests: `python -m unittest tests.test_pdt tests.test_pdt_060 tests.test_pdt_070` · full: `python scripts/ci.py`
- Standalone binaries: `python scripts/build_binary.py` then `python scripts/smoke_binary.py dist/pdt-linux-x64` (or `dist/pdt-windows-x64.exe`)
- Examples: `todo-list` (Rust + `check` + optional patches), `pytest-shortener` (pytest + `test` + `mutate`), `design-only` (constraints + planned, `decisions.toml`)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md), and [SECURITY.md](SECURITY.md).

Licensed under [MIT](LICENSE) — Copyright 2026 Justin Engel.
