"""Live terminal activity spinner and a collapsible tool-activity drawer.

The spinner is a one-line, in-place animation shown while a slow LLM or tool
call is running. Observable tool calls are summarized after the agent loop and
can be expanded with ``/activity``. Private model reasoning is never rendered.
"""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

from rich.text import Text

from .components import glyph
from .console import console

_SPINNER_UNICODE = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
_SPINNER_ASCII = "|/-\\"

_expanded = False
_last_thinking: "ThinkingDrawer | None" = None
_activity_expanded = False
_last_activity: list[dict[str, str]] = []
_active_activities: set["Activity"] = set()
_activity_pause_lock = threading.RLock()
_activity_pause_count = 0


def _spinner_frames() -> str:
    return glyph(_SPINNER_UNICODE, _SPINNER_ASCII)


class Activity:
    """Animated one-line status shown while a slow call is running.

    Shows one current, useful status at a time (for example "Reading files"
    or "Running command") without repeating placeholder "Thinking…" lines.
    """

    def __init__(self, label: str = "Working", detail: str = "") -> None:
        self.label = label
        self.detail = detail
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._thread: threading.Thread | None = None
        self._enabled = bool(console.is_terminal)

    def update(self, *, label: str | None = None, detail: str | None = None) -> None:
        with self._lock:
            if label is not None:
                self.label = label
            if detail is not None:
                self.detail = detail

    def _line(self, frame: str) -> str:
        with self._lock:
            detail = f"  {self.detail}" if self.detail else ""
            return f"{frame} {self.label}…{detail}"

    def _spin(self) -> None:
        frames = _spinner_frames()
        index = 0
        while not self._stop.wait(0.1):
            if self._paused.is_set():
                continue
            sys.stdout.write("\r\x1b[K" + self._line(frames[index % len(frames)]))
            sys.stdout.flush()
            index += 1

    def __enter__(self) -> "Activity":
        with _activity_pause_lock:
            _active_activities.add(self)
            if _activity_pause_count:
                self._paused.set()
        if self._enabled and self._thread is None:
            self._thread = threading.Thread(target=self._spin, daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        with _activity_pause_lock:
            _active_activities.discard(self)
        if self._thread is None or self._stop.is_set():
            return
        self._stop.set()
        self._thread.join(timeout=0.5)
        sys.stdout.write("\r\x1b[K")
        sys.stdout.flush()


def activity(label: str = "Working", detail: str = "") -> Activity:
    """Return a context manager that animates a status line on real terminals.

    The label should describe the current observable work (for example
    "Reading files" or "Running command"), not private model reasoning.
    """
    return Activity(label, detail)


@contextmanager
def pause_activities() -> Iterator[None]:
    """Suspend active spinners while the UI waits for human input."""
    global _activity_pause_count
    should_clear = False
    with _activity_pause_lock:
        _activity_pause_count += 1
        for current in _active_activities:
            current._paused.set()
            should_clear = should_clear or current._thread is not None
    if should_clear and getattr(sys.stdout, "isatty", lambda: False)():
        sys.stdout.write("\r\x1b[K")
        sys.stdout.flush()
    try:
        yield
    finally:
        with _activity_pause_lock:
            _activity_pause_count -= 1
            if not _activity_pause_count:
                for current in _active_activities:
                    current._paused.clear()


def update_live_activity(
    *, label: str | None = None, detail: str | None = None
) -> None:
    """Update the label/detail of every active spinner in place.

    Used by the live tool-lifecycle presentation hooks so the current
    observable tool call is reflected by the existing spinner without any
    new printed output. Safe while activities are paused for input.
    """
    with _activity_pause_lock:
        activities = list(_active_activities)
    for current in activities:
        current.update(label=label, detail=detail)


class ThinkingDrawer:
    """Show a safe work-phase label without retaining private reasoning."""

    def __init__(self, title_hint: str = "Thinking") -> None:
        self.title_hint = title_hint
        self.started = time.monotonic()

    def add(self, _chunk: str) -> None:
        """Accept a provider callback without retaining its reasoning text."""

    @property
    def text(self) -> str:
        return ""

    def title(self) -> str:
        return self.title_hint[:72]

    def elapsed(self) -> int:
        return max(1, round(time.monotonic() - self.started))

    def render(self, *, expanded: bool | None = None) -> None:
        """Print the drawer line, or its full contents when expanded."""
        global _last_thinking
        _last_thinking = self
        show = _expanded if expanded is None else expanded
        header = (
            f"{glyph('▾', 'v')} Working · {self.title()} · {self.elapsed()}s"
            if show
            else f"{glyph('▸', '>')} Working · {self.title()} · {self.elapsed()}s "
            "· /activity for tool details"
        )
        console.print(Text(header, style="muted"))
        if show:
            console.print(
                Text(
                    "  Private model reasoning is hidden; observable tool calls are available with /activity.",
                    style="muted",
                )
            )


def toggle_thinking(argument: str = "") -> bool:
    """Toggle the thinking drawer; ``on``/``off`` force a state."""
    global _expanded
    value = argument.strip().lower()
    if value in {"on", "show", "expand", "open"}:
        _expanded = True
    elif value in {"off", "hide", "collapse", "close"}:
        _expanded = False
    else:
        _expanded = not _expanded
    if _expanded and _last_thinking is not None:
        _last_thinking.render(expanded=True)
    elif not _expanded:
        console.print(Text("Progress details are now collapsed.", style="muted"))
    return _expanded


def thinking_expanded() -> bool:
    return _expanded


def reset_thinking() -> None:
    """Forget the previous drawer at the start of a new task."""
    global _last_thinking, _last_activity, _activity_expanded
    _last_thinking = None
    _last_activity = []
    _activity_expanded = False


def render_tool_activity(entries: list[dict[str, str]]) -> None:
    """Render a truthful, collapsible summary of executed tool calls.

    Counts and details are built from real tool events only. Related tool
    events are grouped into a compact summary (for example "+4 commands,
    4 reads") and can be expanded to show the actual operations and results.
    Running, completed, failed, and cancelled actions are visually
    distinguishable.
    """
    global _last_activity
    if not entries:
        return
    _last_activity = [dict(entry) for entry in entries]
    groups: dict[str, int] = {}
    for entry in entries:
        groups[entry.get("group", "other")] = groups.get(
            entry.get("group", "other"), 0
        ) + 1
    summary = [f"+{len(entries)} calls"]
    labels = {
        "reads": ("read", "reads"),
        "commands": ("command", "commands"),
        "edits": ("edit", "edits"),
        "writes": ("write", "writes"),
        "deletes": ("delete", "deletes"),
        "searches": ("search", "searches"),
    }
    for name, count in groups.items():
        if not count:
            continue
        singular, plural = labels.get(name, (f"{name} action", f"{name} actions"))
        summary.append(f"{count} {singular if count == 1 else plural}")
    marker = glyph("▾", "v") if _activity_expanded else glyph("▸", ">")
    suffix = "" if _activity_expanded else "  ·  /activity to expand"
    console.print(Text(f"{marker} " + "  ·  ".join(summary) + suffix, style="muted"))
    if _activity_expanded:
        for entry in entries:
            label = entry.get("label", "Tool call")
            target = entry.get("target", "")
            result = entry.get("status", "completed")
            detail = f"  {label}"
            if target:
                detail += f"  ·  {target}"
            line = Text(f"  {glyph('·', '-')} {detail}  ", style="muted")
            result_style = {
                "completed": "success",
                "failed": "error",
                "blocked": "warning",
            }.get(result, "muted")
            line.append(
                f"[{result}]",
                style=result_style,
            )
            console.print(line)


def toggle_tool_activity(argument: str = "") -> bool:
    """Expand or collapse the latest observable tool-call group."""
    global _activity_expanded
    value = argument.strip().lower()
    if value in {"on", "show", "expand", "open"}:
        _activity_expanded = True
    elif value in {"off", "hide", "collapse", "close"}:
        _activity_expanded = False
    else:
        _activity_expanded = not _activity_expanded
    if _last_activity:
        render_tool_activity(_last_activity)
    else:
        console.print(Text("No tool activity recorded for this request.", style="muted"))
    return _activity_expanded
