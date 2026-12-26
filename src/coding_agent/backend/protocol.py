"""Python mirror of the HashCode JSONL protocol, version 1 (TASK-010).

The authoritative schema is ``ui/src/protocol.ts`` (TASK-003). This module
mirrors the same envelope, payload, validation, correlation, and framing rules
in pure standard-library Python so the backend bridge can validate incoming
frontend commands and emit validation-checked backend events without importing
Rich or prompt_toolkit.

Public helpers deliberately use snake_case equivalents of the TypeScript
functions:

- ``validate_backend_event`` / ``validate_frontend_command`` / ``validate_payload``
- ``validate_sequence`` / ``validate_envelope``
- ``parse_protocol_line`` / ``decode_line`` and direction-specific decoders
- ``encode_line`` / ``encode_backend_event`` / ``encode_frontend_command``

Validation never raises for malformed input: it returns a
:class:`ValidationResult` with ``ok``, ``value``, ``error``, and ``issues``.
``encode_*`` raises :class:`ProtocolValidationError` for invalid frames.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Generic, Mapping, TypeVar

__all__ = [
    "APPROVAL_CHOICES",
    "APPROVAL_RESOLUTION_STATUSES",
    "AGENT_STATUSES",
    "BACKEND_EVENT_TYPES",
    "COMMAND_NAME_PATTERN",
    "DELETION_CHALLENGE_KINDS",
    "FRONTEND_COMMAND_TYPES",
    "MAX_SAFE_INTEGER",
    "PROTOCOL_VERSION",
    "ProtocolValidationError",
    "REQUIRED_RESPONSE_CORRELATION",
    "TOOL_OUTCOMES",
    "ValidationResult",
    "decode_backend_event_line",
    "decode_frontend_command_line",
    "decode_line",
    "encode_backend_event",
    "encode_frontend_command",
    "encode_line",
    "is_backend_event_type",
    "is_frontend_command_type",
    "parse_protocol_line",
    "validate_backend_event",
    "validate_envelope",
    "validate_frontend_command",
    "validate_payload",
    "validate_sequence",
]

PROTOCOL_VERSION = 1
MAX_SAFE_INTEGER = 9_007_199_254_740_991

APPROVAL_CHOICES = ("once", "session", "reject")
APPROVAL_RESOLUTION_STATUSES = ("approved", "rejected", "cancelled")
AGENT_STATUSES = (
    "idle",
    "thinking",
    "responding",
    "tool",
    "approval",
    "error",
    "cancelled",
)
TOOL_OUTCOMES = ("completed", "failed", "denied", "blocked", "cancelled")
DELETION_CHALLENGE_KINDS = ("file", "folder", "project")

BACKEND_EVENT_TYPES = (
    "hello",
    "user_message",
    "assistant_start",
    "assistant_delta",
    "assistant_end",
    "tool_start",
    "tool_update",
    "tool_end",
    "approval_required",
    "approval_resolved",
    "status",
    "session_updated",
    "session_list",
    "session_deleted",
    "theme_updated",
    "command_result",
    "error",
    "cancelled",
    "final_report",
    "shutdown_ack",
)

FRONTEND_COMMAND_TYPES = (
    "send_message",
    "approval_response",
    "cancel",
    "command",
    "list_sessions",
    "new_session",
    "resume_session",
    "delete_session",
    "shutdown",
)

_BACKEND_EVENT_TYPE_SET = frozenset(BACKEND_EVENT_TYPES)
_FRONTEND_COMMAND_TYPE_SET = frozenset(FRONTEND_COMMAND_TYPES)

REQUIRED_RESPONSE_CORRELATION = {
    "frontend": frozenset({"approval_response"}),
    "backend": frozenset(
        {"command_result", "session_list", "session_deleted", "shutdown_ack"}
    ),
}

COMMAND_NAME_PATTERN = re.compile(r"[a-z][a-z0-9_-]*")

T = TypeVar("T")


@dataclass(frozen=True)
class ValidationResult(Generic[T]):
    """Result of one protocol validation check (mirrors TypeScript result)."""

    ok: bool
    value: T | None = None
    error: str = ""
    issues: tuple[str, ...] = ()


class ProtocolValidationError(ValueError):
    """Raised by ``encode_*`` when a payload/envelope is invalid."""

    def __init__(self, message: str, issues: tuple[str, ...] | list[str] | None = None):
        super().__init__(message)
        self.issues: tuple[str, ...] = tuple(issues) if issues else (message,)


class _SchemaError(Exception):
    pass


def _ok(value: T) -> ValidationResult[T]:
    return ValidationResult(ok=True, value=value)


def _fail(issues: str | list[str]) -> ValidationResult[Any]:
    items = [issues] if isinstance(issues, str) else list(issues)
    return ValidationResult(ok=False, error="; ".join(items), issues=tuple(items))


def is_backend_event_type(value: object) -> bool:
    return isinstance(value, str) and value in _BACKEND_EVENT_TYPE_SET


def is_frontend_command_type(value: object) -> bool:
    return isinstance(value, str) and value in _FRONTEND_COMMAND_TYPE_SET


def _is_record(value: object) -> bool:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def _assert_schema(condition: object, message: str) -> None:
    if not condition:
        raise _SchemaError(message)


def _as_object(value: object, path: str) -> dict[str, Any]:
    _assert_schema(_is_record(value), f"{path} must be an object")
    return value  # type: ignore[return-value]


def _required_string(
    obj: Mapping[str, Any], key: str, *, allow_empty: bool = False
) -> str:
    value = obj.get(key)
    _assert_schema(isinstance(value, str), f"{key} must be a string")
    assert isinstance(value, str)
    if not allow_empty:
        _assert_schema(value.strip() != "", f"{key} must be a non-empty string")
    return value


def _optional_string(obj: Mapping[str, Any], key: str) -> str | None:
    if key not in obj:
        return None
    value = obj[key]
    _assert_schema(isinstance(value, str), f"{key} must be a string when present")
    return value


def _optional_non_empty_string(obj: Mapping[str, Any], key: str) -> str | None:
    if key not in obj:
        return None
    value = obj[key]
    _assert_schema(
        isinstance(value, str) and value.strip() != "",
        f"{key} must be a non-empty string when present",
    )
    return value


def _required_boolean(obj: Mapping[str, Any], key: str) -> bool:
    value = obj.get(key)
    _assert_schema(type(value) is bool, f"{key} must be a boolean")
    return value


def _optional_boolean(obj: Mapping[str, Any], key: str) -> bool | None:
    if key not in obj:
        return None
    return _required_boolean(obj, key)


def _optional_non_negative_integer(
    obj: Mapping[str, Any], key: str
) -> int | None:
    if key not in obj:
        return None
    value = obj[key]
    _assert_schema(
        type(value) is int and 0 <= value <= MAX_SAFE_INTEGER,
        f"{key} must be a non-negative safe integer when present",
    )
    return value


def _required_enum(
    obj: Mapping[str, Any], key: str, values: tuple[str, ...]
) -> str:
    value = obj.get(key)
    _assert_schema(isinstance(value, str), f"{key} must be a string")
    _assert_schema(
        value in values, f"{key} must be one of: {', '.join(values)}"
    )
    return value


def _optional_enum(
    obj: Mapping[str, Any], key: str, values: tuple[str, ...]
) -> str | None:
    if key not in obj:
        return None
    return _required_enum(obj, key, values)


def _non_empty_string_array(
    value: object, path: str, *, allow_empty: bool
) -> list[str]:
    _assert_schema(isinstance(value, list), f"{path} must be an array")
    assert isinstance(value, list)
    if not allow_empty:
        _assert_schema(len(value) > 0, f"{path} must not be empty")
    for index, item in enumerate(value):
        _assert_schema(
            isinstance(item, str) and item.strip() != "",
            f"{path}[{index}] must be a non-empty string",
        )
    return list(value)


def _validate_session_info(value: object, path: str) -> None:
    obj = _as_object(value, path)
    _required_string(obj, "id")
    _optional_boolean(obj, "active")
    _optional_string(obj, "cwd")
    _optional_string(obj, "title")
    _optional_string(obj, "updatedAt")
    _optional_non_negative_integer(obj, "messageCount")


def _validate_deletion_challenge(value: object, path: str) -> None:
    obj = _as_object(value, path)
    _required_enum(obj, "kind", DELETION_CHALLENGE_KINDS)
    _required_string(obj, "expectedText")
    _optional_string(obj, "prompt")


def _validate_choices(value: object) -> None:
    _assert_schema(isinstance(value, list), "choices must be an array")
    assert isinstance(value, list)
    _assert_schema(len(value) > 0, "choices must not be empty")
    for index, item in enumerate(value):
        _assert_schema(
            isinstance(item, str) and item in APPROVAL_CHOICES,
            f"choices[{index}] must be one of: {', '.join(APPROVAL_CHOICES)}",
        )


def _validate_command_name(obj: Mapping[str, Any], key: str = "name") -> str:
    name = _required_string(obj, key)
    _assert_schema(
        COMMAND_NAME_PATTERN.fullmatch(name) is not None,
        f"{key} must match {COMMAND_NAME_PATTERN.pattern}",
    )
    return name


def _validate_backend_fields(event_type: str, obj: Mapping[str, Any]) -> None:
    if event_type == "hello":
        _required_string(obj, "sessionId")
        _required_string(obj, "cwd")
        _required_string(obj, "model")
        _required_string(obj, "provider")
        _required_string(obj, "mode")
        _optional_non_empty_string(obj, "theme")
        if "themes" in obj:
            _non_empty_string_array(obj["themes"], "themes", allow_empty=False)
    elif event_type == "user_message":
        _required_string(obj, "id")
        _required_string(obj, "text")
    elif event_type in ("assistant_start", "assistant_end"):
        _required_string(obj, "id")
    elif event_type == "assistant_delta":
        _required_string(obj, "id")
        _required_string(obj, "text", allow_empty=True)
    elif event_type == "tool_start":
        _required_string(obj, "id")
        _required_string(obj, "name")
        _required_string(obj, "summary")
        _optional_string(obj, "target")
    elif event_type == "tool_update":
        _required_string(obj, "id")
        _required_string(obj, "summary")
    elif event_type == "tool_end":
        _required_string(obj, "id")
        _required_string(obj, "summary")
        _required_boolean(obj, "success")
        _optional_enum(obj, "outcome", TOOL_OUTCOMES)
    elif event_type == "approval_required":
        _required_string(obj, "id")
        _required_string(obj, "prompt")
        _validate_choices(obj.get("choices"))
        _optional_string(obj, "stage")
        _optional_string(obj, "tool")
        _optional_string(obj, "target")
        _optional_string(obj, "reason")
        _optional_string(obj, "preview")
        _optional_string(obj, "diff")
        if "deletionChallenge" in obj:
            _validate_deletion_challenge(
                obj["deletionChallenge"], "deletionChallenge"
            )
    elif event_type == "approval_resolved":
        _required_string(obj, "id")
        _required_enum(obj, "choice", APPROVAL_CHOICES)
        _required_enum(obj, "status", APPROVAL_RESOLUTION_STATUSES)
        _optional_string(obj, "message")
    elif event_type == "status":
        _required_enum(obj, "status", AGENT_STATUSES)
        _optional_string(obj, "detail")
    elif event_type == "session_updated":
        _required_string(obj, "sessionId")
    elif event_type == "session_list":
        sessions = obj.get("sessions")
        _assert_schema(isinstance(sessions, list), "sessions must be an array")
        assert isinstance(sessions, list)
        for index, session in enumerate(sessions):
            _validate_session_info(session, f"sessions[{index}]")
    elif event_type == "session_deleted":
        _required_string(obj, "sessionId")
        _optional_string(obj, "message")
    elif event_type == "theme_updated":
        _required_string(obj, "theme")
        if "themes" in obj:
            _non_empty_string_array(obj["themes"], "themes", allow_empty=False)
    elif event_type == "command_result":
        _validate_command_name(obj)
        _required_boolean(obj, "success")
        _optional_string(obj, "output")
        _optional_string(obj, "error")
        _optional_boolean(obj, "exit")
        _optional_boolean(obj, "clear")
    elif event_type == "error":
        _required_string(obj, "message")
        _optional_string(obj, "code")
        _optional_string(obj, "detail")
    elif event_type == "cancelled":
        _optional_string(obj, "reason")
    elif event_type == "final_report":
        _required_string(obj, "id")
        _required_string(obj, "summary")
        _optional_string(obj, "details")
        _required_boolean(obj, "success")
    elif event_type == "shutdown_ack":
        _optional_string(obj, "reason")


def _validate_frontend_fields(command_type: str, obj: Mapping[str, Any]) -> None:
    if command_type == "send_message":
        _required_string(obj, "text")
    elif command_type == "approval_response":
        _required_string(obj, "id")
        _required_enum(obj, "choice", APPROVAL_CHOICES)
        _optional_string(obj, "confirmation")
        _optional_string(obj, "reason")
    elif command_type == "cancel":
        _optional_string(obj, "reason")
    elif command_type == "command":
        _validate_command_name(obj)
        _optional_string(obj, "argument")
    elif command_type in ("list_sessions", "new_session"):
        pass
    elif command_type in ("resume_session", "delete_session"):
        _required_string(obj, "sessionId")
    elif command_type == "shutdown":
        _optional_string(obj, "reason")


def validate_backend_event(value: object) -> ValidationResult[dict[str, Any]]:
    try:
        obj = _as_object(value, "payload")
        event_type = _required_string(obj, "type")
        if not is_backend_event_type(event_type):
            return _fail(f"unknown backend event type '{event_type}'")
        _validate_backend_fields(event_type, obj)
        return _ok(value)  # type: ignore[arg-type]
    except _SchemaError as exc:
        return _fail(str(exc))


def validate_frontend_command(value: object) -> ValidationResult[dict[str, Any]]:
    try:
        obj = _as_object(value, "payload")
        command_type = _required_string(obj, "type")
        if not is_frontend_command_type(command_type):
            return _fail(f"unknown frontend command type '{command_type}'")
        _validate_frontend_fields(command_type, obj)
        return _ok(value)  # type: ignore[arg-type]
    except _SchemaError as exc:
        return _fail(str(exc))


def validate_payload(
    value: object, direction: str | None = None
) -> ValidationResult[dict[str, Any]]:
    if direction == "backend":
        return validate_backend_event(value)
    if direction == "frontend":
        return validate_frontend_command(value)
    if not _is_record(value) or not isinstance(
        value.get("type") if isinstance(value, dict) else None, str
    ):
        return _fail("payload must be an object with a string type")
    assert isinstance(value, dict)
    payload_type = value["type"]
    if is_backend_event_type(payload_type):
        return validate_backend_event(value)
    if is_frontend_command_type(payload_type):
        return validate_frontend_command(value)
    return _fail(f"unknown payload type '{payload_type}'")


def validate_sequence(
    sequence: object, last_sequence: int | None = None
) -> ValidationResult[int]:
    if type(sequence) is not int or not (0 <= sequence <= MAX_SAFE_INTEGER):
        return _fail("sequence must be a non-negative safe integer")
    assert isinstance(sequence, int)
    if last_sequence is not None and sequence <= last_sequence:
        return _fail("sequence must be strictly greater than the previous sequence")
    return _ok(sequence)


def validate_envelope(
    value: object,
    *,
    direction: str | None = None,
    last_sequence: int | None = None,
) -> ValidationResult[dict[str, Any]]:
    try:
        obj = _as_object(value, "envelope")
        version = obj.get("version")
        _assert_schema(
            type(version) is int and version == PROTOCOL_VERSION,
            f"unsupported protocol version (expected {PROTOCOL_VERSION})",
        )
        sequence_result = validate_sequence(obj.get("sequence"), last_sequence)
        if not sequence_result.ok:
            return _fail(list(sequence_result.issues))
        message_id = _required_string(obj, "messageId")
        correlation_id = _optional_non_empty_string(obj, "correlationId")
        _assert_schema("payload" in obj, "payload is required")

        payload_result = validate_payload(obj["payload"], direction)
        if not payload_result.ok:
            return _fail(list(payload_result.issues))
        payload = payload_result.value
        assert isinstance(payload, dict)
        actual_direction = direction
        if actual_direction is None:
            actual_direction = (
                "backend"
                if is_backend_event_type(payload.get("type"))
                else "frontend"
            )
        if (
            payload["type"] in REQUIRED_RESPONSE_CORRELATION[actual_direction]
            and correlation_id is None
        ):
            _assert_schema(
                False,
                f"correlationId is required for {actual_direction} {payload['type']}",
            )

        envelope: dict[str, Any] = {
            "version": PROTOCOL_VERSION,
            "sequence": sequence_result.value,
            "messageId": message_id,
        }
        if correlation_id is not None:
            envelope["correlationId"] = correlation_id
        envelope["payload"] = payload
        return _ok(envelope)
    except _SchemaError as exc:
        return _fail(str(exc))


def _reject_json_constant(constant: str) -> object:
    raise ValueError(f"invalid JSON constant {constant}")


def parse_protocol_line(
    line: object,
    *,
    direction: str | None = None,
    last_sequence: int | None = None,
) -> ValidationResult[dict[str, Any]]:
    if not isinstance(line, str):
        return _fail("line must be a string")
    text = line.strip()
    if not text:
        return _fail("empty protocol line")
    try:
        raw = json.loads(text, parse_constant=_reject_json_constant)
    except (ValueError, json.JSONDecodeError, RecursionError):
        return _fail("malformed JSON")
    return validate_envelope(
        raw, direction=direction, last_sequence=last_sequence
    )


def decode_line(
    line: object,
    *,
    direction: str | None = None,
    last_sequence: int | None = None,
) -> dict[str, Any] | None:
    result = parse_protocol_line(
        line, direction=direction, last_sequence=last_sequence
    )
    return result.value if result.ok else None


def decode_backend_event_line(
    line: object, *, last_sequence: int | None = None
) -> dict[str, Any] | None:
    return decode_line(
        line, direction="backend", last_sequence=last_sequence
    )


def decode_frontend_command_line(
    line: object, *, last_sequence: int | None = None
) -> dict[str, Any] | None:
    return decode_line(line, direction="frontend", last_sequence=last_sequence)


def encode_line(
    sequence: int,
    payload: Mapping[str, Any],
    *,
    message_id: str | None = None,
    correlation_id: str | None = None,
) -> str:
    payload_type = (
        payload.get("type")
        if isinstance(payload, dict) and isinstance(payload.get("type"), str)
        else "unknown"
    )
    if is_backend_event_type(payload_type):
        direction = "backend"
    elif is_frontend_command_type(payload_type):
        direction = "frontend"
    else:
        validation = validate_payload(payload)
        if not validation.ok:
            raise ProtocolValidationError(validation.error, validation.issues)
        raise ProtocolValidationError("unknown payload type")

    resolved_message_id = (
        message_id
        if message_id is not None
        else f"msg-{sequence}-{payload_type}"
    )
    envelope: dict[str, Any] = {
        "version": PROTOCOL_VERSION,
        "sequence": sequence,
        "messageId": resolved_message_id,
    }
    if correlation_id is not None:
        envelope["correlationId"] = correlation_id
    envelope["payload"] = payload
    result = validate_envelope(envelope, direction=direction)
    if not result.ok:
        raise ProtocolValidationError(result.error, result.issues)
    try:
        text = json.dumps(
            result.value,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError, RecursionError) as exc:
        raise ProtocolValidationError(
            f"payload is not JSON serializable: {exc}"
        ) from exc
    return f"{text}\n"


def encode_backend_event(
    sequence: int,
    payload: Mapping[str, Any],
    *,
    message_id: str | None = None,
    correlation_id: str | None = None,
) -> str:
    return encode_line(
        sequence,
        payload,
        message_id=message_id,
        correlation_id=correlation_id,
    )


def encode_frontend_command(
    sequence: int,
    payload: Mapping[str, Any],
    *,
    message_id: str | None = None,
    correlation_id: str | None = None,
) -> str:
    return encode_line(
        sequence,
        payload,
        message_id=message_id,
        correlation_id=correlation_id,
    )
