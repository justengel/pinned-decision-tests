# Pinned decision tests

[![CI](https://github.com/justengel/pinned-decision-tests/actions/workflows/ci.yml/badge.svg)](https://github.com/justengel/pinned-decision-tests/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/pinned-decision-tests.svg)](https://pypi.org/project/pinned-decision-tests/)
[![Python versions](https://img.shields.io/pypi/pyversions/pinned-decision-tests.svg)](https://pypi.org/project/pinned-decision-tests/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Record the choices an agent would have asked about — then pin them so they can’t silently drift.**

`pdt` is a small, language-agnostic CLI: agents write plain-language rules with rejected alternatives; checks or tests hold those choices in place; a person confirms meaning; CI fails when something is unpinned, planned, or stale.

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
- [How it fits together](#how-it-fits-together)
- [60-second quickstart](#60-second-quickstart)
- [Core concepts](#core-concepts)
- [Runner config](#runner-config)
- [Agent integration](#agent-integration)
- [CI and pre-commit](#ci-and-pre-commit)
- [FAQ](#faq)
- [Status](#status)
- [Contributing](#contributing)
<!-- tocstop -->

## Why

AI agents (and busy teammates) make product choices while building: page size, error shape, storage format, security boundaries. Most of the time you would have said “use your best guess” — but those guesses pile up into the product, and nothing stops the next edit from undoing a choice you already confirmed.

ADRs document intent; they drift. Unit tests lock behavior; they don’t say what was rejected or that a person accepted the meaning. **Pinned decision tests** sit in between: a short, reviewable list of forks, each held by a check that fails when the rejected option is swapped back in.

## How it fits together

```mermaid
flowchart LR
  A[Discuss / build] --> B["Record [[decision]] or [[constraint]]"]
  B --> C["Pin with check / test + pdt alt"]
  C --> D["Person: pdt confirm"]
  D --> E["CI: pdt check --gate"]
  E -->|unpinned / planned / stale| C
  E -->|ok| F[Merge]
```

![Sample `pdt check` output](docs/pdt-check.svg)

## 60-second quickstart

Requires **Python ≥ 3.11** (stdlib only).

```bash
pipx install pinned-decision-tests
# or: pip install pinned-decision-tests
# from git: pipx install "git+https://github.com/justengel/pinned-decision-tests.git"

cd your-project
pdt init --with-agents --with-skill
```

Edit `decisions/<feature>.toml`:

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
pdt brief          # open (guessed) decisions
pdt check          # pins / planned / blocked
pdt check --gate   # also fail planned, blocked, guessed/stale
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
pdt summary | pdt brief
pdt check [--gate] [--base REF] [--only ID ...] [--no-pins]
pdt impact ID
pdt review [--base REF]
pdt alt ID VALUE --why "..."
pdt confirm ID|--all --by NAME [--via AGENT]
pdt flip ID VALUE --rule "..." --why "..." --by NAME
```

</details>

## Core concepts

| Idea | Meaning |
| --- | --- |
| **`[[constraint]]`** | Hard boundary / plain fact. No rejected alternative. Easy default. |
| **`[[decision]]`** | Real fork. Needs ≥1 `[[decision.rejected]]`. |
| **Pin** | With the rejected option applied (`pdt alt` patch), the check/test must **fail**. |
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

## Agent integration

1. Ship [AGENTS.md](AGENTS.md) in the adopting repo (`pdt init --with-agents`), **or**
2. Install the portable skill (standard layout: `skills/pinned-decisions/SKILL.md`):

```bash
npx skills add justengel/pinned-decision-tests --skill pinned-decisions
# or: pdt init --with-skill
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

GitHub Actions workflow in this repo: [`.github/workflows/ci.yml`](.github/workflows/ci.yml) (Python 3.11–3.13).

Optional pre-commit hook: [templates/pre-commit-pdt-check](templates/pre-commit-pdt-check) (`pdt init --with-pre-commit`).

## FAQ

<details>
<summary>How is this different from an ADR?</summary>

ADRs are prose. They don’t fail CI when the code drifts. A pinned decision carries the rejected option and a check that still rejects it.

</details>

<details>
<summary>How is this different from a normal unit test?</summary>

A unit test can pass under both forks. A **pin** requires that swapping in the rejected alternative makes the check fail. Confirmations also record that a person accepted the meaning (fingerprint), not just that tests are green.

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

- Package: `pinned-decision-tests` on PyPI (CLI: `pdt`) · version see [CHANGELOG.md](CHANGELOG.md)
- Tests: `python -m unittest tests.test_pdt` · full: `python scripts/ci.py`
- Examples: `todo-list` (Rust + `check`), `pytest-shortener` (pytest + `test`), `design-only` (constraints + planned)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md), and [SECURITY.md](SECURITY.md).

Licensed under [MIT](LICENSE) — Copyright 2026 Justin Engel.
