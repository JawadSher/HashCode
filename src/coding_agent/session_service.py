"""Reusable persistent-session operations shared by the CLI and backend bridge.

The CLI and the backend bridge need the same session operations: validating
session IDs, creating/listing/renaming/deleting persisted session metadata,
checking existence, generating new IDs, preparing the thread/config/graph
bundle for an interactive run, restoring session-scoped working-directory and
model settings, reading resume snapshots and recovery state for interrupted
runs, carrying session-scoped state into a fresh task, and deleting sessions.
This module owns those operations so storage and validation logic is not
duplicated; presentation (printing, exit codes, protocol frames) stays with the
caller.

All operations accept injectable paths/savers/graph factories so tests can
run against temporary SQLite stores or fakes without starting the
interactive CLI. Storage failures (``OSError``/``sqlite3.Error``/metadata
errors) are re-raised as :class:`SessionStoreError` carrying a user-facing
message instead of crashing. The existing checkpoint schema, the SQLite saver,
and persistence defaults remain compatible.
"""

from __future__ import annotations

import os
import re
import sqlite3
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .graph.builder import build_checkpoint_saver, build_graph
from .modes import normalize_mode
from .session_metadata import (
    SessionMetadata,
    SessionMetadataError,
    SessionMetadataStore,
)
from .state import SESSION_SCOPED_FIELDS

__all__ = [
    "InteractiveSession",
    "SessionRecovery",
    "SessionRuntimeSettings",
    "SessionSnapshot",
    "SessionStoreError",
    "SessionSummary",
    "build_session_recovery",
    "create_session_metadata",
    "delete_session",
    "delete_session_metadata",
    "get_session_metadata",
    "has_session",
    "list_sessions",
    "new_session_id",
    "normalize_session_id",
    "prepare_session",
    "record_session_activity",
    "rename_session",
    "resolve_session_settings",
    "restore_session_working_directory",
    "session_snapshot",
    "task_state_with_session_fields",
    "update_session_metadata",
]

_SESSION_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")

# Session-scoped checkpoint fields carried into each fresh task state.
# ``pending_tasks`` is excluded: a resumed run must not replay stale work.
SESSION_CARRY_FIELDS = tuple(
    name for name in SESSION_SCOPED_FIELDS if name != "pending_tasks"
)

_STORAGE_ERRORS = (OSError, sqlite3.Error, SessionMetadataError)


class SessionStoreError(Exception):
    """Persistent-session storage failed; the message is user-facing."""


@dataclass(frozen=True)
class SessionSummary:
    """One persisted session as returned by :func:`list_sessions`."""

    session_id: str
    title: str | None = None
    cwd: str | None = None
    model: str | None = None
    provider: str | None = None
    agent_mode: str | None = None
    permission_mode: str | None = None
    updated_at: str | None = None
    message_count: int | None = None

    @classmethod
    def from_metadata(cls, metadata: SessionMetadata) -> "SessionSummary":
        return cls(
            session_id=metadata.session_id,
            title=metadata.title,
            cwd=metadata.cwd,
            model=metadata.model,
            provider=metadata.provider,
            agent_mode=metadata.agent_mode,
            permission_mode=metadata.permission_mode,
            updated_at=metadata.updated_at or None,
            message_count=metadata.message_count,
        )


@dataclass(frozen=True)
class InteractiveSession:
    """Thread/config/graph bundle prepared for one interactive run."""

    thread_id: str
    config: dict[str, dict[str, str]]
    active_graph: Any
    persist: bool
    existing_session: bool = False
    metadata: SessionMetadata | None = None


@dataclass(frozen=True)
class SessionSnapshot:
    """Checkpoint snapshot for one session thread."""

    next_nodes: tuple[str, ...] = ()
    values: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SessionRuntimeSettings:
    """Effective session settings after restoring persisted metadata."""

    cwd: str
    model: str
    provider: str
    agent_mode: str
    permission_mode: str
    model_settings: dict[str, Any] | None = None
    cwd_restored: bool = False


