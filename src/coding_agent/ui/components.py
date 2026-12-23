"""Reusable terminal views for headers, status, composer, and concise reports.

The visual language follows opencode's terminal interface: a left-aligned
``┃`` rail for framed content, ``▣`` completion markers, ``→``/``←`` tool
lines, and a warm, low-contrast palette. Everything is plain Rich text so the
same views work in a real terminal, a pipe, and the test suite.
"""

from __future__ import annotations

from pathlib import Path

from rich.text import Text

from .console import console
from .logo import (
    render_wordmark,
    supports_logo,
    wordmark_height,
    wordmark_layout,
    wordmark_width,
)
from .markdown import style_markdown
from .theme_manager import theme_manager

_startup_screen = False

# Give the empty composer room for a short prompt while allowing it to grow with
# additional lines.
COMPOSER_INPUT_ROWS = 3

_UNICODE_SYMBOLS = {
    "rail": "┃",
    "mark": "▣",
    "running": "◐",
    "success": "✓",
    "warning": "△",
    "error": "✗",
    "dot": "·",
}
_ASCII_SYMBOLS = {
    "rail": "|",
    "mark": "*",
    "running": ">",
    "success": "+",
    "warning": "!",
    "error": "x",
    "dot": "-",
}


def glyph(unicode_text: str, ascii_text: str) -> str:
    """Return ``unicode_text`` when the output encoding can represent it."""
    encoding = getattr(console.file, "encoding", None) or "utf-8"
    try:
        unicode_text.encode(encoding)
    except UnicodeEncodeError, LookupError:
        return ascii_text
    return unicode_text


def symbol(name: str) -> str:
    """Return a glyph the active output encoding can actually represent.

    Windows pipes and legacy consoles often use cp1252, where box drawing and
    block characters raise ``UnicodeEncodeError``. The ASCII fallbacks keep the
    same visual structure on those terminals.
    """
    return glyph(_UNICODE_SYMBOLS[name], _ASCII_SYMBOLS[name])


def _compact_brand() -> Text:
    brand = Text()
    brand.append("#", style="#747474 bold")
    brand.append(" hashcode", style="#ffffff bold")
    if len(brand.plain) <= console.width:
        return brand
    return Text("hashcode", style="#ffffff bold")


def _compact_identity(mode: str, project: str) -> Text:
    """Fit the compact mode/project line on narrow terminals without wrapping."""
    mode_text = str(mode)
    project_text = str(project)
    full = Text(mode_text, style="secondary")
    full.append("  ·  ", style="muted")
    full.append(project_text, style="primary")
    if len(full.plain) <= console.width:
        return full
    if len(project_text) <= console.width:
        return Text(project_text, style="primary")
    if len(mode_text) <= console.width:
        return Text(mode_text, style="secondary")
    return Text()


