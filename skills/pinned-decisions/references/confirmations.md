# Confirmations

Ledger: `decisions/confirmed.jsonl`.

Each confirmation stores a **meaning fingerprint** (normalized rule, why, rejected; whitespace ignored) plus a content hash for covers/deps.

| Event | Result |
| --- | --- |
| Person accepts current meaning | **CONFIRMED** |
| Rule / why / rejected meaning changes | **GUESSED** (`confirmation reset since last edit`) |
| Covers or dependency drift only | **STALE** |

```
pdt confirm <id> --by <person> [--via <agent>] [--note "…"]
pdt confirm --all --by <person> [--via <agent>]
pdt flip <id> <value> --rule "…" --why "…" --by <person>
```

- Do not invent a confirmation or edit the ledger by hand.
- Agents may confirm **only** after the person explicitly said yes, with `--by <person>` and `--via <agent>`.
- Confirm without `--via` is for the person running the CLI.
- Do not run `pdt flip` unless the person asked.
