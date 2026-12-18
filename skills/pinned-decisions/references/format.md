# Record file format

Default: `decisions/decisions.toml` holds many nodes. Optional 3–5 area files (`security.toml`, `ui.toml`, `architecture.toml`). A top-level `decisions.toml` also loads. Multi-file layouts still work. Never one file per decision. Never `intent` / `question` / `chose`.

## Constraints (easy default)

```toml
[[constraint]]
id = "prices-are-integer-cents"
rule = "Catalog prices are stored as integer cents."
why = "Hard boundary, not a fork."
```

Alias: `[[boundary]]`. No `rejected` rows.

## Flexible notes (non-blocking)

```toml
[[flexible]]
id = "prefer-short-helpers"
rule = "Prefer short helper names when the public API stays the same."
covers = ["src/"]
```

Alias: `[[note]]`. Or `binding = "flexible"` on a `[[decision]]` / `[[constraint]]`. Flexible items never fail `pdt check --gate`.

## Decisions (real forks)

```toml
[[decision]]
id = "list-shows-ten"
rule = "A list page shows 10 tasks."
why = "Fits a short screen."
explain = "People see ten tasks per screen instead of scrolling a long list."
impact = "high"   # high | medium | low — walk/HTML sort
decided_by = "agent:Visual Docs"   # or a person; alias: author
tags = ["layout"]
examples = [
  { chosen = "PAGE = 10", alt = "PAGE = 25", lang = "rust" },
]
check = "cargo test --quiet --test decisions page_holds_ten"
covers = ["src/lib.rs"]
docs = ["DESIGN.md#listing"]
status = "agent"          # proposal | agent | confirmed | retired
# binding = "decided"     # default; use flexible for a non-blocking note
# forbid = [{ pattern = "PAGE = 25", paths = ["src/**"] }]

[[decision.rejected]]
value = "25"
why = "Scrolls off a short screen."
# optional pin proofs (never required):
# mutate = { file = "src/lib.rs", replace = "PAGE: usize = 10", with = "PAGE: usize = 25" }
# patch = "page-size.25.patch"
```

Required: `id`, `rule`, ≥1 `[[decision.rejected]]` (optional while `status = proposal`). Optional: `why`, `explain`, `impact`, `tags`, `examples` (review snippets), `decided_by`/`author`, `covers`, `depends`, `assumes`, `docs`, `forbid`, `status`, `binding`, `supersedes`, `check` **or** `test` (not both), `requires`, `skip`, `[[decision.example]]` (executable given/expect).

Default enforcement: the project's unit test / check must pass on the chosen code, plus `forbid` and `[[assert]]`. A `.patch` is opt-in. `mutate` must match `replace` exactly once in `file`.

Retire instead of delete: keep the rule, set `status = "retired"`. `[[assert]]` tables (no runner) compare JSON/TOML dotted paths or require text in a file.

`examples` is for phone/chat review (chosen/alt, before/after, or a string). It is **not** the same as `[[decision.example]]` pin rows.

A decision with no real alternative is an error — convert to `[[constraint]]`. Missing `decided_by` warns on `pdt check`. Agent authors missing `explain` or any example warn (`decision.no-explain` / `decision.no-example`). Leading `Decided by: X` in `why` migrates via load / `pdt migrate`.

## Assumptions

```toml
[[assumption]]
id = "screen-rows"
text = "Output is read on a short screen."
# check = "…"   # optional
```

More on runners: [`runners.md`](runners.md). Confirmations: [`confirmations.md`](confirmations.md).
