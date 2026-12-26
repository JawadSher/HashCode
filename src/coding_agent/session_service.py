"""Reusable persistent-session operations shared by the CLI and backend bridge.

The CLI and a future backend bridge process (TASK-014) need the same
session operations: validating session IDs, listing persisted sessions,
checking existence, generating new IDs, preparing the thread/config/graph
bundle for an interactive run, reading resume snapshots for interrupted
runs, carrying session-scoped state into a fresh task, and deleting
sessions. This module owns those operations so storage and validation
logic is not duplicated; presentation (printing, exit codes) stays with
the caller.

All operations accept injectable paths/savers/graph factories so tests can
run against temporary SQLite stores or fakes without starting the
interactive CLI. Storage failures (``OSError``/``sqlite3.Error``) are
re-raised as :class:`SessionStoreError` carrying the original message so
callers can show them as user-facing failures instead of crashes. The
checkpoint schema, the SQLite saver, and persistence defaults are
unchanged.
"""

from __future__ import annotations

import re
import sqlite3
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .graph.builder import build_checkpoint_saver, build_graph
from .state import SESSION_SCOPED_FIELDS

__all__ = [
    "InteractiveSession",
    "SessionSnapshot",
    "SessionStoreError",
    "SessionSummary",
    "delete_session",
    "has_session",
    "list_sessions",
    "new_session_id",
    "normalize_session_id",
    "prepare_session",
    "session_snapshot",
    "task_state_with_session_fields",
]

_SESSION_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")

# Session-scoped checkpoint fields carried into each fresh task state.
# ``pending_tasks`` is excluded: a resumed run must not replay stale work.
SESSION_CARRY_FIELDS = tuple(
    name for name in SESSION_SCOPED_FIELDS if name != "pending_tasks"
)


class SessionStoreError(Exception):
    """Persistent-session storage failed; the message is user-facing."""


@dataclass(frozen=True)
class SessionSummary:
    """One persisted session as returned by :func:`list_sessions`."""

    session_id: str
    # Optional descriptive fields (title, updated_at, message_count) will be
    # added when protocol integration (TASK-014) needs richer SessionInfo.


@dataclass(frozen=True)
class InteractiveSession:
    """Thread/config/graph bundle prepared for one interactive run."""

    thread_id: str
    config: dict[str, dict[str, str]]
    active_graph: Any
    persist: bool
    existing_session: bool = False


@dataclass(frozen=True)
class SessionSnapshot:
    """Checkpoint snapshot for one session thread."""

    next_nodes: tuple[str, ...] = ()
    values: dict[str, Any] = field(default_factory=dict)


def normalize_session_id(value: str) -> str:
    """Validate an explicit session ID before using it as a thread ID."""
    text = str(value).strip()
    if not _SESSION_ID_PATTERN.fullmatch(text):
        raise ValueError(
            "Invalid session id. Use 1-128 letters, digits, '.', '_', ':', "
            "or '-', starting with a letter or digit."
        )
    return text


def new_session_id() -> str:
    """Generate a new unique session ID."""
    return str(uuid.uuid4())


def list_sessions(
    store_path: str | Path,
    *,
    saver_factory: Callable[[Path], Any] = build_checkpoint_saver,
) -> list[SessionSummary]:
    """Return persisted session summaries; empty when the store is absent."""
    path = Path(store_path)
    if not path.exists():
        return []
    try:
        session_ids = saver_factory(path).list_thread_ids()
    except (OSError, sqlite3.Error) as exc:
        raise SessionStoreError(str(exc)) from exc
    return [SessionSummary(session_id=session_id) for session_id in session_ids]


def has_session(
    store_path: str | Path,
    session_id: str,
    *,
    saver_factory: Callable[[Path], Any] = build_checkpoint_saver,
) -> bool:
    """Return whether ``session_id`` exists in the optional store."""
    path = Path(store_path)
    if not path.exists():
        return False
    try:
        return saver_factory(path).has_thread(session_id)
    except (OSError, sqlite3.Error) as exc:
        raise SessionStoreError(str(exc)) from exc


