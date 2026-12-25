"""Interactive approval workflow for side-effecting tool calls.

The approval layer only ever runs after :mod:`coding_agent.permissions.engine`
has classified a call as ``ask``. It shows the user every relevant detail and
returns an explicit outcome. The model can never approve its own call: the only
input source is a human-facing terminal prompt or an explicitly injected test
input function.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .rules import ASK

ONCE = "once"
SESSION = "session"
REJECTED = "rejected"

_APPROVE_WORDS = {"y", "yes", "approve", "approved"}
_SESSION_WORDS = {"always", "session", "allow-session", "allow_session"}
_DELETE_STAGES = {"delete_file", "delete_folder", "delete_project"}


def derive_deletion_stage(
    preview: dict[str, Any] | None,
    fallback: str,
) -> str:
    """Derive the confirmation stage from runtime deletion preview facts."""
    if isinstance(preview, dict) and preview.get("success"):
        if preview.get("is_project_root"):
            return "delete_project"
        if preview.get("is_directory"):
            return "delete_folder"
        return "delete_file"
    return fallback


def _deletion_kind(request: ApprovalRequest) -> str | None:
    """Return the preview-authoritative deletion kind for an approval request."""
    preview = request.preview if isinstance(request.preview, dict) else None
    if preview:
        if preview.get("is_project_root"):
            return "project"
        if preview.get("is_directory"):
            return "folder"
        if preview.get("exists") or "is_directory" in preview:
            return "file"
    if request.stage == "delete_project":
        return "project"
    if request.stage == "delete_folder":
        return "folder"
    if request.stage == "delete_file":
        return "file"
    return None


@dataclass
class ApprovalRequest:
    """Everything the user should see before approving one operation."""

    stage: str
    tool_name: str
    operation: str = ""
    description: str = ""
    target: str = ""
    arguments: dict[str, Any] = field(default_factory=dict)
    reason: str = ""
    preview: dict[str, Any] | None = None
    project_dir: str | Path | None = None
    diff: str = ""
    risk: str = ""
    decision: str = ASK


@dataclass(frozen=True)
class ApprovalOutcome:
    """Result of one approval prompt."""

    approved: bool
    scope: str = REJECTED
    reason: str = ""

    def __bool__(self) -> bool:
        return self.approved


class ApprovalManager:
    """Render approval prompts and collect one-time/session decisions."""

    def __init__(
        self,
        *,
        allow_session_approval: bool = True,
    ) -> None:
        self.allow_session_approval = allow_session_approval

    def prompt(
        self,
        request: ApprovalRequest,
        *,
        input_fn: Callable[[str], str] | None = None,
    ) -> ApprovalOutcome:
        """Show the approval details and return an explicit outcome.

        With an injected ``input_fn`` (tests/legacy callers) the explicit
        input source is used exactly as before. Otherwise the active
        presentation adapter receives a typed request and returns the raw
        answer, while this manager keeps all parsing and safety decisions.
        """
        if input_fn is None:
            return self._prompt_via_presenter(request)
        from ..ui.activity import pause_activities

        with pause_activities():
            return self._prompt_paused(request, input_fn=input_fn)

    def _prompt_via_presenter(self, request: ApprovalRequest) -> ApprovalOutcome:
        """Route one approval through the active presentation request hooks."""
        from ..presentation import get_presenter
        from ..presentation.requests import (
            DeletionConfirmationRequest,
            OperationApprovalRequest,
        )

        presenter = get_presenter()
        deletion_kind = _deletion_kind(request)
        if deletion_kind is not None:
            prompt, expected = _deletion_challenge(request, deletion_kind)
            result = presenter.request_deletion_confirmation(
                DeletionConfirmationRequest(
                    approval=request,
                    deletion_kind=deletion_kind,
                    prompt=prompt,
                    expected_text=expected,
                    kind="danger",
                )
            )
            if result.eof or result.cancelled:
                return ApprovalOutcome(
                    approved=False,
                    scope=REJECTED,
                    reason="Deletion was not confirmed.",
                )
            answer = (result.answer or "").strip()
            if deletion_kind == "file":
                approved = answer.lower() in _APPROVE_WORDS
            else:
                approved = answer == expected
            return ApprovalOutcome(
                approved=approved,
                scope=ONCE if approved else REJECTED,
                reason="" if approved else "Deletion was not confirmed.",
            )

        result = presenter.request_operation_approval(
            OperationApprovalRequest(
                approval=request,
                prompt=_approval_question(request),
                choices=("once", "session", "reject"),
                kind="approval",
            )
        )
        if result.eof:
            return ApprovalOutcome(False, REJECTED, "Input closed before approval.")
        if result.cancelled:
            return ApprovalOutcome(False, REJECTED, "User rejected the operation.")
        choice = (result.choice or "").strip().lower()
        if choice in {"once", "approve_once", "approve-once", "approve", "yes"}:
            return ApprovalOutcome(True, ONCE)
        if choice in {"session", "allow_session", "allow-session", "always"}:
            if self.allow_session_approval:
                return ApprovalOutcome(True, SESSION)
            return ApprovalOutcome(False, REJECTED, "User rejected the operation.")
        if choice in {"reject", "reject_once", "reject-once", "deny", "no"}:
            return ApprovalOutcome(False, REJECTED, "User rejected the operation.")
        normalized = (result.answer or "").strip().lower()
        if normalized in _APPROVE_WORDS:
            return ApprovalOutcome(True, ONCE)
        if self.allow_session_approval and normalized in _SESSION_WORDS:
            return ApprovalOutcome(True, SESSION)
        return ApprovalOutcome(False, REJECTED, "User rejected the operation.")

    def _prompt_paused(
        self,
        request: ApprovalRequest,
        *,
        input_fn: Callable[[str], str] | None = None,
    ) -> ApprovalOutcome:
        """Render and collect approval while live activity is suspended."""
        if input_fn is None:
            return self._prompt_via_presenter(request)
        self._render(request)
        deletion_kind = _deletion_kind(request)
        if deletion_kind:
            approved = self._confirm_deletion(request, input_fn, deletion_kind)
            return ApprovalOutcome(
                approved=approved,
                scope=ONCE if approved else REJECTED,
                reason="" if approved else "Deletion was not confirmed.",
            )

        try:
            answer = input_fn(_approval_question(request))
        except EOFError:
            return ApprovalOutcome(False, REJECTED, "Input closed before approval.")
        normalized = (answer or "").strip().lower()
        if normalized in _APPROVE_WORDS:
            return ApprovalOutcome(True, ONCE)
        if self.allow_session_approval and normalized in _SESSION_WORDS:
            return ApprovalOutcome(True, SESSION)
        return ApprovalOutcome(False, REJECTED, "User rejected the operation.")

    def _render(self, request: ApprovalRequest) -> None:
        from ..presentation import get_presenter

        get_presenter().render_approval(request)

    def _confirm_deletion(
        self,
        request: ApprovalRequest,
        ask: Callable[[str], str],
        deletion_kind: str,
    ) -> bool:
        prompt, expected = _deletion_challenge(request, deletion_kind)
        try:
            answer = ask(prompt).strip()
        except EOFError:
            return False
        if deletion_kind == "file":
            return answer.lower() in _APPROVE_WORDS
        return answer == expected


def _approval_question(request: ApprovalRequest) -> str:
    return (
        f"\nAllow this {request.stage.replace('_', ' ')} stage? "
        "yes / always / no: "
    )


def _deletion_challenge(
    request: ApprovalRequest, deletion_kind: str
) -> tuple[str, str]:
    """Return the exact prompt and expected confirmation text."""
    if deletion_kind == "project":
        project_name = Path(request.project_dir or Path.cwd()).resolve().name
        return (
            f"\nType DELETE and the project name '{project_name}' to delete "
            "the ENTIRE project folder: ",
            f"DELETE {project_name}",
        )
    if deletion_kind == "folder":
        return (
            "\nType DELETE to permanently delete this folder and all its "
            "contents: ",
            "DELETE",
        )
    return "\nDelete this file?  yes / no: ", ""


def _yes_no(ask: Callable[[str], str], prompt: str) -> bool:
    try:
        answer = ask(prompt).strip().lower()
    except EOFError:
        return False
    return answer in _APPROVE_WORDS


def _preview_value(value: Any, limit: int = 400) -> str:
    """Keep the legacy argument-preview helper available for callers."""
    if isinstance(value, str):
        rendered = value.replace("\n", "\\n")
    else:
        rendered = repr(value)
    return rendered if len(rendered) <= limit else rendered[: limit - 3] + "..."


def _format_bytes(total: int) -> str:
    """Render a byte count as a short human-readable size."""
    size = float(total)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"
