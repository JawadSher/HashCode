"""Interactive input, framed prompt, and slash-command completion/help.

The prompt mirrors opencode's composer: a ``┃`` left rail with the active
agent and model, a placeholder on the empty line, a muted hint row, and slash
command completion. Slash-command metadata, parsing, and help are shared from
``coding_agent.runtime.commands``. Non-TTY sessions keep a plain ``input()``
fallback.
"""

import builtins
import sys

from rich.text import Text

from .console import console
from .components import COMPOSER_INPUT_ROWS
from ..config import GROQ_MODEL, PERMISSION_MODE
from ..runtime.commands import COMMANDS, Command, command_help, parse_command
from .theme_manager import theme_manager

try:
    from prompt_toolkit import PromptSession
    from prompt_toolkit.completion import Completer, Completion
    from prompt_toolkit.cursor_shapes import CursorShape
    from prompt_toolkit.filters import Condition, to_filter
    from prompt_toolkit.history import FileHistory
    from prompt_toolkit.key_binding import KeyBindings, KeyPress
    from prompt_toolkit.keys import Keys
    from prompt_toolkit.layout import Dimension, HSplit, Window
    from prompt_toolkit.layout.controls import FormattedTextControl
    from prompt_toolkit.layout.margins import Margin
    from prompt_toolkit.styles import Style
except ImportError:  # pragma: no cover
    PromptSession = FileHistory = KeyBindings = Keys = Style = Condition = None
    CursorShape = None
    Dimension = None
    HSplit = Window = FormattedTextControl = None
    to_filter = None
    Margin = None
    Completer = Completion = None

_Win32Input = _Win32ConsoleInputReader = None
if sys.platform == "win32" and PromptSession is not None:
    try:
        from prompt_toolkit.input.win32 import (
            ConsoleInputReader as _Win32ConsoleInputReader,
            Win32Input as _Win32Input,
        )
    except ImportError:  # pragma: no cover
        _Win32Input = _Win32ConsoleInputReader = None

if _Win32Input is not None:

    class _ShiftEnterConsoleInputReader(_Win32ConsoleInputReader):
        """Keep the Shift modifier for Enter in Windows console input."""

        def _event_to_key_presses(self, event):
            if (
                event.VirtualKeyCode == 13
                and event.ControlKeyState & self.SHIFT_PRESSED
            ):
                return [KeyPress(Keys.ControlJ, "\n")]
            return super()._event_to_key_presses(event)

    class _ShiftEnterWin32Input(_Win32Input):
        """Use key events so Shift+Enter stays distinct from Enter on Windows."""

        def __init__(self):
            super().__init__()
            previous_reader = self.console_input_reader
            self._use_virtual_terminal_input = False
            self.console_input_reader = _ShiftEnterConsoleInputReader()
            close = getattr(previous_reader, "close", None)
            if close is not None:
                close()


def _create_prompt_input():
    if _Win32Input is not None:
        return _ShiftEnterWin32Input()
    return None

_session = None
_mode = "build"
_mode_overridden = False
# Optional per-session metadata shown in the composer; ``None`` keeps the
# process configuration defaults.
_runtime_model: str | None = None
_runtime_provider: str | None = None
_runtime_permission: str | None = None
_palette_draft: tuple[str, int] | None = None
_EMPTY_LABELS = {"", "›"}

_COMMAND_CATEGORIES = {
    "/help": "General",
    "/theme": "Appearance",
    "/mode": "Agent",
    "/thinking": "Activity",
    "/activity": "Activity",
    "/status": "Session",
    "/tools": "Activity",
    "/undo": "Session",
    "/clear": "Session",
    "/exit": "Session",
}


class _SlashCommandCompleter(Completer):  # type: ignore[misc]
    """Complete slash commands while the composer starts with ``/``."""

    def get_completions(self, document, complete_event):
        text = document.text_before_cursor
        if not text.startswith("/") or " " in text:
            return
        for command in COMMANDS:
            if command.startswith(text):
                yield Completion(
                    command,
                    start_position=-len(text),
                    display_meta=_COMMAND_CATEGORIES.get(command, "Command"),
                )


