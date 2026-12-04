"""User-defined runners from decisions/config.toml.

[runner.pytest]
match = "tests/**/*.py"
command = "{bin} {ref} -p pdt.plugins.pytest_plugin -q --tb=line"
bin = "pytest"
bin_env = "PYTEST_BIN"

Placeholders in command: {bin}, {file}, {test_id}, {ref}, {project}, {root}, {decision}.
Pass/fail: exit code (pass_exit, default 0); optional fail_pattern / pass_pattern on output.
Missing bin/files/env → BLOCKED. No built-in language defaults — configure runners explicitly.
"""

from __future__ import annotations

import fnmatch
import os
import platform
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class RunnerSpec:
    name: str
    match: list[str] = field(default_factory=list)
    project: str = ""          # working directory relative to repo root
    command: str = ""          # template with placeholders
    bin: str = ""              # binary name on PATH
    bin_env: str = ""          # env var checked before PATH
    need_files: list[str] = field(default_factory=list)  # paths relative to project
    need_env: list[str] = field(default_factory=list)    # env vars that must be set
    pass_exit: int = 0
    fail_pattern: str = ""     # regex; match in output → fail
    pass_pattern: str = ""     # regex; if set, must match for pass


@dataclass
class ReqStatus:
    """Pre-flight result before invoking a test."""
    status: str  # ok | planned | blocked | skipped
    reason: str = ""
    project: Path | None = None
    runner: RunnerSpec | None = None
    bin_path: str = ""


def parse_runners(cfg: dict) -> list[RunnerSpec]:
    out: list[RunnerSpec] = []
    raw = cfg.get("runner", {})
    if not isinstance(raw, dict):
        return out
    for name, body in raw.items():
        if not isinstance(body, dict):
            continue
        match = body.get("match", [])
        if isinstance(match, str):
            match = [match]
        need_files = body.get("need_files", body.get("files", []))
        if isinstance(need_files, str):
            need_files = [need_files]
        need_env = body.get("need_env", [])
        if isinstance(need_env, str):
            need_env = [need_env]
        out.append(RunnerSpec(
            name=str(name),
            match=[str(m) for m in match],
            project=str(body.get("project", "") or ""),
            command=str(body.get("command", "") or ""),
            bin=str(body.get("bin", "") or ""),
            bin_env=str(body.get("bin_env", "") or ""),
            need_files=[str(f) for f in need_files],
            need_env=[str(e) for e in need_env],
            pass_exit=int(body.get("pass_exit", 0)),
            fail_pattern=str(body.get("fail_pattern", "") or ""),
            pass_pattern=str(body.get("pass_pattern", "") or ""),
        ))
    return out


def test_file(test_ref: str) -> str:
    """Path part of a test target (before optional ``::`` name)."""
    return test_ref.split("::", 1)[0].strip().lstrip("./")


def test_id(test_ref: str) -> str:
    if "::" not in test_ref:
        return ""
    return test_ref.split("::", 1)[1].strip()


def _glob_match(pattern: str, rel: str) -> bool:
    """Match path globs including recursive ``**``."""
    from pathlib import PurePosixPath
    pat = pattern.replace("\\", "/").lstrip("./")
    path = PurePosixPath(rel.replace("\\", "/").lstrip("./"))
    try:
        if path.match(pat):
            return True
    except ValueError:
        pass
    if "**" in pat:
        return fnmatch.fnmatch(str(path), pat.replace("**/", "*").replace("**", "*"))
    return fnmatch.fnmatch(str(path), pat)


def match_runner(runners: list[RunnerSpec], test_ref: str) -> RunnerSpec | None:
    rel = test_file(test_ref)
    for spec in runners:
        for pat in spec.match:
            if _glob_match(pat, rel) or _glob_match(pat, test_ref):
                return spec
    return None


def resolve_bin(spec: RunnerSpec) -> str | None:
    """Resolve runner binary from bin_env, then PATH."""
    if spec.bin_env:
        named = os.environ.get(spec.bin_env)
        if named:
            if Path(named).is_file() and os.access(named, os.X_OK):
                return named
            found = shutil.which(named)
            if found:
                return found
    if not spec.bin:
        return ""  # no binary required
    return shutil.which(spec.bin)


def check_runner_requirements(spec: RunnerSpec, root: Path, project: Path,
                              extra_requires: list[str] | None = None) -> tuple[str | None, str]:
    """Return (reason, bin_path). reason is None when OK."""
    bin_path = resolve_bin(spec)
    if spec.bin and not bin_path:
        hint = f"set {spec.bin_env}=" if spec.bin_env else "install or add to PATH"
        return f"{spec.bin} not found ({hint})", ""
    for key in spec.need_env:
        if not os.environ.get(key):
            return f"env {key} is not set", bin_path or ""
    for rel in spec.need_files:
        if not (project / rel).is_file() and not (root / rel).is_file():
            return f"{rel} is missing under project", bin_path or ""
    for item in extra_requires or []:
        reason = _extra_requirement(item, root, project)
        if reason:
            return reason, bin_path or ""
    return None, bin_path or ""


def _extra_requirement(item: str, root: Path, project: Path) -> str | None:
    """Per-decision requires: ``env:NAME``, ``bin:name``, or a file path."""
    s = item.strip()
    if s.startswith("env:"):
        key = s[4:].strip()
        if not os.environ.get(key):
            return f"env {key} is not set"
        return None
    if s.startswith("bin:"):
        name = s[4:].strip()
        if not shutil.which(name):
            return f"{name} not found"
        return None
    if not (project / s).is_file() and not (root / s).is_file():
        return f"{s} is missing under project"
    return None


