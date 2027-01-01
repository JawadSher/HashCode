"""Versioned SQLite metadata for persistent sessions (TASK-008).

Session metadata (title, working directory, model/provider settings, timestamps
and message count) lives in the same SQLite database as LangGraph checkpoints.
Keeping both in one file associates metadata with exactly one thread ID and
lets session deletion remove checkpoint rows and metadata in one transaction.

The schema is additive and versioned through ``session_store_schema``:

- version 1 is the first metadata schema; opening a legacy checkpoint-only
  database creates the metadata tables and records version 1 without touching
  checkpoint rows;
- older versions migrate forward through explicit ``_migrate_N_to_N+1`` steps;
- a database written by a newer, unknown schema version is rejected explicitly
  instead of being silently opened with missing columns.

This module uses only the standard library and does not import LangGraph or
LangChain; callers convert storage failures into user-facing
``SessionStoreError`` where appropriate.
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping

__all__ = [
    "DEFAULT_SQLITE_TIMEOUT",
    "SESSION_STORE_SCHEMA_VERSION",
    "SessionMetadata",
    "SessionMetadataError",
    "SessionMetadataStore",
    "SessionSchemaError",
    "delete_metadata",
    "ensure_session_schema",
    "fetch_metadata",
    "list_metadata",
    "sqlite_timeout",
    "upsert_metadata",
]

SESSION_STORE_SCHEMA_VERSION = 1
DEFAULT_SQLITE_TIMEOUT = 30.0
_SCHEMA_TABLE = "session_store_schema"
_METADATA_TABLE = "session_metadata"

_REQUIRED_METADATA_COLUMNS: dict[str, str] = {
    "session_id": "TEXT",
    "title": "TEXT",
    "cwd": "TEXT",
    "model": "TEXT",
    "provider": "TEXT",
    "agent_mode": "TEXT",
    "permission_mode": "TEXT",
    "model_settings_json": "TEXT",
    "created_at": "TEXT NOT NULL DEFAULT ''",
    "updated_at": "TEXT NOT NULL DEFAULT ''",
    "message_count": "INTEGER NOT NULL DEFAULT 0",
}

_UNSET: Any = object()


class SessionMetadataError(Exception):
    """Session metadata storage failed; the message is user-facing."""


class SessionSchemaError(SessionMetadataError):
    """The session store uses an unsupported or invalid schema version."""


def sqlite_timeout(default: float = DEFAULT_SQLITE_TIMEOUT) -> float:
    """Resolve the SQLite busy timeout, optionally overridden by environment."""
    raw = os.environ.get("CODING_AGENT_SQLITE_TIMEOUT", "").strip()
    if not raw:
        return float(default)
    try:
        value = float(raw)
    except ValueError:
        return float(default)
    return value if value > 0 else float(default)


@dataclass(frozen=True)
class SessionMetadata:
    """Persistent metadata associated with one session thread."""

    session_id: str
    title: str | None = None
    cwd: str | None = None
    model: str | None = None
    provider: str | None = None
    agent_mode: str | None = None
    permission_mode: str | None = None
    model_settings: dict[str, Any] | None = field(default=None)
    created_at: str = ""
    updated_at: str = ""
    message_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "title": self.title,
            "cwd": self.cwd,
            "model": self.model,
            "provider": self.provider,
            "agent_mode": self.agent_mode,
            "permission_mode": self.permission_mode,
            "model_settings": (
                dict(self.model_settings) if self.model_settings is not None else None
            ),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "message_count": self.message_count,
        }


def _now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


def _row_value(row: Any, key: str) -> Any:
    if isinstance(row, sqlite3.Row):
        return row[key]
    if isinstance(row, tuple):
        if key == "name":
            return row[1] if len(row) > 1 else None
        return row[0] if row else None
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return None


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    ).fetchone()
    return row is not None


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {
        str(_row_value(row, "name"))
        for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
    }


def _create_metadata_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {_SCHEMA_TABLE} (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            version INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {_METADATA_TABLE} (
            session_id TEXT PRIMARY KEY,
            title TEXT,
            cwd TEXT,
            model TEXT,
            provider TEXT,
            agent_mode TEXT,
            permission_mode TEXT,
            model_settings_json TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            message_count INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.execute(
        f"""
        CREATE INDEX IF NOT EXISTS idx_session_metadata_updated
            ON {_METADATA_TABLE} (updated_at DESC)
        """
    )


def _migrate_0_to_1(conn: sqlite3.Connection) -> None:
    """Ensure a legacy/incomplete metadata table has the v1 columns."""
    if not _table_exists(conn, _METADATA_TABLE):
        _create_metadata_table(conn)
        return
    columns = _table_columns(conn, _METADATA_TABLE)
    for name, definition in _REQUIRED_METADATA_COLUMNS.items():
        if name not in columns:
            conn.execute(
                f"ALTER TABLE {_METADATA_TABLE} ADD COLUMN {name} {definition}"
            )
    _create_metadata_table(conn)


def ensure_session_schema(conn: sqlite3.Connection) -> int:
    """Create/migrate the metadata schema and return its version.

    Fresh databases and legacy checkpoint-only databases are transparently
    upgraded to version 1. A version newer than this code supports raises
    :class:`SessionSchemaError` before any schema mutation happens.
    """
    current_version: int | None = None
    if _table_exists(conn, _SCHEMA_TABLE):
        row = conn.execute(
            f"SELECT version FROM {_SCHEMA_TABLE} WHERE id = 1"
        ).fetchone()
        if row is not None:
            raw_version = _row_value(row, "version")
            if isinstance(raw_version, bool) or not isinstance(raw_version, int):
                raise SessionSchemaError(
                    f"Session store schema version {raw_version!r} is invalid."
                )
            current_version = raw_version
            if current_version > SESSION_STORE_SCHEMA_VERSION:
                raise SessionSchemaError(
                    f"Session store schema version {current_version} is newer "
                    f"than supported version {SESSION_STORE_SCHEMA_VERSION}."
                )
            if current_version < 0:
                raise SessionSchemaError(
                    f"Session store schema version {current_version} is invalid."
                )

    if current_version is None:
        # Legacy checkpoint-only database (no schema table), a pre-versioned
        # metadata table, or a fresh database. The metadata table may already
        # exist with older columns, so migrate it forward before recording the
        # version.
        _migrate_0_to_1(conn)
        conn.execute(
            f"DELETE FROM {_SCHEMA_TABLE}"
        )
        conn.execute(
            f"INSERT INTO {_SCHEMA_TABLE} (id, version) VALUES (1, ?)",
            (SESSION_STORE_SCHEMA_VERSION,),
        )
        return SESSION_STORE_SCHEMA_VERSION

    if current_version < SESSION_STORE_SCHEMA_VERSION:
        if current_version < 1:
            _migrate_0_to_1(conn)
        _create_metadata_table(conn)
        conn.execute(
            f"UPDATE {_SCHEMA_TABLE} SET version = ? WHERE id = 1",
            (SESSION_STORE_SCHEMA_VERSION,),
        )
        current_version = SESSION_STORE_SCHEMA_VERSION

    # Version 1 (or later supported versions): reject a corrupted metadata
    # table missing required columns before touching its schema/indexes.
    if _table_exists(conn, _METADATA_TABLE):
        columns = _table_columns(conn, _METADATA_TABLE)
        missing = sorted(set(_REQUIRED_METADATA_COLUMNS) - columns)
        if missing:
            raise SessionSchemaError(
                "Session metadata table is missing required columns: "
                + ", ".join(missing)
            )
    _create_metadata_table(conn)
    return SESSION_STORE_SCHEMA_VERSION


_SECRET_FIELD_MARKERS = ("api_key", "apikey", "secret", "password")


def _is_secret_field(name: str) -> bool:
    lowered = name.strip().lower()
    if any(marker in lowered for marker in _SECRET_FIELD_MARKERS):
        return True
    if "token" not in lowered:
        return False
    # "token" marks credentials (auth_token, access_token, ...) but token
    # budgets such as ``max_tokens`` are non-secret model settings that must
    # survive a session round trip.
    normalized = lowered.replace("-", "_").replace(" ", "_")
    normalized = "_".join(part for part in normalized.split("_") if part)
    if normalized in {
        "max_token",
        "max_tokens",
        "max_output_token",
        "max_output_tokens",
        "max_context_token",
        "max_context_tokens",
        "token_budget",
        "token_count",
        "token_limit",
    }:
        return False
    if normalized.startswith("max_") and normalized.endswith(("_token", "_tokens")):
        return False
    return True


def _sanitize_setting_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): _sanitize_setting_value(item)
            for key, item in value.items()
            if not _is_secret_field(str(key))
        }
    if isinstance(value, (list, tuple)):
        return [_sanitize_setting_value(item) for item in value]
    return value


def _serialize_model_settings(value: Any) -> str | None:
    if value is None or value is _UNSET:
        return None
    if not isinstance(value, Mapping):
        raise SessionMetadataError("model_settings must be a mapping or None.")
    sanitized = _sanitize_setting_value(value)
    try:
        return json.dumps(sanitized, sort_keys=True, default=str)
    except (TypeError, ValueError) as exc:
        raise SessionMetadataError(
            f"model_settings is not JSON serializable: {exc}"
        ) from exc


def _deserialize_model_settings(raw: Any) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        parsed = json.loads(str(raw))
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _metadata_from_row(row: Any) -> SessionMetadata:
    return SessionMetadata(
        session_id=str(_row_value(row, "session_id")),
        title=_row_value(row, "title"),
        cwd=_row_value(row, "cwd"),
        model=_row_value(row, "model"),
        provider=_row_value(row, "provider"),
        agent_mode=_row_value(row, "agent_mode"),
        permission_mode=_row_value(row, "permission_mode"),
        model_settings=_deserialize_model_settings(
            _row_value(row, "model_settings_json")
        ),
        created_at=str(_row_value(row, "created_at") or ""),
        updated_at=str(_row_value(row, "updated_at") or ""),
        message_count=int(_row_value(row, "message_count") or 0),
    )


def fetch_metadata(
    conn: sqlite3.Connection, session_id: str
) -> SessionMetadata | None:
    row = conn.execute(
        f"SELECT * FROM {_METADATA_TABLE} WHERE session_id = ?",
        (str(session_id),),
    ).fetchone()
    return _metadata_from_row(row) if row is not None else None


def list_metadata(
    conn: sqlite3.Connection,
    *,
    session_ids: list[str] | tuple[str, ...] | None = None,
) -> list[SessionMetadata]:
    if session_ids is not None:
        if not session_ids:
            return []
        placeholders = ",".join("?" for _ in session_ids)
        rows = conn.execute(
            f"SELECT * FROM {_METADATA_TABLE} "
            f"WHERE session_id IN ({placeholders})",
            tuple(str(item) for item in session_ids),
        ).fetchall()
    else:
        rows = conn.execute(
            f"SELECT * FROM {_METADATA_TABLE} ORDER BY updated_at DESC, session_id"
        ).fetchall()
    metadata = [_metadata_from_row(row) for row in rows]
    if session_ids is not None:
        # Preserve the caller's ordering (checkpoint store ordering).
        by_id = {item.session_id: item for item in metadata}
        return [by_id[item] for item in session_ids if item in by_id]
    return metadata


def upsert_metadata(
    conn: sqlite3.Connection,
    session_id: str,
    *,
    title: Any = _UNSET,
    cwd: Any = _UNSET,
    model: Any = _UNSET,
    provider: Any = _UNSET,
    agent_mode: Any = _UNSET,
    permission_mode: Any = _UNSET,
    model_settings: Any = _UNSET,
    message_count: Any = _UNSET,
    touch: bool = True,
    now: str | None = None,
) -> SessionMetadata:
    existing = fetch_metadata(conn, session_id)
    timestamp = now or _now_iso()
    created_at = (
        existing.created_at
        if existing is not None and existing.created_at
        else timestamp
    )
    updated_at = (
        timestamp if touch or existing is None else existing.updated_at or timestamp
    )

    def pick(value: Any, current: Any) -> Any:
        return current if value is _UNSET else value

    title_value = pick(title, existing.title if existing else None)
    cwd_value = pick(cwd, existing.cwd if existing else None)
    model_value = pick(model, existing.model if existing else None)
    provider_value = pick(provider, existing.provider if existing else None)
    agent_mode_value = pick(agent_mode, existing.agent_mode if existing else None)
    permission_mode_value = pick(
        permission_mode, existing.permission_mode if existing else None
    )
    if model_settings is _UNSET:
        model_settings_value = (
            dict(existing.model_settings)
            if existing is not None and existing.model_settings is not None
            else None
        )
    else:
        model_settings_value = model_settings
    model_settings_json = _serialize_model_settings(model_settings_value)
    message_count_value = int(
        pick(message_count, existing.message_count if existing else 0) or 0
    )
    if message_count_value < 0:
        message_count_value = 0

    conn.execute(
        f"""
        INSERT INTO {_METADATA_TABLE} (
            session_id, title, cwd, model, provider, agent_mode,
            permission_mode, model_settings_json, created_at, updated_at,
            message_count
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(session_id) DO UPDATE SET
            title = excluded.title,
            cwd = excluded.cwd,
            model = excluded.model,
            provider = excluded.provider,
            agent_mode = excluded.agent_mode,
            permission_mode = excluded.permission_mode,
            model_settings_json = excluded.model_settings_json,
            created_at = excluded.created_at,
            updated_at = excluded.updated_at,
            message_count = excluded.message_count
        """,
        (
            str(session_id),
            title_value,
            cwd_value,
            model_value,
            provider_value,
            agent_mode_value,
            permission_mode_value,
            model_settings_json,
            created_at,
            updated_at,
            message_count_value,
        ),
    )
    metadata = fetch_metadata(conn, session_id)
    assert metadata is not None
    return metadata


def delete_metadata(conn: sqlite3.Connection, session_id: str) -> bool:
    cursor = conn.execute(
        f"DELETE FROM {_METADATA_TABLE} WHERE session_id = ?",
        (str(session_id),),
    )
    return cursor.rowcount > 0


class SessionMetadataStore:
    """Short-lived SQLite connections for session metadata operations."""

    def __init__(
        self,
        path: str | Path,
        *,
        timeout: float | None = None,
        initialize: bool = True,
    ) -> None:
        self.path = Path(path).expanduser()
        self.timeout = float(sqlite_timeout() if timeout is None else timeout)
        if self.timeout <= 0:
            raise ValueError("timeout must be positive")
        if initialize:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self._db() as conn:
                    ensure_session_schema(conn)
            except SessionMetadataError:
                raise
            except (OSError, sqlite3.Error) as exc:
                raise SessionMetadataError(
                    f"Could not open session metadata store {self.path}: {exc}"
                ) from exc

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        try:
            conn = sqlite3.connect(str(self.path), timeout=self.timeout)
        except sqlite3.Error as exc:
            raise SessionMetadataError(str(exc)) from exc
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        except SessionMetadataError:
            raise
        except sqlite3.Error as exc:
            raise SessionMetadataError(str(exc)) from exc
        finally:
            conn.close()

    def schema_version(self) -> int:
        try:
            with self._db() as conn:
                if not _table_exists(conn, _SCHEMA_TABLE):
                    return 0
                row = conn.execute(
                    f"SELECT version FROM {_SCHEMA_TABLE} WHERE id = 1"
                ).fetchone()
                if row is None:
                    return 0
                value = _row_value(row, "version")
                return int(value) if isinstance(value, int) else 0
        except SessionMetadataError:
            raise
        except (OSError, sqlite3.Error) as exc:
            raise SessionMetadataError(str(exc)) from exc

    def get(self, session_id: str) -> SessionMetadata | None:
        try:
            with self._db() as conn:
                return fetch_metadata(conn, session_id)
        except SessionMetadataError:
            raise
        except (OSError, sqlite3.Error) as exc:
            raise SessionMetadataError(str(exc)) from exc

    def list(self) -> list[SessionMetadata]:
        try:
            with self._db() as conn:
                return list_metadata(conn)
        except SessionMetadataError:
            raise
        except (OSError, sqlite3.Error) as exc:
            raise SessionMetadataError(str(exc)) from exc

    def update(
        self,
        session_id: str,
        *,
        title: Any = _UNSET,
        cwd: Any = _UNSET,
        model: Any = _UNSET,
        provider: Any = _UNSET,
        agent_mode: Any = _UNSET,
        permission_mode: Any = _UNSET,
        model_settings: Any = _UNSET,
        message_count: Any = _UNSET,
        touch: bool = True,
    ) -> SessionMetadata:
        try:
            with self._db() as conn:
                return upsert_metadata(
                    conn,
                    session_id,
                    title=title,
                    cwd=cwd,
                    model=model,
                    provider=provider,
                    agent_mode=agent_mode,
                    permission_mode=permission_mode,
                    model_settings=model_settings,
                    message_count=message_count,
                    touch=touch,
                )
        except SessionMetadataError:
            raise
        except (OSError, sqlite3.Error) as exc:
            raise SessionMetadataError(str(exc)) from exc

    def rename(self, session_id: str, title: str) -> SessionMetadata:
        return self.update(session_id, title=title)

    def delete(self, session_id: str) -> bool:
        try:
            with self._db() as conn:
                return delete_metadata(conn, session_id)
        except SessionMetadataError:
            raise
        except (OSError, sqlite3.Error) as exc:
            raise SessionMetadataError(str(exc)) from exc

    def close(self) -> None:
        """No-op: connections are short-lived per operation."""
