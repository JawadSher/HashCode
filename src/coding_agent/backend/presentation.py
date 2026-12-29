"""JSONL presentation/request adapter skeleton for the backend bridge (TASK-010).

The adapter implements the UI-agnostic :class:`Presentation` protocol by
emitting validated protocol events through a :class:`JsonlWriter` and blocking
on correlated frontend responses through a :class:`BridgeRequestRegistry`.
It contains no business decisions: approval parsing/scope rules stay in
``ApprovalManager`` and command/agent semantics stay in the graph/runtime.

This task supplies the transport-facing skeleton (event mapping for core
output/lifecycle/approval/input paths). Full graph integration and command
result/hello wiring are TASK-011; token streaming emission is TASK-012.
Unsupported legacy presentation chrome is an explicit no-op so no terminal
library is ever imported and nothing can write to protocol stdout.
"""

from __future__ import annotations

import json
import threading
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from types import TracebackType
from typing import TYPE_CHECKING, Any

from ..presentation.base import (
    CommandPaletteEntry,
    StreamingDisplay,
    ToolActivityEntry,
)
from ..presentation.broker import (
    RequestBrokerClosedError,
    RequestCancelledError,
    RequestTimeoutError,
)
from ..presentation.requests import (
    ComposerInputRequest,
    ComposerInputResult,
    DeletionConfirmationRequest,
    DeletionConfirmationResult,
    OperationApprovalRequest,
    OperationApprovalResult,
    RunApprovalRequest,
    RunApprovalResult,
    UndoConfirmationRequest,
    UndoConfirmationResult,
)
from .protocol import (
    AGENT_STATUSES,
    APPROVAL_CHOICES,
    APPROVAL_RESOLUTION_STATUSES,
    DELETION_CHALLENGE_KINDS,
    TOOL_OUTCOMES,
    validate_envelope,
)
from .registry import BridgeRequestRegistry
from .transport import JsonlWriter

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..permissions.approval import ApprovalOutcome, ApprovalRequest
    from ..state import AgentState

__all__ = ["JsonlPresentation"]

_DEFAULT_ID_FACTORY = lambda prefix: f"{prefix}-{uuid.uuid4().hex}"  # noqa: E731


def _required_text(value: object, fallback: str) -> str:
    text = value if isinstance(value, str) else ("" if value is None else str(value))
    return text if text.strip() else fallback


def _optional_text(value: object) -> str | None:
    if value is None:
        return None
    text = value if isinstance(value, str) else str(value)
    return text if text else None


def _add_optional(payload: dict[str, Any], key: str, value: object) -> None:
    text = _optional_text(value)
    if text is not None:
        payload[key] = text


def _valid_choices(
    raw: Iterable[object] | None, fallback: tuple[str, ...]
) -> list[str]:
    seen: list[str] = []
    if raw is not None and not isinstance(raw, (str, bytes)):
        try:
            iterator = iter(raw)
        except TypeError:
            iterator = iter(())
    else:
        iterator = iter(())
    for item in iterator:
        if isinstance(item, str) and item in APPROVAL_CHOICES and item not in seen:
            seen.append(item)
    return seen or list(fallback)


def _preview_text(preview: object) -> str | None:
    if preview is None:
        return None
    if isinstance(preview, dict):
        if not preview:
            return None
        try:
            return json.dumps(
                preview,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                default=str,
            )
        except (TypeError, ValueError):
            return str(preview)
    text = str(preview)
    return text if text else None


def _sanitize_command_name(raw: object) -> str:
    """Normalize a command name to the protocol's command-name pattern."""
    text = str(raw or "").strip().lower().lstrip("/")
    cleaned = "".join(
        character
        if character.isascii()
        and (character.islower() or character.isdigit() or character in "_-")
        else "-"
        for character in text
    ).strip("-")
    if not cleaned:
        return "unknown"
    if not ("a" <= cleaned[0] <= "z"):
        cleaned = f"command-{cleaned}"
    return cleaned


@dataclass(frozen=True)
class _ApprovalResolution:
    """Internal wrapper carrying the frontend's raw choice for resolved events."""

    result: Any
    choice: str
    status: str
    message: str = ""


class _NullActivity:
    """No-op activity context manager (live status comes from lifecycle hooks)."""

    def __enter__(self) -> "_NullActivity":
        return self

    def __exit__(self, *exc_info: object) -> None:
        return None

    def update(
        self, *, label: str | None = None, detail: str | None = None
    ) -> None:
        return None


