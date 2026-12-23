"""Terminal and testing tools."""

from __future__ import annotations

import subprocess
import importlib.util
import re
from pathlib import Path
from typing import Any

from .formatting import detect_language, validate_syntax
from .path_utils import resolve_project_path
from .text_io import read_text_file

_SAFE_TARGET_PATH_RE = re.compile(r"^[A-Za-z0-9_./\\ -]+$")


def _timeout_output(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _safe_test_targets(targets: list[str] | tuple[str, ...] | None) -> list[str]:
    """Return validated relative test targets, or an empty list if unsafe."""
    if not targets:
        return []
    cleaned: list[str] = []
    for raw in targets:
        target = str(raw).strip().replace("\\", "/")
        if (
            not target
            or len(target) > 240
            or target.startswith("-")
            or target.startswith("/")
            or ".." in target.split("/")
            or not _SAFE_TARGET_PATH_RE.fullmatch(target)
        ):
            return []
        if target not in cleaned:
            cleaned.append(target)
    return cleaned


def _unittest_modules(targets: list[str]) -> list[str] | None:
    modules: list[str] = []
    for target in targets:
        if not target.endswith(".py"):
            return None
        parts = target[:-3].split("/")
        if not parts or any(not part.isidentifier() for part in parts):
            return None
        module = ".".join(parts)
        if module not in modules:
            modules.append(module)
    return modules


def run_command(
    command: str,
    working_directory: str | Path | None = None,
    timeout: int = 120,
) -> dict[str, Any]:
    """Run a shell command and capture its output.

    Returns a dict with 'stdout', 'stderr', 'returncode', and 'error'.
    Timed-out commands keep any stdout/stderr captured before the timeout.
    """
    try:
        cwd = str(Path(working_directory).resolve()) if working_directory else None
        result = subprocess.run(
            command,
            shell=True,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return {
            "stdout": result.stdout,
            "stderr": result.stderr,
            "returncode": result.returncode,
            "error": None,
        }
    except subprocess.TimeoutExpired as exc:
        stdout = _timeout_output(
            getattr(exc, "stdout", None) or getattr(exc, "output", None)
        )
        stderr = _timeout_output(getattr(exc, "stderr", None))
        timeout_message = f"Command timed out after {timeout} seconds."
        stderr = f"{stderr.rstrip()}\n{timeout_message}".strip()
        return {
            "stdout": stdout,
            "stderr": stderr,
            "returncode": -1,
            "error": "timeout",
        }
    except Exception as exc:  # noqa: BLE001
        return {"stdout": "", "stderr": "", "returncode": -1, "error": str(exc)}


def run_tests(
    working_directory: str | Path | None = None,
    *,
    targets: list[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Run the available test runner in the working directory.

    Optional relative ``targets`` scope pytest/unittest to selected test files
    when safe; otherwise the full suite runs. Results include the command,
    runner identity, and scope so verification can record them.
    """
    safe_targets = _safe_test_targets(targets)
    if importlib.util.find_spec("pytest") is not None:
        command = "python -m pytest -q"
        scope = "full"
        if safe_targets:
            quoted = " ".join(f'"{target}"' for target in safe_targets)
            command = f"{command} {quoted}"
            scope = "targeted"
        result = dict(run_command(command, working_directory))
        result.setdefault("command", command)
        result.setdefault("runner", "pytest")
        result.setdefault("scope", scope)
        return result

    base = Path(working_directory or Path.cwd())
    tests_directory = base / "tests"
    modules = _unittest_modules(safe_targets) if safe_targets else None
    if modules and all((base / target).is_file() for target in safe_targets):
        command = "python -m unittest -v " + " ".join(modules)
        result = dict(run_command(command, working_directory))
        result.setdefault("command", command)
        result.setdefault("runner", "unittest")
        result.setdefault("scope", "targeted")
        return result

    if tests_directory.is_dir():
        command = "python -m unittest discover -s tests -v"
        result = dict(run_command(command, working_directory))
        result.setdefault("command", command)
        result.setdefault("runner", "unittest")
        result.setdefault("scope", "full")
        return result

    return {
        "stdout": "",
        "stderr": "No pytest or unittest test suite is available.",
        "returncode": None,
        "error": "Test runner unavailable",
        "command": "",
        "runner": "",
        "scope": "unavailable",
    }


def check_python_syntax(
    path: str | Path, base: str | Path | None = None
) -> dict[str, Any]:
    """Check Python syntax of a file by compiling it."""
    try:
        if base is not None:
            file_path, error = resolve_project_path(path, base)
            if error or file_path is None:
                return {"valid": False, "error": error}
        else:
            file_path = Path(path)
        if not file_path.exists():
            return {"valid": False, "error": f"File does not exist: {file_path}"}
        if not file_path.is_file():
            return {"valid": False, "error": f"Not a file: {file_path}"}

        source = read_text_file(file_path).text
        compile(source, str(file_path), "exec")
        return {"valid": True, "error": None}
    except SyntaxError as exc:
        return {
            "valid": False,
            "error": f"Syntax error at line {exc.lineno}: {exc.msg}",
        }
    except Exception as exc:  # noqa: BLE001
        return {"valid": False, "error": str(exc)}


def check_source_syntax(
    path: str | Path, base: str | Path | None = None
) -> dict[str, Any]:
    """Check syntax for supported source languages."""
    if base is not None:
        file_path, error = resolve_project_path(path, base)
        if error or file_path is None:
            return {"valid": False, "error": error}
    else:
        file_path = Path(path)
    if not file_path.exists():
        return {"valid": False, "error": f"File does not exist: {file_path}"}

    language = detect_language(file_path)
    if language == "python":
        return check_python_syntax(file_path)

    try:
        content = read_text_file(file_path).text
    except Exception as exc:  # noqa: BLE001
        return {"valid": False, "error": str(exc)}
    return validate_syntax(file_path, content)
