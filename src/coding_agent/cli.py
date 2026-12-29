"""Command-line entry point for the AI Coding Agent."""

from __future__ import annotations

import argparse
import sys
import uuid
from pathlib import Path
from typing import Sequence

from .config import AGENT_MODE, PERMISSION_MODE, PERSIST_SESSIONS
from .distribution import (
    _is_console_script,
    uninstall,
    update,
    version_text,
)
from .events import emit_event, set_session_id
from .graph.builder import build_checkpoint_saver, build_graph, graph
from .modes import normalize_mode
from .paths import session_checkpoint_path
from .session_service import (
    SessionStoreError,
    delete_session,
    list_sessions,
    normalize_session_id,
    prepare_session,
    session_snapshot,
    task_state_with_session_fields,
)
from .setup_config import run_setup
from .state import initial_task_state


def _normalize_session_id(value: str) -> str:
    """Validate an explicit session ID (thin seam over the session service)."""
    return normalize_session_id(value)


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


def _task_state_with_session_fields(
    active_graph: object,
    config: dict[str, dict[str, str]],
) -> dict[str, object]:
    """Build fresh per-task state carrying session-scoped checkpoint data."""
    return task_state_with_session_fields(
        active_graph, config, base_state=create_initial_state()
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
            "start the OpenTUI agent. Run 'hashcode setup' first to "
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
    session_group = parser.add_mutually_exclusive_group()
    session_group.add_argument(
        "--session",
        metavar="ID",
        help="resume or create a persistent session with this ID",
    )
    session_group.add_argument(
        "--new-session",
        action="store_true",
        help="start a new persistent session",
    )
    session_group.add_argument(
        "--list-sessions",
        action="store_true",
        help="list persisted session IDs and exit",
    )
    session_group.add_argument(
        "--delete-session",
        metavar="ID",
        help="delete a persisted session and exit",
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
        "--session",
        "--new-session",
        "--list-sessions",
        "--delete-session",
    }
    if raw[0] in known_first or _is_console_script(sys.argv[0]):
        return raw
    return []


def _report_cli_task_result(result: object) -> bool:
    """Emit completion metadata and return True when the session should exit."""
    execution_status = _result_value(result, "execution_status", "")
    if execution_status == "exited":
        return True
    emit_event(
        "final_completion",
        execution_status=execution_status,
        validation_status=_result_value(result, "validation_status", ""),
        agent_mode=_result_value(result, "agent_mode", ""),
        modified_files=_result_value(result, "modified_files", []),
        deleted_paths=_result_value(result, "deleted_paths", []),
    )
    return False


def _list_sessions() -> int:
    """Print persisted session IDs, if the optional store exists."""
    try:
        summaries = list_sessions(
            session_checkpoint_path(), saver_factory=build_checkpoint_saver
        )
    except SessionStoreError as exc:
        print(f"Could not read persistent sessions: {exc}")
        return 1
    if not summaries:
        print("No persisted sessions.")
        return 0
    for summary in summaries:
        print(summary.session_id)
    return 0


def _delete_session(session_id: str) -> int:
    """Delete one persisted session from the optional checkpoint store."""
    try:
        deleted = delete_session(
            session_checkpoint_path(),
            session_id,
            saver_factory=build_checkpoint_saver,
        )
    except SessionStoreError as exc:
        print(f"Could not delete persistent session: {exc}")
        return 1
    if not deleted:
        print(f"Session not found: {session_id}")
        return 1
    print(f"Deleted session {session_id}.")
    return 0


def _run_interactive_agent(
    *,
    session_id: str | None = None,
    new_session: bool = False,
) -> int:
    """Run the interactive terminal agent until the developer exits."""
    from .presentation import get_presenter
    from .ui.prompts import get_mode, set_mode

    presenter = get_presenter()
    set_mode(normalize_mode(AGENT_MODE), override=False)
    presenter.render_header(str(Path.cwd()), get_mode(), centered=True)

    try:
        session = prepare_session(
            session_id=session_id,
            new_session=new_session,
            persist_sessions=PERSIST_SESSIONS,
            store_path=session_checkpoint_path,
            graph=graph,
            saver_factory=build_checkpoint_saver,
            graph_factory=build_graph,
            new_id_factory=lambda: str(uuid.uuid4()),
        )
    except SessionStoreError as exc:
        presenter.command_output(
            f"Persistent sessions unavailable: {exc}", style="error"
        )
        return 1
    thread_id = session.thread_id
    active_graph = session.active_graph
    config = session.config
    if session.persist:
        if session.existing_session:
            presenter.command_output(f"Resuming session {thread_id}.", style="muted")
        else:
            presenter.command_output(
                f"Session {thread_id}  ·  resume with: hashcode --session {thread_id}",
                style="muted",
            )

    set_session_id(thread_id)
    if session.persist:
        try:
            snapshot = session_snapshot(active_graph, config)
        except SessionStoreError as exc:
            presenter.command_output(
                f"Could not inspect session state: {exc}", style="error"
            )
            return 1
        if snapshot.next_nodes:
            emit_event(
                "session_resume",
                session_id=thread_id,
                next_nodes=list(snapshot.next_nodes),
            )
            presenter.command_output(
                f"Resuming interrupted task ({', '.join(snapshot.next_nodes)}).",
                style="muted",
            )
            set_session_id(thread_id)
            result = active_graph.invoke(None, config=config)
            set_session_id(thread_id)
            if _report_cli_task_result(result):
                return 0

    while True:
        # The agent runtime may set its own session ID; restore the CLI session
        # for every task so events from different tasks stay distinguishable.
        set_session_id(thread_id)
        try:
            task_state = _task_state_with_session_fields(active_graph, config)
        except SessionStoreError as exc:
            presenter.command_output(
                f"Could not read session state: {exc}", style="error"
            )
            return 1
        result = active_graph.invoke(task_state, config=config)
        set_session_id(thread_id)
        if _report_cli_task_result(result):
            break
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
    if getattr(args, "list_sessions", False):
        return _list_sessions()
    if getattr(args, "delete_session", None) is not None:
        try:
            session_id = _normalize_session_id(args.delete_session)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        return _delete_session(session_id)
    session_id = None
    if getattr(args, "session", None) is not None:
        try:
            session_id = _normalize_session_id(args.session)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
    if not getattr(args, "command", None):
        from .opentui_launcher import main as launch_opentui

        launch_args: list[str] = []
        if session_id is not None:
            launch_args.extend(("--session", session_id))
        elif getattr(args, "new_session", False):
            launch_args.append("--new-session")
        return launch_opentui(launch_args)
    handler = getattr(args, "handler", None)
    if handler is None:
        parser.print_help()
        return 2
    result = handler(args)
    return int(result) if isinstance(result, int) else 0