class _JsonlStreamingDisplay:
    """Lazy assistant-streaming handle.

    Emits nothing unless ``append`` is called, so the current non-streaming LLM
    path (which only enters/exits ``streaming``) produces no empty assistant
    turn. Token streaming integration is TASK-012.
    """

    def __init__(self, presenter: "JsonlPresentation", visible: bool = False) -> None:
        self._presenter = presenter
        self._message_id: str | None = None
        self._visible = visible

    def append(self, text: str) -> None:
        if not self._visible:
            return
        if self._message_id is None:
            self._message_id = self._presenter._new_id("assistant")
            self._presenter._emit(
                {"type": "assistant_start", "id": self._message_id}
            )
        self._presenter._emit(
            {
                "type": "assistant_delta",
                "id": self._message_id,
                "text": str(text),
            }
        )

    def update(
        self, *, label: str | None = None, detail: str | None = None
    ) -> None:
        return None

    def __enter__(self) -> "_JsonlStreamingDisplay":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self._message_id is not None and self._visible:
            message_id = self._message_id
            self._message_id = None
            self._presenter._emit(
                {"type": "assistant_end", "id": message_id}
            )


class JsonlPresentation:
    """Presentation adapter that emits protocol JSONL and blocks on the registry."""

    def __init__(
        self,
        writer: JsonlWriter,
        registry: BridgeRequestRegistry | None = None,
        *,
        diagnostics: Callable[[str], None] | None = None,
        id_factory: Callable[[str], str] | None = None,
        request_timeout: float | None = None,
        themes: Sequence[str] | None = None,
    ) -> None:
        self._writer = writer
        self._diagnostics = diagnostics
        self._registry = (
            registry
            if registry is not None
            else BridgeRequestRegistry(diagnostics=diagnostics)
        )
        self._id_factory = id_factory if id_factory is not None else _DEFAULT_ID_FACTORY
        self._id_lock = threading.Lock()
        self._request_timeout = request_timeout
        self._themes = (
            [theme for theme in themes if isinstance(theme, str) and theme.strip()]
            if themes is not None
            else None
        )
        self._activity_expanded = False
        self._origin_lock = threading.Lock()
        self._origins: dict[str, dict[str, str]] = {}
        self._current_origin: dict[str, str] | None = None

    @property
    def writer(self) -> JsonlWriter:
        return self._writer

    @property
    def registry(self) -> BridgeRequestRegistry:
        return self._registry

    @property
    def closed(self) -> bool:
        return self._registry.closed

    def cancel_pending(self, reason: str = "Request cancelled.") -> None:
        """Cancel every pending request while keeping the registry open."""
        self._registry.cancel_all(reason)

    def close(self, reason: str = "Backend transport closed.") -> None:
        """Close the registry, unblocking pending waits and rejecting new ones."""
        self._registry.close(reason)

    def handle_eof(self, reason: str = "Backend input closed.") -> None:
        """Handle protocol-stream EOF: cancel pending waits and close."""
        self._registry.close(reason)

    def _diagnose(self, message: str) -> None:
        if self._diagnostics is None:
            return
        try:
            self._diagnostics(message)
        except Exception:  # noqa: BLE001
            pass

    def _new_id(self, prefix: str) -> str:
        with self._id_lock:
            value = self._id_factory(prefix)
        text = str(value).strip()
        return text or f"{prefix}-{uuid.uuid4().hex}"

    def _emit(
        self,
        payload: dict[str, Any],
        *,
        correlation_id: str | None = None,
        message_id: str | None = None,
    ) -> dict[str, Any]:
        return self._writer.write(
            payload,
            correlation_id=correlation_id,
            message_id=message_id,
        )

    # --- protocol lifecycle helpers (TASK-011) ---

    def _remember_origin(
        self, request_id: str, *, message_id: str, source: str, text: str
    ) -> None:
        with self._origin_lock:
            self._origins[request_id] = {
                "messageId": message_id,
                "source": source,
                "text": text,
            }

    def _discard_origin(self, request_id: str) -> None:
        with self._origin_lock:
            self._origins.pop(request_id, None)

    def _take_origin(self, request_id: str) -> dict[str, str] | None:
        with self._origin_lock:
            return self._origins.pop(request_id, None)

    def _set_current_origin(self, origin: dict[str, str] | None) -> None:
        with self._origin_lock:
            self._current_origin = dict(origin) if origin is not None else None

    def _turn_correlation(self) -> str | None:
        with self._origin_lock:
            origin = self._current_origin
            if not origin:
                return None
            value = origin.get("messageId")
            return value if isinstance(value, str) and value else None

    def emit_hello(
        self,
        *,
        session_id: str,
        cwd: str,
        model: str,
        provider: str,
        mode: str,
        theme: str | None = None,
        themes: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "type": "hello",
            "sessionId": _required_text(session_id, "session"),
            "cwd": _required_text(cwd, "."),
            "model": _required_text(model, "unknown"),
            "provider": _required_text(provider, "unknown"),
            "mode": _required_text(mode, "build"),
        }
        _add_optional(payload, "theme", theme)
        selected_themes = self._themes if themes is None else [
            item
            for item in themes
            if isinstance(item, str) and item.strip()
        ]
        if selected_themes:
            payload["themes"] = list(selected_themes)
        return self._emit(payload)

    def emit_session_updated(
        self,
        session_id: str,
        *,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        return self._emit(
            {
                "type": "session_updated",
                "sessionId": _required_text(session_id, "session"),
            },
            correlation_id=correlation_id,
        )

    def emit_session_list(
        self,
        sessions: Sequence[Mapping[str, Any]],
        *,
        correlation_id: str,
    ) -> dict[str, Any]:
        """Return lightweight session metadata for one list request."""
        return self._emit(
            {"type": "session_list", "sessions": [dict(item) for item in sessions]},
            correlation_id=correlation_id,
        )

    def emit_session_deleted(
        self,
        session_id: str,
        *,
        correlation_id: str,
        message: str | None = None,
    ) -> dict[str, Any]:
        """Acknowledge deletion of a persisted session."""
        payload: dict[str, Any] = {
            "type": "session_deleted",
            "sessionId": _required_text(session_id, "session"),
        }
        _add_optional(payload, "message", message)
        return self._emit(payload, correlation_id=correlation_id)

    def emit_shutdown_ack(
        self,
        *,
        reason: str | None = None,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        resolved_correlation = (
            correlation_id
            if isinstance(correlation_id, str) and correlation_id.strip()
            else self._new_id("shutdown")
        )
        payload: dict[str, Any] = {"type": "shutdown_ack"}
        if isinstance(reason, str) and reason.strip():
            payload["reason"] = reason
        return self._emit(payload, correlation_id=resolved_correlation)

    # --- session frame / transcript chrome ---

    def render_header(self, project: str, mode: str, *, centered: bool = False) -> None:
        # `hello` metadata is emitted by the backend entrypoint (TASK-011).
        return None

    def begin_conversation(self) -> None:
        return None

    def position_composer(self) -> None:
        return None

    def clear(self) -> None:
        return None

    # --- conversation output ---

    def _emit_assistant(self, message: str, *, heading: str = "") -> str:
        message_id = self._new_id("assistant")
        correlation_id = self._turn_correlation()
        self._emit(
            {"type": "assistant_start", "id": message_id},
            correlation_id=correlation_id,
        )
        text = f"{heading}\n\n{message}" if heading else str(message)
        self._emit(
            {
                "type": "assistant_delta",
                "id": message_id,
                "text": text,
            },
            correlation_id=correlation_id,
        )
        self._emit(
            {"type": "assistant_end", "id": message_id},
            correlation_id=correlation_id,
        )
        return message_id

    def render_user_message(self, message: str) -> None:
        self._emit(
            {
                "type": "user_message",
                "id": self._new_id("user"),
                "text": _required_text(message, "(empty message)"),
            },
            correlation_id=self._turn_correlation(),
        )

    def render_response(self, message: str, *, heading: str = "") -> None:
        self._emit_assistant(message, heading=heading)

    def render_markdown(self, text: str) -> None:
        self._emit_assistant(text)

    def render_error(self, message: str) -> None:
        self._emit(
            {"type": "error", "message": _required_text(message, "Error")}
        )

    def status(self, message: str, kind: str = "info") -> None:
        agent_status = "error" if kind == "error" else "thinking"
        payload: dict[str, Any] = {"type": "status", "status": agent_status}
        _add_optional(payload, "detail", message)
        self._emit(payload)

    def render_section(self, title: str, *, style: str = "primary") -> None:
        return None

    def render_marked_line(
        self,
        marker: str,
        text: str,
        *,
        style: str = "",
        indent: str = "",
        leading_newline: bool = False,
    ) -> None:
        return None

    def activity(
        self, label: str = "Working", detail: str = ""
    ) -> _NullActivity:
        return _NullActivity()

    def reset_activity(self) -> None:
        return None

    def toggle_tool_activity(self, argument: str = "") -> bool:
        value = str(argument or "").strip().lower()
        if value in {"on", "show", "expand", "open"}:
            self._activity_expanded = True
        elif value in {"off", "hide", "collapse", "close"}:
            self._activity_expanded = False
        elif value.startswith("/"):
            # Preserve the standalone adapter's historical false result for
            # unknown slash-like arguments without changing command semantics.
            pass
        else:
            self._activity_expanded = not self._activity_expanded
        return self._activity_expanded

    def apply_theme(self, name: str) -> None:
        payload: dict[str, Any] = {
            "type": "theme_updated",
            "theme": _required_text(name, "default"),
        }
        if self._themes:
            payload["themes"] = list(self._themes)
        self._emit(payload)

    # --- reports ---

    def render_verification(self, state: "AgentState") -> None:
        return None

    def render_task_summary(self, state: "AgentState") -> None:
        return None

    def _final_report_payload(
        self, message: str, state: "AgentState", *, heading: str = ""
    ) -> dict[str, Any]:
        task_summary = str(_state_field(state, "task_summary", "") or "").strip()
        execution_status = str(
            _state_field(state, "execution_status", "") or ""
        ).strip()
        validation_status = str(
            _state_field(state, "validation_status", "") or ""
        ).strip()
        summary = (
            task_summary
            or str(heading).strip()
            or str(message).strip()[:500]
            or "Task complete"
        )
        payload: dict[str, Any] = {
            "type": "final_report",
            "id": self._new_id("report"),
            "summary": summary,
            "success": validation_status != "failed"
            and execution_status not in {"failed", "error", "cancelled"},
        }
        if task_summary and task_summary != summary:
            payload["details"] = task_summary
        return payload

    def render_final_report(
        self, message: str, state: "AgentState", *, heading: str = ""
    ) -> None:
        self._emit_assistant(message, heading=heading)
        self._emit(
            self._final_report_payload(message, state, heading=heading),
            correlation_id=self._turn_correlation(),
        )

    def emit_final_report(
        self,
        state: "AgentState",
        *,
        heading: str = "",
        message: str = "",
    ) -> dict[str, Any]:
        return self._emit(
            self._final_report_payload(message, state, heading=heading),
            correlation_id=self._turn_correlation(),
        )

    def observe_command_result(self, result: Any) -> dict[str, Any]:
        outputs = tuple(getattr(result, "outputs", ()) or ())
        events = tuple(getattr(result, "events", ()) or ())
        error_lines = [
            str(getattr(output, "text", ""))
            for output in outputs
            if getattr(output, "style", "") == "error"
        ]
        normal_lines = [
            str(getattr(output, "text", ""))
            for output in outputs
            if getattr(output, "style", "") != "error"
        ]
        unknown = any(
            getattr(event, "kind", "") == "unknown" for event in events
        )
        undo_status = getattr(result, "undo_status", None)
        success = not unknown and not error_lines and undo_status != "incomplete"
        payload: dict[str, Any] = {
            "type": "command_result",
            "name": _sanitize_command_name(getattr(result, "command", "")),
            "success": success,
        }
        if normal_lines:
            payload["output"] = "\n".join(normal_lines)
        if error_lines:
            payload["error"] = "\n".join(error_lines)
        if bool(getattr(result, "should_exit", False)):
            payload["exit"] = True
        if bool(getattr(result, "cleared", False)):
            payload["clear"] = True
        correlation_id = self._turn_correlation() or self._new_id("command")
        return self._emit(payload, correlation_id=correlation_id)

    def render_tool_activity(self, entries: Sequence[ToolActivityEntry]) -> None:
        return None

    def render_command_palette(
        self, commands: Sequence[CommandPaletteEntry], *, query: str = ""
    ) -> None:
        return None

    def render_approval(self, request: "ApprovalRequest") -> None:
        return None

    # --- command output ---

    def command_output(self, text: str, *, style: str = "") -> None:
        if style == "error":
            self._emit(
                {"type": "error", "message": _required_text(text, "Error")}
            )
        return None

    # --- streaming ---

    def streaming(self, title: str, *, visible: bool = False) -> StreamingDisplay:
        return _JsonlStreamingDisplay(self, visible=visible)

    # --- live tool lifecycle and agent status (TASK-008) ---

    def tool_start(
        self, call_id: str, name: str, summary: str = "", target: str = ""
    ) -> None:
        payload: dict[str, Any] = {
            "type": "tool_start",
            "id": _required_text(call_id, "tool-call"),
            "name": _required_text(name, "tool"),
            "summary": _required_text(summary, _required_text(name, "tool")),
        }
        _add_optional(payload, "target", target)
        self._emit(payload)

    def tool_update(self, call_id: str, summary: str) -> None:
        self._emit(
            {
                "type": "tool_update",
                "id": _required_text(call_id, "tool-call"),
                "summary": _required_text(summary, "working"),
            }
        )

    def tool_end(
        self,
        call_id: str,
        name: str,
        *,
        summary: str = "",
        target: str = "",
        outcome: str = "completed",
        success: bool = True,
        duration_ms: int = 0,
    ) -> None:
        payload: dict[str, Any] = {
            "type": "tool_end",
            "id": _required_text(call_id, "tool-call"),
            "summary": _required_text(summary, _required_text(name, "done")),
            "success": bool(success),
        }
        if isinstance(outcome, str) and outcome in TOOL_OUTCOMES:
            payload["outcome"] = outcome
        self._emit(payload)

    def set_agent_status(self, status: str, detail: str = "") -> None:
        if status not in AGENT_STATUSES:
            self._diagnose(f"ignored unknown agent status {status!r}")
            return
        payload: dict[str, Any] = {"type": "status", "status": status}
        _add_optional(payload, "detail", detail)
        self._emit(payload)

    # --- request hooks (blocking until answered through the registry) ---

    def _abandon(self, request_id: str, reason: str) -> None:
        try:
            self._registry.discard(request_id, reason)
        except Exception:  # noqa: BLE001
            pass

    def _wait_request(self, request_id: str) -> tuple[Any, str | None]:
        try:
            result = self._registry.wait(
                request_id, timeout=self._request_timeout
            )
        except RequestTimeoutError as exc:
            self._diagnose(
                f"request {request_id!r} timed out waiting for frontend response"
            )
            self._registry.discard(request_id, str(exc))
            return None, "timeout"
        except (RequestCancelledError, RequestBrokerClosedError) as exc:
            if self._registry.closed:
                self._diagnose(
                    f"request {request_id!r} ended because transport closed: {exc}"
                )
                return None, "eof"
            self._diagnose(f"request {request_id!r} cancelled: {exc}")
            return None, "cancelled"
        return result, None

    def _emit_approval_resolved(
        self,
        request_id: str,
        choice: str,
        status: str,
        message: str = "",
    ) -> None:
        if choice not in APPROVAL_CHOICES:
            choice = "reject"
        if status not in APPROVAL_RESOLUTION_STATUSES:
            status = "cancelled"
        payload: dict[str, Any] = {
            "type": "approval_resolved",
            "id": request_id,
            "choice": choice,
            "status": status,
        }
        _add_optional(payload, "message", message)
        self._emit(payload)

    def _approval_payload(
        self, request_id: str, prompt: str, choices: list[str]
    ) -> dict[str, Any]:
        return {
            "type": "approval_required",
            "id": request_id,
            "prompt": prompt,
            "choices": choices,
        }

    def _add_approval_details(
        self, payload: dict[str, Any], approval_request: Any
    ) -> None:
        _add_optional(payload, "stage", getattr(approval_request, "stage", None))
        tool_name = getattr(approval_request, "tool_name", None)
        if tool_name is None:
            tool_name = getattr(approval_request, "tool", None)
        _add_optional(payload, "tool", tool_name)
        _add_optional(payload, "target", getattr(approval_request, "target", None))
        _add_optional(payload, "reason", getattr(approval_request, "reason", None))
        _add_optional(payload, "preview", _preview_text(getattr(approval_request, "preview", None)))
        _add_optional(payload, "diff", getattr(approval_request, "diff", None))

    def _register_pending(
        self,
        request_id: str,
        *,
        kind: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> bool:
        """Register a pending request; return False when the bridge is closed."""
        try:
            self._registry.register(request_id, kind=kind, metadata=metadata)
        except RequestBrokerClosedError as exc:
            self._diagnose(
                f"cannot register request {request_id!r}: {exc}"
            )
            return False
        return True

    def _register_and_emit_approval(
        self,
        request_id: str,
        kind: str,
        payload: dict[str, Any],
        *,
        metadata: Mapping[str, Any] | None = None,
    ) -> bool:
        if not self._register_pending(
            request_id, kind=kind, metadata=metadata
        ):
            return False
        try:
            self._emit(payload, message_id=request_id)
        except Exception:
            self._abandon(request_id, "Failed to emit approval request.")
            raise
        return True

    def _finish_approval(
        self,
        request_id: str,
        raw: Any,
        error: str | None,
        result_cls: type[Any],
    ) -> Any:
        if error is not None:
            is_eof = error == "eof"
            choice = "reject"
            status = "cancelled"
            message = {
                "eof": "Transport closed before a response arrived.",
                "cancelled": "Request cancelled.",
                "timeout": "Timed out waiting for a response.",
            }.get(error, "Request cancelled.")
            self._emit_approval_resolved(request_id, choice, status, message)
            return result_cls(
                request_id=request_id,
                eof=is_eof,
                cancelled=not is_eof,
            )

        if isinstance(raw, _ApprovalResolution):
            result = raw.result
            choice = raw.choice
            status = raw.status
            message = raw.message
        else:
            result = raw
            choice, status, message = _derive_resolution(raw)
        if isinstance(result, result_cls):
            if getattr(result, "request_id", request_id) != request_id:
                try:
                    result = replace(result, request_id=request_id)
                except Exception:  # noqa: BLE001
                    pass
        else:
            result = result_cls(request_id=request_id)
        self._emit_approval_resolved(request_id, choice, status, message)
        return result

    def request_composer_input(
        self, request: ComposerInputRequest
    ) -> ComposerInputResult:
        request_id = request.request_id
        if not self._register_pending(
            request_id,
            kind="composer_input",
            metadata={"prompt": request.prompt, "input_kind": request.kind},
        ):
            return ComposerInputResult(request_id=request_id, eof=True)
        try:
            raw, error = self._wait_request(request_id)
        except Exception:
            self._abandon(request_id, "Failed while waiting for composer input.")
            raise
        if error is not None:
            return ComposerInputResult(
                request_id=request_id,
                eof=error == "eof",
                cancelled=error != "eof",
            )
        if isinstance(raw, ComposerInputResult):
            if raw.request_id != request_id:
                raw = replace(raw, request_id=request_id)
            return raw
        if isinstance(raw, str):
            return ComposerInputResult(request_id=request_id, text=raw)
        if isinstance(raw, Mapping):
            return ComposerInputResult(
                request_id=request_id,
                text=str(raw.get("text", "")),
                eof=bool(raw.get("eof", False)),
                cancelled=bool(raw.get("cancelled", False)),
            )
        return ComposerInputResult(request_id=request_id, text=str(raw))

    def request_run_approval(self, request: RunApprovalRequest) -> RunApprovalResult:
        choices = _valid_choices(("once", "reject"), ("once", "reject"))
        payload = self._approval_payload(
            request.request_id,
            _required_text(request.prompt, "Allow this run?"),
            choices,
        )
        _add_optional(payload, "reason", getattr(request, "reason", None))
        if not self._register_and_emit_approval(
            request.request_id,
            "run_approval",
            payload,
            metadata={"kind": request.kind, "choices": tuple(choices)},
        ):
            return RunApprovalResult(request_id=request.request_id, eof=True)
        raw, error = self._wait_request(request.request_id)
        return self._finish_approval(
            request.request_id, raw, error, RunApprovalResult
        )

    def request_operation_approval(
        self, request: OperationApprovalRequest
    ) -> OperationApprovalResult:
        choices = _valid_choices(request.choices, ("once", "session", "reject"))
        payload = self._approval_payload(
            request.request_id,
            _required_text(request.prompt, "Allow this operation?"),
            choices,
        )
        self._add_approval_details(payload, request)
        if not self._register_and_emit_approval(
            request.request_id,
            "operation_approval",
            payload,
            metadata={
                "stage": request.stage,
                "tool": request.tool_name,
                "target": request.target,
                "choices": tuple(choices),
            },
        ):
            return OperationApprovalResult(
                request_id=request.request_id, eof=True
            )
        raw, error = self._wait_request(request.request_id)
        return self._finish_approval(
            request.request_id, raw, error, OperationApprovalResult
        )

    def request_deletion_confirmation(
        self, request: DeletionConfirmationRequest
    ) -> DeletionConfirmationResult:
        deletion_kind = (
            request.deletion_kind
            if request.deletion_kind in DELETION_CHALLENGE_KINDS
            else "file"
        )
        choices = ["once", "reject"]
        payload = self._approval_payload(
            request.request_id,
            _required_text(request.prompt, "Confirm this deletion?"),
            choices,
        )
        self._add_approval_details(payload, request)
        expected_text = str(request.expected_text or "")
        if expected_text.strip():
            challenge: dict[str, Any] = {
                "kind": deletion_kind,
                "expectedText": expected_text,
            }
            _add_optional(challenge, "prompt", request.prompt)
            payload["deletionChallenge"] = challenge
        if not self._register_and_emit_approval(
            request.request_id,
            "deletion_confirmation",
            payload,
            metadata={
                "deletion_kind": deletion_kind,
                "expected_text": expected_text,
                "choices": tuple(choices),
            },
        ):
            return DeletionConfirmationResult(
                request_id=request.request_id, eof=True
            )
        raw, error = self._wait_request(request.request_id)
        return self._finish_approval(
            request.request_id, raw, error, DeletionConfirmationResult
        )

    def request_undo_confirmation(
        self, request: UndoConfirmationRequest
    ) -> UndoConfirmationResult:
        choices = ["once", "reject"]
        payload = self._approval_payload(
            request.request_id,
            _required_text(
                request.prompt,
                f"Roll back {request.change_count} tracked change(s)?",
            ),
            choices,
        )
        if not self._register_and_emit_approval(
            request.request_id,
            "undo_confirmation",
            payload,
            metadata={
                "change_count": request.change_count,
                "choices": tuple(choices),
            },
        ):
            return UndoConfirmationResult(
                request_id=request.request_id, eof=True
            )
        raw, error = self._wait_request(request.request_id)
        return self._finish_approval(
            request.request_id, raw, error, UndoConfirmationResult
        )

    def request_input(self, prompt: str, *, kind: str = "input") -> str:
        request_id = self._new_id("input")
        if not self._register_pending(
            request_id,
            kind="composer_input",
            metadata={"prompt": prompt, "input_kind": kind},
        ):
            raise EOFError
        raw, error = self._wait_request(request_id)
        if error == "eof":
            raise EOFError
        if error is not None:
            return ""
        if isinstance(raw, ComposerInputResult):
            if raw.eof:
                raise EOFError
            return raw.text or ""
        if isinstance(raw, str):
            return raw
        if isinstance(raw, Mapping):
            return str(raw.get("text", ""))
        return str(raw)

    def request_approval(
        self,
        request: "ApprovalRequest",
        *,
        input_fn: Callable[[str], str] | None = None,
    ) -> "ApprovalOutcome":
        # The graph/ApprovalManager prefer the typed request hooks above; this
        # legacy convenience hook still blocks on a correlated frontend answer
        # when called directly, with all decisions left to ApprovalManager.
        # Bind this adapter for the current context so ApprovalManager routes
        # through our JSONL request hooks instead of the legacy Rich adapter.
        from ..permissions.approval import ApprovalManager
        from ..presentation.base import presenter_scope

        with presenter_scope(self):
            if input_fn is not None:
                return ApprovalManager().prompt(request, input_fn=input_fn)
            return ApprovalManager().prompt(request)

    # --- frontend envelope dispatch (called by reader/transport loop) ---

    def handle_frontend_envelope(self, envelope: Mapping[str, Any]) -> bool:
        """Process one validated frontend envelope and resolve matching waits.

        Returns ``True`` when the envelope resolved or matched a pending
        backend request, ``False`` for ignored/unknown/unmatched envelopes.
        Invalid envelopes are diagnosed and ignored rather than raising.
        """
        validation = validate_envelope(envelope, direction="frontend")
        if not validation.ok:
            self._diagnose(
                f"ignored invalid frontend envelope: {validation.error}"
            )
            return False
        env = validation.value
        assert env is not None
        payload = env["payload"]
        payload_type = payload["type"]
        correlation_id = env.get("correlationId")

        if payload_type == "approval_response":
            target = self._find_pending_approval_target(
                correlation_id, payload.get("id")
            )
            if target is None:
                self._diagnose(
                    "ignored approval_response with no matching pending request"
                )
                return False
            info = self._registry.info(target)
            if info is None:
                return False
            resolution = self._build_approval_resolution(
                target, info.kind, info.metadata, payload
            )
            return self._registry.resolve(target, resolution)

        if payload_type == "send_message":
            target = None
            if correlation_id and self._registry.kind_of(correlation_id) == "composer_input":
                if self._registry.has_pending(correlation_id):
                    target = correlation_id
            if target is None:
                pending = self._registry.pending_of_kind("composer_input")
                if pending:
                    target = pending[0]
            if target is None:
                return False
            result = ComposerInputResult(
                request_id=target, text=str(payload["text"])
            )
            return self._registry.resolve(target, result)

        if payload_type == "command":
            target = None
            if correlation_id and self._registry.kind_of(correlation_id) == "command":
                if self._registry.has_pending(correlation_id):
                    target = correlation_id
            if target is None:
                pending = self._registry.pending_of_kind("command")
                if pending:
                    target = pending[0]
            if target is None:
                self._diagnose("ignored command with no matching pending request")
                return False
            return self._registry.resolve(target, dict(payload))

        if payload_type == "shutdown":
            reason = payload.get("reason")
            reason_text = (
                reason
                if isinstance(reason, str) and reason.strip()
                else "Frontend requested shutdown."
            )
            self._diagnose(f"frontend requested shutdown: {reason_text}")
            self._registry.cancel_all(reason_text)
            return False

        return False

    def _find_pending_approval_target(
        self, correlation_id: str | None, payload_id: str | None
    ) -> str | None:
        for candidate in (correlation_id, payload_id):
            if not candidate:
                continue
            if self._registry.has_pending(candidate):
                kind = self._registry.kind_of(candidate)
                if kind in {
                    "operation_approval",
                    "deletion_confirmation",
                    "run_approval",
                    "undo_confirmation",
                    "legacy_approval",
                }:
                    return candidate
        return None

    def _build_approval_resolution(
        self,
        target: str,
        kind: str,
        metadata: Mapping[str, Any],
        payload: Mapping[str, Any],
    ) -> _ApprovalResolution:
        choice = str(payload.get("choice", "reject"))
        if choice not in APPROVAL_CHOICES:
            choice = "reject"
        offered = metadata.get("choices")
        restricted = isinstance(offered, (list, tuple, set, frozenset))
        if restricted:
            allowed = {
                item
                for item in offered  # type: ignore[union-attr]
                if isinstance(item, str) and item in APPROVAL_CHOICES
            }
        else:
            allowed = set(APPROVAL_CHOICES)
        if restricted and choice not in allowed:
            self._diagnose(
                f"approval_response chose unoffered option {choice!r} "
                f"for request {target!r}"
            )
            choice = "reject"
        confirmation = payload.get("confirmation")
        confirmation_text = (
            str(confirmation) if isinstance(confirmation, str) else ""
        )
        reason = payload.get("reason")
        message = str(reason) if isinstance(reason, str) else ""

        if kind in ("operation_approval", "legacy_approval"):
            result: Any = OperationApprovalResult(
                request_id=target,
                choice=choice,
                answer=confirmation_text,
            )
        elif kind == "deletion_confirmation":
            deletion_kind = metadata.get("deletion_kind", "file")
            if choice != "once":
                answer = ""
            elif deletion_kind == "file":
                answer = confirmation_text or "yes"
            else:
                answer = confirmation_text
            result = DeletionConfirmationResult(
                request_id=target, answer=answer
            )
        elif kind == "run_approval":
            result = RunApprovalResult(
                request_id=target,
                answer="yes" if choice == "once" else "no",
            )
        elif kind == "undo_confirmation":
            result = UndoConfirmationResult(
                request_id=target,
                answer="yes" if choice == "once" else "no",
            )
        else:
            result = OperationApprovalResult(
                request_id=target,
                choice=choice,
                answer=confirmation_text,
            )
        status = "approved" if choice in ("once", "session") else "rejected"
        return _ApprovalResolution(
            result=result,
            choice=choice,
            status=status,
            message=message,
        )


def _state_field(state: Any, name: str, default: Any = None) -> Any:
    if isinstance(state, Mapping):
        return state.get(name, default)
    return getattr(state, name, default)


def _derive_resolution(raw: Any) -> tuple[str, str, str]:
    """Derive (choice, status, message) from an externally resolved result."""
    eof = bool(getattr(raw, "eof", False))
    cancelled = bool(getattr(raw, "cancelled", False))
    if eof or cancelled:
        return "reject", "cancelled", ""
    choice = str(getattr(raw, "choice", "") or "").strip().lower()
    answer = str(getattr(raw, "answer", "") or "").strip().lower()
    if choice not in APPROVAL_CHOICES:
        if answer in {"yes", "once", "approve", "approve_once"}:
            choice = "once"
        elif answer in {"always", "session", "allow_session"}:
            choice = "session"
        elif answer in {"no", "reject", "deny"}:
            choice = "reject"
        elif isinstance(raw, str) and raw.strip():
            text = raw.strip().lower()
            choice = (
                "once"
                if text in {"yes", "once"}
                else "session"
                if text in {"always", "session"}
                else "reject"
            )
        else:
            choice = "reject"
    status = "approved" if choice in ("once", "session") else "rejected"
    return choice, status, str(getattr(raw, "reason", "") or "")
