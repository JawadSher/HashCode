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
_MAX_TEST_RESULTS_CHARS = 4000
_DIAGNOSTIC_EXCERPT_MAX_CHARS = 1200
_DIAGNOSTIC_STREAM_MAX_CHARS = 600
_MAX_DIAGNOSTICS = 8
_MAX_FAILING_TEST_HINTS = 5
_MAX_FAILING_TEST_HINTS_PER_STREAM = 3
_FAILING_TEST_HINT_MAX_CHARS = 240
_DIAGNOSTIC_TRUNCATION_MARKER = "\n... [truncated] ...\n"
_FAILURE_LINE_RE = re.compile(
    r"(?i)(\berror\b|\bfailed\b|\bfailure\b|\bexception\b|traceback|"
    r"assertionerror|assert\b|^\s*E\d{3}\b|\bfails?\b)"
)
_FAILING_TEST_PATTERNS = (
    re.compile(r"(?m)^\s*FAILED\s+(.+?)\s*$"),
    re.compile(r"(?m)^\s*FAIL:\s+(.+?)\s*$"),
    re.compile(r"(?m)^\s*FAIL\s+(.+?)\s*$"),
    re.compile(r"(?m)^\s*ERROR:\s+(.+?)\s*$"),
    re.compile(r"(?m)^\s*ERROR\s+(.+?)\s*$"),
    re.compile(r"(?m)^\s*[✕×]\s+(.+?)\s*$"),
    re.compile(r"(?m)^\s*●\s+(.+?)\s*$"),
    re.compile(r"(?m)^\s*not ok\s+\d+\s+(.+?)\s*$"),
)
_MAX_TEST_FILES = 200
_MAX_TEST_SCAN_FILES = 3000
_MAX_TEST_SCAN_DIRS = 1000
_MAX_TARGET_TEST_FILES = 20
_TEST_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "dist",
    "build",
    "target",
    "out",
    "bin",
    "obj",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".idea",
    ".vscode",
    "coverage",
    "htmlcov",
    ".next",
    ".nuxt",
    "vendor",
    "site-packages",
    ".cache",
}
# Verification only executes recognized, generated command forms from the
# project profile or a validated safe allowlist. Repository configuration is
# untrusted; arbitrary command strings are never executed.
_SAFE_TEST_COMMANDS: dict[str, tuple[str, str]] = {
    "python -m pytest": ("pytest", "python"),
    "python -m pytest -q": ("pytest", "python"),
    "python -m unittest discover -s tests": ("unittest", "python"),
    "python -m unittest discover -s tests -v": ("unittest", "python"),
    "uv run python -m pytest": ("pytest", "command"),
    "uv run python -m pytest -q": ("pytest", "command"),
    "uv run python -m unittest discover -s tests": ("unittest", "command"),
    "poetry run pytest": ("pytest", "command"),
    "poetry run pytest -q": ("pytest", "command"),
    "poetry run python -m unittest discover -s tests": ("unittest", "command"),
    "npm test": ("npm", "command"),
    "npm run test": ("npm", "command"),
    "pnpm test": ("pnpm", "command"),
    "yarn test": ("yarn", "command"),
    "bun test": ("bun", "command"),
    "cargo test": ("cargo", "command"),
    "go test ./...": ("go", "command"),
    "bundle exec rspec": ("rspec", "command"),
    "bundle exec rake test": ("rake", "command"),
    "mvn test": ("mvn", "command"),
    "./gradlew test": ("gradle", "command"),
}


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


def _extract_failing_test_hints(
    texts: Iterable[Any],
    *,
    limit: int = _MAX_FAILING_TEST_HINTS,
    per_stream_limit: int = _MAX_FAILING_TEST_HINTS_PER_STREAM,
) -> list[str]:
    """Extract bounded, redacted failing-test hints from runner output.

    Each stream contributes at most ``per_stream_limit`` unique hints and the
    combined result is capped at ``limit``.
    """
    hints: list[str] = []
    for text in texts:
        if len(hints) >= limit:
            break
        raw = str(text or "")
        if not raw:
            continue
        stream_hints: list[str] = []
        for pattern in _FAILING_TEST_PATTERNS:
            for match in pattern.finditer(raw):
                hint = _bounded_label(match.group(1), _FAILING_TEST_HINT_MAX_CHARS)
                if not hint or hint in stream_hints:
                    continue
                stream_hints.append(hint)
                if len(stream_hints) >= per_stream_limit:
                    break
            if len(stream_hints) >= per_stream_limit:
                break
        for hint in stream_hints:
            if hint not in hints:
                hints.append(hint)
            if len(hints) >= limit:
                return hints
    return hints


