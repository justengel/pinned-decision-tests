# Confirmations and review

Ledger: `decisions/confirmed.jsonl`. Pending flip requests: `decisions/pending-flips.jsonl`.

Each confirmation stores a **meaning fingerprint** (normalized rule, why, rejected; whitespace ignored) plus a content hash for covers/deps.

| Event | Result |
| --- | --- |
| Person accepts current meaning | **CONFIRMED** |
| Unconfirmed + agent `decided_by` | **AGENT-PROPOSED** |
| Unconfirmed + human/unknown author | **GUESSED** |
| Rule / why / rejected meaning changes | **GUESSED** or **AGENT-PROPOSED** (`confirmation reset since last edit`); `pdt check` fails until reconfirm |
| Covers or dependency drift only | **STALE** |
| Ledger id missing from the tree | `pdt check` fails (retire as a tombstone or restore) |
| Confirmed constraint reworded | needs reconfirm (`pdt confirm` accepts constraint ids) |

```
pdt confirm <id> [<id> ...] --by <person> [--via <agent>] [--note "…"]
pdt confirm --all --by <person> [--via <agent>]
pdt reject <id> --by <person> --note "…"
pdt confirm --impact low --by <person> [--via <agent>]
pdt flip <id> <value> --rule "…" --why "…" --by <person>
pdt brief [FILE ...] [--files FILE ...] [--agent-only] [--by AUTHOR] [--unconfirmed]   # read-only; never runs tests
pdt capture notes.md   # default file decisions/decisions.toml
pdt check --docs
pdt diff --against main
pdt review [--agent-only] [--by AUTHOR] [--unconfirmed]
pdt review --interactive --by <person> [--agent-only]
pdt review --html out.html [--agent-only] [--unconfirmed]
pdt walk --unconfirmed --json
pdt next --json
pdt migrate [--dry-run]
```

- Do not invent a confirmation or edit the ledger by hand.
- Agents may confirm **only** after the person explicitly said yes, with `--by <person>` and `--via <agent>`.
- Confirm without `--via` is for the person running the CLI.
- Do not run `pdt flip` unless the person asked.
- **Reject** (`pdt reject` or interactive) records a pending flip note only — it does not change code.
- Set `decided_by = "agent:…"` when an agent records a fork; include `explain` + `examples`. Walkthrough: [`walkthrough.md`](walkthrough.md).
- Optional `impact` / `tags` on decisions help HTML review; **Confirm all** on a low-impact group copies `pdt confirm --impact low --by <you>` (you still run it in the project).