# Keep the composer compact on wide terminals while staying responsive on
# smaller ones. Roughly matches the ~860px reference cap in terminal cells.
_MAX_COMPOSER_WIDTH = 100
_COMPOSER_WIDTH_RATIO = 0.94


def _clip_fragments(fragments, width: int):
    """Trim styled fragments so their combined text never exceeds ``width``."""
    clipped = []
    remaining = max(0, width)
    for style, text in fragments:
        if remaining <= 0:
            break
        if len(text) > remaining:
            text = text[:remaining]
        if text:
            clipped.append((style, text))
            remaining -= len(text)
    return clipped


def _metadata_line(width: int):
    """Build the model/agent row shown inside the bottom of the composer."""
    mode_label = str(_mode).capitalize()
    model = str(
        _runtime_model if _runtime_model is not None else (GROQ_MODEL or "")
    )
    provider_name = str(
        _runtime_provider if _runtime_provider is not None else "groq"
    ).strip()
    provider_label = (
        provider_name[:1].upper() + provider_name[1:].lower()
        if provider_name
        else "Groq"
    )
    provider = f"  {provider_label}"
    permission = str(
        _runtime_permission
        if _runtime_permission is not None
        else (PERMISSION_MODE or "")
    ).strip().lower()
    separator = "  ·  "
    prefix_width = 3 + len(mode_label) + len(separator)

    def build(model_text: str, show_provider: bool, show_permission: bool):
        fragments = [
            ("class:composer-fill", "   "),
            ("class:composer-mode", mode_label),
            ("class:composer-separator", separator),
            ("class:composer-model", model_text),
        ]
        if show_provider:
            fragments.append(("class:composer-provider", provider))
        if show_permission and permission:
            fragments.append(("class:composer-separator", separator))
            fragments.append(("class:composer-permission", permission))
        return fragments

    fragments = None
    for show_provider, show_permission in (
        (True, True),
        (True, False),
        (False, False),
    ):
        if show_permission and not permission:
            continue
        tail_width = (len(provider) if show_provider else 0) + (
            len(separator) + len(permission) if show_permission else 0
        )
        model_limit = width - prefix_width - tail_width
        if model_limit >= 4:
            model_text = model
            if len(model_text) > model_limit:
                model_text = model_text[: model_limit - 1] + "…"
            fragments = build(model_text, show_provider, show_permission)
            break
    if fragments is None:
        available = max(0, width - 2)
        if available > 0:
            fragments = [
                ("class:composer-fill", "   "),
                ("class:composer-mode", mode_label[:available]),
            ]
        elif width > 0:
            fragments = [("class:composer-fill", " " * width)]
        else:
            fragments = []

    fragments = _clip_fragments(fragments, width)
    used = sum(len(text) for _style, text in fragments)
    if used < width:
        fragments.append(("class:composer-fill", " " * (width - used)))
    return fragments


def _footer_line(width: int):
    """Build the right-aligned shortcut row shown below the composer."""
    full = [
        ("class:composer-key", "shift+tab"),
        ("class:composer-hint", " agents"),
        ("class:composer-hint", "  "),
        ("class:composer-key", "ctrl+p"),
        ("class:composer-hint", " commands"),
        ("class:composer-hint", "  "),
        ("class:composer-key", "shift+enter"),
        ("class:composer-hint", " newline"),
    ]
    medium = [
        ("class:composer-key", "shift+tab"),
        ("class:composer-hint", " agents"),
        ("class:composer-hint", "  "),
        ("class:composer-key", "ctrl+p"),
        ("class:composer-hint", " commands"),
    ]
    compact = [
        ("class:composer-key", "shift+tab"),
        ("class:composer-hint", " agents"),
        ("class:composer-hint", "  "),
        ("class:composer-key", "ctrl+p"),
        ("class:composer-hint", " commands"),
    ]
    keys_only = [
        ("class:composer-key", "shift+tab"),
        ("class:composer-hint", "  "),
        ("class:composer-key", "ctrl+p"),
    ]
    ctrl_only = [("class:composer-key", "ctrl+p")]
    hints = []
    for candidate in (full, medium, compact, keys_only, ctrl_only):
        if width >= sum(len(text) for _style, text in candidate):
            hints = candidate
            break
    hints_width = sum(len(text) for _style, text in hints)

    fragments = []
    if not hints:
        fragments.append(("class:composer-hint", " " * width))
    elif width >= hints_width + 2:
        fragments.append(("class:composer-hint", "~"))
        fragments.append(("class:composer-hint", " " * (width - 1 - hints_width)))
        fragments.extend(hints)
    else:
        fragments.append(("class:composer-hint", " " * (width - hints_width)))
        fragments.extend(hints)
    return _clip_fragments(fragments, width)


