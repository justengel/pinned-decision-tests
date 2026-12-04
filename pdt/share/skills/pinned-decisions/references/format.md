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
check = "cargo test --quiet --test decisions page_holds_ten"
covers = ["src/lib.rs"]

[[decision.rejected]]
value = "25"
why = "Scrolls off a short screen."
patch = "page-size.25.patch"
```

Required: `id`, `rule`, ≥1 `[[decision.rejected]]`. Optional: `why`, `covers`, `depends`, `assumes`, `check` **or** `test` (not both), `requires`, `skip`, `[[decision.example]]`.

A decision with no real alternative is an error — convert to `[[constraint]]`.

## Assumptions

```toml
[[assumption]]
id = "screen-rows"
text = "Output is read on a short screen."
# check = "…"   # optional
```

More on runners: [`runners.md`](runners.md). Confirmations: [`confirmations.md`](confirmations.md).
