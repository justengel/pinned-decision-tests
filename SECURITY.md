# Security Policy

## Supported versions

Security fixes go to the `main` branch, which is what
`pipx install "git+https://github.com/justengel/pinned-decision-tests.git"` installs.

| Version | Supported |
| --- | --- |
| 0.3.x | Yes |
| < 0.3 | No |

## Reporting a vulnerability

Please **do not** open a public issue for security reports.

Report privately using one of:

1. GitHub **Private vulnerability reporting** on
   [justengel/pinned-decision-tests](https://github.com/justengel/pinned-decision-tests/security/advisories/new)
   (preferred once the public repo exists), or
2. A private message to the maintainer [@justengel](https://github.com/justengel) on GitHub.

Include enough detail to reproduce the issue. You should hear back within a few
business days. If the report is accepted, we will coordinate a fix and credit
you if you want that.

## `pdt check` runs the project's commands

`pdt check` runs the `check = "…"` commands in `decisions/*.toml` and the
`[runner.*]` commands in `decisions/config.toml` through your shell, the same
way `make` runs a Makefile or `npm test` runs `package.json` scripts. It also
applies the rejected-option patches in `decisions/` to a temporary copy of the
project and runs those commands again.

- Only run `pdt check` in a repository whose `decisions/` you trust, just as you
  would only run its tests or build.
- In CI, treat `pdt check` on a pull request from a fork like running that pull
  request's test suite: no secrets in that job.

Reports about malicious configs in *other* people's repositories are out of
scope for this package.