def _welcome_subtitle(mode: str, project: str, left_pad: int) -> Text:
    """Place mode and project names under their matching logo portions."""
    hash_width, gap, code_width = wordmark_layout()
    mode_text = " ".join(str(mode).split()) or "build"
    project_text = " ".join(str(project).split()) or "HashCode"
    if len(project_text) > code_width:
        project_text = project_text[: code_width - 1] + "…"
    mode_start = max(0, (hash_width - len(mode_text)) // 2)
    code_start = hash_width + gap
    project_start = code_start + max(0, (code_width - len(project_text)) // 2)
    line = Text()
    line.append(" " * (left_pad + mode_start))
    line.append(mode_text, style="secondary")
    gap_width = project_start - (mode_start + len(mode_text))
    if gap_width > 0:
        line.append(" " * gap_width)
    line.append(project_text, style="primary")
    return line


def _welcome_hint() -> str:
    """Return the welcome screen subtitle."""
    return "What are we building today?"


def _welcome_commands() -> str:
    """Return the concise exit and command hint shown on startup."""
    return "/help commands  ·  /exit to leave"


def render_header(project: str, mode: str, *, centered: bool = False) -> None:
    """Show the compact wordmark and session identity above the prompt."""
    global _startup_screen
    encoding = getattr(console.file, "encoding", None)
    full_logo = (
        console.is_terminal
        and bool(console.color_system)
        and supports_logo(encoding)
        and console.width >= wordmark_width() + 2
    )
    if centered and console.is_terminal:
        # Reserve room for the branding, composer, and footer on the welcome view.
        logo_rows = wordmark_height() if full_logo else 1
        composer_rows = COMPOSER_INPUT_ROWS + 4  # input, metadata, panel pad, gap, footer
        total_rows = logo_rows + 1 + 1 + 1 + 1 + composer_rows
        top_padding = max(0, (console.height - total_rows) // 2)
        if top_padding:
            console.print("\n" * top_padding, end="")
        _startup_screen = True

    project_name = Path(project).name or project
    if full_logo:
        logo_left = max(0, (console.width - wordmark_width()) // 2)
        console.print(render_wordmark(), justify="center")
        # console.print(_welcome_subtitle(mode, project_name, logo_left))
        console.print()
    else:
        console.print(_compact_brand(), justify="center")
        console.print(_compact_identity(mode, project_name), justify="center")
    console.print(Text(_welcome_hint(), style="muted"), justify="center")
    console.print(Text(_welcome_commands(), style="muted"), justify="center")
    console.print()
    if centered and console.is_terminal:
        console.file.flush()


def begin_conversation() -> None:
    """Replace the centered welcome view with the chat transcript."""
    global _startup_screen
    if not _startup_screen:
        return
    _startup_screen = False
    console.clear()


def position_composer_at_bottom() -> None:
    """Anchor follow-up prompts near the bottom of an interactive terminal."""
    if _startup_screen or not console.is_terminal:
        return
    # The active composer occupies the input rows plus the metadata row and
    # the shortcut footer. Keep the block anchored to the bottom.
    composer_rows = COMPOSER_INPUT_ROWS + 4
    row = max(1, console.height - composer_rows + 1)
    console.file.write(f"\x1b[{row};1H")
    console.file.flush()


def status(message: str, kind: str = "info") -> None:
    """Print a single terse progress line with an opencode-style marker."""
    tokens = {
        "success": ("success", "success"),
        "warning": ("warning", "warning"),
        "error": ("error", "error"),
        "running": ("running", "info"),
        "info": ("dot", "muted"),
    }
    icon, style = tokens.get(kind, tokens["info"])
    text = Text(f"{symbol(icon)} ", style=style)
    text.append(message, style="muted" if kind == "info" else style)
    console.print(text)


def _frame(*rows: Text) -> Text:
    """Stack rows inside an opencode-style ``┃`` left rail."""
    block = Text()
    for index, row in enumerate(rows):
        if index:
            block.append("\n")
        block.append(f"{symbol('rail')} ", style="border")
        block.append_text(row)
    return block


def _marker(title: str, *, style: str = "primary") -> Text:
    text = Text(f"{symbol('mark')} ", style=style)
    text.append(title, style="primary")
    return text


def render_approval(request) -> None:
    """Render a prominent permission request panel with clear choices."""
    target = request.target or next(
        (
            str(request.arguments.get(key, ""))
            for key in ("path", "working_directory", "command", "query")
            if request.arguments.get(key)
        ),
        "",
    )
    deleting = request.stage in {"delete_file", "delete_folder", "delete_project"} or (
        getattr(request, "preview", None) is not None
        and request.preview.get("is_project_root")
    )

    rows: list[Text] = []
    rows.append(Text(f"{symbol('warning')}  Permission required", style="permission"))
    rows.append(Text(""))
    rows.append(
        Text(
            f"{request.operation or request.stage}"
            f"  ·  {request.tool_name or request.stage}",
            style="secondary",
        )
    )
    rows.append(Text(""))
    for label, value in (
        ("Stage", request.stage),
        ("Target", target),
        ("Risk", request.risk),
        ("Reason approval needed", request.reason),
        ("Description", request.description),
    ):
        if value:
            row = Text(f"{label}  ", style="muted")
            row.append(str(value), style="secondary")
            rows.append(row)
    if request.arguments:
        rows.append(Text(""))
        rows.append(Text("Arguments", style="muted"))
        for key, value in request.arguments.items():
            row = Text(f"  {key}  ", style="muted")
            row.append(str(value)[:400], style="secondary")
            rows.append(row)
    command = request.arguments.get("command")
    if command:
        rows.append(Text(f"Command: {str(command)[:400]}", style="secondary"))

    rows.append(Text(""))
    choices = "yes / always / no"
    if deleting:
        choices = "DELETE / no"
    rows.append(Text(f"Allow this action?  {choices}", style="accent"))

    console.print()
    console.print(_frame(*rows))

    if request.diff:
        from .formatter import format_diff

        console.print(Text("Proposed changes", style="muted"))
        console.print(format_diff(_truncate(request.diff, 6000)))
    elif getattr(request, "preview", None):
        preview = request.preview
        preview_text = (
            f"Deletion preview: {preview.get('file_count', 0)} file(s), "
            f"{preview.get('directory_count', 0)} folder(s), "
            f"{preview.get('total_bytes', 0)} bytes"
        )
        console.print(Text(preview_text, style="muted"))
        for entry in preview.get("entries", [])[:10]:
            console.print(Text(f"  {entry}", style="muted"))
    console.print()


def render_error(message: str) -> None:
    """Render a failure without a heavy panel."""
    block = Text()
    block.append(f"{symbol('rail')} ", style="border")
    block.append("Error", style="error")
    block.append(f"\n{symbol('rail')} ", style="border")
    block.append(str(message), style="secondary")
    console.print(block)


def render_verification(state) -> None:
    counts = {"passed": 0, "failed": 0, "skipped": 0}
    for item in state.verification_steps:
        if item.get("status") in counts:
            counts[item["status"]] += 1
    success = (
        state.validation_status == "passed"
        and counts["failed"] == 0
        and counts["skipped"] == 0
    )
    rows = [
        Text(f"Validation: {state.validation_status}"),
        Text(
            f"Checks: {counts['passed']} passed, {counts['failed']} failed, "
            f"{counts['skipped']} skipped"
        ),
        Text(
            f"Tests: {state.tests_status} "
            f"({'executed' if state.tests_executed else 'not executed'})"
        ),
        Text(f"Lint/format: {state.lint_status}"),
        Text(
            f"Files created: {len(state.created_files)} | "
            f"modified: {len(state.modified_files)} | "
            f"deleted: {len(state.deleted_paths)}"
        ),
    ]
    style = "success" if success else "warning"
    console.print()
    console.print(_marker("Task report", style=style))
    for row in rows:
        line = Text("  ")
        line.append_text(row)
        console.print(line)


def render_task_summary(state) -> None:
    """Show a concise, readable summary after each task."""
    execution_status = str(state.execution_status or "")
    failure = any(
        execution_status.startswith(prefix)
        for prefix in ("proposal_failed", "agent_loop_failed", "apply_error")
    )
    rows: list[Text] = []
    if failure:
        _, _, detail = execution_status.partition(":")
        title = "Request stopped"
        rows.append(Text(detail.strip() or execution_status, style="error"))
        header_style = "error"
    else:
        title = "Task summary"
        row = Text(f"Agent mode: {state.agent_mode}  |  ")
        row.append(f"Validation: {state.validation_status}", style="secondary")
        rows.append(row)
        header_style = "primary"

    changed = (
        len(state.modified_files) + len(state.created_files) + len(state.deleted_paths)
    )
    if changed or failure:
        rows.append(
            Text(
                f"{len(state.created_files)} created  |  "
                f"{len(state.modified_files)} modified  |  "
                f"{len(state.deleted_paths)} deleted",
                style="muted",
            )
        )
    if failure and not changed:
        rows.append(Text("No files changed.", style="muted"))
    test_execution = "yes" if state.tests_executed else "no"
    rows.append(
        Text(
            f"Tests executed: {test_execution} (status: {state.tests_status})  |  "
            f"Lint/format: {state.lint_status}",
            style="secondary",
        )
    )
    if state.tests_executed and state.test_results:
        rows.append(Text(_summary_excerpt(state.test_results), style="muted"))
    if state.lint_status == "failed" and state.lint_results:
        rows.append(Text(_summary_excerpt(state.lint_results), style="warning"))
    if state.validation_errors:
        error_lines = [str(error) for error in state.validation_errors[:3]]
        rows.append(Text("Issues: " + "  |  ".join(error_lines), style="warning"))
        if len(state.validation_errors) > 3:
            rows.append(
                Text(
                    f"... and {len(state.validation_errors) - 3} more issues",
                    style="muted",
                )
            )
    if state.rejected_operations or state.skipped_operations:
        rows.append(
            Text(
                f"Rejected: {len(state.rejected_operations)}  |  "
                f"Skipped: {len(state.skipped_operations)}",
                style="muted",
            )
        )
    conflicts = (state.rollback_result or {}).get("conflicts", [])
    if conflicts:
        rows.append(
            Text(
                "; ".join(
                    f"Rollback conflict: {item.get('path')} ({item.get('reason')})"
                    for item in conflicts[:3]
                ),
                style="warning",
            )
        )
    if state.rollback_result and not state.rollback_result.get("success", True):
        rows.append(Text("Rollback: incomplete", style="warning"))

    console.print()
    console.print(_marker(title, style=header_style))
    for row in rows:
        line = Text("  ")
        line.append_text(row)
        console.print(line)

    paths = [
        f"{item.get('action', 'changed')} {item.get('path', '')}"
        for item in state.change_summary[:5]
        if isinstance(item, dict) and item.get("path")
    ]
    if paths:
        console.print(Text("Changed: " + "  |  ".join(paths), style="muted"))
        console.print(
            Text(
                "Rollback strategy: undo this session's edits; preserve later user changes.",
                style="muted",
            )
        )
        if len(state.change_summary) > 5:
            console.print(
                Text(f"... and {len(state.change_summary) - 5} more", style="muted")
            )
    console.print(Text("Full details: events.jsonl", style="muted"))


def render_response(message: str, *, heading: str = "") -> None:
    """Render assistant text with restrained chat-style spacing."""
    if message.strip():
        console.print()
    if heading:
        console.print(_marker(heading, style="muted"))
    if message.strip():
        console.print(style_markdown(message.strip()))
        console.print()


def render_user_message(message: str) -> None:
    """Render a submitted request as a full-width block with an accent rail."""
    if not message.strip():
        return
    inner_width = max(8, console.width - 2)
    rail = symbol("rail")
    lines = message.strip().splitlines() or [""]
    block = Text()
    for index, line in enumerate(lines):
        if index:
            block.append("\n")
        block.append(" ", style="on #202020")
        block.append(f"{rail} ", style="#568BFF bold on #202020")
        block.append(line, style="bold #F5F5F5 on #202020")
        block.append(" " * max(0, inner_width - 2 - len(line)), style="on #202020")
    console.print(block)
    console.print()


def render_tool_activity(entries: list[dict[str, str]]) -> None:
    """Render a truthful, collapsible summary of executed tool calls."""
    global _last_activity
    if not entries:
        return
    _last_activity = [dict(entry) for entry in entries]
    groups: dict[str, int] = {}
    for entry in entries:
        groups[entry.get("group", "other")] = (
            groups.get(entry.get("group", "other"), 0) + 1
        )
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
    from .activity import _activity_expanded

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


def render_command_palette(commands: list[dict[str, str]], *, query: str = "") -> None:
    """Render a centered, layered command palette with grouped filterable commands."""
    console.print()
    console.print(Text("Search commands", style="muted"))
    if query:
        console.print(Text(f"Filter: {query}", style="metadata"))
    console.print()
    current_group = None
    for command in commands:
        group = command.get("group", "Other")
        if group != current_group:
            current_group = group
            console.print(Text(group, style="accent.secondary"))
        name = command.get("name", "")
        shortcut = command.get("shortcut", "")
        desc = command.get("description", "")
        line = Text(f"  {name}", style="secondary")
        if shortcut:
            line.append(f"  {shortcut}", style="muted")
        if desc:
            line.append(f"  — {desc}", style="muted")
        console.print(line)
    console.print()


def _summary_excerpt(value: str, limit: int = 180) -> str:
    normalized = " ".join(str(value).split())
    return normalized if len(normalized) <= limit else normalized[: limit - 3] + "..."


def _truncate(value: str, limit: int) -> str:
    return value if len(value) <= limit else value[:limit] + "\n... diff truncated ..."
