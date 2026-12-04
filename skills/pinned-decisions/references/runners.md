# User-defined runners

pdt has **no built-in language or engine runners**. Level-3 `test = "…"` needs `[runner.*]` in `decisions/config.toml`.

```toml
[runner.pytest]
match = "tests/**/*.py"
command = "{bin} -m pytest {ref} -p pdt.plugins.pytest_plugin -q --tb=line"
bin = "python3"
bin_env = "PYTHON_BIN"
# project = "subdir/"
# need_files = ["pyproject.toml"]
# need_env = ["CI"]
# pass_exit = 0
# fail_pattern = "FAIL"
# pass_pattern = "passed"
```

**Placeholders:** `{bin}`, `{file}`, `{test_id}`, `{ref}`, `{project}`, `{root}`, `{decision}`.

**Requirements:** `bin` from `bin_env` then PATH; `need_files` / `need_env`. Per-decision: `requires = ["path", "env:NAME", "bin:name"]` or `skip = "platform:windows"`.

**Pass/fail:** exit code (`pass_exit`, default 0); optional `fail_pattern` / `pass_pattern` on combined stdout/stderr.

**Level 2:** `check = "bash…"` from the project root — no runner config needed.

Missing test file → **PLANNED**. Missing requirement or no match → **BLOCKED**.
