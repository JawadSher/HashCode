"""Runtime-side tool lifecycle and agent status emission (TASK-008).

The runtime owns *when* observable events happen; the presentation layer
owns *how* they are shown. This module provides the small failure-proof
emitters used by :mod:`coding_agent.runtime.tool_executor` and
:mod:`coding_agent.runtime.agent_loop` to forward bounded, content-free
lifecycle data to the active presenter as it happens.

Emission is strictly additive and best-effort:

- It never changes tool, permission, approval, validation, or retry
  behavior.
- It never writes to the ``events.jsonl`` audit log; audit events and UI
  events stay independent.
- Summaries never include file contents, command output, or private model
  reasoning: only the humanized tool name and a bounded target label
  (path, working directory, or command) are reported, mirroring the fields
  the existing post-loop tool-activity drawer already shows.

Status and outcome values mirror ``ui/src/protocol.ts`` (``AgentStatus``
and ``ToolOutcome``) so a JSONL adapter can forward them directly.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..presentation import get_presenter

__all__ = [
    "AGENT_STATUS_APPROVAL",
    "AGENT_STATUS_CANCELLED",
    "AGENT_STATUS_ERROR",
    "AGENT_STATUS_IDLE",
    "AGENT_STATUS_RESPONDING",
    "AGENT_STATUS_THINKING",
    "AGENT_STATUS_TOOL",
    "TOOL_OUTCOME_BLOCKED",
    "TOOL_OUTCOME_CANCELLED",
    "TOOL_OUTCOME_COMPLETED",
    "TOOL_OUTCOME_DENIED",
    "TOOL_OUTCOME_FAILED",
    "emit_agent_status",
    "emit_tool_end",
    "emit_tool_start",
    "emit_tool_update",
    "outcome_from_envelope",
    "resolve_presenter",
    "summarize_tool_call",
]

# Mirrors ui/src/protocol.ts AgentStatus.
AGENT_STATUS_IDLE = "idle"
AGENT_STATUS_THINKING = "thinking"
AGENT_STATUS_RESPONDING = "responding"
AGENT_STATUS_TOOL = "tool"
AGENT_STATUS_APPROVAL = "approval"
AGENT_STATUS_ERROR = "error"
AGENT_STATUS_CANCELLED = "cancelled"

# Mirrors ui/src/protocol.ts ToolOutcome.
TOOL_OUTCOME_COMPLETED = "completed"
TOOL_OUTCOME_FAILED = "failed"
TOOL_OUTCOME_DENIED = "denied"
TOOL_OUTCOME_BLOCKED = "blocked"
TOOL_OUTCOME_CANCELLED = "cancelled"

_MAX_TARGET_CHARS = 120


def resolve_presenter(presenter: Any = None) -> Any:
    """Return an explicit presenter or the active context presenter.

    Never raises: lifecycle emission is optional and best-effort, so tests
    or callers that never configure a presentation layer still work.
    """
    if presenter is not None:
        return presenter
    try:
        return get_presenter()
    except Exception:  # noqa: BLE001 - UI events never break execution
        return None


def summarize_tool_call(
    name: str, arguments: Mapping[str, Any]
) -> tuple[str, str]:
    """Return a bounded, content-free ``(summary, target)`` for one tool call."""
    target = str(
        arguments.get("path")
        or arguments.get("working_directory")
        or arguments.get("command")
        or ""
    ).strip()
    return name.replace("_", " "), target[:_MAX_TARGET_CHARS]


def outcome_from_envelope(envelope: Mapping[str, Any]) -> tuple[bool, str]:
    """Map a normalized tool envelope to ``(success, outcome)``."""
    if envelope.get("success"):
        return True, TOOL_OUTCOME_COMPLETED
    if envelope.get("denied"):
        return False, TOOL_OUTCOME_DENIED
    if envelope.get("repeated") or envelope.get("limit_exceeded"):
        return False, TOOL_OUTCOME_BLOCKED
    return False, TOOL_OUTCOME_FAILED


def _notify(presenter: Any, method: str, *args: Any, **kwargs: Any) -> None:
    if presenter is None:
        return
    try:
        hook = getattr(presenter, method, None)
        if callable(hook):
            hook(*args, **kwargs)
    except Exception:  # noqa: BLE001 - presentation failures never break tools
        pass


def emit_tool_start(
    presenter: Any, call_id: str, name: str, summary: str, target: str = ""
) -> None:
    """Report the start of one observable tool call (stable ``call_id``)."""
    _notify(presenter, "tool_start", call_id, name, summary, target)


def emit_tool_update(presenter: Any, call_id: str, summary: str) -> None:
    """Report observable progress for a still-running tool call."""
    _notify(presenter, "tool_update", call_id, summary)


def emit_tool_end(
    presenter: Any,
    call_id: str,
    name: str,
    *,
    summary: str,
    target: str,
    outcome: str,
    success: bool,
    duration_ms: int,
) -> None:
    """Report the end of one observable tool call."""
    _notify(
        presenter,
        "tool_end",
        call_id,
        name,
        summary=summary,
        target=target,
        outcome=outcome,
        success=success,
        duration_ms=duration_ms,
    )


def emit_agent_status(presenter: Any, status: str, detail: str = "") -> None:
    """Report an agent status change (idle/thinking/responding/tool/...)."""
    _notify(presenter, "set_agent_status", status, detail)
