"""Legacy Rich/prompt_toolkit presentation adapter.

Pure delegation to the existing :mod:`coding_agent.ui` modules: rendered
output and request behavior are identical to the pre-adapter CLI. This is
the only presentation module allowed to import Rich or prompt_toolkit; it
does so lazily inside methods so importing the adapter class itself is
side-effect free.

No business logic lives here: approval decisions stay in
:class:`~coding_agent.permissions.approval.ApprovalManager`, permission
classification in the permissions engine, and command semantics in the
graph nodes. This adapter renders, collects input, or forwards — nothing
else.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only, never imported at runtime
    from ..permissions.approval import ApprovalOutcome, ApprovalRequest
    from ..state import AgentState

from .base import (
    CommandPaletteEntry,
    StreamingDisplay,
    ToolActivityEntry,
)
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

__all__ = ["LegacyRichPresentation"]


class _LegacyStreamingDisplay:
    """Mirror of ``graph/nodes.py::_chat_with_events`` streaming behavior.

    Visible terminal streaming uses the Rich ``Live``+``Spinner``+``Group``
    display the graph node previously built inline; the non-visible path
    wraps ``ui.activity`` and ignores appended chunks, matching the
    current fallback exactly.
    """

    def __init__(self, presenter: "LegacyRichPresentation", title: str, *, visible: bool) -> None:
        self._presenter = presenter
        self._title = title
        self._visible = visible
        self._live = None  # rich.live.Live when visible terminal streaming
        self._spinner = None  # rich.spinner.Spinner for the visible path
        self._activity = None  # ui.activity.Activity context manager
        self._chunks: list[str] = []

    def append(self, text: str) -> None:
        if self._live is None or self._spinner is None:
            # Non-visible/non-terminal path: current behavior drops chunks.
            return
        from rich.console import Group
        from rich.text import Text

        self._chunks.append(text)
        self._live.update(
            Group(self._spinner, Text("".join(self._chunks), style="assistant"))
        )

    def update(self, *, label: str | None = None, detail: str | None = None) -> None:
        if self._activity is not None:
            self._activity.update(label=label, detail=detail)

    def __enter__(self) -> "_LegacyStreamingDisplay":
        from ..ui.console import console

        if self._visible:
            if not console.is_terminal:
                # Original visible-streaming branch on a non-terminal called
                # stream_chat directly without a spinner or live display.
                return self
            from rich.console import Group
            from rich.live import Live
            from rich.spinner import Spinner
            from rich.text import Text

            self._spinner = Spinner(
                "dots",
                text=Text(f" {self._title}…", style="muted"),
                style="info",
            )
            self._live = Live(
                Group(self._spinner, Text("", style="assistant")),
                console=console,
                refresh_per_second=12,
                transient=True,
            )
            self._live.__enter__()
        else:
            from ..ui.activity import activity

            self._activity = activity("Working", self._title)
            self._activity.__enter__()
        return self

    def __exit__(self, *exc_info: object) -> None:
        if self._live is not None:
            self._live.__exit__(*exc_info)
            self._live = None
            self._spinner = None
        if self._activity is not None:
            self._activity.__exit__(*exc_info)
            self._activity = None


class LegacyRichPresentation:
    """Presentation implementation backed by the current Rich UI."""

    # --- session frame / transcript chrome ---

    def render_header(self, project: str, mode: str, *, centered: bool = False) -> None:
        from ..ui.components import render_header

        render_header(project, mode, centered=centered)

    def begin_conversation(self) -> None:
        from ..ui.components import begin_conversation

        begin_conversation()

    def position_composer(self) -> None:
        from ..ui.components import position_composer_at_bottom

        position_composer_at_bottom()

    def clear(self) -> None:
        from ..ui.console import console

        console.clear()

    # --- conversation output ---

    def render_user_message(self, message: str) -> None:
        from ..ui.components import render_user_message

        render_user_message(message)

    def render_response(self, message: str, *, heading: str = "") -> None:
        from ..ui.components import render_response

        render_response(message, heading=heading)

    def render_markdown(self, text: str) -> None:
        from ..ui.console import console
        from ..ui.markdown import style_markdown

        console.print(style_markdown(text))

    def render_error(self, message: str) -> None:
        from ..ui.components import render_error

        render_error(message)

    def status(self, message: str, kind: str = "info") -> None:
        from ..ui.components import status

        status(message, kind=kind)

    def render_section(self, title: str, *, style: str = "primary") -> None:
        from ..ui.components import symbol
        from ..ui.console import console

        line = f"\n{symbol('mark')} {title}"
        if style:
            console.print(line, style=style)
        else:
            console.print(line)

    def render_marked_line(
        self,
        marker: str,
        text: str,
        *,
        style: str = "",
        indent: str = "",
        leading_newline: bool = False,
    ) -> None:
        from ..ui.components import symbol
        from ..ui.console import console

        line = (
            f"{chr(10) if leading_newline else ''}"
            f"{indent}{symbol(marker)} {text}"
        )
        if style:
            console.print(line, style=style)
        else:
            console.print(line)

    def activity(
        self, label: str = "Working", detail: str = ""
    ):
        from ..ui.activity import activity

        return activity(label, detail)

    def reset_activity(self) -> None:
        from ..ui.activity import reset_thinking

        reset_thinking()

    def toggle_tool_activity(self, argument: str = "") -> bool:
        from ..ui.activity import toggle_tool_activity

        return toggle_tool_activity(argument)

    def apply_theme(self, name: str) -> None:
        from ..ui.console import console
        from ..ui.theme import THEMES

        console.push_theme(THEMES[name].rich_theme(), inherit=False)

    # --- reports ---

    def render_verification(self, state: "AgentState") -> None:
        from ..ui.components import render_verification

        render_verification(state)

    def render_task_summary(self, state: "AgentState") -> None:
        from ..ui.components import render_task_summary

        render_task_summary(state)

    def render_final_report(self, message: str, state: "AgentState", *, heading: str = "") -> None:
        from ..ui.components import render_response, render_task_summary

        render_response(message, heading=heading)
        render_task_summary(state)

    def render_tool_activity(self, entries: Sequence[ToolActivityEntry]) -> None:
        from ..ui.components import render_tool_activity

        render_tool_activity(list(entries))

    def render_command_palette(self, commands: Sequence[CommandPaletteEntry], *, query: str = "") -> None:
        from ..ui.components import render_command_palette

        render_command_palette([dict(entry) for entry in commands], query=query)

    def render_approval(self, request: "ApprovalRequest") -> None:
        from ..ui.components import render_approval

        render_approval(request)

    # --- command output ---

    def command_output(self, text: str, *, style: str = "") -> None:
        from ..ui.console import console

        if style:
            console.print(text, style=style)
        else:
            console.print(text)

    # --- streaming ---

    def streaming(self, title: str, *, visible: bool = False) -> StreamingDisplay:
        return _LegacyStreamingDisplay(self, title, visible=visible)

    # --- live tool lifecycle and agent status (TASK-008) ---

    def tool_start(
        self, call_id: str, name: str, summary: str = "", target: str = ""
    ) -> None:
        from ..ui.activity import update_live_activity

        detail = " ".join(part for part in (summary, target) if part)
        update_live_activity(detail=detail[:120])

    def tool_update(self, call_id: str, summary: str) -> None:
        from ..ui.activity import update_live_activity

        update_live_activity(detail=str(summary)[:120])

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
        from ..ui.activity import update_live_activity

        update_live_activity(detail="")

    def set_agent_status(self, status: str, detail: str = "") -> None:
        # The legacy spinner and terse status lines already communicate
        # activity; agent-status changes stay silent so terminal output is
        # unchanged. A JSONL adapter maps these to protocol `status` events.
        return None

    # --- request hooks ---

    def request_composer_input(
        self, request: ComposerInputRequest
    ) -> ComposerInputResult:
        try:
            text = self.request_input(request.prompt, kind=request.kind)
        except EOFError:
            return ComposerInputResult(request_id=request.request_id, eof=True)
        return ComposerInputResult(request_id=request.request_id, text=text)

    def request_run_approval(
        self, request: RunApprovalRequest
    ) -> RunApprovalResult:
        try:
            answer = self.request_input(request.prompt, kind=request.kind)
        except EOFError:
            return RunApprovalResult(request_id=request.request_id, eof=True)
        return RunApprovalResult(request_id=request.request_id, answer=answer)

    def request_operation_approval(
        self, request: OperationApprovalRequest
    ) -> OperationApprovalResult:
        from ..ui.activity import pause_activities

        with pause_activities():
            self.render_approval(request.approval)
            try:
                answer = self.request_input(request.prompt, kind=request.kind)
            except EOFError:
                return OperationApprovalResult(
                    request_id=request.request_id, eof=True
                )
        return OperationApprovalResult(
            request_id=request.request_id, answer=answer
        )

    def request_deletion_confirmation(
        self, request: DeletionConfirmationRequest
    ) -> DeletionConfirmationResult:
        from ..ui.activity import pause_activities

        with pause_activities():
            self.render_approval(request.approval)
            try:
                answer = self.request_input(request.prompt, kind=request.kind)
            except EOFError:
                return DeletionConfirmationResult(
                    request_id=request.request_id, eof=True
                )
        return DeletionConfirmationResult(
            request_id=request.request_id, answer=answer
        )

    def request_undo_confirmation(
        self, request: UndoConfirmationRequest
    ) -> UndoConfirmationResult:
        try:
            answer = self.request_input(request.prompt, kind=request.kind)
        except EOFError:
            return UndoConfirmationResult(
                request_id=request.request_id, eof=True
            )
        return UndoConfirmationResult(
            request_id=request.request_id, answer=answer
        )

    def request_input(self, prompt: str, *, kind: str = "input") -> str:
        from ..ui.prompts import prompt_input

        return prompt_input(prompt, kind=kind)

    def request_approval(
        self,
        request: "ApprovalRequest",
        *,
        input_fn: Callable[[str], str] | None = None,
    ) -> "ApprovalOutcome":
        from ..permissions.approval import ApprovalManager

        return ApprovalManager().prompt(request, input_fn=input_fn)
