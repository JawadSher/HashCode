"""Command-line entry point for the AI Coding Agent."""

from __future__ import annotations

import argparse
import sys
import uuid
from pathlib import Path
from typing import Sequence

from .config import AGENT_MODE, PERMISSION_MODE
from .distribution import (
    _is_console_script,
    uninstall,
    update,
    version_text,
)
from .events import emit_event, set_session_id
from .graph.builder import graph
from .modes import normalize_mode
from .setup_config import run_setup
from .state import initial_task_state


def create_initial_state() -> dict[str, object]:
    """Create a fresh state for one coding-agent task from model defaults."""
    from .ui.prompts import get_mode, has_mode_override

    return initial_task_state(
        agent_mode=(
            normalize_mode(get_mode())
            if has_mode_override()
            else normalize_mode(AGENT_MODE)
        ),
        permission_mode=PERMISSION_MODE,
    )


def _result_value(result: object, key: str, default: object = None) -> object:
    """Read one field from either a dict or an AgentState result."""
    if isinstance(result, dict):
        return result.get(key, default)
    return getattr(result, key, default)


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level CLI parser for distribution commands."""
    parser = argparse.ArgumentParser(
        prog="hashcode",
        description=(
            "HashCode - a terminal-first AI coding agent built with "
            "LangGraph, Groq, and Tavily."
        ),
        epilog=(
            "Run 'hashcode' with no command inside a project directory to "
            "start the interactive agent. Run 'hashcode setup' first to "
            "configure your API keys."
        ),
    )
    parser.add_argument(
        "--version",
        "-V",
        action="version",
        version=version_text(),
        help="show the installed HashCode version and exit",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="<command>")

    setup_parser = subparsers.add_parser(
        "setup",
        help="configure GROQ_API_KEY and TAVILY_API_KEY",
        description=(
            "Guide you through saving API keys in the per-user HashCode "
            "configuration file. Existing project .env files and environment "
            "variables still take precedence."
        ),
    )
    setup_parser.set_defaults(handler=lambda _args: run_setup())

    update_parser = subparsers.add_parser(
        "update",
        help="update HashCode or pin a specific released version",
        description=(
            "Update the uv-managed HashCode tool from the official PyPI "
            "index. Pass a version to pin it, for example: hashcode update 0.2.0"
        ),
    )
    update_parser.add_argument(
        "version",
        nargs="?",
        help="release version to install instead of the latest release",
    )
    update_parser.add_argument(
        "--version",
        dest="pinned_version",
        metavar="VERSION",
        help="release version to install (same as the positional VERSION)",
    )

    def _run_update(args: argparse.Namespace) -> int:
        if args.version and args.pinned_version:
            print("Specify the target version only once.")
            return 2
        target = args.pinned_version or args.version
        return update(target)

    update_parser.set_defaults(handler=_run_update)

    uninstall_parser = subparsers.add_parser(
        "uninstall",
        help="remove HashCode without deleting unrelated files",
        description=(
            "Uninstall the uv-managed HashCode tool. User configuration is "
            "preserved unless --purge-config is supplied. Projects, logs, and "
            "unrelated files are never removed."
        ),
    )
    uninstall_parser.add_argument(
        "--purge-config",
        action="store_true",
        help="also remove HashCode-owned API/theme configuration and input history",
    )
    uninstall_parser.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="skip the uninstall confirmation prompt",
    )
    uninstall_parser.set_defaults(
        handler=lambda args: uninstall(purge_config=args.purge_config, yes=args.yes)
    )
    return parser


def _resolve_argv(argv: Sequence[str] | None) -> list[str]:
    """Read args for real console invocation while keeping test calls safe."""
    if argv is not None:
        return list(argv)
    raw = list(sys.argv[1:])
    if not raw:
        return []
    known_first = {
        "-h",
        "--help",
        "-V",
        "--version",
        "setup",
        "update",
        "uninstall",
    }
    if raw[0] in known_first or _is_console_script(sys.argv[0]):
        return raw
    return []


def _run_interactive_agent() -> int:
    """Run the interactive terminal agent until the developer exits."""
    from .ui import render_header
    from .ui.prompts import get_mode, set_mode

    set_mode(normalize_mode(AGENT_MODE), override=False)
    render_header(str(Path.cwd()), get_mode(), centered=True)
    thread_id = str(uuid.uuid4())
    set_session_id(thread_id)

    while True:
        # The agent runtime may set its own session ID; restore the CLI session
        # for every task so events from different tasks stay distinguishable.
        set_session_id(thread_id)
        result = graph.invoke(
            create_initial_state(),
            config={"configurable": {"thread_id": thread_id}},
        )
        set_session_id(thread_id)

        execution_status = _result_value(result, "execution_status", "")
        if execution_status == "exited":
            break

        emit_event(
            "final_completion",
            execution_status=execution_status,
            validation_status=_result_value(result, "validation_status", ""),
            agent_mode=_result_value(result, "agent_mode", ""),
            modified_files=_result_value(result, "modified_files", []),
            deleted_paths=_result_value(result, "deleted_paths", []),
        )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run HashCode or one of its distribution/setup commands."""
    parser = build_parser()
    try:
        args = parser.parse_args(_resolve_argv(argv))
    except SystemExit as exc:
        code = exc.code
        if code is None:
            return 0
        return code if isinstance(code, int) else 1
    if not getattr(args, "command", None):
        return _run_interactive_agent()
    handler = getattr(args, "handler", None)
    if handler is None:
        parser.print_help()
        return 2
    result = handler(args)
    return int(result) if isinstance(result, int) else 0