def delete_session(
    store_path: str | Path,
    session_id: str,
    *,
    saver_factory: Callable[[Path], Any] = build_checkpoint_saver,
) -> bool:
    """Delete one persisted session; False when it does not exist."""
    path = Path(store_path)
    if not path.exists():
        return False
    try:
        saver = saver_factory(path)
        if not saver.has_thread(session_id):
            return False
        saver.delete_thread(session_id)
    except (OSError, sqlite3.Error) as exc:
        raise SessionStoreError(str(exc)) from exc
    return True


def prepare_session(
    *,
    session_id: str | None = None,
    new_session: bool = False,
    persist_sessions: bool = False,
    store_path: str | Path | Callable[[], str | Path] | None = None,
    graph: Any = None,
    saver_factory: Callable[[Path], Any] = build_checkpoint_saver,
    graph_factory: Callable[..., Any] = build_graph,
    new_id_factory: Callable[[], str] = new_session_id,
) -> InteractiveSession:
    """Resolve persistence, thread ID, graph, and config for one run.

    Persistence is opt-in: enabled by an explicit session ID, the
    new-session flag, or the ``persist_sessions`` default. Without
    persistence the caller's in-memory ``graph`` is used and a fresh
    thread ID is still assigned so in-memory checkpoints stay per-run.
    With persistence, the saver is opened at ``store_path`` (a path or a
    zero-argument callable resolved lazily, so non-persistent runs never
    touch the store location) and the graph is rebuilt with it via
    ``graph_factory``; ``existing_session`` reports whether the thread
    already had checkpoints (resume vs new).
    """
    persist = bool(persist_sessions or session_id is not None or new_session)
    thread_id = session_id or new_id_factory()
    active_graph = graph
    existing_session = False
    if persist:
        if store_path is None:
            raise ValueError("store_path is required for persistent sessions")
        try:
            resolved_store = store_path() if callable(store_path) else store_path
            saver = saver_factory(Path(resolved_store))
            existing_session = saver.has_thread(thread_id)
            active_graph = graph_factory(checkpointer=saver)
        except (OSError, sqlite3.Error) as exc:
            raise SessionStoreError(str(exc)) from exc
    return InteractiveSession(
        thread_id=thread_id,
        config={"configurable": {"thread_id": thread_id}},
        active_graph=active_graph,
        persist=persist,
        existing_session=existing_session,
    )


def session_snapshot(
    active_graph: Any, config: Mapping[str, Any]
) -> SessionSnapshot:
    """Read next nodes and checkpoint values for one session thread."""
    try:
        snapshot = active_graph.get_state(config)
    except (OSError, sqlite3.Error) as exc:
        raise SessionStoreError(str(exc)) from exc
    next_nodes = tuple(getattr(snapshot, "next", ()) or ())
    values = getattr(snapshot, "values", None)
    return SessionSnapshot(
        next_nodes=next_nodes,
        values=dict(values) if isinstance(values, dict) else {},
    )


def task_state_with_session_fields(
    active_graph: Any,
    config: Mapping[str, Any],
    *,
    base_state: Mapping[str, Any],
) -> dict[str, Any]:
    """Build fresh per-task state while carrying session-scoped checkpoint data."""
    state: dict[str, Any] = dict(base_state)
    get_state = getattr(active_graph, "get_state", None)
    if not callable(get_state):
        return state
    try:
        snapshot = get_state(config)
    except (OSError, sqlite3.Error) as exc:
        raise SessionStoreError(str(exc)) from exc
    values = getattr(snapshot, "values", None)
    if not isinstance(values, dict):
        return state
    for name in SESSION_CARRY_FIELDS:
        if name not in values:
            continue
        value = values[name]
        if isinstance(value, list):
            value = list(value)
        state[name] = value
    return state
