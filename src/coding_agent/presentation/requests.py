"""Typed presentation requests and results for interactive input.

The dataclasses in this module are the neutral request/response contract
between the Python runtime (graph nodes, permissions/approval, undo) and the
active :class:`~coding_agent.presentation.base.Presentation` adapter. They
contain no terminal-library imports and no business decisions: adapters only
render the request, collect the raw human answer (or a structured choice),
and echo the request's ``request_id`` in the result.

Parsing and validation stay in Python business owners:

- ``nodes.user_input`` parses yes/no run approval answers.
- ``nodes._undo_session_changes`` parses undo confirmation answers.
- :class:`~coding_agent.permissions.approval.ApprovalManager` parses
  once/session/reject answers, session-approval allowance, deletion challenge
  text (``DELETE`` / ``DELETE <project name>``), and EOF handling.

Every request carries a stable, unique ``request_id`` generated when the
request is constructed. Response correlation (for example in a future JSONL
bridge) can use that ID to match an out-of-band frontend response back to the
blocked call.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover - typing only, never imported at runtime
    from ..permissions.approval import ApprovalRequest

__all__ = [
    "ComposerInputRequest",
    "ComposerInputResult",
    "DeletionConfirmationRequest",
    "DeletionConfirmationResult",
    "OperationApprovalRequest",
    "OperationApprovalResult",
    "RunApprovalRequest",
    "RunApprovalResult",
    "UndoConfirmationRequest",
    "UndoConfirmationResult",
    "new_request_id",
]


def new_request_id(prefix: str = "request") -> str:
    """Return a stable, unique request identifier for response correlation."""
    return f"{prefix}-{uuid.uuid4().hex}"


# --- composer input ---------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class ComposerInputRequest:
    """Ask for the main developer/composer input."""

    request_id: str = field(default_factory=lambda: new_request_id("input"))
    prompt: str = "\n"
    kind: str = "input"
    purpose: str = "composer"


@dataclass(frozen=True, kw_only=True)
class ComposerInputResult:
    """Raw composer input collected by the presentation adapter."""

    request_id: str
    text: str = ""
    eof: bool = False
    cancelled: bool = False


# --- run approval -----------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class RunApprovalRequest:
    """Ask for one-time run-level approval before project modifications."""

    request_id: str = field(default_factory=lambda: new_request_id("run-approval"))
    prompt: str = (
        "\nAllow targeted code modifications for this run?  yes / no: "
    )
    kind: str = "approval"
    choices: tuple[str, ...] = ("yes", "no")
    reason: str = "Targeted code modifications require explicit run approval."


@dataclass(frozen=True, kw_only=True)
class RunApprovalResult:
    """Raw run-approval answer; parsing stays in the graph node."""

    request_id: str
    answer: str = ""
    eof: bool = False
    cancelled: bool = False


# --- per-operation approval -------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class OperationApprovalRequest:
    """Show one proposed side-effecting operation and collect an answer.

    ``approval`` carries the complete :class:`ApprovalRequest` details
    (stage, tool, operation, target, arguments, preview, diff, reason, risk).
    ``choices`` advertises the choices the frontend may offer; the Python
    :class:`ApprovalManager` still decides whether a chosen scope is allowed.
    """

    approval: "ApprovalRequest"
    request_id: str = field(default_factory=lambda: new_request_id("approval"))
    prompt: str = ""
    choices: tuple[str, ...] = ("once", "session", "reject")
    kind: str = "approval"

    @property
    def stage(self) -> str:
        return str(getattr(self.approval, "stage", ""))

    @property
    def tool_name(self) -> str:
        return str(getattr(self.approval, "tool_name", ""))

    @property
    def tool(self) -> str:
        """Alias for frontends that expose the approval as ``tool``."""
        return self.tool_name

    @property
    def operation(self) -> str:
        return str(getattr(self.approval, "operation", ""))

    @property
    def description(self) -> str:
        return str(getattr(self.approval, "description", ""))

    @property
    def target(self) -> str:
        return str(getattr(self.approval, "target", ""))

    @property
    def arguments(self) -> dict[str, Any]:
        value = getattr(self.approval, "arguments", None)
        return dict(value) if isinstance(value, dict) else {}

    @property
    def project_dir(self) -> str | Path | None:
        return getattr(self.approval, "project_dir", None)

    @property
    def reason(self) -> str:
        return str(getattr(self.approval, "reason", ""))

    @property
    def preview(self) -> dict[str, Any] | None:
        value = getattr(self.approval, "preview", None)
        return value if isinstance(value, dict) else None

    @property
    def diff(self) -> str:
        return str(getattr(self.approval, "diff", ""))

    @property
    def risk(self) -> str:
        return str(getattr(self.approval, "risk", ""))


@dataclass(frozen=True, kw_only=True)
class OperationApprovalResult:
    """Raw answer or structured choice for one operation approval.

    ``answer`` is the unparsed legacy prompt text (``yes`` / ``always`` /
    ``no`` / ...). ``choice`` may be a canonical ``once`` / ``session`` /
    ``reject`` choice from a structured frontend; ``ApprovalManager`` still
    validates it against session-approval allowance.
    """

    request_id: str
    answer: str = ""
    choice: str = ""
    eof: bool = False
    cancelled: bool = False


# --- typed deletion confirmation -------------------------------------------


@dataclass(frozen=True, kw_only=True)
class DeletionConfirmationRequest:
    """Show a deletion approval panel plus its strength-scaled confirmation.

    ``deletion_kind`` is ``file``, ``folder`` or ``project``. For folder and
    project deletions ``expected_text`` is the exact confirmation challenge
    (``DELETE`` or ``DELETE <project name>``); the human answer is compared
    against it by ``ApprovalManager``, never by the adapter. File deletions
    keep the existing yes/no question.
    """

    approval: "ApprovalRequest"
    request_id: str = field(default_factory=lambda: new_request_id("deletion"))
    deletion_kind: str = "file"
    prompt: str = ""
    expected_text: str = ""
    kind: str = "danger"

    @property
    def stage(self) -> str:
        return str(getattr(self.approval, "stage", ""))

    @property
    def tool_name(self) -> str:
        return str(getattr(self.approval, "tool_name", ""))

    @property
    def target(self) -> str:
        return str(getattr(self.approval, "target", ""))

    @property
    def reason(self) -> str:
        return str(getattr(self.approval, "reason", ""))

    @property
    def preview(self) -> dict[str, Any] | None:
        value = getattr(self.approval, "preview", None)
        return value if isinstance(value, dict) else None

    @property
    def diff(self) -> str:
        return str(getattr(self.approval, "diff", ""))


@dataclass(frozen=True, kw_only=True)
class DeletionConfirmationResult:
    """Raw confirmation text for a typed deletion challenge."""

    request_id: str
    answer: str = ""
    eof: bool = False
    cancelled: bool = False


# --- undo confirmation ------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class UndoConfirmationRequest:
    """Ask before rolling back this session's tracked changes."""

    request_id: str = field(default_factory=lambda: new_request_id("undo"))
    prompt: str = ""
    change_count: int = 0
    kind: str = "approval"
    choices: tuple[str, ...] = ("yes", "no")


@dataclass(frozen=True, kw_only=True)
class UndoConfirmationResult:
    """Raw undo-confirmation answer; parsing stays in the graph node."""

    request_id: str
    answer: str = ""
    eof: bool = False
    cancelled: bool = False
