"""Validated, permission-gated tool execution for the dynamic agent loop."""

from __future__ import annotations

import difflib
import json
import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..config import TOOL_TIMEOUT_SECONDS
from ..events import emit_debug, emit_event
from ..modes import (
    mode_allows_tool,
    mode_offers_tool,
    mode_tool_names,
    normalize_mode,
)
from ..permissions import (
    ALLOW,
    ASK,
    DENY,
    ApprovalRequest,
    PermissionDecision,
    PermissionPolicy,
    derive_deletion_stage,
)
from ..tool_calls import normalize_raw_arguments, parse_tool_arguments
from ..tools import edit_ops, git_ops
from ..tools.path_utils import resolve_project_path
from ..tools.text_io import normalize_newlines, read_text_file
from ..tools.registry import (
    ToolRegistry,
    ToolSpec,
    normalize_tool_result,
    tool_error_result,
    truncate_tool_result,
    validate_tool_arguments,
)
from .evidence import CACHEABLE_TOOLS
from .lifecycle import (
    AGENT_STATUS_APPROVAL,
    TOOL_OUTCOME_CANCELLED,
    TOOL_OUTCOME_FAILED,
    emit_agent_status,
    emit_tool_end,
    emit_tool_start,
    emit_tool_update,
    outcome_from_envelope,
    resolve_presenter,
    summarize_tool_call,
)
from .session import AgentSession

_DELETE_TOOLS = {"delete_file", "delete_path", "delete_directory"}
_WRITE_TOOLS = {
    "create_file",
    "replace_text",
    "replace_lines",
    "insert_lines",
    "git_restore",
}
_MUTATING_TOOLS = _WRITE_TOOLS | _DELETE_TOOLS
_GIT_INSPECTION_TOOLS = {"git_status", "git_diff"}

# Kept as an internal alias so existing call sites stay readable; the canonical
# result envelope helpers now live in the centralized tool registry.
_error_envelope = tool_error_result


