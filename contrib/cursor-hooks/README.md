# Optional Cursor hooks

These scripts are **not** required to use `pdt`. They are optional helpers for
Cursor sessions in a repository that already uses `decisions/`.

| Script | Role |
| --- | --- |
| `session_decisions.py` | On session start, list open decisions |
| `unrecorded_decision.py` | On stop, send the agent back if something is unpinned |
| `person_only.py` | Block agent `confirm` / `flip` / ledger edits without `--via` |

Wire them from your own Cursor hooks config if you want them. The portable
skill lives under `skills/pinned-decisions/` and is installed with standard
skill installers (`npx skills add …`). Project rules for agents are in root
`AGENTS.md`.