@dataclass(frozen=True)
class SessionRecovery:
    """Explicit restart recovery state for one session thread."""

    session_id: str
    next_nodes: tuple[str, ...] = ()
    retryable: tuple[dict[str, Any], ...] = ()
    pending_approvals: tuple[dict[str, Any], ...] = ()
    needs_reconciliation: tuple[dict[str, Any], ...] = ()
    completed_tools: int = 0
    failed_tools: int = 0
    rejected_tools: int = 0

    @property
    def has_interrupted_task(self) -> bool:
        return bool(self.next_nodes)

    @property
    def can_auto_resume(self) -> bool:
        """Whether resuming the checkpoint cannot replay uncertain work."""
        return (
            self.has_interrupted_task
            and not self.needs_reconciliation
            and not self.pending_approvals
        )

    @property
    def needs_user_action(self) -> bool:
        return bool(self.needs_reconciliation or self.pending_approvals)

    def blocker_message(self) -> str:
        parts: list[str] = []
        if self.needs_reconciliation:
            calls = ", ".join(
                f"{item.get('tool', 'tool')}:{item.get('call_id', '?')}"
                for item in self.needs_reconciliation
            )
            parts.append(
                "Interrupted tool side effects require reconciliation before "
                f"resuming: {calls}."
            )
        if self.pending_approvals:
            calls = ", ".join(
                f"{item.get('tool', 'tool')}:{item.get('call_id', '?')}"
                for item in self.pending_approvals
            )
            parts.append(
                "Pending approval requests must be confirmed again: " + calls + "."
            )
        return " ".join(parts)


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


def _open_metadata_store(store_path: str | Path) -> SessionMetadataStore:
    try:
        return SessionMetadataStore(Path(store_path))
    except (OSError, sqlite3.Error, SessionMetadataError) as exc:
        raise SessionStoreError(str(exc)) from exc


def _saver_has_metadata_api(saver: Any) -> bool:
    return all(
        callable(getattr(saver, name, None))
        for name in (
            "get_session_metadata",
            "update_session_metadata",
            "list_session_metadata",
        )
    )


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
        saver = saver_factory(path)
        session_ids = list(saver.list_thread_ids())
        if _saver_has_metadata_api(saver):
            metadata_rows = list(saver.list_session_metadata())
        else:
            metadata_rows = _open_metadata_store(path).list()
    except SessionStoreError:
        raise
    except _STORAGE_ERRORS as exc:
        raise SessionStoreError(str(exc)) from exc

    by_id = {item.session_id: item for item in metadata_rows}
    ordered_ids: list[str] = []
    for item in sorted(
        metadata_rows, key=lambda row: (row.updated_at, row.session_id), reverse=True
    ):
        ordered_ids.append(item.session_id)
    for session_id in session_ids:
        if session_id not in ordered_ids:
            ordered_ids.append(session_id)
    summaries: list[SessionSummary] = []
    for session_id in ordered_ids:
        metadata = by_id.get(session_id)
        if metadata is not None:
            summaries.append(SessionSummary.from_metadata(metadata))
        else:
            summaries.append(SessionSummary(session_id=session_id))
    return summaries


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
        saver = saver_factory(path)
        has_session_record = getattr(saver, "has_session", None)
        if callable(has_session_record):
            return bool(has_session_record(session_id))
        if bool(saver.has_thread(session_id)):
            return True
        if _saver_has_metadata_api(saver):
            return saver.get_session_metadata(session_id) is not None
        return False
    except _STORAGE_ERRORS as exc:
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
        delete_records = getattr(saver, "delete_session", None)
        if callable(delete_records):
            return bool(delete_records(session_id))
        if not saver.has_thread(session_id):
            metadata_deleted = False
            if _saver_has_metadata_api(saver):
                metadata_deleted = bool(saver.delete_session_metadata(session_id))
            if not metadata_deleted:
                return False
        else:
            saver.delete_thread(session_id)
            if _saver_has_metadata_api(saver) and callable(
                getattr(saver, "delete_session_metadata", None)
            ):
                saver.delete_session_metadata(session_id)
    except _STORAGE_ERRORS as exc:
        raise SessionStoreError(str(exc)) from exc
    return True


def _normalized_optional_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def create_session_metadata(
    store_path: str | Path,
    session_id: str,
    *,
    title: str | None = None,
    cwd: str | Path | None = None,
    model: str | None = None,
    provider: str | None = None,
    agent_mode: str | None = None,
    permission_mode: str | None = None,
    model_settings: Mapping[str, Any] | None = None,
    message_count: int = 0,
) -> SessionMetadata:
    """Create or update one session's metadata record."""
    normalized_id = normalize_session_id(session_id)
    store = _open_metadata_store(store_path)
    fields: dict[str, Any] = {
        "title": _normalized_optional_text(title),
        "cwd": str(Path(cwd).expanduser()) if cwd is not None else None,
        "model": _normalized_optional_text(model),
        "provider": _normalized_optional_text(provider),
        "agent_mode": _normalized_optional_text(agent_mode),
        "permission_mode": _normalized_optional_text(permission_mode),
        "message_count": int(message_count),
    }
    if model_settings is not None:
        fields["model_settings"] = dict(model_settings)
    try:
        return store.update(normalized_id, **fields)
    except _STORAGE_ERRORS as exc:
        raise SessionStoreError(str(exc)) from exc