def serialize_tool_envelope(envelope: dict[str, Any], max_chars: int) -> str:
    """Serialize one tool envelope within the cap without slicing JSON."""
    if max_chars <= 0:
        return json.dumps(envelope, default=str)
    bounded = truncate_tool_result(envelope, max_chars)
    serialized = json.dumps(bounded, default=str)
    if len(serialized) <= max_chars:
        return serialized
    # Defensive retry for an already-truncated envelope: shrink again until the
    # exact serialized JSON fits. The truncator retains structured status and
    # marker fields even at tiny caps.
    for limit in (max_chars // 2, max(2, max_chars // 4), 2):
        if limit <= 0:
            break
        retry = truncate_tool_result(bounded, limit)
        serialized = json.dumps(retry, default=str)
        if len(serialized) <= max_chars:
            return serialized
    return serialized if len(serialized) <= max_chars else "{}"


@dataclass
class ToolCall:
    """One tool call proposed by the LLM."""

    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    raw_arguments: str = ""
    parse_error: str | None = None
    validation_errors: list[str] = field(default_factory=list)


def parse_tool_call(raw_call: dict[str, Any], index: int = 0) -> ToolCall:
    """Convert a normalized LLM tool-call dict into a :class:`ToolCall`.

    Accepts both the normalized client shape (parsed ``arguments`` plus optional
    ``raw_arguments``/``parse_error``/``validation_errors`` metadata) and raw
    test/legacy replies where ``arguments`` is a JSON string.
    """
    call_id = str(raw_call.get("id") or f"call_{index}")
    name = str(raw_call.get("name") or "")
    raw_value = raw_call.get("arguments", "{}")
    arguments, parse_error = parse_tool_arguments(raw_value)

    raw_arguments = raw_call.get("raw_arguments")
    if not isinstance(raw_arguments, str):
        raw_arguments = raw_value
    normalized_raw = normalize_raw_arguments(raw_arguments)

    client_parse_error = raw_call.get("parse_error")
    if client_parse_error:
        parse_error = str(client_parse_error)

    raw_validation_errors = raw_call.get("validation_errors") or []
    if isinstance(raw_validation_errors, (list, tuple)):
        validation_errors = [str(error) for error in raw_validation_errors]
    else:
        validation_errors = [str(raw_validation_errors)]

    return ToolCall(
        id=call_id,
        name=name,
        arguments=arguments,
        raw_arguments=normalized_raw,
        parse_error=parse_error,
        validation_errors=validation_errors,
    )


def _effective_arguments(
    spec: ToolSpec, arguments: dict[str, Any], project_dir: str
) -> dict[str, Any]:
    """Add safe defaults the runtime owns (e.g. command working directory)."""
    effective = dict(arguments)
    if spec.name in {"run_command", "run_tests"}:
        if not effective.get("working_directory"):
            effective["working_directory"] = project_dir
    return effective


def _permission_error_type(rule: str) -> str:
    return {
        "project_boundary": "outside_project",
        "secret_file": "secret_file",
        "protected_path": "protected_path",
        "dangerous_command": "dangerous_command",
        "readonly_mode": "permission_denied",
        "rule_override": "permission_denied",
        "session_approval": "permission_denied",
        "user_rejected": "user_rejected",
        "agent_mode": "mode_restricted",
    }.get(rule, "permission_denied")


def _permission_denial(
    call: ToolCall,
    decision: PermissionDecision,
    *,
    approved: bool | None = None,
    stage: str | None = None,
    error_type: str | None = None,
) -> dict[str, Any]:
    """Return a structured denial envelope the model can reason about."""
    extra: dict[str, Any] = {
        "denied": True,
        "permission": decision.decision,
        "decision": decision.decision,
        "reason": decision.reason,
        "rule": decision.rule,
        "error_type": error_type or _permission_error_type(decision.rule),
        "approval_required": decision.decision == ASK,
        "risk": decision.risk,
    }
    if decision.target:
        extra["target"] = decision.target
    if approved is not None:
        extra["approved"] = approved
    if stage:
        extra["stage"] = stage
    return _error_envelope(call.name, decision.reason, **extra)


def _mode_denial(
    call: ToolCall,
    spec: ToolSpec,
    policy: PermissionPolicy,
    session: AgentSession,
    *,
    mode_name: str,
    reason: str,
    project_dir: str,
    arguments: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Record and return a structured agent-mode denial without dispatching."""
    active_arguments = arguments if isinstance(arguments, dict) else call.arguments
    decision = PermissionDecision(
        decision=DENY,
        reason=reason,
        rule="agent_mode",
        tool=call.name,
        risk=spec.risk,
        target=str(
            active_arguments.get("path")
            or active_arguments.get("working_directory")
            or active_arguments.get("command")
            or project_dir
        ),
    )
    session.record_denial(f"{call.name}: denied by agent mode '{mode_name}'")
    emit_event(
        "permission_decision",
        tool=call.name,
        risk=spec.risk,
        decision=DENY,
        rule="agent_mode",
        reason=reason,
        mode=policy.mode,
        agent_mode=mode_name,
        step=session.step,
    )
    emit_event(
        "tool_result",
        tool=call.name,
        success=False,
        denied=True,
        rule="agent_mode",
        step=session.step,
    )
    return _permission_denial(call, decision)


def _dispatch_with_timeout(
    registry: ToolRegistry,
    spec: ToolSpec,
    arguments: dict[str, Any],
    project_dir: str,
    timeout: int,
) -> dict[str, Any]:
    """Run one tool and return its normalized registry envelope.

    Side-effecting tools are never abandoned mid-write: their handlers (and
    command tools) enforce their own timeouts. Read-only work can safely run in
    a worker thread that is abandoned on timeout.
    """
    if not spec.read_only or timeout <= 0:
        return registry.execute(spec.name, arguments, base=project_dir)

    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(registry.execute, spec.name, arguments, base=project_dir)
    try:
        return future.result(timeout=timeout)
    except TimeoutError:
        return _error_envelope(
            spec.name,
            f"Tool '{spec.name}' timed out after {timeout} seconds.",
            error_type="timeout",
        )
    except Exception as exc:  # noqa: BLE001 - runtime stays alive
        return _error_envelope(
            spec.name,
            f"Tool '{spec.name}' failed: {exc}",
            error_type="execution_error",
        )
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def _approval_context(
    spec: ToolSpec, arguments: dict[str, Any], project_dir: str
) -> tuple[dict[str, Any] | None, str]:
    """Build optional deletion preview and diff text for an approval prompt."""
    if spec.name in _DELETE_TOOLS:
        path = str(arguments.get("path", "")).strip()
        if path:
            preview = edit_ops.preview_delete(path, base=project_dir)
            if not preview.get("success"):
                return {
                    "_error": preview.get("error", "Deletion preview unavailable.")
                }, ""
            return preview, ""
        return None, ""

    try:
        if spec.name == "replace_text":
            path = str(arguments.get("path", "")).strip()
            old_text = str(arguments.get("old_text", ""))
            new_text = str(arguments.get("new_text", ""))
            target, error = resolve_project_path(path, project_dir)
            if error or target is None:
                return {"_error": error or "Invalid target path."}, ""
            if target.is_file():
                original = read_text_file(target).text
                proposed = original.replace(
                    normalize_newlines(old_text), normalize_newlines(new_text)
                )
                result = edit_ops.get_file_diff(path, proposed, base=project_dir)
                return None, str(result.get("diff") or "")

        if spec.name == "replace_lines":
            path = str(arguments.get("path", "")).strip()
            target, error = resolve_project_path(path, project_dir)
            if error or target is None:
                return {"_error": error or "Invalid target path."}, ""
            if target.is_file():
                original = read_text_file(target).text
                lines = original.splitlines(keepends=True)
                start = max(1, int(arguments.get("start_line", 1)))
                end = min(len(lines), int(arguments.get("end_line", len(lines))))
                if start <= end:
                    replacement = normalize_newlines(
                        str(arguments.get("new_content", ""))
                    ).splitlines(keepends=True)
                    if replacement and not replacement[-1].endswith("\n"):
                        replacement[-1] += "\n"
                    proposed = "".join(lines[: start - 1] + replacement + lines[end:])
                    result = edit_ops.get_file_diff(path, proposed, base=project_dir)
                    return None, str(result.get("diff") or "")

        if spec.name == "insert_lines":
            path = str(arguments.get("path", "")).strip()
            target, error = resolve_project_path(path, project_dir)
            if error or target is None:
                return {"_error": error or "Invalid target path."}, ""
            if target.is_file():
                original = read_text_file(target).text
                lines = original.splitlines(keepends=True)
                insert_at = max(
                    1, min(int(arguments.get("line_number", 1)), len(lines) + 1)
                )
                insertion = normalize_newlines(
                    str(arguments.get("content", ""))
                ).splitlines(keepends=True)
                if insertion and not insertion[-1].endswith("\n"):
                    insertion[-1] += "\n"
                proposed = "".join(
                    lines[: insert_at - 1] + insertion + lines[insert_at - 1 :]
                )
                result = edit_ops.get_file_diff(path, proposed, base=project_dir)
                return None, str(result.get("diff") or "")

        if spec.name == "create_file":
            path = str(arguments.get("path", "")).strip()
            content = normalize_newlines(str(arguments.get("content", "")))
            if path:
                target, error = resolve_project_path(path, project_dir)
                if error or target is None:
                    return {"_error": error or "Invalid target path."}, ""
                original = read_text_file(target).text if target.is_file() else ""
                diff = difflib.unified_diff(
                    original.splitlines(keepends=True),
                    content.splitlines(keepends=True),
                    fromfile=f"a/{path}",
                    tofile=f"b/{path}",
                    lineterm="",
                )
                return None, "".join(diff)

        if spec.name == "git_restore":
            path = str(arguments.get("path", "")).strip()
            target, error = resolve_project_path(
                path, project_dir, follow_symlinks=False
            )
            if error or target is None:
                return {"_error": error or "Invalid restore target."}, ""
            base_root = Path(project_dir).expanduser().resolve()
            if target == base_root:
                return {
                    "_error": "Refusing to restore the whole project with git_restore."
                }, ""
            try:
                relative = target.relative_to(base_root).as_posix()
            except ValueError:
                return {"_error": "Restore target is outside the project."}, ""
            status = git_ops.git_status(project_dir)
            if not status.get("success"):
                return {
                    "_error": status.get("error")
                    or "Git status is unavailable for git_restore."
                }, ""
            diff_result = git_ops.git_diff(project_dir, path=relative)
            diff = (
                str(diff_result.get("diff") or "") if diff_result.get("success") else ""
            )
            if not diff:
                matching = [
                    line
                    for line in status.get("changes", [])
                    if line[3:].strip() == relative
                ]
                status_note = matching[0] if matching else "No working-tree changes."
                diff = (
                    f"Git restore target: {relative}\n"
                    f"Status: {status_note}\n"
                    "Restoring resets this file to the Git index content."
                )
            return None, diff
    except Exception:  # noqa: BLE001 - preview is best-effort
        return None, ""
    return None, ""


_READ_TOOLS = {
    "read_file",
    "read_file_lines",
    "search_in_file",
    "find_function_or_class",
    "get_file_diff",
}


def _record_side_effect(
    session: AgentSession,
    call: ToolCall,
    raw: Any,
) -> bool:
    """Track files inspected/modified/deleted by successful tool calls.

    Returns True when a filesystem side effect was actually applied so the
    session can advance its workspace version.
    """
    if not isinstance(raw, dict):
        return False
    if "success" in raw:
        if not raw.get("success"):
            return False
    elif raw.get("error"):
        return False
    path = str(call.arguments.get("path", "")).strip()
    if not path:
        return False
    if call.name in _READ_TOOLS:
        session.record_inspected_file(path)
        return False
    if call.name == "git_restore":
        if raw.get("already_clean"):
            return False
        if raw.get("method") == "removed_agent_created_untracked_file":
            if raw.get("success"):
                session.record_deleted_path(path)
        else:
            session.record_modified_file(path)
        return True
    if call.name in _WRITE_TOOLS and not raw.get("already_present"):
        session.record_modified_file(path)
        return True
    if call.name in _DELETE_TOOLS:
        session.record_deleted_path(path)
        return True
    return False


def _invalidate_evidence_after_command(
    session: AgentSession, call: ToolCall
) -> None:
    """Conservatively reset cached evidence after any command/test execution."""
    if call.name not in {"run_command", "run_tests"}:
        return
    session.evidence_store.invalidate_all()
    emit_event(
        "evidence_cache",
        tool=call.name,
        outcome="invalidate",
        scope="all",
        generation=session.evidence_store.generation,
        step=session.step,
    )


def execute_tool_call(
    call: ToolCall,
    *,
    registry: ToolRegistry,
    policy: PermissionPolicy,
    project_dir: str,
    session: AgentSession,
    timeout: int = TOOL_TIMEOUT_SECONDS,
    presenter: Any = None,
) -> dict[str, Any]:
    """Validate, authorize, execute, and normalize one tool call.

    The observable tool lifecycle (start/end with the stable ``call.id``
    and a bounded, content-free summary/target) is reported through the
    presentation layer as it happens. Lifecycle emission is strictly
    additive: it never alters validation, permission, approval, or
    execution behavior and never writes to the ``events.jsonl`` audit
    log. ``presenter`` may be passed explicitly (used by
    ``execute_tool_calls`` so parallel worker threads share the calling
    thread's presenter); without it the active context presenter is used.
    """
    lifecycle_presenter = resolve_presenter(presenter)
    summary, target = summarize_tool_call(call.name, call.arguments)
    emit_tool_start(lifecycle_presenter, call.id, call.name, summary, target)
    started_at = time.perf_counter()
    try:
        envelope = _execute_tool_call_core(
            call,
            registry=registry,
            policy=policy,
            project_dir=project_dir,
            session=session,
            timeout=timeout,
            presenter=lifecycle_presenter,
        )
    except BaseException as exc:  # noqa: BLE001 - end event precedes propagation
        outcome = (
            TOOL_OUTCOME_CANCELLED
            if isinstance(exc, KeyboardInterrupt)
            else TOOL_OUTCOME_FAILED
        )
        emit_tool_end(
            lifecycle_presenter,
            call.id,
            call.name,
            summary=summary,
            target=target,
            outcome=outcome,
            success=False,
            duration_ms=int((time.perf_counter() - started_at) * 1000),
        )
        raise
    success, outcome = outcome_from_envelope(envelope)
    emit_tool_end(
        lifecycle_presenter,
        call.id,
        call.name,
        summary=summary,
        target=target,
        outcome=outcome,
        success=success,
        duration_ms=int((time.perf_counter() - started_at) * 1000),
    )
    return envelope


def _execute_tool_call_core(
    call: ToolCall,
    *,
    registry: ToolRegistry,
    policy: PermissionPolicy,
    project_dir: str,
    session: AgentSession,
    timeout: int = TOOL_TIMEOUT_SECONDS,
    presenter: Any = None,
) -> dict[str, Any]:
    """Validate, authorize, and execute one tool call (lifecycle wrapper owns UI events)."""
    emit_event(
        "tool_call",
        tool=call.name,
        argument_keys=sorted(call.arguments.keys()),
        step=session.step,
    )

    if call.parse_error:
        emit_event("tool_call_invalid", tool=call.name, reason=call.parse_error)
        return _error_envelope(
            call.name, call.parse_error, error_type="malformed_arguments"
        )

    spec = registry.get(call.name)
    if spec is None:
        error = f"Unknown tool: {call.name}"
        emit_event("tool_call_invalid", tool=call.name, reason=error)
        return _error_envelope(call.name, error, error_type="unknown_tool")

    emit_event(
        "tool_selected",
        tool=call.name,
        category=spec.category,
        permission=spec.permission,
        risk=spec.risk,
        read_only=spec.read_only,
        argument_keys=sorted(call.arguments.keys()),
        step=session.step,
    )
    emit_debug(
        "tool_decision_inputs",
        tool=call.name,
        category=spec.category,
        permission=spec.permission,
        risk=spec.risk,
        read_only=spec.read_only,
        argument_keys=sorted(call.arguments.keys()),
        project_dir=project_dir,
        agent_mode=session.agent_mode,
        permission_mode=policy.mode,
    )

    # Explicit runtime offered-set enforcement happens before schema
    # validation or permission evaluation. The LLM client still validates
    # provider tool names first; this protects direct/future callers and
    # prevents bypassing the mode policy through a different permission mode.
    policy_mode = normalize_mode(getattr(policy, "agent_mode", "build"))
    session_mode = normalize_mode(session.agent_mode)
    mode_offered, mode_reason = mode_offers_tool(policy_mode, call.name)
    denial_mode = policy_mode
    if mode_offered and session_mode != policy_mode:
        offered_by_session, session_reason = mode_offers_tool(
            session_mode, call.name
        )
        if not offered_by_session:
            mode_offered, mode_reason, denial_mode = (
                False,
                session_reason,
                session_mode,
            )
    if not mode_offered:
        return _mode_denial(
            call,
            spec,
            policy,
            session,
            mode_name=denial_mode,
            reason=mode_reason,
            project_dir=project_dir,
        )

    if call.validation_errors:
        errors = call.validation_errors
        error = f"Invalid arguments for {call.name}: " + "; ".join(errors)
        emit_event(
            "tool_call_invalid",
            tool=call.name,
            errors=errors,
            step=session.step,
        )
        return _error_envelope(
            call.name,
            error,
            invalid_arguments=errors,
            error_type="invalid_arguments",
        )

    effective_arguments = _effective_arguments(spec, call.arguments, project_dir)
    errors = validate_tool_arguments(spec, effective_arguments)
    if errors:
        error = f"Invalid arguments for {call.name}: " + "; ".join(errors)
        emit_event(
            "tool_call_invalid",
            tool=call.name,
            errors=errors,
            step=session.step,
        )
        return _error_envelope(
            call.name,
            error,
            invalid_arguments=errors,
            error_type="invalid_arguments",
        )

    emit_event(
        "arguments_validated",
        tool=call.name,
        valid=True,
        argument_keys=sorted(effective_arguments.keys()),
        step=session.step,
    )

    # Agent-mode enforcement happens in the runtime as well as in the
    # permission engine so a read-only mode cannot be bypassed by permission
    # overrides, session allowlists, or a policy created with a different mode.
    command = str(effective_arguments.get("command", "") or "")
    command_is_safe = bool(command) and policy.rules.safe_validation(command)
    mode_name = policy_mode
    mode_allowed, mode_reason = mode_allows_tool(
        policy_mode,
        call.name,
        permission=spec.permission,
        arguments=effective_arguments,
        command_is_safe=command_is_safe,
    )
    if mode_allowed and session_mode != policy_mode:
        allowed_by_session, session_reason = mode_allows_tool(
            session_mode,
            call.name,
            permission=spec.permission,
            arguments=effective_arguments,
            command_is_safe=command_is_safe,
        )
        if not allowed_by_session:
            mode_allowed, mode_reason, mode_name = (
                False,
                session_reason,
                session_mode,
            )
    if not mode_allowed:
        return _mode_denial(
            call,
            spec,
            policy,
            session,
            mode_name=mode_name,
            reason=mode_reason,
            project_dir=project_dir,
            arguments=effective_arguments,
        )

    permission = policy.evaluate(
        spec.name,
        spec.permission,
        effective_arguments,
        project_dir=project_dir,
        approval_stage=spec.approval_stage,
        description=spec.description,
    )
    emit_event(
        "permission_decision",
        tool=call.name,
        risk=spec.risk,
        decision=permission.decision,
        rule=permission.rule,
        reason=permission.reason,
        mode=policy.mode,
        agent_mode=mode_name,
        step=session.step,
    )
    emit_debug(
        "permission_outcome",
        tool=call.name,
        decision=permission.decision,
        rule=permission.rule,
        reason=permission.reason,
        approval_required=permission.decision == ASK,
        agent_mode=mode_name,
    )

    if permission.decision == DENY:
        if permission.rule == "project_boundary":
            session.record_denial(f"{call.name}: outside project boundary")
        elif permission.rule in {"readonly_mode", "rule_override"}:
            session.record_denial(f"{call.name}: denied")
        else:
            session.record_denial(f"{call.name}: {permission.reason}")
        emit_event(
            "tool_result",
            tool=call.name,
            success=False,
            denied=True,
            rule=permission.rule,
            step=session.step,
        )
        return _permission_denial(call, permission)

    # Before modifying files in a Git repository, require that existing user
    # changes have been inspected. A clean repository is marked inspected
    # automatically; a dirty one requires git_status/git_diff first.
    if spec.name in _MUTATING_TOOLS and not session.git_inspected:
        snapshot = git_ops.git_status(project_dir)
        if snapshot.get("success"):
            summary = str(snapshot.get("summary") or "")
            session.git_status_summary = summary
            if snapshot.get("clean"):
                session.mark_git_inspected()
            else:
                error = (
                    "Existing user changes were detected in Git. Inspect them "
                    "with git_status and git_diff before modifying files so "
                    "unrelated work is preserved."
                )
                session.record_denial(f"{call.name}: git inspection required")
                emit_event(
                    "permission_decision",
                    tool=call.name,
                    risk=spec.risk,
                    decision=DENY,
                    rule="git_inspection_required",
                    reason=error,
                    step=session.step,
                )
                emit_event(
                    "tool_result",
                    tool=call.name,
                    success=False,
                    denied=True,
                    rule="git_inspection_required",
                    step=session.step,
                )
                return _error_envelope(
                    call.name,
                    error,
                    denied=True,
                    rule="git_inspection_required",
                    error_type="git_inspection_required",
                    git_status=summary,
                    error_message=error,
                )

    if permission.decision == ASK:
        emit_tool_update(presenter, call.id, "approval required")
        emit_agent_status(presenter, AGENT_STATUS_APPROVAL, call.name)
        preview, diff = _approval_context(spec, effective_arguments, project_dir)
        if preview and preview.get("_error"):
            error = str(preview.get("_error"))
            session.record_denial(f"{call.name}: {error}")
            failed = PermissionDecision(
                decision=DENY,
                reason=error,
                rule="approval_preview_failed",
                tool=call.name,
                risk=spec.risk,
                target=str(effective_arguments.get("path", "")),
            )
            return _permission_denial(
                call,
                failed,
                approved=False,
                error_type="permission_denied",
            )
        if spec.name in _DELETE_TOOLS or spec.approval_stage in {
            "delete_file",
            "delete_folder",
            "delete_project",
        }:
            stage = derive_deletion_stage(
                preview,
                spec.approval_stage
                or ("delete_file" if spec.name == "delete_file" else "delete_folder"),
            )
        else:
            stage = spec.approval_stage or spec.name
        path_label = str(
            effective_arguments.get("path")
            or effective_arguments.get("working_directory")
            or project_dir
        )
        request = ApprovalRequest(
            stage=stage,
            tool_name=call.name,
            operation=call.name,
            description=spec.description,
            target=path_label,
            arguments=effective_arguments,
            reason=permission.reason,
            preview=preview if preview and not preview.get("_error") else None,
            project_dir=project_dir,
            diff=diff,
            risk=spec.risk,
            decision=ASK,
        )
        outcome = policy.confirm_approval(request)
        emit_event(
            "approval_result",
            tool=call.name,
            stage=stage,
            approved=outcome.approved,
            scope=outcome.scope,
            step=session.step,
        )
        if not outcome.approved:
            rejection = PermissionDecision(
                decision=DENY,
                reason=f"User rejected tool call: {call.name}",
                rule="user_rejected",
                tool=call.name,
                risk=spec.risk,
                target=path_label,
            )
            session.record_denial(f"{call.name}: rejected by user")
            emit_event(
                "tool_result",
                tool=call.name,
                success=False,
                denied=True,
                rule="user_rejected",
                step=session.step,
            )
            return _permission_denial(
                call,
                rejection,
                approved=False,
                stage=stage,
                error_type="user_rejected",
            )

    # Read-through evidence cache: return a cached result without re-dispatching
    # the handler when the target fingerprint is unchanged. Permission has
    # already been evaluated (ALLOW or approved ASK), so cached content never
    # crosses a denial boundary. Cache events are content-free (tool/outcome).
    cached = None
    if call.name in CACHEABLE_TOOLS:
        cached = session.evidence_store.lookup(
            call.name, effective_arguments, project_dir
        )
        emit_event(
            "evidence_cache",
            tool=call.name,
            outcome="hit" if cached is not None else "miss",
            step=session.step,
        )
    if cached is not None:
        if call.name in _GIT_INSPECTION_TOOLS:
            session.mark_git_inspected()
        _record_side_effect(session, call, cached.get("result"))
        emit_event(
            "tool_result",
            tool=call.name,
            success=True,
            cache_hit=True,
            rule="cache_hit",
            step=session.step,
        )
        return truncate_tool_result(cached, session.max_output_chars)

    started = time.perf_counter()
    try:
        journal_context = (
            session.change_journal.active() if not spec.read_only else nullcontext()
        )
        with journal_context:
            envelope = _dispatch_with_timeout(
                registry, spec, effective_arguments, project_dir, timeout
            )
    except Exception as exc:  # noqa: BLE001 - tool failures never crash the loop
        duration_ms = int((time.perf_counter() - started) * 1000)
        error = f"Tool '{call.name}' failed: {exc}"
        # A timed-out or failed command may still have changed files on disk.
        _invalidate_evidence_after_command(session, call)
        emit_event(
            "tool_result",
            tool=call.name,
            success=False,
            error=error[:500],
            duration_ms=duration_ms,
            step=session.step,
        )
        return _error_envelope(call.name, error, duration_ms=duration_ms)

    duration_ms = envelope.get("duration_ms")
    if duration_ms is None:
        duration_ms = int((time.perf_counter() - started) * 1000)
    emit_event(
        "tool_execution",
        tool=call.name,
        duration_ms=duration_ms,
        step=session.step,
    )
    emit_event(
        "tool_result",
        tool=call.name,
        success=bool(envelope.get("success")),
        error=(envelope.get("error") or "")[:500] or None,
        duration_ms=duration_ms,
        step=session.step,
    )
    if envelope.get("success"):
        if call.name in _GIT_INSPECTION_TOOLS:
            session.mark_git_inspected()
        progressed = _record_side_effect(session, call, envelope.get("result"))
        if progressed or call.name in {"run_command", "run_tests"}:
            session.workspace_revision += 1
        # Cache successful read-only results for read-through reuse and expose a
        # non-sensitive evidence reference for later summaries/continuation.
        # Store the result bounded to the evidence entry cap (independent of a
        # tighter model-facing cap) so large read results still resolve.
        if call.name in CACHEABLE_TOOLS:
            store_envelope = truncate_tool_result(
                envelope,
                max(1, int(session.evidence_store.max_entry_chars)),
            )
        else:
            store_envelope = envelope
        evidence_ref = session.evidence_store.store(
            call.name, effective_arguments, project_dir, store_envelope
        )
        if evidence_ref:
            envelope = dict(envelope)
            envelope["evidence_ref"] = evidence_ref
            version = session.evidence_store.version_for(evidence_ref)
            if version:
                envelope["evidence_version"] = version
        # Invalidate cached evidence affected by mutations. Path-scoped
        # invalidation keeps unrelated reads valid; command execution is
        # conservatively treated as a full reset below regardless of success.
        if call.name in _MUTATING_TOOLS:
            path = str(effective_arguments.get("path", "")).strip()
            if path:
                session.evidence_store.invalidate_path(path, project_dir)
                emit_event(
                    "evidence_cache",
                    tool=call.name,
                    outcome="invalidate",
                    scope="path",
                    step=session.step,
                )
    _invalidate_evidence_after_command(session, call)
    return truncate_tool_result(envelope, session.max_output_chars)


_MAX_PARALLEL_READ_WORKERS = 4


def _parallel_safe_read(
    call: ToolCall,
    *,
    registry: ToolRegistry,
    policy: PermissionPolicy,
    project_dir: str,
    session: AgentSession,
) -> bool:
    """Return whether one call may join a parallel read-only segment.

    The pre-evaluation is side-effect free with respect to approvals: it only
    inspects registry metadata and classifies the call. Approval prompts and
    denial/approval recording happen later when a barrier call executes.
    """
    if call.parse_error or call.validation_errors:
        return False
    spec = registry.get(call.name)
    if spec is None or not spec.read_only:
        return False
    effective_arguments = _effective_arguments(spec, call.arguments, project_dir)
    if validate_tool_arguments(spec, effective_arguments):
        return False

    policy_mode = normalize_mode(getattr(policy, "agent_mode", "build"))
    session_mode = normalize_mode(session.agent_mode)
    command = str(effective_arguments.get("command", "") or "")
    command_is_safe = bool(command) and policy.rules.safe_validation(command)
    for mode_name in {policy_mode, session_mode}:
        offered, _reason = mode_offers_tool(mode_name, call.name)
        if not offered:
            return False
        allowed, _reason = mode_allows_tool(
            mode_name,
            call.name,
            permission=spec.permission,
            arguments=effective_arguments,
            command_is_safe=command_is_safe,
        )
        if not allowed:
            return False

    decision = policy.evaluate(
        spec.name,
        spec.permission,
        effective_arguments,
        project_dir=project_dir,
        approval_stage=spec.approval_stage,
        description=spec.description,
    )
    return decision.decision == ALLOW


def _execute_read_segment(
    calls: list[ToolCall],
    *,
    registry: ToolRegistry,
    policy: PermissionPolicy,
    project_dir: str,
    session: AgentSession,
    timeout: int,
    presenter: Any = None,
    call_handler: Any = None,
) -> list[dict[str, Any]]:
    """Execute one contiguous safe read-only segment, preserving call order."""
    executor_fn = call_handler if call_handler is not None else execute_tool_call
    if len(calls) == 1:
        return [
            executor_fn(
                calls[0],
                registry=registry,
                policy=policy,
                project_dir=project_dir,
                session=session,
                timeout=timeout,
                presenter=presenter,
            )
        ]

    max_workers = min(_MAX_PARALLEL_READ_WORKERS, len(calls))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [
            executor.submit(
                executor_fn,
                call,
                registry=registry,
                policy=policy,
                project_dir=project_dir,
                session=session,
                timeout=timeout,
                presenter=presenter,
            )
            for call in calls
        ]
        results: list[dict[str, Any]] = []
        for call, future in zip(calls, futures):
            try:
                results.append(future.result())
            except Exception as exc:  # noqa: BLE001
                results.append(
                    _error_envelope(call.name, f"Tool execution failed: {exc}")
                )
        return results


def _cancelled_tool_envelope(call: ToolCall) -> dict[str, Any]:
    """Build a structured model-visible envelope for a cancelled call."""
    return _error_envelope(
        call.name,
        f"Tool '{call.name}' was cancelled.",
        error_type="cancelled",
        cancelled=True,
    )


def _is_cancellation_requested(
    session: AgentSession, cancel_event: threading.Event | None
) -> bool:
    return bool(getattr(session, "cancelled", False)) or (
        cancel_event is not None and cancel_event.is_set()
    )


def _execute_tool_calls_impl(
    calls: list[ToolCall],
    *,
    registry: ToolRegistry,
    policy: PermissionPolicy,
    project_dir: str,
    session: AgentSession,
    timeout: float = TOOL_TIMEOUT_SECONDS,
    presenter: Any = None,
    cancel_event: threading.Event | None = None,
    handle_cancellation: bool = False,
    call_handler: Any = None,
) -> list[dict[str, Any]]:
    if not calls:
        return []
    lifecycle_presenter = resolve_presenter(presenter)
    # Resolve at call time so existing tests that patch module-level
    # ``execute_tool_call`` continue to observe the real legacy path.
    executor = call_handler if call_handler is not None else execute_tool_call

    results: list[dict[str, Any]] = []
    index = 0
    total = len(calls)
    while index < total:
        if handle_cancellation and _is_cancellation_requested(session, cancel_event):
            results.extend(_cancelled_tool_envelope(call) for call in calls[index:])
            break

        if _parallel_safe_read(
            calls[index],
            registry=registry,
            policy=policy,
            project_dir=project_dir,
            session=session,
        ):
            end = index + 1
            while end < total and _parallel_safe_read(
                calls[end],
                registry=registry,
                policy=policy,
                project_dir=project_dir,
                session=session,
            ):
                end += 1
            try:
                results.extend(
                    _execute_read_segment(
                        calls[index:end],
                        registry=registry,
                        policy=policy,
                        project_dir=project_dir,
                        session=session,
                        timeout=timeout,
                        presenter=lifecycle_presenter,
                        call_handler=executor,
                    )
                )
            except KeyboardInterrupt:
                if not handle_cancellation:
                    raise
                results.extend(
                    _cancelled_tool_envelope(call) for call in calls[index:end]
                )
                index = end
                results.extend(
                    _cancelled_tool_envelope(call) for call in calls[index:]
                )
                break
            index = end
            continue

        try:
            results.append(
                executor(
                    calls[index],
                    registry=registry,
                    policy=policy,
                    project_dir=project_dir,
                    session=session,
                    timeout=timeout,
                    presenter=lifecycle_presenter,
                )
            )
        except KeyboardInterrupt:
            if not handle_cancellation:
                raise
            results.append(_cancelled_tool_envelope(calls[index]))
            index += 1
            results.extend(_cancelled_tool_envelope(call) for call in calls[index:])
            break
        index += 1
    return results


def execute_tool_calls(
    calls: list[ToolCall],
    *,
    registry: ToolRegistry,
    policy: PermissionPolicy,
    project_dir: str,
    session: AgentSession,
    timeout: int = TOOL_TIMEOUT_SECONDS,
    presenter: Any = None,
) -> list[dict[str, Any]]:
    """Execute a batch in order, parallelizing contiguous safe read segments.

    Non-read-only, ASK, denied, and invalid calls are single sequential
    barriers. Each preceding read segment is fully awaited before a barrier
    starts, and later read segments only start after the barrier completes, so
    reads never observe partial side effects and results keep call order.

    The presenter is resolved once in the calling thread and passed down so
    parallel worker threads report lifecycle events to the same presentation
    surface (worker threads do not inherit the context presenter).
    """
    return _execute_tool_calls_impl(
        calls,
        registry=registry,
        policy=policy,
        project_dir=project_dir,
        session=session,
        timeout=timeout,
        presenter=presenter,
    )


@dataclass
class ToolExecutionService:
    """Trusted execution seam for LangChain tool adapters.

    All model-proposed calls -- whether invoked individually through a tool
    adapter or as one model-ordered batch through the middleware -- flow
    through the existing registry/executor pipeline. This service adds only
    structured cancellation handling; validation, mode/permission policy,
    approvals, execution, evidence/journaling and bounded results remain owned
    by :func:`execute_tool_call`/:func:`execute_tool_calls`.

    TASK-005 adds an optional durable lifecycle ledger. When ``ledger`` is
    supplied, every call is recorded before execution and its terminal state
    is persisted after execution: a completed/failed/rejected/cancelled
    attempt is never re-executed (its durable outcome is returned to the
    model), an interrupted side effect is surfaced for reconciliation, and a
    side-effecting call cannot run unless its write-ahead "requested" row was
    persisted successfully. Storage failures block side-effecting calls (an
    unrecorded mutation is worse than a delayed one) and are reported as
    explicit ``lifecycle_storage_error`` envelopes; read-only calls continue
    with lifecycle tracking disabled for that call.
    """

    registry: ToolRegistry
    policy: PermissionPolicy
    project_dir: str
    session: AgentSession
    timeout: float = TOOL_TIMEOUT_SECONDS
    presenter: Any = None
    cancel_event: threading.Event | None = None
    ledger: Any = None
    session_id: str = ""

    def __post_init__(self) -> None:
        self.project_dir = str(self.project_dir)
        if (
            isinstance(self.timeout, bool)
            or not isinstance(self.timeout, (int, float))
            or float(self.timeout) <= 0
        ):
            raise ValueError("timeout must be a positive number.")
        self._lifecycle_states: dict[str, Any] = {}
        self._lifecycle_lock = threading.Lock()

    @property
    def max_output_chars(self) -> int:
        return int(getattr(self.session, "max_output_chars", 0) or 0)

    def is_cancelled(self) -> bool:
        return _is_cancellation_requested(self.session, self.cancel_event)

    def offered_tool_names(self, *, mode: str | None = None) -> tuple[str, ...]:
        """Return the mode-filtered names offered to a model for this service."""
        if mode is not None:
            return mode_tool_names(mode)
        policy_mode = normalize_mode(getattr(self.policy, "agent_mode", "build"))
        session_mode = normalize_mode(
            getattr(self.session, "agent_mode", policy_mode)
        )
        if policy_mode == session_mode:
            return mode_tool_names(policy_mode)
        session_offered = set(mode_tool_names(session_mode))
        return tuple(
            name
            for name in mode_tool_names(policy_mode)
            if name in session_offered
        )

    # ------------------------------------------------------------------
    # Durable lifecycle (TASK-005)
    # ------------------------------------------------------------------
    def _ledger_session_id(self) -> str:
        return self.session_id or str(self.session.session_id)

    def _side_effect_call(self, call: ToolCall) -> bool:
        """Whether this call needs write-ahead durability protection."""
        spec = self.registry.get(call.name)
        if spec is None:
            return False
        return not bool(spec.read_only)

    def _existing_lifecycle_outcome(
        self, call: ToolCall, attempt: int
    ) -> dict[str, Any] | None:
        """Return the durable outcome for a terminal prior attempt, if any.

        A completed side effect is never replayed: the stored envelope is
        returned to the model with ``replayed=True`` so it can reason about
        the resume. Failed/rejected/cancelled attempts return None — the
        caller re-executes through the trusted executor under a fresh
        attempt number, which is the existing safe behavior for those
        outcomes.
        """
        ledger = self.ledger
        if ledger is None:
            return None
        record = ledger.get(self._ledger_session_id(), call.id, attempt)
        if record is None:
            return None
        if record.state == "completed" and record.result is not None:
            envelope = dict(record.result)
            envelope["replayed"] = True
            envelope["replay_attempt"] = attempt
            return envelope
        if record.state == "interrupted" and bool(record.side_effect):
            return _error_envelope(
                call.name,
                (
                    f"Tool '{call.name}' was interrupted mid-execution in a "
                    "previous run and its side effect may be partially "
                    "applied. Reconcile the affected files before retrying."
                ),
                error_type="reconciliation_required",
                needs_reconciliation=True,
                replay_attempt=attempt,
            )
        return None

    def _next_attempt(self, call: ToolCall) -> int:
        """Return the attempt number for this call under this service.

        Attempt 0 is used for the first delivery. A *terminal* prior outcome
        (completed) never opens a new attempt: the durable result is returned
        to the model instead. A failed/cancelled/rejected prior attempt opens
        the next attempt number so its durable history stays distinct.
        """
        latest = self.ledger.latest_attempt(self._ledger_session_id(), call.id)
        if latest is None:
            return 0
        record, attempt = latest
        if record.state in {"failed", "cancelled", "rejected"}:
            return attempt + 1
        return attempt

    def _record_attempt(self, call: ToolCall, attempt: int) -> None:
        with self._lifecycle_lock:
            self._lifecycle_states[call.id] = attempt

    def _lifecycle_execute(self, call: ToolCall) -> dict[str, Any]:
        """Execute one call with durable lifecycle tracking (TASK-005)."""
        ledger = self.ledger
        session_id = self._ledger_session_id()
        attempt = self._next_attempt(call)
        side_effect = self._side_effect_call(call)

        # A completed or interrupted prior attempt is never re-executed.
        prior = self._existing_lifecycle_outcome(call, attempt)
        if prior is not None:
            return prior

        # Write-ahead "requested" row. Storage failure blocks side-effecting
        # calls explicitly; read-only calls proceed untracked (their failure
        # mode is benign and the existing pipeline already bounds them).
        try:
            ledger.record_requested(
                session_id=session_id,
                call_id=call.id,
                attempt=attempt,
                tool=call.name,
                arguments=call.arguments,
                side_effect=side_effect,
            )
            self._record_attempt(call, attempt)
        except Exception as exc:  # noqa: BLE001 - storage errors are structured
            if side_effect:
                return _error_envelope(
                    call.name,
                    (
                        f"Durable tool lifecycle storage failed for "
                        f"'{call.name}'; the side effect was not executed. "
                        f"{exc}"
                    ),
                    error_type="lifecycle_storage_error",
                    storage_failed=True,
                )
            return self._execute_trusted(call)

        # Cancellation between the write-ahead row and dispatch.
        if self.is_cancelled():
            try:
                ledger.transition(
                    session_id=session_id,
                    call_id=call.id,
                    attempt=attempt,
                    from_state="requested",
                    to_state="cancelled",
                    message="Cancelled before dispatch.",
                )
            except Exception:  # noqa: BLE001 - reporting must not mask cancel
                pass
            return _cancelled_tool_envelope(call)

        try:
            if side_effect:
                ledger.transition(
                    session_id=session_id,
                    call_id=call.id,
                    attempt=attempt,
                    from_state="requested",
                    to_state="authorized",
                )
                ledger.transition(
                    session_id=session_id,
                    call_id=call.id,
                    attempt=attempt,
                    from_state="authorized",
                    to_state="running",
                )
            envelope = self._execute_trusted(call)
        except KeyboardInterrupt:
            try:
                ledger.transition(
                    session_id=session_id,
                    call_id=call.id,
                    attempt=attempt,
                    from_state="running",
                    to_state="interrupted",
                    message="Interrupted during execution.",
                )
            except Exception:  # noqa: BLE001
                pass
            return _cancelled_tool_envelope(call)
        except BaseException as exc:
            try:
                ledger.transition(
                    session_id=session_id,
                    call_id=call.id,
                    attempt=attempt,
                    from_state="running",
                    to_state="failed",
                    error_type="execution_error",
                    message=str(exc),
                )
            except Exception:  # noqa: BLE001
                pass
            return _error_envelope(
                call.name,
                f"Tool '{call.name}' failed: {exc}",
                error_type="execution_error",
            )

        try:
            success = bool(envelope.get("success"))
            ledger.transition(
                session_id=session_id,
                call_id=call.id,
                attempt=attempt,
                from_state="running" if side_effect else "requested",
                to_state="completed" if success else "failed",
                result=envelope,
                error_type=(
                    None if success else str(envelope.get("error_type") or "")
                ),
            )
        except Exception:  # noqa: BLE001 - outcome already produced
            pass
        return envelope

    def _execute_trusted(self, call: ToolCall) -> dict[str, Any]:
        """Dispatch to the trusted executor (no lifecycle logic)."""
        return execute_tool_call(
            call,
            registry=self.registry,
            policy=self.policy,
            project_dir=self.project_dir,
            session=self.session,
            timeout=self.timeout,
            presenter=self.presenter,
        )

    def execute(self, call: ToolCall) -> dict[str, Any]:
        """Execute one call through the trusted executor, never directly."""
        if self.is_cancelled():
            return _cancelled_tool_envelope(call)
        if self.ledger is not None:
            return self._lifecycle_execute(call)
        try:
            return self._execute_trusted(call)
        except KeyboardInterrupt:
            return _cancelled_tool_envelope(call)
        except Exception as exc:  # noqa: BLE001 - failures become structured results
            return _error_envelope(
                call.name,
                f"Tool '{call.name}' failed: {exc}",
                error_type="execution_error",
            )

    def execute_many(self, calls: Sequence[ToolCall]) -> list[dict[str, Any]]:
        """Execute a model-ordered batch with safe read concurrency/barriers.

        With a durable ledger attached, each call additionally flows through
        the TASK-005 lifecycle wrapper in :meth:`execute` before reaching the
        batch scheduler, so side-effect barriers keep their ordering while
        every attempt is durably recorded.
        """
        call_list = list(calls)
        if not call_list:
            return []
        try:
            return _execute_tool_calls_impl(
                call_list,
                registry=self.registry,
                policy=self.policy,
                project_dir=self.project_dir,
                session=self.session,
                timeout=self.timeout,
                presenter=self.presenter,
                cancel_event=self.cancel_event,
                handle_cancellation=True,
                call_handler=lambda call, **_kwargs: self.execute(call),
            )
        except KeyboardInterrupt:
            return [_cancelled_tool_envelope(call) for call in call_list]
        except Exception as exc:  # noqa: BLE001 - failures become structured results
            return [
                _error_envelope(
                    call.name,
                    f"Tool '{call.name}' failed: {exc}",
                    error_type="execution_error",
                )
                for call in call_list
            ]
