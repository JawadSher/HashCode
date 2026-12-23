"""Verification lifecycle for applied changes (Phase 8).

Successful tool execution is not proof that the task is complete. This module
builds an evidence record for the changes a session made: it inspects the
modified files, produces a unified diff from the recorded change journal, runs
syntax checks, runs the project's tests when a suite exists, runs configured
linters/formatters, and aggregates any errors so the graph can decide whether
to report success, retry with a correction, or stop at the retry limit.

Nothing here claims a check passed unless it actually ran and succeeded. A
missing test suite or unavailable linter is recorded as skipped, never as a
pass.
"""

from __future__ import annotations

import difflib
import os
import re
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .events import _redact_text
from .tools import terminal
from .tools.change_tracker import FileChange
from .tools.text_io import decode_bytes, read_text_file

_MAX_DIFF_CHARS = 20_000
_DIAGNOSTIC_EXCERPT_MAX_CHARS = 1200
_MAX_DIAGNOSTICS = 8
_DIAGNOSTIC_TRUNCATION_MARKER = "\n... [truncated] ...\n"
_FAILURE_LINE_RE = re.compile(
    r"(?i)(\berror\b|\bfailed\b|\bfailure\b|\bexception\b|traceback|"
    r"assertionerror|assert\b|^\s*E\d{3}\b|\bfails?\b)"
)


def _bounded_label(value: Any, max_chars: int) -> str:
    cleaned = " ".join(_redact_text(str(value or ""), max_chars=None).split())
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max(0, max_chars - 3)] + "..."


