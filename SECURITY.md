# Security Policy

## Supported versions

Security fixes are applied to the latest released version on PyPI / the `main` branch.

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

## Scope notes

`pdt` runs shell commands and project test runners configured by the adopting
repository (`check = "…"` and `[runner.*]`). Treat those configs as trusted code
for the project that owns them. Reports about malicious configs in *other*
people's repos are generally out of scope for this package.