def get_session_metadata(
    store_path: str | Path,
    session_id: str,
) -> SessionMetadata | None:
    """Return one session's metadata, or None when absent/missing store."""
    path = Path(store_path)
    if not path.exists():
        return None
    store = _open_metadata_store(path)
    try:
        return store.get(session_id)
    except _STORAGE_ERRORS as exc:
        raise SessionStoreError(str(exc)) from exc


def update_session_metadata(
    store_path: str | Path,
    session_id: str,
    *,
    title: Any = None,
    cwd: Any = None,
    model: Any = None,
    provider: Any = None,
    agent_mode: Any = None,
    permission_mode: Any = None,
    model_settings: Any = None,
    message_count: Any = None,
    touch: bool = True,
) -> SessionMetadata:
    """Update selected metadata fields (None leaves the existing value)."""
    store = _open_metadata_store(store_path)
    fields: dict[str, Any] = {}
    if title is not None:
        fields["title"] = _normalized_optional_text(title)
    if cwd is not None:
        fields["cwd"] = str(Path(cwd).expanduser())
    if model is not None:
        fields["model"] = _normalized_optional_text(model)
    if provider is not None:
        fields["provider"] = _normalized_optional_text(provider)
    if agent_mode is not None:
        fields["agent_mode"] = _normalized_optional_text(agent_mode)
    if permission_mode is not None:
        fields["permission_mode"] = _normalized_optional_text(permission_mode)
    if model_settings is not None:
        fields["model_settings"] = dict(model_settings)
    if message_count is not None:
        if isinstance(message_count, bool) or int(message_count) < 0:
            raise ValueError("message_count must be a non-negative integer.")
        fields["message_count"] = int(message_count)
    try:
        return store.update(session_id, touch=touch, **fields)
    except _STORAGE_ERRORS as exc:
        raise SessionStoreError(str(exc)) from exc


def rename_session(
    store_path: str | Path,
    session_id: str,
    title: str,
    *,
    saver_factory: Callable[[Path], Any] = build_checkpoint_saver,
) -> SessionMetadata:
    """Rename an existing persisted session (metadata and/or checkpoints)."""
    clean_title = _normalized_optional_text(title)
    if clean_title is None:
        raise ValueError("Session title must not be empty.")
    if not has_session(store_path, session_id, saver_factory=saver_factory):
        raise SessionStoreError(f"Session '{session_id}' was not found.")
    return update_session_metadata(store_path, session_id, title=clean_title)


def delete_session_metadata(
    store_path: str | Path,
    session_id: str,
) -> bool:
    """Delete only the metadata row for one session."""
    path = Path(store_path)
    if not path.exists():
        return False
    store = _open_metadata_store(path)
    try:
        return bool(store.delete(session_id))
    except _STORAGE_ERRORS as exc:
        raise SessionStoreError(str(exc)) from exc


def record_session_activity(
    store_path: str | Path,
    session_id: str,
    *,
    increment_messages: int = 0,
    title: str | None = None,
) -> SessionMetadata | None:
    """Touch updated_at and optionally increment message_count."""
    if isinstance(increment_messages, bool) or increment_messages < 0:
        raise ValueError("increment_messages must be a non-negative integer.")
    store = _open_metadata_store(store_path)
    try:
        existing = store.get(session_id)
        if existing is None:
            return store.update(
                session_id,
                title=_normalized_optional_text(title),
                message_count=int(increment_messages),
            )
        fields: dict[str, Any] = {
            "message_count": existing.message_count + int(increment_messages)
        }
        if title is not None and not existing.title:
            fields["title"] = _normalized_optional_text(title)
        return store.update(session_id, **fields)
    except _STORAGE_ERRORS as exc:
        raise SessionStoreError(str(exc)) from exc


def restore_session_working_directory(
    metadata: SessionMetadata | None,
) -> str | None:
    """Change to a persisted session working directory when it still exists."""
    if metadata is None or not metadata.cwd:
        return None
    target = Path(metadata.cwd).expanduser()
    try:
        if not target.is_dir():
            return None
        os.chdir(target)
        return str(target.resolve())
    except OSError:
        return None


