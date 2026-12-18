# Contributing

Thanks for helping improve pinned decision tests (`pdt`).

## Development

Requires **Python ≥ 3.11** and **git**.

```bash
git clone https://github.com/justengel/pinned-decision-tests.git
cd pinned-decision-tests
python -m pip install -e .

# unit tests + skill validation + examples
python scripts/ci.py
# or:
python -m unittest tests.test_pdt tests.test_pdt_060 tests.test_pdt_070
python scripts/validate_skill.py
```

Optional install check (what `pipx install git+…` builds):

```bash
python -m pip install build
python -m build
```

## Project layout

| Path | Role |
| --- | --- |
| `pdt/` | CLI and library (stdlib only) |
| `skills/pinned-decisions/` | Portable Agent Skill (`npx skills add`) |
| `AGENTS.md` | Agent-neutral project guide (also copied by `pdt init --with-agents`) |
| `docs/design.md` | Format and runner contract |
| `examples/` | Textbook adopters (Rust todo-list, pytest URL shortener, design-only) |
| `contrib/cursor-hooks/` | Optional Cursor hooks for repos that use pdt |

## Pull requests

1. Branch from `main`.
2. Keep changes focused. Prefer `[[constraint]]` for plain facts; use `[[decision]]` only for real forks.
3. Run `python scripts/ci.py` before opening the PR.
4. Do not invent confirmations (`pdt confirm` / `pdt flip` / edits to `decisions/confirmed.jsonl` are person-owned).
5. Stay language- and engine-agnostic in `pdt/` source: runners are user-defined in `decisions/config.toml`.

## Code of conduct

Participation is covered by [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

## Security

See [SECURITY.md](SECURITY.md).