def skip_reason(skip: str) -> str | None:
    """If skip condition applies on this host, return a reason; else None."""
    if not skip or not skip.strip():
        return None
    s = skip.strip().lower()
    sysname = platform.system().lower()
    plat = sysname
    if s in ("always", "true", "1", "yes"):
        return "skip=always"
    if s.startswith("platform:"):
        want = s.split(":", 1)[1].strip()
        aliases = {"win32": "windows", "windows": "windows", "linux": "linux",
                   "darwin": "darwin", "mac": "darwin", "macos": "darwin"}
        want = aliases.get(want, want)
        if plat == want or sysname == want:
            return f"skipped on {plat}"
        return None
    if s in ("windows", "linux", "darwin", "mac", "macos", "win32"):
        aliases = {"mac": "darwin", "macos": "darwin", "win32": "windows"}
        want = aliases.get(s, s)
        if plat == want:
            return f"skipped on {plat}"
        return None
    return f"unknown skip condition {skip!r}"


def _file_present(root: Path, test_ref: str, runners: list[RunnerSpec]) -> bool:
    rel = test_file(test_ref)
    if not rel:
        return False
    if (root / rel).is_file():
        return True
    spec = match_runner(runners, test_ref)
    if spec and spec.project:
        proj = (root / spec.project).resolve()
        if (proj / rel).is_file():
            return True
        # file path may include the project prefix
        if rel.startswith(spec.project.rstrip("/") + "/") and (root / rel).is_file():
            return True
    return False


def preflight(root: Path, test_ref: str, runners: list[RunnerSpec],
              extra_requires: list[str] | None = None,
              skip: str = "") -> ReqStatus:
    rel = test_file(test_ref)
    if not _file_present(root, test_ref, runners):
        return ReqStatus("planned", f"{rel or test_ref} is not in the tree")

    skipped = skip_reason(skip)
    if skipped:
        return ReqStatus("skipped", skipped)

    spec = match_runner(runners, test_ref)
    if spec is None:
        return ReqStatus(
            "blocked",
            f"no runner matches {test_ref!r} (add [runner.*] with match/command in decisions/config.toml)",
        )
    if not spec.command.strip():
        return ReqStatus("blocked", f"runner {spec.name!r} has no command", runner=spec)

    project = (root / spec.project).resolve() if spec.project else root
    reason, bin_path = check_runner_requirements(spec, root, project, extra_requires)
    if reason:
        return ReqStatus("blocked", reason, project=project, runner=spec, bin_path=bin_path)
    return ReqStatus("ok", "", project=project, runner=spec, bin_path=bin_path)


def expand_command(spec: RunnerSpec, root: Path, project: Path, test_ref: str,
                   decision_id: str, bin_path: str) -> str:
    rel = test_file(test_ref)
    # Prefer path relative to project when the file lives there
    file_arg = rel
    if spec.project and rel.startswith(spec.project.rstrip("/") + "/"):
        file_arg = rel[len(spec.project.rstrip("/")) + 1:]
    elif spec.project and (project / rel).is_file():
        file_arg = rel
    values = {
        "bin": bin_path or spec.bin,
        "file": file_arg,
        "test_id": test_id(test_ref),
        "ref": test_ref if not spec.project else (
            f"{file_arg}::{test_id(test_ref)}" if test_id(test_ref) else file_arg
        ),
        "project": str(project),
        "root": str(root),
        "decision": decision_id,
    }
    try:
        return spec.command.format(**values)
    except KeyError as e:
        raise ValueError(f"runner {spec.name!r} command has unknown placeholder {e}") from e


def interpret_result(spec: RunnerSpec, returncode: int, output: str) -> bool:
    """True when the run passes per exit code and optional output patterns."""
    if spec.fail_pattern and re.search(spec.fail_pattern, output, re.MULTILINE):
        return False
    if spec.pass_pattern:
        if not re.search(spec.pass_pattern, output, re.MULTILINE):
            return False
        # pass_pattern matched; still require exit unless only pattern matters —
        # default: both exit and pattern must agree when pass_pattern is set
        return returncode == spec.pass_exit
    return returncode == spec.pass_exit


def run_test(root: Path, test_ref: str, decision_id: str, timeout: int,
             status: ReqStatus) -> tuple[bool, str]:
    """Execute the matched runner command. Returns (ok, output)."""
    assert status.runner is not None and status.project is not None
    spec = status.runner
    project = status.project
    cmd = expand_command(spec, root, project, test_ref, decision_id, status.bin_path)
    env = os.environ.copy()
    env["PDT_ROOT"] = str(root)
    env["PDT_DECISION"] = decision_id
    env["PDT_PROJECT"] = str(project)
    # Ensure this repo's pdt is importable when the command loads the pytest plugin.
    pdt_root = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = os.pathsep.join(
        p for p in (pdt_root, env.get("PYTHONPATH", "")) if p
    )
    try:
        p = subprocess.run(
            cmd, shell=True, cwd=project, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout, env=env,
        )
    except subprocess.TimeoutExpired:
        return False, f"timed out after {timeout}s"
    out = (p.stdout or "") + (p.stderr or "")
    ok = interpret_result(spec, p.returncode, out)
    return ok, _tail(out)


def _tail(text: str, n: int = 20) -> str:
    lines = [l for l in text.strip().splitlines() if l.strip()]
    return "\n".join(lines[-n:])
