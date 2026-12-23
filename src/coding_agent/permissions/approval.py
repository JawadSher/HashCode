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
        """Show the approval details and return an explicit outcome."""
        from ..ui.activity import pause_activities

        with pause_activities():
            return self._prompt_paused(request, input_fn=input_fn)

    def _prompt_paused(
        self,
        request: ApprovalRequest,
        *,
        input_fn: Callable[[str], str] | None = None,
    ) -> ApprovalOutcome:
        """Render and collect approval while live activity is suspended."""
        self._render(request)
        deletion_kind = _deletion_kind(request)
        if input_fn is None:
            from ..ui.prompts import prompt_input

            kind = "danger" if deletion_kind else "approval"

            def ask(text: str) -> str:
                return prompt_input(text, kind=kind)

        else:
            ask = input_fn

        if deletion_kind:
            approved = self._confirm_deletion(request, ask, deletion_kind)
            return ApprovalOutcome(
                approved=approved,
                scope=ONCE if approved else REJECTED,
                reason="" if approved else "Deletion was not confirmed.",
            )

        try:
            answer = ask(
                f"\nAllow this {request.stage.replace('_', ' ')} stage? "
                "yes / always / no: "
            )
        except EOFError:
            return ApprovalOutcome(False, REJECTED, "Input closed before approval.")
        normalized = (answer or "").strip().lower()
        if normalized in _APPROVE_WORDS:
            return ApprovalOutcome(True, ONCE)
        if self.allow_session_approval and normalized in _SESSION_WORDS:
            return ApprovalOutcome(True, SESSION)
        return ApprovalOutcome(False, REJECTED, "User rejected the operation.")

    def _render(self, request: ApprovalRequest) -> None:
        from ..ui.components import render_approval

        render_approval(request)

    def _confirm_deletion(
        self,
        request: ApprovalRequest,
        ask: Callable[[str], str],
        deletion_kind: str,
    ) -> bool:
        try:
            if deletion_kind == "project":
                project_name = Path(request.project_dir or Path.cwd()).resolve().name
                answer = ask(
                    f"\nType DELETE and the project name '{project_name}' to delete "
                    "the ENTIRE project folder: "
                ).strip()
                return answer == f"DELETE {project_name}"
            if deletion_kind == "folder":
                answer = ask(
                    "\nType DELETE to permanently delete this folder and all its "
                    "contents: "
                ).strip()
                return answer == "DELETE"
        except EOFError:
            return False
        return _yes_no(ask, "\nDelete this file?  yes / no: ")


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
