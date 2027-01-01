"""Runnable backend bridge process for the JSONL protocol (TASK-011).

This module wires the existing interactive agent (LangGraph workflow, command
service, session service, approvals, undo) to the JSONL presentation adapter
built in TASK-010, without changing the legacy ``hashcode`` CLI:

- A worker thread runs the same graph invocation loop the CLI uses, with the
  JSONL adapter bound as the active presenter, so rendering, approvals, and
  composer input all flow through the protocol. ``send_message`` frames from
  the frontend resolve the composer request the graph is blocked on.
- A daemon reader thread owns stdin, validates frontend frames, and
  dispatches them to the adapter (approval responses, composer input,
  commands, shutdown). EOF closes the adapter registry so the worker exits
  cleanly; a frontend ``shutdown`` gets a correlated ``shutdown_ack`` and
  unblocks the worker the same way. Full cancellation semantics are TASK-013.
- Stdout is reserved for protocol frames; stray library output is redirected
  to stderr through :func:`isolated_process_stdout`. Diagnostics go to
  stderr only. ``events.jsonl`` stays an independent audit log.

Heavy imports (graph, session service, UI theme registry) are deferred to
run time so importing this module stays side-effect free and never loads
Rich, prompt_toolkit, or LangGraph.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, TextIO

from .presentation import JsonlPresentation
from .transport import (
    JsonlReader,
    JsonlWriter,
    default_protocol_stream,
    isolated_process_stdout,
    stderr_diagnostics,
)

__all__ = [
    "BackendOptions",
    "BackendRuntime",
    "run_backend",
]


@dataclass
class BackendOptions:
    """Launch options for the backend process (all production defaults).

    ``llm`` and ``graph`` are test-only injection seams: when provided, the
    runtime patches the graph's LLM client or runs the injected graph
    instead of the production ones. Production always leaves them ``None``.
    """

    session_id: str | None = None
    new_session: bool = False
    persist_sessions: bool = False
    llm: Any | None = None
    graph: Any | None = None
    store_path: Any | None = None


class BackendRuntime:
    """Coordinate the reader/worker threads for one backend process."""

    def __init__(
        self,
        adapter: JsonlPresentation,
        *,
        input_stream: TextIO | None = None,
        diagnostics: Callable[[str], None] | None = None,
        session_handler: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        import sys

        self._adapter = adapter
        self._input_stream = input_stream if input_stream is not None else sys.stdin
        self._diagnostics = diagnostics
        self._session_handler = session_handler
        self._stop = threading.Event()
        self._stopped = threading.Event()
        self._worker: threading.Thread | None = None

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    @property
    def stopped_clean(self) -> bool:
        return self._stopped.is_set()

    def request_stop(self) -> None:
        self._stop.set()

    def mark_stopped(self) -> None:
        self._stopped.set()

    def _diagnose(self, message: str) -> None:
        if self._diagnostics is None:
            return
        try:
            self._diagnostics(message)
        except Exception:  # noqa: BLE001
            pass

    # --- worker ---

    def start_worker(self, target: Callable[[], Any]) -> threading.Thread:
        """Start the graph worker thread and return it."""

        def _wrapped() -> None:
            try:
                target()
            except BaseException as exc:  # noqa: BLE001 - never kill process
                self._diagnose(f"graph worker failed: {exc.__class__.__name__}: {exc}")
                try:
                    self._adapter.render_error(
                        f"Backend worker failed: {exc.__class__.__name__}"
                    )
                except Exception:  # noqa: BLE001
                    pass
            finally:
                self.request_stop()
                self.mark_stopped()

        worker = threading.Thread(
            target=_wrapped, name="hashcode-backend-worker", daemon=False
        )
        self._worker = worker
        worker.start()
        return worker

    # --- reader ---

    def read_loop(self) -> None:
        """Read frontend frames until EOF, dispatching each to the adapter.

        On EOF the adapter registry is closed so pending worker waits
        resolve as EOF and the graph exits. This method runs on a daemon
        thread; the process lifecycle is owned by the worker join.
        """
        try:
            for envelope in JsonlReader.read_stream(
                self._input_stream,
                diagnostics=self._diagnostics,
                enforce_sequence=False,
            ):
                self._dispatch(envelope)
                if self._stop.is_set():
                    return
        except BaseException as exc:  # noqa: BLE001
            self._diagnose(f"reader failed: {exc.__class__.__name__}: {exc}")
        finally:
            if not self._stop.is_set():
                try:
                    self._adapter.handle_eof("Backend input closed.")
                except Exception as exc:  # noqa: BLE001
                    self._diagnose(f"EOF handling failed: {exc}")
            else:
                # Worker was asked to stop; still clean up the adapter.
                try:
                    self._adapter.close("Backend shutting down.")
                except Exception as exc:  # noqa: BLE001
                    self._diagnose(f"shutdown close failed: {exc}")

    def _dispatch(self, envelope: dict[str, Any]) -> None:
        payload = envelope.get("payload")
        payload_type = payload.get("type") if isinstance(payload, dict) else None
        if payload_type == "shutdown":
            reason = payload.get("reason") if isinstance(payload, dict) else None
            reason_text = (
                reason
                if isinstance(reason, str) and reason.strip()
                else "Frontend requested shutdown."
            )
            self._diagnose(f"frontend requested shutdown: {reason_text}")
            # Cancel pending waits (registry stays open for the adapter's
            # own contract), then close it so the worker cannot re-block.
            try:
                self._adapter.handle_frontend_envelope(envelope)
            except Exception as exc:  # noqa: BLE001
                self._diagnose(f"shutdown dispatch error: {exc}")
            try:
                self._adapter.emit_shutdown_ack(
                    reason=reason_text,
                    correlation_id=envelope.get("messageId"),
                )
            except Exception as exc:  # noqa: BLE001
                self._diagnose(f"failed to emit shutdown_ack: {exc}")
            self._adapter.close(reason_text)
            self.request_stop()
            self.mark_stopped()
            return
        if payload_type in {"list_sessions", "new_session", "resume_session", "delete_session"}:
            if self._session_handler is None:
                self._diagnose("ignored session command: no session handler")
                return
            try:
                self._session_handler(envelope)
            except Exception as exc:  # noqa: BLE001
                self._diagnose(f"session dispatch error: {exc}")
                self._adapter.render_error(
                    f"Session operation failed: {exc.__class__.__name__}"
                )
            return
        try:
            self._adapter.handle_frontend_envelope(envelope)
        except Exception as exc:  # noqa: BLE001
            self._diagnose(f"envelope dispatch error: {exc}")

    # --- shutdown ---

    def shutdown(self, reason: str | None = None) -> None:
        self._diagnose("backend shutting down" + (f": {reason}" if reason else ""))
        self.request_stop()
        try:
            self._adapter.close(reason or "Backend transport closed.")
        except Exception as exc:  # noqa: BLE001
            self._diagnose(f"shutdown close failed: {exc}")


def run_backend(
    *,
    protocol_stream: TextIO | None = None,
    input_stream: TextIO | None = None,
    diagnostic_stream: TextIO | None = None,
    options: BackendOptions | None = None,
) -> int:
    """Run the backend bridge until EOF, frontend shutdown, or ``/exit``.

    All parameters are injectable for tests; production calls this with no
    arguments so it binds the real stdin/stdout/stderr. Returns a process
    exit code (0 for a clean end, 1 when session preparation fails).
    """
    diagnostics = stderr_diagnostics(diagnostic_stream)
    protocol = (
        protocol_stream if protocol_stream is not None else default_protocol_stream()
    )
    with isolated_process_stdout(
        protocol_stream=protocol,
        diagnostic_stream=(
            diagnostic_stream if diagnostic_stream is not None else None
        )
        or __import__("sys").stderr,
    ):
        return _run_backend_inner(
            protocol,
            input_stream=input_stream,
            diagnostics=diagnostics,
            options=options,
        )


def _run_backend_inner(
    protocol: TextIO,
    *,
    input_stream: TextIO | None,
    diagnostics: Callable[[str], None],
    options: BackendOptions | None,
) -> int:
    from .. import config as _config
    from ..events import set_session_id
    from ..llm import set_active_model
    from ..modes import normalize_mode
    from ..session_service import (
        SessionStoreError,
        prepare_session,
        resolve_session_settings,
    )
    from ..ui import prompts as _prompts

    default_mode = normalize_mode(getattr(_config, "AGENT_MODE", "build"))
    default_permission = str(
        getattr(_config, "PERMISSION_MODE", "ask") or "ask"
    ).strip().lower()
    default_model = str(getattr(_config, "GROQ_MODEL", "") or "")
    default_provider = str(
        getattr(_config, "LLM_PROVIDER", "groq") or "groq"
    ).strip().lower()
    default_cwd = _cwd_text()
    _prompts.set_mode(default_mode, override=False)
    _prompts.reset_session_display_metadata()
    set_active_model(None)

    opts = options if options is not None else BackendOptions()
    writer = JsonlWriter(protocol, diagnostics=diagnostics)
    adapter = JsonlPresentation(
        writer,
        diagnostics=diagnostics,
        themes=_theme_names(),
    )
    runtime = BackendRuntime(
        adapter,
        input_stream=input_stream,
        diagnostics=diagnostics,
    )

    store_path_factory = _store_path_factory(opts)
    try:
        session = prepare_session(
            session_id=opts.session_id,
            new_session=opts.new_session,
            persist_sessions=bool(
                opts.persist_sessions or getattr(_config, "PERSIST_SESSIONS", False)
            ),
            store_path=store_path_factory,
            graph=opts.graph if opts.graph is not None else _default_graph(),
            saver_factory=_build_saver,
            graph_factory=_build_graph,
            new_id_factory=lambda: str(uuid.uuid4()),
            cwd=default_cwd,
            model=default_model,
            provider=default_provider,
            agent_mode=default_mode,
            permission_mode=default_permission,
            model_settings=_model_settings_metadata(default_model, default_provider),
        )
    except (SessionStoreError, ValueError) as exc:
        adapter.render_error(f"Persistent sessions unavailable: {exc}")
        writer.close()
        return 1

    thread_id = session.thread_id
    active_graph = session.active_graph
    config = session.config
    settings = resolve_session_settings(
        session.metadata,
        cwd=default_cwd,
        model=default_model,
        provider=default_provider,
        agent_mode=default_mode,
        permission_mode=default_permission,
    )
    active_store_path = store_path_factory()
    runtime._session_handler = _make_session_handler(
        adapter,
        store_path=active_store_path,
        active_session_id=thread_id,
    )
    mode = settings.agent_mode
    permission_mode = settings.permission_mode
    _prompts.set_mode(mode, override=True)
    _prompts.set_session_display_metadata(
        model=settings.model,
        provider=settings.provider,
        permission_mode=permission_mode,
    )
    set_active_model(settings.model if settings.provider == "groq" else None)
    set_session_id(thread_id)

    adapter.emit_hello(
        session_id=thread_id,
        cwd=settings.cwd or _cwd_text(),
        model=settings.model,
        provider=settings.provider,
        mode=mode,
        theme=_theme_name(),
        themes=_theme_names(),
    )
    adapter.emit_session_updated(thread_id)
    adapter.set_agent_status("idle")

    worker = runtime.start_worker(
        _make_worker(
            adapter,
            runtime,
            active_graph,
            config,
            thread_id,
            mode=mode,
            permission_mode=permission_mode,
            session=session,
            store_path=active_store_path,
        )
    )
    reader = threading.Thread(
        target=runtime.read_loop, name="hashcode-backend-reader", daemon=True
    )
    reader.start()

    llm_patch_token = _install_llm_patch(opts.llm)
    try:
        worker.join()
    finally:
        _remove_llm_patch(llm_patch_token)
        set_active_model(None)
        _prompts.reset_session_display_metadata()
        _prompts.set_mode(default_mode, override=False)
        runtime.shutdown("Backend exit.")
        writer.close()
    return 0


def _make_worker(
    adapter: JsonlPresentation,
    runtime: BackendRuntime,
    active_graph: Any,
    config: dict[str, Any],
    thread_id: str,
    *,
    mode: str,
    permission_mode: str,
    session: Any,
    store_path: Any = None,
) -> Callable[[], None]:
    """Build the graph-loop worker bound to the adapter as presenter."""

    def worker() -> None:
        from ..presentation.base import presenter_scope

        with presenter_scope(adapter):
            if session.persist:
                if not _resume_interrupted(
                    adapter,
                    active_graph,
                    config,
                    thread_id,
                    session=session,
                    store_path=store_path,
                ):
                    return
            _graph_loop(
                adapter,
                runtime,
                active_graph,
                config,
                thread_id,
                mode=mode,
                permission_mode=permission_mode,
                session=session,
                store_path=store_path,
            )

    return worker


def _recovery_ledger_path() -> Any:
    """Resolve the default tool lifecycle ledger path (test seam)."""
    from ..runtime.tool_lifecycle import default_ledger_path

    return default_ledger_path()


def _resume_interrupted(
    adapter: JsonlPresentation,
    active_graph: Any,
    config: dict[str, Any],
    thread_id: str,
    *,
    session: Any = None,
    store_path: Any = None,
) -> bool:
    """Resume an interrupted persisted session; False when blocked/finished."""
    from ..events import emit_event, set_session_id
    from ..session_service import SessionStoreError, build_session_recovery

    try:
        recovery = build_session_recovery(
            active_graph,
            config,
            session_id=thread_id,
            ledger_path=_recovery_ledger_path(),
        )
    except SessionStoreError as exc:
        adapter.render_error(f"Could not inspect session state: {exc}")
        return False
    if recovery.needs_user_action:
        adapter.render_error(
            "Session cannot be resumed safely. " + recovery.blocker_message()
        )
        return False
    if not recovery.has_interrupted_task:
        return True
    set_session_id(thread_id)
    emit_event(
        "session_resume",
        session_id=thread_id,
        next_nodes=list(recovery.next_nodes),
    )
    result = active_graph.invoke(None, config=config)
    set_session_id(thread_id)
    exited = _result_value(result, "execution_status", "") == "exited"
    if not exited:
        _complete_turn(adapter, result, thread_id)
    _persist_session_activity(
        adapter,
        session,
        store_path,
        thread_id,
        result,
        increment_messages=0 if exited else 1,
    )
    return not exited


def _graph_loop(
    adapter: JsonlPresentation,
    runtime: BackendRuntime,
    active_graph: Any,
    config: dict[str, Any],
    thread_id: str,
    *,
    mode: str,
    permission_mode: str = "ask",
    session: Any = None,
    store_path: Any = None,
) -> None:
    """Run graph invocations until exit, EOF, or frontend shutdown.

    Mirrors the CLI loop: fresh per-task state carrying session-scoped
    checkpoint fields, session ID restored for every task, exit when the
    graph reports ``exited`` (without a final-completion audit event).
    The loop also respects ``runtime.stopped`` for clean cancellation.
    """
    from ..events import emit_event, set_session_id
    from ..session_service import SessionStoreError, task_state_with_session_fields

    while not runtime.stopped and not runtime.stopped_clean:
        set_session_id(thread_id)
        try:
            task_state = task_state_with_session_fields(
                active_graph,
                config,
                base_state=_initial_state(mode, permission_mode),
            )
        except SessionStoreError as exc:
            adapter.render_error(f"Could not read session state: {exc}")
            return
        task_state["permission_mode"] = permission_mode
        result = active_graph.invoke(task_state, config=config)
        set_session_id(thread_id)
        execution_status = _result_value(result, "execution_status", "")
        if execution_status == "exited":
            _persist_session_activity(
                adapter,
                session,
                store_path,
                thread_id,
                result,
                increment_messages=0,
            )
            return
        emit_event(
            "final_completion",
            execution_status=execution_status,
            validation_status=_result_value(result, "validation_status", ""),
            agent_mode=_result_value(result, "agent_mode", ""),
            modified_files=_result_value(result, "modified_files", []),
            deleted_paths=_result_value(result, "deleted_paths", []),
        )
        _complete_turn(adapter, result, thread_id)
        _persist_session_activity(
            adapter,
            session,
            store_path,
            thread_id,
            result,
        )


def _complete_turn(
    adapter: JsonlPresentation,
    result: Any,
    thread_id: str,
) -> None:
    """Emit the protocol turn completion for one finished graph invocation.

    The graph's ``final_report`` node renders assistant text through the
    adapter but never emits the protocol ``final_report`` event, so the
    runtime emits it here, followed by the session update and the return to
    the idle status.
    """
    adapter.emit_final_report(result)
    adapter.emit_session_updated(thread_id)
    adapter.set_agent_status("idle")


def _result_value(result: object, key: str, default: object = None) -> object:
    if isinstance(result, dict):
        return result.get(key, default)
    return getattr(result, key, default)


def _initial_state(mode: str, permission_mode: str | None = None) -> dict[str, Any]:
    from .. import config as _config
    from ..state import initial_task_state

    resolved_permission = (
        permission_mode
        if permission_mode is not None
        else getattr(_config, "PERMISSION_MODE", "ask")
    )
    return initial_task_state(
        agent_mode=mode, permission_mode=resolved_permission
    )


def _persist_session_activity(
    adapter: JsonlPresentation,
    session: Any,
    store_path: Any,
    thread_id: str,
    result: Any,
    *,
    increment_messages: int = 1,
) -> None:
    """Record completed-turn metadata updates for persisted sessions."""
    if (
        session is None
        or not getattr(session, "persist", False)
        or getattr(session, "metadata", None) is None
        or store_path is None
    ):
        return
    from ..session_service import (
        SessionStoreError,
        record_session_activity,
        update_session_metadata,
    )

    try:
        record_session_activity(
            store_path, thread_id, increment_messages=increment_messages
        )
        fields: dict[str, Any] = {}
        agent_mode = _result_value(result, "agent_mode", None)
        if isinstance(agent_mode, str) and agent_mode.strip():
            fields["agent_mode"] = agent_mode
        permission_mode = _result_value(result, "permission_mode", None)
        if isinstance(permission_mode, str) and permission_mode.strip():
            fields["permission_mode"] = permission_mode
        if fields:
            update_session_metadata(store_path, thread_id, **fields)
    except SessionStoreError as exc:
        adapter.render_error(f"Could not update session metadata: {exc}")


def _model_settings_metadata(model: str, provider: str) -> dict[str, Any]:
    try:
        from ..model_config import ModelSettings

        return ModelSettings.from_environment(
            provider=provider, model=model
        ).safe_summary()
    except Exception:  # noqa: BLE001 - metadata fallback must not block startup
        return {"provider": provider, "model": model}


def _theme_names() -> list[str]:
    from ..ui.theme import THEMES

    return [name for name in THEMES if isinstance(name, str) and name.strip()]


def _theme_name() -> str:
    from ..ui.theme_manager import theme_manager

    return theme_manager.name


def _cwd_text() -> str:
    from pathlib import Path

    try:
        return str(Path.cwd())
    except OSError:
        return "."


def _store_path_factory(opts: BackendOptions) -> Callable[[], Any]:
    if opts.store_path is not None:
        value = opts.store_path
        return lambda: value
    from ..paths import session_checkpoint_path

    return session_checkpoint_path


def _make_session_handler(
    adapter: JsonlPresentation,
    *,
    store_path: Any,
    active_session_id: str,
) -> Callable[[dict[str, Any]], None]:
    """Build handlers for session list/delete protocol frames.

    Starting or resuming a session requires a new graph/checkpoint context;
    the frontend performs those operations by restarting this backend with
    the existing ``--new-session`` or ``--session`` arguments.
    """
    from ..session_service import (
        SessionStoreError,
        SessionSummary,
        delete_session,
        list_sessions,
        normalize_session_id,
    )

    def handle(envelope: dict[str, Any]) -> None:
        payload = envelope.get("payload")
        if not isinstance(payload, dict):
            return
        payload_type = payload.get("type")
        correlation_id = envelope.get("messageId")
        if not isinstance(correlation_id, str) or not correlation_id:
            adapter.render_error("Session request is missing its message ID.")
            return

        try:
            if payload_type == "list_sessions":
                summaries = list_sessions(store_path)
                listed_ids = {summary.session_id for summary in summaries}
                if active_session_id not in listed_ids:
                    summaries.append(SessionSummary(active_session_id))
                adapter.emit_session_list(
                    [
                        _session_list_entry(
                            summary,
                            active=summary.session_id == active_session_id,
                        )
                        for summary in summaries
                    ],
                    correlation_id=correlation_id,
                )
                return

            if payload_type == "delete_session":
                session_id = normalize_session_id(payload.get("sessionId", ""))
                if session_id == active_session_id:
                    adapter.render_error(
                        "Cannot delete the active session. Start or resume another session first."
                    )
                    return
                if not delete_session(store_path, session_id):
                    adapter.render_error(f"Session '{session_id}' was not found.")
                    return
                adapter.emit_session_deleted(
                    session_id,
                    correlation_id=correlation_id,
                    message="Session deleted.",
                )
                return

            if payload_type in {"new_session", "resume_session"}:
                adapter.render_error(
                    "Session switching must be started by the frontend transport."
                )
                return
        except (SessionStoreError, ValueError, OSError) as exc:
            adapter.render_error(f"Session operation failed: {exc}")

    return handle


def _session_list_entry(summary: Any, *, active: bool) -> dict[str, Any]:
    """Emit optional metadata fields only when present for v1 compatibility."""
    entry: dict[str, Any] = {"id": summary.session_id, "active": active}
    title = getattr(summary, "title", None)
    if title is not None:
        entry["title"] = title
    cwd = getattr(summary, "cwd", None)
    if cwd is not None:
        entry["cwd"] = cwd
    updated_at = getattr(summary, "updated_at", None)
    if updated_at is not None:
        entry["updatedAt"] = updated_at
    message_count = getattr(summary, "message_count", None)
    if message_count is not None:
        entry["messageCount"] = message_count
    return entry


def _default_graph() -> Any:
    from ..graph.builder import graph

    return graph


def _build_saver(path: Any) -> Any:
    from ..graph.builder import build_checkpoint_saver

    return build_checkpoint_saver(path)


def _build_graph(**kwargs: Any) -> Any:
    from ..graph.builder import build_graph

    return build_graph(**kwargs)


def _install_llm_patch(llm: Any | None):
    """Install the test-only LLM injection seam; production passes ``None``."""
    if llm is None:
        return None
    from ..graph import nodes

    previous = nodes.LLMClient
    nodes.LLMClient = lambda *args, **kwargs: llm  # noqa: E731 - test seam
    return nodes, previous


def _remove_llm_patch(token: Any) -> None:
    if token is None:
        return
    nodes, previous = token
    nodes.LLMClient = previous
