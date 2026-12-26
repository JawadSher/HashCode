"""UI-agnostic presentation interface for HashCode.

Ownership boundaries
--------------------
This module defines the neutral presentation contract between the agent
runtime (graph nodes, agent loop, permissions/approval flow, CLI) and
whatever presents output to the user.

- The **interface** (this module) never imports ``rich`` or
  ``prompt_toolkit``. It stays importable in environments that never touch
  a terminal library, such as a future JSONL backend bridge process whose
  stdout must carry only protocol frames.
- The **legacy adapter** (:mod:`coding_agent.presentation.legacy`) is the
  only presentation module allowed to import Rich/prompt_toolkit. It
  delegates every method to the existing ``coding_agent.ui`` functions so
  rendered output and request behavior stay identical to the pre-adapter
  CLI. A future JSONL adapter will implement the same interface by emitting
  protocol events and blocking on correlated frontend responses.
- **Business logic stays in its owners**: approval decisions live in
  :mod:`coding_agent.permissions.approval`, permission classification in
  :mod:`coding_agent.permissions.engine`, command semantics in
  :mod:`coding_agent.runtime.commands` (invoked by the graph's `user_input`
  node), and session/undo behavior in the runtime. Presentation implementations only render, collect input, or
  emit transport events; they never decide, validate, or record approvals.

Thread-safety expectations
--------------------------
Implementations may be invoked from a backend worker thread (the JSONL
bridge runs the graph in a worker thread while the main thread reads
stdin):

- The active presenter is resolved through a :mod:`contextvars`
  ``ContextVar``, so each execution context (and therefore each thread)
  sees its own presenter. A thread does **not** inherit the presenter set
  in another thread; code that spawns a worker must either set the
  presenter inside that worker or pass the presenter explicitly.
- A presenter instance is expected to be called from one thread at a
  time, but implementations must still serialize their own writes: the
  legacy Rich console is not thread-safe for concurrent prints, and a
  JSONL adapter must guard frame writes with a lock.
- Request hooks (``request_input`` / ``request_approval``) block until a
  human answers. Adapters must remain responsive to cancellation while
  waiting.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from contextvars import ContextVar, Token
from typing import TYPE_CHECKING, Protocol, TypedDict, runtime_checkable

if TYPE_CHECKING:  # pragma: no cover - typing only, never imported at runtime
    from ..permissions.approval import ApprovalOutcome, ApprovalRequest
    from ..state import AgentState
    from .requests import (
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

__all__ = [
    "CommandPaletteEntry",
    "Presentation",
    "StreamingDisplay",
    "ToolActivityEntry",
    "default_presenter_factory",
    "get_presenter",
    "presenter_scope",
    "reset_presenter",
    "set_presenter",
]


class ToolActivityEntry(TypedDict, total=False):
    """One observable tool call as recorded by the agent loop."""

    group: str
    label: str
    target: str
    status: str


class CommandPaletteEntry(TypedDict, total=False):
    """One slash-command row shown in the command palette."""

    name: str
    shortcut: str
    description: str
    group: str


class StreamingDisplay(Protocol):
    """Live handle for one streaming assistant response.

    Used as a context manager around one LLM call. ``append`` receives only
    *visible* assistant content chunks; private model reasoning never reaches
    the presentation layer. ``update`` adjusts the surrounding activity
    label/detail. Adapters that cannot stream (for example a non-terminal
    legacy pipe) may treat ``append`` as a no-op, exactly like the current
    non-visible streaming path.
    """

    def append(self, text: str) -> None: ...

    def update(self, *, label: str | None = None, detail: str | None = None) -> None: ...

    def __enter__(self) -> "StreamingDisplay": ...

    def __exit__(self, *exc_info: object) -> None: ...


@runtime_checkable
class Presentation(Protocol):
    """Everything the runtime needs to show output or collect input.

    Method groups map to the existing ``coding_agent.ui`` responsibilities
    so the legacy adapter is pure delegation. A JSONL adapter implements
    the same methods by emitting protocol events instead of terminal
    output; request hooks block on correlated frontend responses
    (refined by TASK-006).
    """

    # --- session frame / transcript chrome ---

    def render_header(self, project: str, mode: str, *, centered: bool = False) -> None:
        """Show the wordmark/session identity above the prompt."""

    def begin_conversation(self) -> None:
        """Switch from the welcome screen to the chat transcript."""

    def position_composer(self) -> None:
        """Hint to anchor the input composer; no-op without a live composer."""

    def clear(self) -> None:
        """Clear the visible transcript surface (``/clear``)."""

    # --- conversation output ---

    def render_user_message(self, message: str) -> None:
        """Echo a submitted user request."""

    def render_response(self, message: str, *, heading: str = "") -> None:
        """Render final assistant text (markdown) with optional heading."""

    def render_markdown(self, text: str) -> None:
        """Render standalone markdown (for example proposed changes)."""

    def render_error(self, message: str) -> None:
        """Render a failure without a heavy panel."""

    def status(self, message: str, kind: str = "info") -> None:
        """Print one terse progress line; kind is one of the
        ``coding_agent.ui.components.status`` kinds (``info``, ``success``,
        ``warning``, ``error``, ``running``)."""

    def render_section(self, title: str, *, style: str = "primary") -> None:
        """Render a section heading line with a leading newline."""

    def render_marked_line(
        self,
        marker: str,
        text: str,
        *,
        style: str = "",
        indent: str = "",
        leading_newline: bool = False,
    ) -> None:
        """Render one line prefixed by an encoding-safe semantic marker glyph.

        Marker names mirror the terminal symbol vocabulary (``mark``,
        ``error``, ``success``, ``rail``, ...); adapters may map them to
        their own visual representation.
        """

    def activity(
        self, label: str = "Working", detail: str = ""
    ) -> AbstractContextManager[object]:
        """Open a transient working indicator around a slow runtime call."""

    def reset_activity(self) -> None:
        """Forget transient activity state at the start of a fresh task."""

    def toggle_tool_activity(self, argument: str = "") -> bool:
        """Expand or collapse the latest observable tool-call summary."""

    def apply_theme(self, name: str) -> None:
        """Apply a validated named theme to the presentation surface."""

    # --- reports ---

    def render_verification(self, state: "AgentState") -> None:
        """Render the post-task verification report."""

    def render_task_summary(self, state: "AgentState") -> None:
        """Render the concise per-task summary."""

    def render_final_report(self, message: str, state: "AgentState", *, heading: str = "") -> None:
        """Render the final assistant response followed by the task summary."""

    def render_tool_activity(self, entries: Sequence[ToolActivityEntry]) -> None:
        """Render the collapsible observable tool-call summary."""

    def render_command_palette(self, commands: Sequence[CommandPaletteEntry], *, query: str = "") -> None:
        """Render the grouped, filterable command palette."""

    def render_approval(self, request: "ApprovalRequest") -> None:
        """Render the permission request panel with all its details."""

    # --- command output ---

    def command_output(self, text: str, *, style: str = "") -> None:
        """Print one plain command-result line (optional Rich style name)."""

    # --- streaming ---

    def streaming(self, title: str, *, visible: bool = False) -> StreamingDisplay:
        """Open a live streaming display for one LLM call.

        ``visible`` mirrors the legacy behavior: on a real terminal the
        visible path shows streamed text live; otherwise the display
        degrades to an activity spinner and ``append`` is a no-op.
        """

    # --- live tool lifecycle and agent status (TASK-008) ---

    def tool_start(
        self, call_id: str, name: str, summary: str = "", target: str = ""
    ) -> None:
        """Report the start of one observable tool call.

        ``call_id`` is the stable tool-call identifier correlating this
        event with later ``tool_update``/``tool_end`` events. ``summary``
        and ``target`` are bounded, content-free display fields.
        """

    def tool_update(self, call_id: str, summary: str) -> None:
        """Report observable progress for a still-running tool call."""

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
        """Report the end of one tool call.

        ``outcome`` is one of ``completed``, ``failed``, ``denied``,
        ``blocked``, or ``cancelled`` (mirrors the JSONL protocol's
        ``tool_end`` payload); ``duration_ms`` covers the observable call
        from start to end, including any approval wait.
        """

    def set_agent_status(self, status: str, detail: str = "") -> None:
        """Report an agent status change.

        ``status`` is one of ``idle``, ``thinking``, ``responding``,
        ``tool``, ``approval``, ``error``, or ``cancelled``; ``detail``
        is a short bounded label.
        """

    # --- request hooks (blocking until answered) ---
    #
    # Typed request/response methods are the primary contract used by the
    # runtime (composer input, run approval, per-operation approval, typed
    # deletion confirmation, and undo confirmation). Every request carries a
    # stable ``request_id`` and every result echoes it so a future JSONL
    # adapter can correlate responses across threads. Business parsing and
    # approval rules stay in the graph nodes and ``ApprovalManager``; adapters
    # only render, collect raw answers/structured choices, and report EOF or
    # cancellation.

    def request_composer_input(
        self, request: "ComposerInputRequest"
    ) -> "ComposerInputResult":
        """Collect one composer input line for ``request``."""

    def request_run_approval(
        self, request: "RunApprovalRequest"
    ) -> "RunApprovalResult":
        """Collect a raw yes/no answer to the run-level approval request."""

    def request_operation_approval(
        self, request: "OperationApprovalRequest"
    ) -> "OperationApprovalResult":
        """Render one operation approval panel and collect its raw decision."""

    def request_deletion_confirmation(
        self, request: "DeletionConfirmationRequest"
    ) -> "DeletionConfirmationResult":
        """Render deletion details and collect the typed confirmation text."""

    def request_undo_confirmation(
        self, request: "UndoConfirmationRequest"
    ) -> "UndoConfirmationResult":
        """Ask for confirmation before rolling back tracked changes."""

    # Legacy convenience hooks retained for existing callers/tests.

    def request_input(self, prompt: str, *, kind: str = "input") -> str:
        """Collect one line of user input (kind: ``input``, ``approval``
        or ``danger`` in the legacy composer)."""

    def request_approval(
        self,
        request: "ApprovalRequest",
        *,
        input_fn: Callable[[str], str] | None = None,
    ) -> "ApprovalOutcome":
        """Show the approval details and return the human decision.

        The decision logic stays in ``ApprovalManager``; implementations
        only present the request and collect the answer. ``input_fn`` is
        an explicitly injected input source for tests.
        """


_presenter: ContextVar[Presentation | None] = ContextVar(
    "hashcode_presenter", default=None
)


def default_presenter_factory() -> Presentation:
    """Return the default presenter: the legacy Rich adapter.

    The adapter is imported lazily so importing this module (or the
    package) never loads Rich or prompt_toolkit; only callers that fall
    back to the default presenter pay for the terminal libraries.
    """
    from .legacy import LegacyRichPresentation

    return LegacyRichPresentation()


def get_presenter() -> Presentation:
    """Return the presenter for the current context.

    Without an explicit presenter the legacy Rich adapter is returned, so
    default behavior keeps working when nothing is installed.
    """
    presenter = _presenter.get()
    if presenter is not None:
        return presenter
    return default_presenter_factory()


def set_presenter(presenter: Presentation) -> None:
    """Set the presenter for the current execution context."""
    _presenter.set(presenter)


def reset_presenter() -> None:
    """Clear the explicit presenter for the current execution context.

    The next ``get_presenter()`` falls back to the default adapter.
    """
    _presenter.set(None)


@contextmanager
def presenter_scope(presenter: Presentation) -> Iterator[Presentation]:
    """Temporarily bind ``presenter`` for the current execution context.

    Useful for adapters that delegate back through ``get_presenter()``: the
    previous context value is restored on exit and other threads are
    unaffected.
    """
    token: Token = _presenter.set(presenter)
    try:
        yield presenter
    finally:
        _presenter.reset(token)
