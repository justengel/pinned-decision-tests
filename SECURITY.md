# Security Policy

## Reporting a problem

Open an issue. If you would rather not post the details publicly, send a
message to [@justengel](https://github.com/justengel) on GitHub. Fixes go to
the `main` branch.

## `pdt check` runs the project's commands

`pdt check` runs the `check = "…"` commands in `decisions/*.toml` (and a
top-level `decisions.toml`) and the `[runner.*]` commands in
`decisions/config.toml` through your shell, the same way `make` runs a Makefile
or `npm test` runs `package.json` scripts. When a rejected option has an
optional `patch` or `mutate`, it applies that mutation to a temporary copy of
the project and runs those commands again.

- Only run `pdt check` in a repository whose `decisions/` you trust, just as you
  would only run its tests or build.
- In CI, treat `pdt check` on a pull request from a fork like running that pull
  request's test suite: no secrets in that job.

Reports about malicious configs in *other* people's repositories are out of
scope for this package.
