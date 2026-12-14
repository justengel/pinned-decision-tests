# Feature file format

`decisions/<feature>.toml` holds many nodes. Never one file per decision. Never `intent` / `question` / `chose`.

## Constraints (easy default)

```toml
[[constraint]]
id = "prices-are-integer-cents"
rule = "Catalog prices are stored as integer cents."
why = "Hard boundary, not a fork."
```

Alias: `[[boundary]]`. No `rejected` rows.

## Decisions (real forks)

```toml
[[decision]]
id = "list-shows-ten"
rule = "A list page shows 10 tasks."
why = "Fits a short screen."
decided_by = "agent:Visual Docs"   # or a person; alias: author
impact = "low"                     # optional: high | medium | low (HTML review)
tags = ["layout"]                  # optional labels for HTML filters
check = "cargo test --quiet --test decisions page_holds_ten"
covers = ["src/lib.rs"]

[[decision.rejected]]
value = "25"
why = "Scrolls off a short screen."
patch = "page-size.25.patch"
# decided_by = "agent:Visual Docs"  # optional per rejected option
```

Required: `id`, `rule`, ≥1 `[[decision.rejected]]`. Optional: `why`, `decided_by`/`author`, `impact`, `tags`, `covers`, `depends`, `assumes`, `check` **or** `test` (not both), `requires`, `skip`, `[[decision.example]]`.

A decision with no real alternative is an error — convert to `[[constraint]]`. Missing `decided_by` warns on `pdt check`. Leading `Decided by: X` in `why` migrates via load / `pdt migrate` (hyphen-safe; `Visual Docs agent` → `agent:Visual Docs`).

## Assumptions

```toml
[[assumption]]
id = "screen-rows"
text = "Output is read on a short screen."
# check = "…"   # optional
```

More on runners: [`runners.md`](runners.md). Confirmations: [`confirmations.md`](confirmations.md).