# Explicit lint/format configuration only: a tool being installed is not the
# same as the project asking for it to be enforced.
@dataclass(frozen=True)
class LintTool:
    name: str
    module: str
    arguments: tuple[str, ...] = ()


@dataclass(frozen=True)
class _TestPlan:
    command: str
    runner: str
    execution: str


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
    tests_scope: str = "not_run"
    test_command: str = ""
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
        runner: str = "",
        exit_code: int | None = None,
        output: Any = "",
        stdout: Any = "",
        stderr: Any = "",
        failing_tests: Iterable[str] | None = None,
    ) -> None:
        """Record one bounded, secret-safe failure diagnostic (untrusted)."""
        if len(self.diagnostics) >= _MAX_DIAGNOSTICS:
            return
        normalized_code = (
            exit_code
            if isinstance(exit_code, int) and not isinstance(exit_code, bool)
            else None
        )
        stdout_text = str(stdout or "")
        stderr_text = str(stderr or "")
        output_text = str(output or "")
        if not output_text:
            output_text = "\n".join(
                part for part in (stdout_text, stderr_text) if part
            )
        if failing_tests is None:
            hints = _extract_failing_test_hints(
                (stdout_text, stderr_text, output_text)
            )
        else:
            hints = []
            for hint in failing_tests:
                cleaned = _bounded_label(hint, _FAILING_TEST_HINT_MAX_CHARS)
                if cleaned and cleaned not in hints:
                    hints.append(cleaned)
                if len(hints) >= _MAX_FAILING_TEST_HINTS:
                    break
        self.diagnostics.append(
            {
                "check": _bounded_label(check or "verification", 80),
                "command": _bounded_label(command, 240),
                "profile": _bounded_label(profile, 120),
                "runner": _bounded_label(runner, 80),
                "exit_code": normalized_code,
                "excerpt": bounded_diagnostic_excerpt(output_text),
                "stdout_excerpt": (
                    bounded_diagnostic_excerpt(
                        stdout_text, _DIAGNOSTIC_STREAM_MAX_CHARS
                    )
                    if stdout_text
                    else ""
                ),
                "stderr_excerpt": (
                    bounded_diagnostic_excerpt(
                        stderr_text, _DIAGNOSTIC_STREAM_MAX_CHARS
                    )
                    if stderr_text
                    else ""
                ),
                "failing_tests": hints,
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
                runner="file-inspection",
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
                runner="syntax",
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


def _is_test_skip_dir(name: str) -> bool:
    return name in _TEST_SKIP_DIRS or name.startswith(".")


def _is_python_test_file(path: Path) -> bool:
    if path.suffix.lower() != ".py":
        return False
    name = path.name.lower()
    return name.startswith("test_") or name.endswith("_test.py")


def _discover_test_files(project_dir: Path) -> tuple[list[Path], bool]:
    """Find Python test files with bounded, deterministic directory scanning."""
    files: list[Path] = []
    if not project_dir.is_dir():
        return files, False
    scanned = 0
    scanned_dirs = 0
    for current, dirs, names in os.walk(project_dir):
        scanned_dirs += 1
        if scanned_dirs > _MAX_TEST_SCAN_DIRS:
            return files, True
        dirs[:] = sorted(
            name for name in dirs if not _is_test_skip_dir(name)
        )
        for name in sorted(names):
            scanned += 1
            if scanned > _MAX_TEST_SCAN_FILES:
                return files, True
            path = Path(current) / name
            if _is_python_test_file(path):
                files.append(path)
                if len(files) >= _MAX_TEST_FILES:
                    return files, True
    return files, False


def _test_files(project_dir: Path) -> list[Path]:
    return _discover_test_files(project_dir)[0]


def _normalize_relative_path(path: str | Path, root: Path) -> str:
    candidate = Path(str(path))
    if candidate.is_absolute():
        try:
            return candidate.resolve().relative_to(root.resolve()).as_posix()
        except OSError, ValueError, RuntimeError:
            return candidate.as_posix()
    text = candidate.as_posix()
    if text.startswith("./"):
        text = text[2:]
    return text


def _test_stem_matches_source(test_stem: str, source_stem: str) -> bool:
    test_stem = test_stem.lower().strip("_")
    source_stem = source_stem.lower().strip("_")
    if not test_stem or not source_stem:
        return False
    if source_stem in {"__init__", "conftest"}:
        return False
    if test_stem == source_stem:
        return True
    normalized = test_stem
    if normalized.startswith("test_"):
        normalized = normalized[len("test_") :]
    if normalized.endswith("_test"):
        normalized = normalized[: -len("_test")]
    if normalized == source_stem:
        return True
    if normalized.startswith(source_stem + "_"):
        return True
    if normalized.endswith("_" + source_stem):
        return True
    return False


def _select_targeted_tests(
    root: Path,
    test_files: list[Path],
    modified_files: Iterable[str],
) -> list[str]:
    """Return safe relative test targets relevant to changed Python files."""
    if not test_files:
        return []
    changed = [
        _normalize_relative_path(path, root)
        for path in (modified_files or [])
        if str(path).strip()
    ]
    changed_py = [
        path
        for path in changed
        if path.lower().endswith(".py")
    ]
    if not changed_py:
        return []
    changed_lower = {path.lower() for path in changed_py}
    changed_stems = [Path(path).stem for path in changed_py]
    matches: list[str] = []
    for test_file in test_files:
        relative = _normalize_relative_path(test_file, root)
        stem = test_file.stem
        is_changed_test = relative.lower() in changed_lower
        is_relevant = is_changed_test or any(
            _test_stem_matches_source(stem, source_stem)
            for source_stem in changed_stems
        )
        if is_relevant and relative not in matches:
            matches.append(relative)
            if len(matches) > _MAX_TARGET_TEST_FILES:
                return []
    return matches


def _detect_profile_test_commands(root: Path) -> list[str]:
    if not root.is_dir():
        return []
    try:
        from .context import project as project_discovery

        languages = project_discovery.detect_languages(root)
        managers = project_discovery.detect_package_managers(root)
        commands = project_discovery.detect_test_and_build_commands(
            root, languages, managers
        )
    except Exception:  # noqa: BLE001 - discovery failure falls back to no plan
        return []
    raw_commands = commands.get("test_commands") if isinstance(commands, dict) else []
    if not isinstance(raw_commands, list | tuple):
        return []
    return [str(command) for command in raw_commands if str(command).strip()]


def _recognize_safe_test_command(value: str) -> _TestPlan | None:
    command = " ".join(str(value or "").split())
    spec = _SAFE_TEST_COMMANDS.get(command)
    if spec is None:
        return None
    runner, execution = spec
    return _TestPlan(command=command, runner=runner, execution=execution)


def _runner_unavailable(result: dict[str, Any]) -> bool:
    returncode = result.get("returncode")
    if returncode is None:
        return True
    if returncode in {126, 127, 9009}:
        return True
    error = str(result.get("error") or "").strip().lower()
    if error == "timeout":
        return False
    stderr = str(result.get("stderr") or "").lower()
    stdout = str(result.get("stdout") or "").lower()
    text = stderr or stdout
    if any(
        marker in text
        for marker in (
            "is not recognized as an internal or external command",
            "is not recognized as the name of a cmdlet",
            "command not found",
            "executable not found",
            ": not found",
            "no such file or directory",
            "not installed",
        )
    ):
        return True
    if error and any(
        marker in error
        for marker in ("unavailable", "not recognized", "not found", "no such file")
    ):
        return True
    if "no module named" in text and any(
        tool in text for tool in ("pytest", "unittest")
    ):
        return True
    return False


def _infer_test_runner(command: str) -> str:
    lowered = (command or "").lower()
    if "pytest" in lowered:
        return "pytest"
    if "unittest" in lowered:
        return "unittest"
    return ""


def _targeted_no_tests_collected(result: dict[str, Any]) -> bool:
    returncode = result.get("returncode")
    if returncode == 5:
        return True
    if returncode in (None, 0):
        return False
    combined = (
        str(result.get("stdout") or "") + "\n" + str(result.get("stderr") or "")
    ).lower()
    return any(
        marker in combined
        for marker in (
            "no tests ran",
            "no tests collected",
            "collected 0 items",
        )
    )


def _plan_supports_targeting(plan: _TestPlan) -> bool:
    return plan.execution == "python" or plan.runner == "pytest"


def _execute_test_plan(
    root: Path,
    plan: _TestPlan,
    targets: list[str],
) -> dict[str, Any]:
    if plan.execution == "python":
        if targets:
            result = terminal.run_tests(str(root), targets=targets)
        else:
            result = terminal.run_tests(str(root))
        return dict(result)
    safe_targets = terminal._safe_test_targets(targets) if targets else []
    if safe_targets and plan.runner == "pytest":
        quoted = " ".join(f'"{target}"' for target in safe_targets)
        command = f"{plan.command} {quoted}"
        result = dict(
            terminal.run_command(command, working_directory=str(root))
        )
        result.setdefault("command", command)
        result.setdefault("runner", plan.runner)
        result.setdefault("scope", "targeted")
        return result
    result = dict(
        terminal.run_command(plan.command, working_directory=str(root))
    )
    result.setdefault("command", plan.command)
    result.setdefault("runner", plan.runner)
    result.setdefault("scope", "full")
    return result


def run_tests(
    report: VerificationReport,
    project_dir: str | Path,
    modified_files: Iterable[str] = (),
    test_commands: Iterable[str] | None = None,
) -> None:
    """Run the project's configured/recognized tests, recording real outcomes."""
    root = Path(project_dir)
    python_files, scan_truncated = _discover_test_files(root)
    configured = [
        str(command).strip()
        for command in (test_commands or [])
        if str(command).strip()
    ]
    candidates = (
        configured if configured else _detect_profile_test_commands(root)
    )
    plans: list[_TestPlan] = []
    ignored: list[str] = []
    for candidate in candidates:
        plan = _recognize_safe_test_command(candidate)
        if plan is None:
            ignored.append(candidate)
        elif plan not in plans:
            plans.append(plan)
    for command in ignored:
        report.add(
            "tests",
            "skipped",
            "Ignored unrecognized/unsafe test command: "
            + _bounded_label(command, 120),
        )

    if ignored and not plans:
        detail = (
            "Configured test command is not recognized/safe and was not "
            "executed."
        )
        report.add("tests", "skipped", detail)
        report.tests_status = "unavailable"
        report.tests_executed = False
        report.tests_scope = "unavailable"
        report.add_diagnostic(
            "tests",
            command="(configured test command)",
            profile="project-tests",
            runner="",
            exit_code=None,
            output=detail,
        )
        report.fail(detail)
        return

    plan: _TestPlan | None = None
    for candidate_plan in plans:
        if candidate_plan.runner in {"pytest", "unittest"}:
            if python_files:
                plan = candidate_plan
                break
            continue
        plan = candidate_plan
        break

    if plan is None:
        if python_files:
            plan = _TestPlan(command="", runner="python", execution="python")
        else:
            detail = "No test files were found."
            if scan_truncated:
                detail = "No test files were found within the bounded scan."
            report.add("tests", "skipped", detail)
            report.tests_status = "not_run"
            report.tests_scope = "none"
            return

    targets = (
        _select_targeted_tests(root, python_files, modified_files)
        if python_files and _plan_supports_targeting(plan)
        else []
    )
    scan_note = (
        f"; test discovery capped at {_MAX_TEST_FILES} file(s)"
        if scan_truncated
        else ""
    )
    fallback_note = ""
    result = _execute_test_plan(root, plan, targets)
    if targets and str(result.get("scope") or "") == "full":
        fallback_note = "runner fell back from targeted selection"
        targets = []
    elif targets and _targeted_no_tests_collected(result):
        report.add(
            "tests",
            "skipped",
            "Targeted test selection matched no tests; fell back to the full suite.",
        )
        fallback_note = "fallback from targeted selection"
        targets = []
        result = _execute_test_plan(root, plan, [])

    scope_label = "targeted" if targets else "full"
    if fallback_note:
        scope_label = f"full ({fallback_note})"
    result_scope = str(result.get("scope") or "")
    if result_scope in {"full", "targeted"}:
        report.tests_scope = result_scope
    else:
        report.tests_scope = "targeted" if targets else "full"

    returncode = result.get("returncode")
    stdout = str(result.get("stdout") or "")
    stderr = str(result.get("stderr") or "")
    command = str(result.get("command") or plan.command or "project test runner")
    runner = str(result.get("runner") or plan.runner or _infer_test_runner(command))
    if runner == "python":
        runner = _infer_test_runner(command) or "python"
    report.test_command = command
    error_detail = str(result.get("error") or "")
    report.test_results = bounded_diagnostic_excerpt(
        f"Command: {command}\n"
        f"Scope: {scope_label}{scan_note}\n"
        f"STDOUT:\n{stdout}\n"
        f"STDERR:\n{stderr}\n"
        f"Return code: {returncode}",
        _MAX_TEST_RESULTS_CHARS,
    )

    if _runner_unavailable(result):
        report.tests_status = "unavailable"
        report.tests_executed = False
        report.tests_scope = "unavailable"
        detail = error_detail or stderr.strip() or "Test runner unavailable."
        report.add("tests", "skipped", detail)
        report.add_diagnostic(
            "tests",
            command=command,
            profile="project-tests",
            runner=runner,
            exit_code=(
                returncode
                if isinstance(returncode, int) and not isinstance(returncode, bool)
                else None
            ),
            output="\n".join(
                part for part in (stdout, stderr, detail) if part
            ),
            stdout=stdout,
            stderr=stderr,
        )
        report.fail(
            "Project tests were found but could not be executed "
            f"({error_detail or detail})."
        )
        return

    report.tests_executed = True
    if returncode == 0:
        report.tests_status = "passed"
        if python_files and plan.runner in {"python", "pytest", "unittest"}:
            detail = (
                f"{len(python_files)} test file(s) passed "
                f"(scope: {scope_label}{scan_note}; command: {command})."
            )
        else:
            detail = (
                f"Test command passed "
                f"(scope: {scope_label}{scan_note}; command: {command})."
            )
        report.add("tests", "passed", detail)
    else:
        report.tests_status = "failed"
        if error_detail == "timeout":
            detail = (
                f"Test runner timed out "
                f"(scope: {scope_label}{scan_note}; command: {command})."
            )
            report.fail("Project tests timed out.")
        else:
            detail = (
                f"Test runner returned {returncode} "
                f"(scope: {scope_label}{scan_note}; command: {command})."
            )
            report.fail(f"Project tests failed with return code {returncode}.")
        report.add("tests", "failed", detail)
        report.add_diagnostic(
            "tests",
            command=command,
            profile="project-tests",
            runner=runner,
            exit_code=(
                returncode
                if isinstance(returncode, int) and not isinstance(returncode, bool)
                else None
            ),
            output="\n".join(
                part
                for part in (
                    stdout,
                    stderr,
                    error_detail if error_detail else "",
                )
                if part
            ),
            stdout=stdout,
            stderr=stderr,
        )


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
            report.test_results = bounded_diagnostic_excerpt(
                "\n\n".join(run_results), _MAX_TEST_RESULTS_CHARS
            )
            report.add("execution", "failed", f"{relative} exited non-zero.")
            error_detail = str(result.get("error") or "")
            report.add_diagnostic(
                "execution",
                command=command,
                profile="python-direct",
                runner="python",
                exit_code=(
                    returncode
                    if isinstance(returncode, int)
                    and not isinstance(returncode, bool)
                    else None
                ),
                output="\n".join(
                    part
                    for part in (stdout, stderr, error_detail)
                    if part
                ),
                stdout=stdout,
                stderr=stderr,
            )
            if error_detail == "timeout":
                report.fail(f"Direct execution validation timed out for {target}.")
            else:
                report.fail(f"Direct execution validation failed for {target}.")
            return False
    if run_results:
        report.test_results = bounded_diagnostic_excerpt(
            "\n\n".join(run_results), _MAX_TEST_RESULTS_CHARS
        )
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
        report.add(
            "lint",
            "skipped",
            "No modified Python file to lint; no supported lint tool is "
            "configured for other languages.",
        )
        report.lint_status = "skipped"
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
        lowered_output = output.lower()
        if any(
            marker in lowered_output
            for marker in (
                "no module named",
                "not recognized",
                "command not found",
                "not installed",
            )
        ):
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
            runner=linter.name,
            exit_code=(
                returncode
                if isinstance(returncode, int) and not isinstance(returncode, bool)
                else None
            ),
            output=output,
            stdout=stdout,
            stderr=stderr,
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
    test_commands: Iterable[str] | None = None,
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
    run_tests(report, project_dir, modified, test_commands)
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
