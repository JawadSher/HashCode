"""Slash-command semantics shared by the legacy and backend presentations.

The command service owns parsing, command dispatch, state updates, and
structured outcomes. It never writes to the terminal directly: every visible
result and side effect goes through the active :class:`Presentation`
(rendering, theme application, clear-screen, activity toggles, and
confirmation requests). Rollback continues to use ``ChangeJournal`` and the
existing state fields; no undo logic is duplicated here.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..events import emit_event
from ..modes import normalize_mode
from ..presentation import get_presenter
from ..presentation.requests import UndoConfirmationRequest
from ..tools.change_tracker import ChangeJournal

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..presentation import Presentation
    from ..state import AgentState


_COMMANDS: tuple[str, ...] = (
    "/help",
    "/theme",
    "/mode",
    "/thinking",
    "/activity",
    "/status",
    "/tools",
    "/undo",
    "/clear",
    "/exit",
)
COMMANDS = _COMMANDS

_EXIT_ALIASES = frozenset({"exit", "quit", "q"})
_UNDO_YES = frozenset({"y", "yes"})


@dataclass(frozen=True)
class Command:
    """A parsed slash command name and optional stripped argument."""

    name: str
    argument: str = ""


@dataclass(frozen=True)
class CommandOutput:
    """One visible command-result line emitted through the presenter."""

    text: str
    style: str = ""


@dataclass(frozen=True)
class CommandEvent:
    """One structured side effect that a backend adapter can observe."""

    kind: str
    name: str = ""
    value: str = ""
    enabled: bool | None = None


@dataclass(frozen=True)
class CommandResult:
    """Structured outcome of one input line handled by ``CommandService``.

    ``handled`` is false for ordinary (non-command) requests. Commands that
    ask to leave the interactive loop set ``should_exit``; every other handled
    command continues. ``outputs`` records visible command lines and ``events``
    records side effects (theme/mode/activity/clear/undo/exit/unknown) without
    requiring terminal access.
    """

    handled: bool
    command: str = ""
    argument: str = ""
    should_exit: bool = False
    outputs: tuple[CommandOutput, ...] = ()
    events: tuple[CommandEvent, ...] = ()
    theme: str | None = None
    mode: str | None = None
    cleared: bool = False
    activity_enabled: bool | None = None
    undo_status: str | None = None

    @property
    def should_continue(self) -> bool:
        return not self.should_exit

    @property
    def exit_requested(self) -> bool:
        return self.should_exit

    @property
    def clear_requested(self) -> bool:
        return self.cleared


def parse_command(value: str) -> Command | None:
    """Parse a leading ``/`` command, returning ``None`` for ordinary text."""
    text = value.strip()
    if not text.startswith("/"):
        return None
    parts = text[1:].split(maxsplit=1)
    return Command(
        parts[0].lower() if parts else "",
        parts[1].strip() if len(parts) > 1 else "",
    )


def command_help() -> str:
    """Return the existing slash-command help text."""
    return (
        "Ctrl+P  search commands; Esc restores the current draft\n"
        "Shift+Enter  add a new line (Ctrl+J and Alt+Enter work too)\n"
        "/help      show this command list\n"
        "/theme     list themes, or switch with /theme <name>\n"
        "/mode      show mode, or switch build | plan | explore | review\n"
        "/thinking  alias for safe /activity details\n"
        "/activity  show or hide observable tool activity\n"
        "/tools     alias for /activity\n"
        "/status    show the current session state\n"
        "/undo      undo this session's tracked changes\n"
        "/clear     clear the terminal\n"
        "/exit      leave HashCode"
    )


def undo_confirmation_prompt(change_count: int) -> str:
    """Return the exact confirmation prompt used by ``/undo``."""
    return f"\nUndo {change_count} tracked change(s) from this session?  yes / no: "


def request_undo_confirmation(presenter: "Presentation", change_count: int) -> str:
    """Collect the raw ``/undo`` answer through the typed presenter request."""
    prompt = undo_confirmation_prompt(change_count)
    result = presenter.request_undo_confirmation(
        UndoConfirmationRequest(
            prompt=prompt,
            change_count=change_count,
            kind="approval",
            choices=("yes", "no"),
        )
    )
    if result.eof or result.cancelled:
        return ""
    return result.answer or ""


def _print_undo_result(
    result: dict[str, Any], output: Callable[[str, str], None]
) -> None:
    """Render a concise summary of a session undo attempt."""
    restored = list(result.get("restored") or [])
    deleted = list(result.get("deleted") or [])
    skipped = list(result.get("skipped") or [])
    conflicts = list(result.get("conflicts") or [])
    errors = list(result.get("errors") or [])
    counts = (
        f"restored {len(restored)}, removed {len(deleted)}"
        + (f", skipped {len(skipped)}" if skipped else "")
    )
    if result.get("success"):
        output(f"Undo complete: {counts}.", "success")
        return
    output(
        f"Undo incomplete ({counts}); conflicting paths were preserved instead "
        "of being overwritten.",
        "warning",
    )
    for conflict in conflicts[:10]:
        output(
            f"  conflict: {conflict.get('path')} ({conflict.get('reason')})",
            "warning",
        )
    for error in errors[:10]:
        output(
            f"  error: {error.get('path')} ({error.get('error')})",
            "error",
        )


def undo_session_changes(
    state: "AgentState",
    *,
    presenter: "Presentation | None" = None,
    confirmation: Callable[["Presentation", int], str] | None = None,
    output: Callable[[str, str], None] | None = None,
    emit: Callable[..., Any] | None = None,
) -> str:
    """Confirm and roll back the session's tracked changes from ``/undo``.

    Returns one of ``"nothing"``, ``"cancelled"``, ``"complete"``, or
    ``"incomplete"``. The actual restore/delete/conflict logic remains in
    :meth:`ChangeJournal.rollback`.
    """
    presenter = presenter or get_presenter()
    confirmation = confirmation or request_undo_confirmation
    emit = emit or emit_event
    if output is None:

        def output(text: str, style: str = "") -> None:
            if style:
                presenter.command_output(text, style=style)
            else:
                presenter.command_output(text)

    journal = state.change_journal
    if not isinstance(journal, ChangeJournal) or not journal.changes:
        output(
            "Nothing to undo; no tracked changes remain in this session.",
            "muted",
        )
        return "nothing"

    changes = list(journal.changes)
    output(f"Tracked changes in this session ({len(changes)}):", "muted")
    for change in reversed(changes[-10:]):
        output(f"  {change.action}  {change.path}", "muted")
    if len(changes) > 10:
        output(f"  ... and {len(changes) - 10} more", "muted")

    answer = confirmation(presenter, len(changes)).strip().lower()
    if answer not in _UNDO_YES:
        output("Undo cancelled; no files were changed.", "muted")
        emit(
            "rollback_cancelled",
            source="slash_command",
            tracked=len(changes),
        )
        return "cancelled"

    result = journal.rollback()
    state.change_summary = journal.summary()
    emit(
        "rollback",
        source="slash_command",
        success=bool(result.get("success")),
        restored=list(result.get("restored") or []),
        deleted=list(result.get("deleted") or []),
        skipped=list(result.get("skipped") or []),
        conflicts=list(result.get("conflicts") or []),
        errors=list(result.get("errors") or []),
    )
    _print_undo_result(result, output)
    return "complete" if result.get("success") else "incomplete"


def _resolve_theme_manager():
    from ..ui.theme_manager import theme_manager

    return theme_manager


def _resolve_themes() -> Mapping[str, Any]:
    from ..ui.theme import THEMES

    return THEMES


def _resolve_set_mode() -> Callable[[str], None]:
    from ..ui.prompts import set_mode

    return set_mode


class CommandService:
    """Execute slash commands through the active presentation boundary.

    Dependencies are injectable for tests and for the graph node's existing
    monkeypatch seams. With no explicit dependencies the service resolves the
    active presenter, theme manager, theme catalog, and prompt-mode setter
    lazily on use.
    """

    def __init__(
        self,
        *,
        presenter: "Presentation | None" = None,
        theme_manager: Any | None = None,
        themes: Mapping[str, Any] | None = None,
        set_mode: Callable[[str], None] | None = None,
        emit_event: Callable[..., Any] | None = None,
        undo_confirmation: Callable[["Presentation", int], str] | None = None,
    ) -> None:
        self._presenter = presenter
        self._theme_manager_dep = theme_manager
        self._themes_dep = themes
        self._set_mode = set_mode
        self._emit_event = emit_event
        self._undo_confirmation = undo_confirmation

    def _get_theme_manager(self):
        if self._theme_manager_dep is None:
            self._theme_manager_dep = _resolve_theme_manager()
        return self._theme_manager_dep

    def _get_themes(self) -> Mapping[str, Any]:
        if self._themes_dep is None:
            self._themes_dep = _resolve_themes()
        return self._themes_dep

    def _set_prompt_mode(self, mode: str) -> None:
        setter = self._set_mode or _resolve_set_mode()
        setter(mode)

    def _emit(self, event: str, **payload: Any) -> None:
        emitter = self._emit_event
        if emitter is None:
            emitter = emit_event
        emitter(event, **payload)

    def execute(
        self,
        state: "AgentState",
        text: str,
        *,
        presenter: "Presentation | None" = None,
    ) -> CommandResult:
        """Handle one raw input line for ``state``.

        Ordinary input returns ``CommandResult(handled=False)`` unchanged. A
        recognized slash command (including bare ``exit``/``quit``/``q`` and
        unknown slash commands) is fully executed, updates state exactly as
        the legacy node did, and returns its structured outcome.
        """
        raw = str(text or "").strip()
        if not raw:
            return CommandResult(handled=False)
        request_text = "/exit" if raw.lower() in _EXIT_ALIASES else raw
        command = parse_command(request_text)
        if command is None:
            return CommandResult(handled=False)

        active = presenter or self._presenter or get_presenter()
        outputs: list[CommandOutput] = []
        events: list[CommandEvent] = []

        def output(text: str, style: str = "") -> None:
            if style:
                active.command_output(text, style=style)
            else:
                active.command_output(text)
            outputs.append(CommandOutput(text, style))

        def finish(
            *,
            command_name: str | None = None,
            should_exit: bool = False,
            theme: str | None = None,
            mode: str | None = None,
            cleared: bool = False,
            activity_enabled: bool | None = None,
            undo_status: str | None = None,
        ) -> CommandResult:
            result = CommandResult(
                handled=True,
                command=command_name if command_name is not None else command.name,
                argument=command.argument,
                should_exit=should_exit,
                outputs=tuple(outputs),
                events=tuple(events),
                theme=theme,
                mode=mode,
                cleared=cleared,
                activity_enabled=activity_enabled,
                undo_status=undo_status,
            )
            observer = getattr(active, "observe_command_result", None)
            if callable(observer):
                observer(result)
            return result

        if command.name in _EXIT_ALIASES:
            output("Goodbye.", "muted")
            state.user_request = ""
            state.execution_status = "exited"
            events.append(CommandEvent("exit", name="exit"))
            return finish(command_name="exit", should_exit=True)

        if command.name == "help":
            output(command_help())
            return finish()

        if command.name == "theme":
            manager = self._get_theme_manager()
            themes = self._get_themes()
            if not command.argument:
                for name, definition in themes.items():
                    output(f"{name}: {definition.description}")
            elif manager.select(command.argument):
                active.apply_theme(manager.name)
                events.append(CommandEvent("theme", name=manager.name))
                output(f"Theme set to {manager.name}.")
            else:
                output(
                    f"Unknown theme '{command.argument}'. "
                    f"Available: {', '.join(themes)}"
                )
            return finish(theme=manager.name)

        if command.name == "mode":
            if not command.argument:
                output(f"Agent mode: {state.agent_mode}")
            else:
                mode = normalize_mode(command.argument)
                if mode != command.argument.lower():
                    output(
                        "Unknown mode. Choose build, plan, explore, or review."
                    )
                else:
                    state.agent_mode = mode
                    self._set_prompt_mode(mode)
                    events.append(CommandEvent("mode", name=mode))
                    output(f"Agent mode set to {mode}.")
            return finish(mode=state.agent_mode)

        if command.name == "thinking":
            output(
                "Private model reasoning is hidden. Showing observable tool "
                "activity instead.",
                "muted",
            )
            enabled = bool(active.toggle_tool_activity(command.argument))
            events.append(
                CommandEvent(
                    "activity",
                    name="thinking",
                    value=command.argument,
                    enabled=enabled,
                )
            )
            return finish(activity_enabled=enabled)

        if command.name in {"activity", "tools"}:
            enabled = bool(active.toggle_tool_activity(command.argument))
            events.append(
                CommandEvent(
                    "activity",
                    name=command.name,
                    value=command.argument,
                    enabled=enabled,
                )
            )
            return finish(activity_enabled=enabled)

        if command.name == "status":
            manager = self._get_theme_manager()
            output(
                f"Ready \u00b7 mode: {state.agent_mode} "
                f"\u00b7 theme: {manager.name}"
            )
            return finish(theme=manager.name, mode=state.agent_mode)

        if command.name == "undo":
            status = undo_session_changes(
                state,
                presenter=active,
                confirmation=self._undo_confirmation,
                output=output,
                emit=self._emit,
            )
            events.append(CommandEvent("undo", value=status))
            return finish(undo_status=status)

        if command.name == "clear":
            active.clear()
            events.append(CommandEvent("clear", name="clear"))
            return finish(cleared=True)

        output(
            f"Unknown command '/{command.name}'. Type /help for available "
            "commands."
        )
        events.append(CommandEvent("unknown", name=command.name))
        return finish()


def execute_command(
    state: "AgentState",
    text: str,
    *,
    presenter: "Presentation | None" = None,
    **dependencies: Any,
) -> CommandResult:
    """Convenience wrapper executing one input line with a fresh service."""
    return CommandService(presenter=presenter, **dependencies).execute(
        state, text, presenter=presenter
    )


__all__ = [
    "COMMANDS",
    "Command",
    "CommandEvent",
    "CommandOutput",
    "CommandResult",
    "CommandService",
    "command_help",
    "execute_command",
    "parse_command",
    "request_undo_confirmation",
    "undo_confirmation_prompt",
    "undo_session_changes",
]