def _prompt_toolbar():
    """Build the composer metadata row and its right-aligned footer."""
    width = _composer_width()
    return _metadata_line(max(1, width - 2)) + [("", "\n")] + _footer_line(width)


def _terminal_width() -> int:
    width = console.width
    if _session is not None:
        try:
            width = _session.app.output.get_size().columns
        except AttributeError, OSError, RuntimeError:
            pass
    try:
        width = int(width)
    except TypeError, ValueError:
        width = 80
    return max(1, width)


def _composer_width() -> int:
    """Return the responsive, capped width available inside the composer."""
    width = _terminal_width()
    return max(
        1,
        min(int(width * _COMPOSER_WIDTH_RATIO), _MAX_COMPOSER_WIDTH, width),
    )


if Margin is not None:

    class _ComposerGutter(Margin):
        """Center the composer by keeping its unused columns outside the panel."""

        def __init__(self, side: str) -> None:
            self._side = side

        def get_width(self, get_ui_content) -> int:
            leftover = max(0, _terminal_width() - _composer_width())
            left = leftover // 2
            return left if self._side == "left" else leftover - left

        def create_margin(self, window_render_info, width: int, height: int):
            if width <= 0:
                return []
            return [
                ("class:composer-gutter", " " * width),
                ("", "\n"),
            ] * max(1, height)

    class _ComposerRail(Margin):
        """Paint one continuous blue rail beside the complete composer panel."""

        def get_width(self, get_ui_content) -> int:
            return 1

        def create_margin(self, window_render_info, width: int, height: int):
            return [
                ("class:composer-rail", "▌" * width),
                ("", "\n"),
            ] * max(1, height)

    class _ComposerPadding(Margin):
        """Reserve one panel-colored cell on the inner right edge."""

        def get_width(self, get_ui_content) -> int:
            return 1

        def create_margin(self, window_render_info, width: int, height: int):
            return [
                ("class:composer-padding", " " * width),
                ("", "\n"),
            ] * max(1, height)

def _replace_layout_item(container, target, replacement) -> bool:
    """Replace a layout child while preserving its conditional containers."""
    if container is target:
        return True
    children = getattr(container, "children", None)
    if isinstance(children, list):
        for index, child in enumerate(children):
            if child is target:
                children[index] = replacement
                return True
            if _replace_layout_item(child, target, replacement):
                return True
    content = getattr(container, "content", None)
    if content is not None:
        if content is target:
            container.content = replacement
            return True
        if _replace_layout_item(content, target, replacement):
            return True
    return False


def _install_composer_layout() -> None:
    """Use separate layout rows for input padding, metadata, gap, and footer."""
    if HSplit is None or Window is None or FormattedTextControl is None:
        return
    windows = list(_session.layout.find_all_windows())
    toolbar_window = next(
        (
            window
            for window in windows
            if getattr(window.content, "style", None)
            == "class:bottom-toolbar.text"
            or window.style == "class:bottom-toolbar"
        ),
        None,
    )
    if toolbar_window is not None and not getattr(
        toolbar_window, "_hashcode_split_toolbar", False
    ):
        toolbar_rows = [
            Window(
                FormattedTextControl(
                    lambda: _metadata_line(max(1, _composer_width() - 2))
                ),
                style="class:composer-panel",
                height=Dimension.exact(1),
            ),
            Window(
                height=Dimension.exact(1),
                style="class:composer-panel",
            ),
            Window(
                height=Dimension.exact(1),
                style="class:composer-gap",
            ),
            Window(
                FormattedTextControl(lambda: _footer_line(_composer_width())),
                style="class:composer-toolbar",
                height=Dimension.exact(1),
            ),
        ]
        parts = ("metadata", "panel-bottom-padding", "gap", "footer")
        for row, part in zip(toolbar_rows, parts):
            row._hashcode_toolbar_part = part
        wrapper = HSplit(toolbar_rows)
        if _replace_layout_item(_session.layout.container, toolbar_window, wrapper):
            toolbar_window._hashcode_split_toolbar = True