def _normalize_permission_mode(
    value: str | None, default: str
) -> str:
    text = str(value or "").strip().lower()
    if text in {"ask", "auto", "readonly"}:
        return text
    fallback = str(default or "").strip().lower()
    return fallback if fallback in {"ask", "auto", "readonly"} else "ask"


def resolve_session_settings(
    metadata: SessionMetadata | None,
    *,
    cwd: str | Path,
    model: str | None,
    provider: str | None,
    agent_mode: str | None,
    permission_mode: str | None,
) -> SessionRuntimeSettings:
    """Resolve effective settings from persisted metadata and caller defaults.

    A persisted working directory is restored with ``os.chdir`` only when it
    still exists; otherwise the current directory is kept. Persisted model,
    provider, agent mode and permission mode take precedence over process
    defaults for resumed sessions.
    """
    default_cwd = str(cwd)
    restored_cwd = restore_session_working_directory(metadata)
    resolved_cwd = restored_cwd or default_cwd
    persisted_model = (
        str(metadata.model).strip()
        if metadata is not None and metadata.model
        else ""
    )
    resolved_model = persisted_model or str(model or "")
    persisted_provider = (
        str(metadata.provider).strip()
        if metadata is not None and metadata.provider
        else ""
    )
    resolved_provider = persisted_provider or str(provider or "groq")
    persisted_agent_mode = (
        metadata.agent_mode
        if metadata is not None and metadata.agent_mode
        else None
    )
    resolved_agent_mode = normalize_mode(persisted_agent_mode or agent_mode)
    persisted_permission = (
        metadata.permission_mode
        if metadata is not None and metadata.permission_mode
        else None
    )
    resolved_permission = _normalize_permission_mode(
        persisted_permission, permission_mode or "ask"
    )
    model_settings = (
        dict(metadata.model_settings)
        if metadata is not None and metadata.model_settings is not None
        else None
    )
    return SessionRuntimeSettings(
        cwd=resolved_cwd,
        model=resolved_model,
        provider=resolved_provider,
        agent_mode=resolved_agent_mode,
        permission_mode=resolved_permission,
        model_settings=model_settings,
        cwd_restored=restored_cwd is not None,
    )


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
    title: str | None = None,
    cwd: str | Path | None = None,
    model: str | None = None,
    provider: str | None = None,
    agent_mode: str | None = None,
    permission_mode: str | None = None,
    model_settings: Mapping[str, Any] | None = None,
) -> InteractiveSession:
    """Resolve persistence, thread ID, metadata, graph, and config for one run.

    Persistence is opt-in: enabled by an explicit session ID, the
    new-session flag, or the ``persist_sessions`` default. Without
    persistence the caller's in-memory ``graph`` is used and a fresh
    thread ID is still assigned so in-memory checkpoints stay per-run.
    With persistence, the saver is opened at ``store_path`` (a path or a
    zero-argument callable resolved lazily, so non-persistent runs never
    touch the store location) and the graph is rebuilt with it via
    ``graph_factory``. A new session receives its supplied metadata; a
    resumed session restores persisted metadata and only fills fields that
    were missing (for legacy checkpoint-only stores).
    """
    persist = bool(persist_sessions or session_id is not None or new_session)
    thread_id = session_id or new_id_factory()
    active_graph = graph
    existing_session = False
    metadata: SessionMetadata | None = None
    if persist:
        if store_path is None:
            raise ValueError("store_path is required for persistent sessions")
        try:
            resolved_store = Path(
                store_path() if callable(store_path) else store_path
            )
            saver = saver_factory(resolved_store)
            existing_session = bool(saver.has_thread(thread_id))
            if _saver_has_metadata_api(saver):
                metadata = saver.get_session_metadata(thread_id)
                if metadata is not None:
                    existing_session = True
                else:
                    has_session_record = getattr(saver, "has_session", None)
                    if not existing_session and callable(has_session_record):
                        existing_session = bool(has_session_record(thread_id))
                supplied: dict[str, Any] = {
                    "title": _normalized_optional_text(title),
                    "cwd": (
                        str(Path(cwd).expanduser()) if cwd is not None else None
                    ),
                    "model": _normalized_optional_text(model),
                    "provider": _normalized_optional_text(provider),
                    "agent_mode": _normalized_optional_text(agent_mode),
                    "permission_mode": _normalized_optional_text(
                        permission_mode
                    ),
                }
                if model_settings is not None:
                    supplied["model_settings"] = dict(model_settings)
                if metadata is None:
                    metadata = saver.update_session_metadata(
                        thread_id,
                        **supplied,
                        message_count=0,
                    )
                else:
                    missing = {
                        key: value
                        for key, value in supplied.items()
                        if value is not None and getattr(metadata, key) is None
                    }
                    if missing:
                        metadata = saver.update_session_metadata(
                            thread_id, touch=False, **missing
                        )
            elif not existing_session:
                has_session_record = getattr(saver, "has_session", None)
                if callable(has_session_record):
                    existing_session = bool(has_session_record(thread_id))
            active_graph = graph_factory(checkpointer=saver)
        except _STORAGE_ERRORS as exc:
            raise SessionStoreError(str(exc)) from exc
    return InteractiveSession(
        thread_id=thread_id,
        config={"configurable": {"thread_id": thread_id}},
        active_graph=active_graph,
        persist=persist,
        existing_session=existing_session,
        metadata=metadata,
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


def build_session_recovery(
    active_graph: Any,
    config: Mapping[str, Any],
    *,
    session_id: str | None = None,
    ledger: Any | None = None,
    ledger_path: str | Path | None = None,
) -> SessionRecovery:
    """Inspect checkpoint + durable tool lifecycle state for safe restart.

    Rows stuck before dispatch are resolved as safely retryable, running side
    effects become ``interrupted`` and block automatic resume pending
    reconciliation, and pending approvals stay pending and require fresh
    confirmation. If an explicitly supplied ledger path does not exist there
    are no tool lifecycle records to recover.
    """
    snapshot = session_snapshot(active_graph, config)
    configured = config.get("configurable") if isinstance(config, Mapping) else None
    resolved_session_id = (
        session_id
        or (
            configured.get("thread_id")
            if isinstance(configured, Mapping)
            else None
        )
        or ""
    )
    resolved_ledger = ledger
    if resolved_ledger is None and ledger_path is not None:
        path = Path(ledger_path).expanduser()
        if path.exists():
            try:
                from .runtime.tool_lifecycle import ToolLifecycleLedger
            except ImportError as exc:  # pragma: no cover - defensive
                raise SessionStoreError(str(exc)) from exc
            try:
                resolved_ledger = ToolLifecycleLedger(path)
            except Exception as exc:  # noqa: BLE001 - ledger wraps storage errors
                raise SessionStoreError(str(exc)) from exc

    plan: dict[str, Any] = {
        "retryable": [],
        "pending_approvals": [],
        "needs_reconciliation": [],
        "completed": 0,
        "failed": 0,
        "rejected": 0,
    }
    if resolved_ledger is not None and resolved_session_id:
        try:
            from .runtime.tool_lifecycle import lifecycle_recovery_plan
        except ImportError as exc:  # pragma: no cover - defensive
            raise SessionStoreError(str(exc)) from exc
        try:
            if callable(getattr(resolved_ledger, "recover_session", None)):
                resolved_ledger.recover_session(resolved_session_id)
            plan = lifecycle_recovery_plan(resolved_ledger, resolved_session_id)
        except Exception as exc:  # noqa: BLE001 - ledger wraps storage errors
            raise SessionStoreError(str(exc)) from exc

    pending_approvals = [dict(item) for item in plan.get("pending_approvals", [])]
    needs_reconciliation = [
        dict(item) for item in plan.get("needs_reconciliation", [])
    ]
    # Checkpoint-level safety: a crash before apply_changes may have left
    # partially applied file operations; a crash in request_approval left an
    # approval decision incomplete. Surface both explicitly instead of blindly
    # replaying the pending node on restart.
    if "apply_changes" in snapshot.next_nodes:
        needs_reconciliation.append(
            {
                "call_id": "checkpoint:apply_changes",
                "attempt": 0,
                "tool": "apply_changes",
                "stage": "checkpoint",
                "arguments": {},
            }
        )
    if "request_approval" in snapshot.next_nodes:
        pending_approvals.append(
            {
                "call_id": "checkpoint:request_approval",
                "attempt": 0,
                "tool": "request_approval",
                "stage": "approval",
            }
        )

    return SessionRecovery(
        session_id=str(resolved_session_id),
        next_nodes=snapshot.next_nodes,
        retryable=tuple(dict(item) for item in plan.get("retryable", [])),
        pending_approvals=tuple(pending_approvals),
        needs_reconciliation=tuple(needs_reconciliation),
        completed_tools=int(plan.get("completed", 0) or 0),
        failed_tools=int(plan.get("failed", 0) or 0),
        rejected_tools=int(plan.get("rejected", 0) or 0),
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