def bounded_diagnostic_excerpt(
    text: Any, max_chars: int = _DIAGNOSTIC_EXCERPT_MAX_CHARS
) -> str:
    """Return a secret-redacted, bounded excerpt of untrusted command output.

    Large outputs keep the first and last portion plus up to half of the cap
    for lines that look like failures, so actionable errors survive truncation.
    """
    raw = _redact_text(str(text or ""), max_chars=None).strip()
    if not raw or max_chars <= 0:
        return ""
    if len(raw) <= max_chars:
        return raw
    marker = _DIAGNOSTIC_TRUNCATION_MARKER
    if max_chars <= len(marker) + 2:
        return raw[:max_chars]

    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    failing: list[str] = []
    seen: set[str] = set()
    for line in lines:
        if line in seen or not _FAILURE_LINE_RE.search(line):
            continue
        seen.add(line)
        failing.append(line)

    if failing and max_chars > 2 * len(marker) + 40:
        fail_text = "\n".join(failing)
        fail_budget = min(
            len(fail_text),
            max(40, (max_chars - 2 * len(marker) - 2) // 2),
        )
        if len(fail_text) > fail_budget:
            half = max(0, (fail_budget - len(marker)) // 2)
            if half > 0:
                fail_block = (
                    fail_text[:half].rstrip()
                    + marker
                    + fail_text[-half:].lstrip()
                )
            else:
                fail_block = fail_text[:fail_budget]
        else:
            fail_block = fail_text
        remaining = max_chars - 2 * len(marker) - 2 - len(fail_block)
        if remaining >= 20:
            head_budget = remaining // 2
            tail_budget = remaining - head_budget
            head = raw[:head_budget].rstrip()
            tail = raw[-tail_budget:].lstrip() if tail_budget > 0 else ""
            parts = [part for part in (head, fail_block, tail) if part]
            result = marker.join(parts)
            if len(result) > max_chars:
                result = result[:max_chars]
            return result

    available = max_chars - len(marker)
    head_budget = available // 2
    tail_budget = available - head_budget
    head = raw[:head_budget].rstrip()
    tail = raw[-tail_budget:].lstrip() if tail_budget > 0 else ""
    result = marker.join(part for part in (head, tail) if part)
    return result[:max_chars]


# Explicit lint/format configuration only: a tool being installed is not the
# same as the project asking for it to be enforced.
@dataclass(frozen=True)
class LintTool:
    name: str
    module: str
    arguments: tuple[str, ...] = ()


@dataclass
class VerificationReport:
    """Evidence gathered while verifying one batch of changes."""

    steps: list[dict[str, Any]] = field(default_factory=list)
    diff: str = ""
    diff_files: int = 0
    errors: list[str] = field(default_factory=list)
    tests_executed: bool = False
    tests_status: str = "not_run"
    lint_status: str = "not_configured"
    lint_results: str = ""
    test_results: str | None = None
    diagnostics: list[dict[str, Any]] = field(default_factory=list)
    fatal: bool = False

    def add(self, name: str, status: str, detail: str = "") -> None:
        self.steps.append({"name": name, "status": status, "detail": detail})

    def add_diagnostic(
        self,
        check: str,
        *,
        command: str = "",
        profile: str = "",
        exit_code: int | None = None,
        output: Any = "",
    ) -> None:
        """Record one bounded, secret-safe failure diagnostic (untrusted)."""
        if len(self.diagnostics) >= _MAX_DIAGNOSTICS:
            return
        normalized_code = (
            exit_code
            if isinstance(exit_code, int) and not isinstance(exit_code, bool)
            else None
        )
        self.diagnostics.append(
            {
                "check": _bounded_label(check or "verification", 80),
                "command": _bounded_label(command, 240),
                "profile": _bounded_label(profile, 120),
                "exit_code": normalized_code,
                "excerpt": bounded_diagnostic_excerpt(output),
                "untrusted": True,
            }
        )

    def fail(self, error: str, *, fatal: bool = False) -> None:
        if error not in self.errors:
            self.errors.append(error)
        if fatal:
            self.fatal = True

    @property
    def passed(self) -> bool:
        return not self.errors

    def counts(self) -> dict[str, int]:
        counts = {"passed": 0, "failed": 0, "skipped": 0}
        for step in self.steps:
            status = str(step.get("status", ""))
            if status in counts:
                counts[status] += 1
        return counts


def _target(project_dir: str | Path, path: str | Path) -> Path:
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = Path(project_dir) / candidate
    return candidate


def _was_deleted(relative: str, deleted_paths: Iterable[str]) -> bool:
    path = Path(relative)
    for deleted in deleted_paths:
        deleted_path = Path(str(deleted))
        if path == deleted_path or deleted_path in path.parents:
            return True
    return False


def _decode(data: bytes | None) -> str | None:
    if data is None:
        return None
    try:
        return decode_bytes(data).text
    except UnicodeDecodeError, ValueError:
        return None


def inspect_files(
    report: VerificationReport,
    project_dir: str | Path,
    modified_files: Iterable[str],
    deleted_paths: Iterable[str],
) -> None:
    """Inspect every modified path and record what was actually found."""
    deleted = list(deleted_paths)
    inspected = 0
    for relative in modified_files:
        target = _target(project_dir, relative)
        if not target.exists():
            reason = (
                "was deleted with approval"
                if _was_deleted(str(relative), deleted)
                else "is missing"
            )
            report.add("inspect", "skipped", f"{relative} {reason}")
            continue
        if target.is_dir():
            report.add("inspect", "passed", f"{relative}: directory")
            inspected += 1
            continue
        try:
            text_file = read_text_file(target)
        except Exception as exc:  # noqa: BLE001 - unreadable file is a failure
            report.add("inspect", "failed", f"{relative}: {exc}")
            report.add_diagnostic(
                "inspect",
                command="inspect modified file",
                profile="file-inspection",
                output=f"{relative}: {exc}",
            )
            report.fail(f"Cannot read modified file {relative}: {exc}", fatal=True)
            continue
        line_count = len(text_file.text.splitlines())
        report.add(
            "inspect",
            "passed",
            f"{relative}: {line_count} line(s), encoding {text_file.encoding}",
        )
        inspected += 1
    if not inspected and not any(step["name"] == "inspect" for step in report.steps):
        report.add("inspect", "skipped", "No modified files to inspect.")


def _unified_diff(original: str, proposed: str, filename: str) -> str:
    diff = difflib.unified_diff(
        original.splitlines(keepends=True),
        proposed.splitlines(keepends=True),
        fromfile=f"a/{filename}",
        tofile=f"b/{filename}",
        lineterm="",
    )
    return "".join(diff)


def generate_diff(
    report: VerificationReport,
    changes: Iterable[FileChange],
    project_dir: str | Path,
) -> str:
    """Build a bounded unified diff from the exact bytes recorded in the journal."""
    root = Path(project_dir).expanduser()
    try:
        root = root.resolve()
    except OSError:
        pass
    parts: list[str] = []
    for change in changes:
        path = Path(change.path)
        try:
            relative = path.relative_to(root).as_posix()
        except ValueError:
            relative = path.name
        if change.action == "created":
            original, proposed = "", _decode(change.written_bytes)
        elif change.action == "modified":
            original = _decode(change.original_bytes)
            proposed = _decode(change.written_bytes)
        elif change.action == "deleted":
            original, proposed = _decode(change.original_bytes), ""
        else:
            report.add("diff", "skipped", f"{relative}: unknown change action")
            continue
        if original is None or proposed is None:
            report.add("diff", "skipped", f"{relative}: binary or undecodable content")
            continue
        diff = _unified_diff(original, proposed, relative)
        if diff:
            parts.append(diff)
            report.diff_files += 1
    joined = "\n".join(parts)
    if len(joined) > _MAX_DIFF_CHARS:
        joined = joined[:_MAX_DIFF_CHARS] + "\n... [diff truncated]"
    report.diff = joined
    if report.diff_files:
        report.add("diff", "passed", f"Generated diff for {report.diff_files} file(s).")
    else:
        report.add("diff", "skipped", "No recorded change content to diff.")
    return joined


def run_syntax_checks(
    report: VerificationReport,
    project_dir: str | Path,
    modified_files: Iterable[str],
) -> None:
    """Run syntax checks on every modified file that still exists."""
    checked = 0
    for relative in modified_files:
        target = _target(project_dir, relative)
        if not target.is_file():
            continue
        result = terminal.check_source_syntax(target)
        checked += 1
        if result.get("valid") is False:
            error = f"Syntax error in {relative}: {result.get('error')}"
            report.add("syntax", "failed", error)
            report.add_diagnostic(
                "syntax",
                command=f"syntax-check {relative}",
                profile="syntax",
                output=error,
            )
            report.fail(error, fatal=True)
        elif result.get("valid") is None:
            report.add(
                "syntax",
                "skipped",
                f"{relative}: {result.get('error') or 'no validator available'}",
            )
        else:
            report.add("syntax", "passed", relative)
    if not checked:
        report.add("syntax", "skipped", "No existing modified file to check.")


def _test_files(project_dir: Path) -> list[Path]:
    return [
        path
        for path in project_dir.rglob("*")
        if path.is_file()
        and (path.name.startswith("test_") or path.name.endswith("_test.py"))
    ]


def run_tests(report: VerificationReport, project_dir: str | Path) -> None:
    """Run the project's test suite when one exists, recording real outcomes."""
    root = Path(project_dir)
    test_files = _test_files(root)
    if not test_files:
        report.add("tests", "skipped", "No test files were found.")
        report.tests_status = "not_run"
        return

    result = terminal.run_tests(project_dir)
    returncode = result.get("returncode")
    stdout = str(result.get("stdout") or "")
    stderr = str(result.get("stderr") or "")
    command = str(result.get("command") or "project test runner")
    report.test_results = (
        f"STDOUT:\n{stdout}\n"
        f"STDERR:\n{stderr}\n"
        f"Return code: {returncode}"
    )
    if returncode is None:
        report.tests_status = "unavailable"
        report.tests_executed = False
        error_detail = str(result.get("error") or "Test runner unavailable.")
        report.add(
            "tests",
            "skipped",
            error_detail,
        )
        report.add_diagnostic(
            "tests",
            command=command,
            profile="project-tests",
            exit_code=None,
            output="\n".join(part for part in (stdout, stderr, error_detail) if part),
        )
        report.fail(
            "Project tests were found but could not be executed "
            f"({result.get('error') or 'test runner unavailable'})."
        )
        return
    report.tests_executed = True
    if returncode == 0:
        report.tests_status = "passed"
        report.add("tests", "passed", f"{len(test_files)} test file(s) passed.")
    else:
        report.tests_status = "failed"
        report.add("tests", "failed", f"Test runner returned {returncode}.")
        report.add_diagnostic(
            "tests",
            command=command,
            profile="project-tests",
            exit_code=returncode,
            output=f"STDOUT:\n{stdout}\nSTDERR:\n{stderr}",
        )
        report.fail(f"Project tests failed with return code {returncode}.")


def run_direct_execution(
    report: VerificationReport,
    project_dir: str | Path,
    modified_files: Iterable[str],
) -> bool:
    """Execute modified Python entry files when no test suite exists."""
    root = Path(project_dir)
    run_results: list[str] = []
    for relative in modified_files:
        target = _target(root, relative)
        if not target.is_file() or target.suffix.lower() != ".py":
            continue
        command = f'"{sys.executable}" "{target}"'
        result = terminal.run_command(
            command,
            working_directory=str(root),
        )
        stdout = str(result.get("stdout") or "")
        stderr = str(result.get("stderr") or "")
        returncode = result.get("returncode")
        run_results.append(
            f"Command: python {target}\n"
            f"STDOUT:\n{stdout}\n"
            f"STDERR:\n{stderr}\n"
            f"Return code: {returncode}"
        )
        if returncode != 0:
            report.test_results = "\n\n".join(run_results)
            report.add("execution", "failed", f"{relative} exited non-zero.")
            report.add_diagnostic(
                "execution",
                command=command,
                profile="python-direct",
                exit_code=returncode if isinstance(returncode, int) else None,
                output="\n".join(
                    part
                    for part in (stdout, stderr, str(result.get("error") or ""))
                    if part
                ),
            )
            report.fail(f"Direct execution validation failed for {target}.")
            return False
    if run_results:
        report.test_results = "\n\n".join(run_results)
        report.add("execution", "passed", "Modified Python files executed.")
    else:
        report.add("execution", "skipped", "No executable Python file was modified.")
    return True


def _configured_linters(project_dir: Path) -> list[LintTool]:
    """Detect explicitly configured linters/formatters for this project."""
    tool_config: dict[str, Any] = {}
    pyproject = project_dir / "pyproject.toml"
    if pyproject.is_file():
        try:
            data = tomllib.loads(read_text_file(pyproject).text)
            if isinstance(data.get("tool"), dict):
                tool_config = data["tool"]
        except OSError, ValueError, tomllib.TOMLDecodeError:
            tool_config = {}

    linters: list[LintTool] = []
    if (
        "ruff" in tool_config
        or (project_dir / "ruff.toml").is_file()
        or (project_dir / ".ruff.toml").is_file()
    ):
        linters.append(LintTool("ruff", "ruff", ("check",)))
    if "black" in tool_config:
        linters.append(LintTool("black", "black", ("--check", "--quiet")))
    if "pylint" in tool_config or (project_dir / ".pylintrc").is_file():
        linters.append(LintTool("pylint", "pylint", ("--errors-only",)))
    flake8_configured = (project_dir / ".flake8").is_file() or "flake8" in tool_config
    if not flake8_configured:
        for name in ("setup.cfg", "tox.ini"):
            config = project_dir / name
            if not config.is_file():
                continue
            try:
                if "[flake8]" in read_text_file(config).text:
                    flake8_configured = True
                    break
            except OSError:
                continue
    if flake8_configured:
        linters.append(LintTool("flake8", "flake8"))
    return linters


def run_lint(
    report: VerificationReport,
    project_dir: str | Path,
    modified_files: Iterable[str],
) -> None:
    """Run configured linters/formatters against the modified Python files."""
    root = Path(project_dir)
    python_files = [
        _target(root, relative)
        for relative in modified_files
        if _target(root, relative).is_file()
        and _target(root, relative).suffix.lower() == ".py"
    ]
    if not python_files:
        report.add("lint", "skipped", "No modified Python file to lint.")
        return
    linters = _configured_linters(root)
    if not linters:
        report.add("lint", "skipped", "No lint/format configuration was found.")
        report.lint_status = "not_configured"
        return

    outcomes: list[str] = []
    ran_any = False
    for linter in linters:
        quoted = " ".join(f'"{path}"' for path in python_files)
        arguments = " ".join(linter.arguments)
        command = f'"{sys.executable}" -m {linter.module} {arguments} {quoted}'.strip()
        result = terminal.run_command(command, working_directory=str(root))
        returncode = result.get("returncode")
        stdout = str(result.get("stdout") or "")
        stderr = str(result.get("stderr") or "")
        output = (stdout + stderr).strip()
        if returncode == 0:
            ran_any = True
            outcomes.append(f"{linter.name}: passed")
            continue
        if returncode is None:
            outcomes.append(f"{linter.name}: skipped ({result.get('error')})")
            continue
        if "No module named" in output or "not recognized" in output:
            outcomes.append(f"{linter.name}: skipped (tool not installed)")
            continue
        report.lint_status = "failed"
        detail = (
            _redact_text(output, max_chars=2000)
            if output
            else f"exit code {returncode}"
        )
        outcomes.append(f"{linter.name}: failed ({detail})")
        report.add_diagnostic(
            "lint",
            command=command,
            profile=linter.name,
            exit_code=returncode if isinstance(returncode, int) else None,
            output=output,
        )
        report.fail(f"{linter.name} reported problems in modified files.")

    report.lint_results = "\n".join(outcomes)
    if report.lint_status != "failed":
        report.lint_status = "passed" if ran_any else "skipped"
    report.add(
        "lint",
        report.lint_status if report.lint_status in {"passed", "failed"} else "skipped",
        ", ".join(linter.name for linter in linters),
    )


def inspect_errors(report: VerificationReport) -> None:
    """Record the aggregated error inspection step."""
    if report.errors:
        report.add(
            "errors",
            "failed",
            f"{len(report.errors)} issue(s): " + "; ".join(report.errors[:5]),
        )
    else:
        report.add("errors", "passed", "No verification errors.")


def verify_changes(
    *,
    project_dir: str | Path,
    modified_files: Iterable[str],
    deleted_paths: Iterable[str],
    changes: Iterable[FileChange],
) -> VerificationReport:
    """Run the full verification lifecycle and return its evidence record."""
    modified = list(modified_files)
    deleted = list(deleted_paths)
    report = VerificationReport()

    inspect_files(report, project_dir, modified, deleted)
    generate_diff(report, changes, project_dir)
    run_syntax_checks(report, project_dir, modified)
    if report.fatal:
        inspect_errors(report)
        return report
    run_tests(report, project_dir)
    if report.tests_status == "not_run":
        run_direct_execution(report, project_dir, modified)
    run_lint(report, project_dir, modified)
    inspect_errors(report)
    return report


__all__ = [
    "LintTool",
    "VerificationReport",
    "bounded_diagnostic_excerpt",
    "generate_diff",
    "inspect_errors",
    "inspect_files",
    "run_direct_execution",
    "run_lint",
    "run_syntax_checks",
    "run_tests",
    "verify_changes",
]