def _prompt_style():
    return Style.from_dict(
        {
            # Reset prompt_toolkit's default ``bottom-toolbar: reverse`` style,
            # which otherwise turns the composer panel into a light bar.
            "bottom-toolbar": "noreverse #F5F5F5",
            "bottom-toolbar.text": "noreverse #F5F5F5",
            "prompt": "bg:#202020 #F5F5F5",
            "prompt.mode": "bg:#202020 bold #F5F5F5",
            "prompt.meta": "bg:#202020 #858585",
            "prompt.border": "#292929",
            "prompt.permission": "bg:#202020 #d29922 bold",
            "prompt.danger": "bg:#202020 #f85149 bold",
            "prompt.input": "bg:#202020 bold #F5F5F5",
            "composer-panel": "noreverse bg:#202020 #F5F5F5",
            "composer-toolbar": "noreverse #F5F5F5",
            "composer-padding": "noreverse bg:#202020",
            "composer-gap": "noreverse",
            "placeholder": "bg:#202020 #858585",
            "composer-fill": "bg:#202020 #F5F5F5",
            "composer-rail": "noreverse #568BFF bg:#202020",
            "composer-mode": "bg:#202020 #568BFF bold",
            "composer-model": "bg:#202020 #F5F5F5",
            "composer-provider": "bg:#202020 #858585",
            "composer-separator": "bg:#202020 #858585",
            "composer-permission": "bg:#202020 #858585",
            "composer-gutter": "noreverse",
            "composer-footer": "#858585",
            "composer-hint": "#858585",
            "composer-key": "#F5F5F5 bold",
            "completion-menu.completion": "bg:#202020 #F5F5F5",
            "completion-menu.completion.current": "bg:#292929 #F5F5F5",
            "completion-menu.meta.completion": "bg:#202020 #858585",
            "completion-menu.meta.completion.current": "bg:#292929 #858585",
        }
    )


def _prompt_message(message: str, kind: str = "input"):
    """Build the composer text: a framed meta line or a framed question."""
    label = message.strip()
    if kind in {"approval", "danger"}:
        rail = "prompt.danger" if kind == "danger" else "prompt.permission"
        return [
            (f"class:{rail}", "┃"),
            ("class:prompt", f" {label}"),
            ("", "\n"),
            (f"class:{rail}", "┃"),
            ("class:prompt.input", " › "),
        ]
    if label and label not in _EMPTY_LABELS:
        return [("class:composer-rail", "┃"), ("class:prompt", f" {label} ")]
    return [
        ("", "\n"),
        ("class:prompt.input", "   "),
    ]


def _prompt_continuation(width, line_number, is_soft_wrap):
    return [("class:prompt.input", "   ")]


def _prompt_placeholder(message: str):
    if message.strip() in _EMPTY_LABELS:
        available = max(0, _composer_width() - 5)
        for candidate in (
            "Ask anything...  ( /help for commands )",
            "Ask anything...",
            "Ask...",
        ):
            # Leave a spare cell so the placeholder never soft-wraps onto a
            # continuation row when it exactly fills the composer.
            if len(candidate) < available:
                return candidate
        return "Ask" if available > 3 else ""
    return None


