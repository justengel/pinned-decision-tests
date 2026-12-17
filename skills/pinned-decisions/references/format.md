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
explain = "People see ten tasks per screen instead of scrolling a long list."
impact = "high"   # high | medium | low — walk/HTML sort
decided_by = "agent:Visual Docs"   # or a person; alias: author
explain = "People see ten tasks per screen instead of scrolling a long list."
impact = "high"                     # optional: high | medium | low (HTML / walk)
tags = ["layout"]                  # optional labels for HTML filters
examples = [
  { chosen = "PAGE = 10", alt = "PAGE = 25", lang = "rust" },
]
check = "cargo test --quiet --test decisions page_holds_ten"
covers = ["src/lib.rs"]
docs = ["DESIGN.md#listing"]
status = "agent"          # proposal | agent | confirmed | retired
# supersedes = ["old-page-size"]
# forbid = [{ pattern = "PAGE = 25", paths = ["src/**"] }]

[[decision.rejected]]
value = "25"
why = "Scrolls off a short screen."
patch = "page-size.25.patch"
# decided_by = "agent:Visual Docs"  # optional per rejected option
```

Required: `id`, `rule`, ≥1 `[[decision.rejected]]` (optional while `status = proposal`). Optional: `why`, `explain`, `impact`, `tags`, `examples` (review snippets), `decided_by`/`author`, `covers`, `depends`, `assumes`, `docs`, `forbid`, `status`, `supersedes`, `check` **or** `test` (not both), `requires`, `skip`, `[[decision.example]]` (executable given/expect).

Retire instead of delete: keep the rule, set `status = "retired"`. `[[assert]]` tables (no runner) compare JSON/TOML dotted paths or require text in a file.

`examples` is for phone/chat review (chosen/alt, before/after, or a string). It is **not** the same as `[[decision.example]]` pin rows. A string `example = "…"` works only when you are not also using `[[decision.example]]` (TOML type clash).

A decision with no real alternative is an error — convert to `[[constraint]]`. Missing `decided_by` warns on `pdt check`. Agent authors missing `explain` or any example warn (`decision.no-explain` / `decision.no-example`). Leading `Decided by: X` in `why` migrates via load / `pdt migrate` (hyphen-safe; `Visual Docs agent` → `agent:Visual Docs`).

## Assumptions

```toml
[[assumption]]
id = "screen-rows"
text = "Output is read on a short screen."
# check = "…"   # optional
```

More on runners: [`runners.md`](runners.md). Confirmations: [`confirmations.md`](confirmations.md).
