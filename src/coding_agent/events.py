"""Structured JSONL event log with session IDs, redaction, and debug mode.

Every significant step (user request, project context, LLM request/response,
tool selection, argument validation, permission decision, approval, execution,
validation, retry, completion) is appended as one JSON object per line to
``events.jsonl`` so runs can be inspected, replayed, or mined later.

Retention is append-only. Starting a task writes a ``run_started`` marker and
never truncates the shared log, so interleaved tasks and concurrent processes
retain one another's events. Every record carries a ``run_id`` and, when
available, the active ``session_id`` so events stay attributable.

Two rules shape this module:

- **Observable facts only.** We log what happened (tool offered, arguments
  validated, rule that decided a call, duration, status), never a model's
  explanation of why it did something as if that were its internal reasoning.
- **No secrets, no file contents.** Field names that look secret are redacted,
  API-key-like values are scrubbed, and long values are truncated. Callers must
  still avoid passing file bodies or environment dumps.

``emit_debug`` writes extra decision metadata only when ``CODING_AGENT_DEBUG``
is enabled. Emission never raises: logging must not break the agent loop. The
first logging failure is reported once to stderr and exposed through
:func:`last_logging_error`.
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import uuid
from contextlib import contextmanager
from contextvars import ContextVar, Token
from datetime import datetime
from pathlib import Path
from typing import Any, BinaryIO, Iterator

from . import config
from .config import DEBUG_MODE, EVENTS_LOG_PATH

_SESSION_ID: ContextVar[str | None] = ContextVar(
    "coding_agent_session_id", default=None
)
_RUN_ID: ContextVar[str | None] = ContextVar("coding_agent_run_id", default=None)
_MAX_FIELD_CHARS = 4000
_WRITE_LOCK = threading.Lock()
_DIAGNOSTIC_LOCK = threading.Lock()
_LAST_LOGGING_ERROR: str | None = None

_SECRET_KEY_NAMES = {
    "api_key",
    "apikey",
    "key",
    "token",
    "access_token",
    "refresh_token",
    "secret",
    "client_secret",
    "password",
    "passwd",
    "authorization",
    "auth",
    "credential",
    "credentials",
    "private_key",
    "env",
    "environment",
    "environ",
}

_SECRET_PATTERNS = (
    re.compile(r"\b(?:gsk|sk|tvly|xox[baprs])[-_][A-Za-z0-9][A-Za-z0-9._-]{6,}"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{6,}"),
    re.compile(
        r"(?i)\b(?:api[_-]?key|token|password|secret)\s*[:=]\s*['\"]?" r"[^\s'\"]{4,}"
    ),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
)


def set_session_id(session_id: str | None) -> Token[str | None]:
    """Make ``session_id`` the active session for events in this context."""
    return _SESSION_ID.set(session_id)


def reset_session_id(token: Token[str | None]) -> None:
    """Restore the previous session ID after :func:`set_session_id`."""
    _SESSION_ID.reset(token)


def current_session_id() -> str | None:
    """Return the active session ID, if any."""
    return _SESSION_ID.get()


def current_run_id() -> str | None:
    """Return the active task/run ID, if any."""
    return _RUN_ID.get()


def last_logging_error() -> str | None:
    """Return the first non-fatal logging failure message, if one occurred."""
    with _DIAGNOSTIC_LOCK:
        return _LAST_LOGGING_ERROR


def _is_secret_key(name: str) -> bool:
    normalized = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    if normalized in _SECRET_KEY_NAMES:
        return True
    return normalized.endswith(
        ("_key", "_token", "_secret", "_password", "_credential")
    )


def _known_secrets() -> tuple[str, ...]:
    values = (config.GROQ_API_KEY, config.TAVILY_API_KEY)
    return tuple(
        value for value in values if isinstance(value, str) and len(value) >= 8
    )


def _redact_text(text: str, max_chars: int | None = _MAX_FIELD_CHARS) -> str:
    for secret in _known_secrets():
        text = text.replace(secret, "[REDACTED]")
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    if max_chars is not None and len(text) > max_chars:
        text = text[:max_chars] + "... [truncated]"
    return text


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key): ("[REDACTED]" if _is_secret_key(str(key)) else _redact(item))
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_redact(item) for item in value]
    if isinstance(value, str):
        return _redact_text(value)
    return value


def _report_logging_failure(operation: str, error: Exception) -> None:
    """Expose the first logging failure once without raising into the loop."""
    global _LAST_LOGGING_ERROR
    with _DIAGNOSTIC_LOCK:
        if _LAST_LOGGING_ERROR is not None:
            return
        message = (
            f"HashCode: event logging failed while trying to {operation} "
            f"{EVENTS_LOG_PATH}: {error}. Continuing without further log warnings."
        )
        _LAST_LOGGING_ERROR = message
    try:
        print(message, file=sys.stderr, flush=True)
    except Exception:  # noqa: BLE001 - diagnostics must never break the loop
        pass


@contextmanager
def _locked_log(log: BinaryIO) -> Iterator[None]:
    """Serialize one full JSONL line across threads and processes."""
    fd = log.fileno()
    if os.name == "nt":
        import msvcrt

        log.seek(0)
        msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
        try:
            yield
        finally:
            log.seek(0)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)


def _append_line(line: str) -> None:
    """Append one complete line atomically without truncating existing events."""
    data = (line + "\n").encode("utf-8")
    with _WRITE_LOCK:
        with EVENTS_LOG_PATH.open("ab", buffering=0) as log:
            with _locked_log(log):
                written = log.write(data)
                if written != len(data):
                    raise OSError(
                        f"short event-log write ({written} of {len(data)} bytes)"
                    )


def emit_event(event_type: str, **fields: Any) -> None:
    """Append one structured event to the JSONL log (best-effort)."""
    try:
        session_id = _SESSION_ID.get()
        run_id = _RUN_ID.get()
        if run_id is None:
            run_id = uuid.uuid4().hex
            _RUN_ID.set(run_id)
        record: dict[str, Any] = {
            "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
            "type": event_type,
        }
        record.update(_redact(fields))
        record["run_id"] = run_id
        if session_id:
            record["session_id"] = session_id
        _append_line(json.dumps(record, default=str))
    except Exception as error:  # noqa: BLE001 - logging must not break the loop
        _report_logging_failure("append an event to", error)


def emit_debug(event_type: str, **fields: Any) -> None:
    """Emit ``debug.<event_type>`` metadata only when debug mode is enabled."""
    if not DEBUG_MODE:
        return
    emit_event(f"debug.{event_type}", **fields)


def reset_events() -> str:
    """Start a new logical run without truncating earlier events.

    Returns the new ``run_id``. A ``run_started`` marker is appended so runs
    remain distinguishable even when they share a project log or session ID.
    """
    run_id = uuid.uuid4().hex
    _RUN_ID.set(run_id)
    emit_event("run_started")
    return run_id


def read_events(path: Path | None = None) -> list[dict[str, Any]]:
    """Read valid JSON-object events from the log (empty when unavailable)."""
    log_path = path if path is not None else EVENTS_LOG_PATH
    try:
        raw = log_path.read_bytes()
    except OSError:
        return []
    events: list[dict[str, Any]] = []
    for raw_line in raw.splitlines():
        if not raw_line.strip():
            continue
        try:
            line = raw_line.decode("utf-8")
        except UnicodeDecodeError:
            continue
        try:
            parsed = json.loads(line)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(parsed, dict):
            events.append(parsed)
    return events


__all__ = [
    "current_run_id",
    "current_session_id",
    "emit_debug",
    "emit_event",
    "last_logging_error",
    "read_events",
    "reset_events",
    "reset_session_id",
    "set_session_id",
]