def _multiline_key_bindings(*, palette_enabled: bool = True):
    """Bind multiline input and the optional Ctrl+P command picker."""
    if KeyBindings is None:
        return None
    bindings = KeyBindings()

    @bindings.add(Keys.ControlJ)
    def _insert_newline(event) -> None:
        event.current_buffer.insert_text("\n")

    def _delete_before_cursor(event) -> None:
        """Delete the previous character, including a preceding newline."""
        event.current_buffer.delete_before_cursor(count=1)

    # Some terminal emulators report Backspace as Control-H. Handle both key
    # names explicitly so deleting at the start of a line joins it to the one
    # above, matching ordinary text editor behavior.
    @bindings.add(Keys.Backspace)
    def _backspace(event) -> None:
        _delete_before_cursor(event)

    if palette_enabled:
        # Terminals that disambiguate modified Enter keys (xterm
        # modifyOtherKeys / kitty) still arrive as ControlM, but keep the raw
        # sequence as key data so Shift+Enter and Ctrl+Enter can add a line
        # while plain Enter submits.
        newline_enter_sequences = {
            "\x1b[27;2;13~",  # Shift + Enter
            "\x1b[27;5;13~",  # Ctrl + Enter
            "\x1b[27;6;13~",  # Ctrl + Shift + Enter
        }

        @bindings.add(Keys.ControlM)
        def _submit_or_newline(event) -> None:
            buffer = event.current_buffer
            if buffer.complete_state is not None:
                completion = buffer.complete_state.current_completion
                if completion is not None:
                    buffer.apply_completion(completion)
                else:
                    buffer.cancel_completion()
                return
            data = event.key_sequence[-1].data if event.key_sequence else ""
            if data in newline_enter_sequences:
                buffer.insert_text("\n")
            else:
                buffer.validate_and_handle()

        @bindings.add(Keys.Escape, Keys.ControlM)
        def _alt_enter_newline(event) -> None:
            event.current_buffer.insert_text("\n")

    if palette_enabled:

        @bindings.add(Keys.BackTab)
        def _cycle_agent_mode(event) -> None:
            global _mode, _mode_overridden
            modes = ("build", "plan", "explore", "review")
            _mode = modes[(modes.index(_mode) + 1) % len(modes)]
            _mode_overridden = True
            event.app.invalidate()

    if palette_enabled:

        @bindings.add(Keys.ControlP)
        def _open_command_palette(event) -> None:
            global _palette_draft
            buffer = event.current_buffer
            if _palette_draft is None:
                _palette_draft = (buffer.text, buffer.cursor_position)
            buffer.text = "/"
            buffer.cursor_position = 1
            buffer.start_completion(select_first=True)

        @bindings.add(Keys.Escape, filter=Condition(lambda: _palette_draft is not None))
        def _close_command_palette(event) -> None:
            global _palette_draft
            text, cursor_position = _palette_draft
            buffer = event.current_buffer
            buffer.text = text
            buffer.cursor_position = min(cursor_position, len(text))
            _palette_draft = None

    return bindings


def set_mode(mode: str, *, override: bool = True) -> None:
    """Set the active prompt mode, optionally marking it as a user override."""
    global _mode, _mode_overridden
    _mode = mode
    _mode_overridden = override


def get_mode() -> str:
    return _mode


def has_mode_override() -> bool:
    return _mode_overridden


def set_session_display_metadata(
    *,
    model: str | None = None,
    provider: str | None = None,
    permission_mode: str | None = None,
) -> None:
    """Set session-restored model/provider/permission values for the composer."""
    global _runtime_model, _runtime_provider, _runtime_permission
    _runtime_model = model
    _runtime_provider = provider
    _runtime_permission = permission_mode


def reset_session_display_metadata() -> None:
    """Return the composer metadata to process configuration defaults."""
    set_session_display_metadata()


def _plain_input(message: str) -> str:
    label = message if message.strip() else "\n› "
    try:
        return builtins.input(label)
    except KeyboardInterrupt:
        console.print(Text("\nInput cancelled.", style="warning"))
        return ""


def _apply_session_layout(*, composer: bool = True) -> None:
    """Size the composer and apply terminal-cell padding and spacing."""
    # Completion menus float over the composer; never reserve extra input rows.
    _session.reserve_space_for_menu = 0
    _install_composer_layout()
    left_margin = _ComposerGutter("left") if Margin is not None else None
    right_margin = _ComposerGutter("right") if Margin is not None else None
    rail_margin = _ComposerRail() if Margin is not None else None
    padding_margin = _ComposerPadding() if Margin is not None else None
    for window in _session.layout.find_all_windows():
        control = window.content
        is_input = getattr(control, "buffer", None) is _session.default_buffer
        toolbar_part = getattr(window, "_hashcode_toolbar_part", None)
        is_toolbar = (
            getattr(control, "style", None) == "class:bottom-toolbar.text"
            or window.style == "class:bottom-toolbar"
        )
        if not (is_input or toolbar_part or is_toolbar):
            continue
        if is_input or toolbar_part in {"metadata", "panel-bottom-padding"}:
            window.style = "class:composer-panel"
        elif toolbar_part == "gap":
            window.style = "class:composer-gap"
        else:
            window.style = "class:composer-toolbar"
        window.width = None
        # Without this, prompt_toolkit's root HSplit grows the input window to
        # fill all remaining terminal rows instead of staying content-sized.
        if to_filter is not None:
            window.dont_extend_height = to_filter(True)
        if composer and is_input:
            if Dimension is not None:
                window.height = Dimension(min=COMPOSER_INPUT_ROWS)
            if left_margin is not None and right_margin is not None:
                window.left_margins = [left_margin, rail_margin]
                window.right_margins = [padding_margin, right_margin]
        elif composer and (toolbar_part or is_toolbar):
            if left_margin is not None and right_margin is not None:
                if toolbar_part in {"metadata", "panel-bottom-padding"}:
                    window.left_margins = [left_margin, rail_margin]
                    window.right_margins = [padding_margin, right_margin]
                else:
                    window.left_margins = [left_margin]
                    window.right_margins = [right_margin]
        else:
            # Inline approval prompts stay flush with the conversation column.
            window.left_margins = []
            window.right_margins = []


def prompt_input(message: str, *, input_fn=None, kind: str = "input") -> str:
    if input_fn is not None:
        return input_fn(message)
    if not getattr(sys.stdin, "isatty", lambda: False)() or PromptSession is None:
        return _plain_input(message)
    global _session
    if _session is None:
        path = theme_manager.path.parent / "history"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            history = FileHistory(str(path))
        except OSError, RuntimeError:
            history = None
        try:
            _session = PromptSession(
                history=history,
                input=_create_prompt_input(),
                style=_prompt_style(),
                cursor=(
                    CursorShape.BLINKING_BLOCK if CursorShape is not None else None
                ),
                reserve_space_for_menu=0,
            )
        except Exception:
            # Some embedded terminals report TTY input without exposing a usable
            # native console. Fall back to ordinary input in that case.
            return _plain_input(message)
    is_main = message.strip() in _EMPTY_LABELS
    try:
        _apply_session_layout(composer=is_main)
    except Exception:
        pass
    placeholder = _prompt_placeholder(message)
    options = {
        "multiline": is_main,
        "key_bindings": _multiline_key_bindings(palette_enabled=is_main),
        "bottom_toolbar": _prompt_toolbar if is_main else None,
        "placeholder": placeholder,
        "prompt_continuation": _prompt_continuation,
    }
    if placeholder is not None:
        # Keep the placeholder argument as plain text for callers, then style
        # it as muted inside the composer once the prompt application starts.
        def _style_placeholder() -> None:
            current = _session.placeholder
            if isinstance(current, str) and current:
                _session.placeholder = [("class:placeholder", current)]

        options["pre_run"] = _style_placeholder
    else:
        _session.placeholder = None
    if is_main and Completer is not None:
        options["completer"] = _SlashCommandCompleter()
        options["complete_while_typing"] = True
    try:
        # The submitted request is rendered once in the framed transcript;
        # approvals keep their question visible after the answer is entered.
        _session.erase_when_done = is_main
        result = _session.prompt(_prompt_message(message, kind), **options)
        return result
    except KeyboardInterrupt:
        console.print(Text("\nInput cancelled.", style="warning"))
        return ""
    finally:
        global _palette_draft
        _palette_draft = None
