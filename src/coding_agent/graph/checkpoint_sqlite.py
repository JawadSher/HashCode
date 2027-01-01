"""Standard-library SQLite persistent checkpoint store for LangGraph.

The optional persistent session feature needs checkpoints to survive process
restarts without adding another runtime dependency. This module implements the
small synchronous subset of ``BaseCheckpointSaver`` used by the compiled graph
on top of Python's built-in ``sqlite3`` module.

Only checkpoint state, metadata, and pending writes are stored. The active
change journal is serialized through the shared LangGraph serializer so a
resumed session can still roll back exact session changes. The database should
be treated as private local state because checkpoint values can contain project
content.
"""

from __future__ import annotations

import os
import random
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Sequence

from langgraph.checkpoint.base import (
    WRITES_IDX_MAP,
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    RunnableConfig,
    get_checkpoint_id,
    get_checkpoint_metadata,
)

from ..session_metadata import (
    SessionMetadata,
    SessionMetadataError,
    delete_metadata,
    ensure_session_schema,
    fetch_metadata,
    list_metadata,
    sqlite_timeout,
    upsert_metadata,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS checkpoints (
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    checkpoint_id TEXT NOT NULL,
    parent_checkpoint_id TEXT,
    checkpoint_type TEXT NOT NULL,
    checkpoint BLOB NOT NULL,
    metadata_type TEXT NOT NULL,
    metadata BLOB NOT NULL,
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
);
CREATE INDEX IF NOT EXISTS idx_checkpoints_latest
    ON checkpoints (thread_id, checkpoint_ns, checkpoint_id DESC);
CREATE TABLE IF NOT EXISTS writes (
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    checkpoint_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    channel TEXT NOT NULL,
    value_type TEXT NOT NULL,
    value BLOB NOT NULL,
    task_path TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
);
"""


class SQLiteCheckpointSaver(BaseCheckpointSaver[str]):
    """Persist LangGraph checkpoints and pending writes in one SQLite file."""

    def __init__(
        self,
        path: str | Path,
        *,
        serde: Any | None = None,
        timeout: float | None = None,
    ) -> None:
        super().__init__(serde=serde)
        self.path = Path(path).expanduser()
        self.timeout = float(
            sqlite_timeout() if timeout is None else timeout
        )
        if self.timeout <= 0:
            raise ValueError("timeout must be positive")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self._db() as conn:
                # Validate/version the metadata schema before creating anything
                # so a store written by a newer schema is rejected untouched.
                ensure_session_schema(conn)
                conn.executescript(_SCHEMA)
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass
        except (OSError, sqlite3.Error, SessionMetadataError) as exc:
            raise OSError(
                f"Could not open persistent session store {self.path}: {exc}"
            ) from exc

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.path), timeout=self.timeout)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    @staticmethod
    def _blob(value: Any) -> bytes:
        return bytes(value) if value is not None else b""

    def _decode_metadata(self, row: sqlite3.Row) -> CheckpointMetadata:
        return self.serde.loads_typed(
            (row["metadata_type"], self._blob(row["metadata"]))
        )

    def _decode_checkpoint(self, row: sqlite3.Row) -> Checkpoint:
        return self.serde.loads_typed(
            (row["checkpoint_type"], self._blob(row["checkpoint"]))
        )

    def _pending_writes(
        self,
        conn: sqlite3.Connection,
        thread_id: str,
        checkpoint_ns: str,
        checkpoint_id: str,
    ) -> list[tuple[str, str, Any]]:
        rows = conn.execute(
            """
            SELECT task_id, channel, value_type, value
            FROM writes
            WHERE thread_id = ? AND checkpoint_ns = ? AND checkpoint_id = ?
            ORDER BY task_path, task_id, idx
            """,
            (thread_id, checkpoint_ns, checkpoint_id),
        ).fetchall()
        return [
            (
                row["task_id"],
                row["channel"],
                self.serde.loads_typed((row["value_type"], self._blob(row["value"]))),
            )
            for row in rows
        ]

    def _tuple_from_row(
        self,
        conn: sqlite3.Connection,
        row: sqlite3.Row,
        *,
        checkpoint: Checkpoint | None = None,
        metadata: CheckpointMetadata | None = None,
    ) -> CheckpointTuple:
        thread_id = row["thread_id"]
        checkpoint_ns = row["checkpoint_ns"]
        checkpoint_id = row["checkpoint_id"]
        parent_id = row["parent_checkpoint_id"]
        return CheckpointTuple(
            config={
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": checkpoint_id,
                }
            },
            checkpoint=(
                checkpoint if checkpoint is not None else self._decode_checkpoint(row)
            ),
            metadata=metadata if metadata is not None else self._decode_metadata(row),
            parent_config=(
                {
                    "configurable": {
                        "thread_id": thread_id,
                        "checkpoint_ns": checkpoint_ns,
                        "checkpoint_id": parent_id,
                    }
                }
                if parent_id
                else None
            ),
            pending_writes=self._pending_writes(
                conn, thread_id, checkpoint_ns, checkpoint_id
            ),
        )

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        thread_id = config["configurable"]["thread_id"]
        checkpoint_ns = config["configurable"].get("checkpoint_ns", "")
        checkpoint_id = get_checkpoint_id(config)
        with self._db() as conn:
            if checkpoint_id:
                row = conn.execute(
                    """
                    SELECT * FROM checkpoints
                    WHERE thread_id = ? AND checkpoint_ns = ? AND checkpoint_id = ?
                    """,
                    (thread_id, checkpoint_ns, checkpoint_id),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT * FROM checkpoints
                    WHERE thread_id = ? AND checkpoint_ns = ?
                    ORDER BY checkpoint_id DESC
                    LIMIT 1
                    """,
                    (thread_id, checkpoint_ns),
                ).fetchone()
            if row is None:
                return None
            return self._tuple_from_row(conn, row)

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        clauses: list[str] = []
        params: list[Any] = []
        if config is not None:
            thread_id = config["configurable"]["thread_id"]
            clauses.append("thread_id = ?")
            params.append(thread_id)
            config_ns = config["configurable"].get("checkpoint_ns")
            if config_ns is not None:
                clauses.append("checkpoint_ns = ?")
                params.append(config_ns)
            config_checkpoint_id = get_checkpoint_id(config)
            if config_checkpoint_id:
                clauses.append("checkpoint_id = ?")
                params.append(config_checkpoint_id)
        query = "SELECT * FROM checkpoints"
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY thread_id, checkpoint_ns, checkpoint_id DESC"
        before_checkpoint_id = get_checkpoint_id(before) if before else None
        with self._db() as conn:
            rows = conn.execute(query, params).fetchall()
            for row in rows:
                checkpoint_id = row["checkpoint_id"]
                if before_checkpoint_id and checkpoint_id >= before_checkpoint_id:
                    continue
                metadata = self._decode_metadata(row)
                if filter and not all(
                    query_value == metadata.get(query_key)
                    for query_key, query_value in filter.items()
                ):
                    continue
                if limit is not None:
                    if limit <= 0:
                        break
                    limit -= 1
                yield self._tuple_from_row(conn, row, metadata=metadata)

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        thread_id = config["configurable"]["thread_id"]
        checkpoint_ns = config["configurable"].get("checkpoint_ns", "")
        parent_checkpoint_id = config["configurable"].get("checkpoint_id")
        checkpoint_type, checkpoint_blob = self.serde.dumps_typed(dict(checkpoint))
        metadata_type, metadata_blob = self.serde.dumps_typed(
            get_checkpoint_metadata(config, metadata)
        )
        with self._db() as conn:
            conn.execute(
                """
                INSERT INTO checkpoints (
                    thread_id, checkpoint_ns, checkpoint_id,
                    parent_checkpoint_id, checkpoint_type, checkpoint,
                    metadata_type, metadata
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (thread_id, checkpoint_ns, checkpoint_id)
                DO UPDATE SET
                    parent_checkpoint_id = excluded.parent_checkpoint_id,
                    checkpoint_type = excluded.checkpoint_type,
                    checkpoint = excluded.checkpoint,
                    metadata_type = excluded.metadata_type,
                    metadata = excluded.metadata
                """,
                (
                    thread_id,
                    checkpoint_ns,
                    checkpoint["id"],
                    parent_checkpoint_id,
                    checkpoint_type,
                    sqlite3.Binary(checkpoint_blob),
                    metadata_type,
                    sqlite3.Binary(metadata_blob),
                ),
            )
        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint["id"],
            }
        }

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        thread_id = config["configurable"]["thread_id"]
        checkpoint_ns = config["configurable"].get("checkpoint_ns", "")
        checkpoint_id = config["configurable"]["checkpoint_id"]
        with self._db() as conn:
            for index, (channel, value) in enumerate(writes):
                write_index = WRITES_IDX_MAP.get(channel, index)
                if write_index >= 0:
                    exists = conn.execute(
                        """
                        SELECT 1 FROM writes
                        WHERE thread_id = ? AND checkpoint_ns = ?
                          AND checkpoint_id = ? AND task_id = ? AND idx = ?
                        """,
                        (
                            thread_id,
                            checkpoint_ns,
                            checkpoint_id,
                            task_id,
                            write_index,
                        ),
                    ).fetchone()
                    if exists is not None:
                        continue
                value_type, value_blob = self.serde.dumps_typed(value)
                conn.execute(
                    """
                    INSERT INTO writes (
                        thread_id, checkpoint_ns, checkpoint_id,
                        task_id, idx, channel, value_type, value, task_path
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
                    DO UPDATE SET
                        channel = excluded.channel,
                        value_type = excluded.value_type,
                        value = excluded.value,
                        task_path = excluded.task_path
                    """,
                    (
                        thread_id,
                        checkpoint_ns,
                        checkpoint_id,
                        task_id,
                        write_index,
                        channel,
                        value_type,
                        sqlite3.Binary(value_blob),
                        task_path,
                    ),
                )

    # --- session metadata (TASK-008) ---

    def get_session_metadata(self, session_id: str) -> SessionMetadata | None:
        with self._db() as conn:
            return fetch_metadata(conn, session_id)

    def list_session_metadata(
        self, session_ids: Sequence[str] | None = None
    ) -> list[SessionMetadata]:
        with self._db() as conn:
            return list_metadata(
                conn,
                session_ids=tuple(session_ids) if session_ids is not None else None,
            )

    def update_session_metadata(
        self, session_id: str, **fields: Any
    ) -> SessionMetadata:
        with self._db() as conn:
            return upsert_metadata(conn, session_id, **fields)

    def delete_session_metadata(self, session_id: str) -> bool:
        with self._db() as conn:
            return delete_metadata(conn, session_id)

    def delete_session(self, thread_id: str) -> bool:
        """Delete one thread's checkpoints, pending writes and metadata together."""
        with self._db() as conn:
            metadata_deleted = delete_metadata(conn, thread_id)
            writes = conn.execute(
                "DELETE FROM writes WHERE thread_id = ?", (thread_id,)
            )
            checkpoints = conn.execute(
                "DELETE FROM checkpoints WHERE thread_id = ?", (thread_id,)
            )
            return bool(
                metadata_deleted
                or writes.rowcount > 0
                or checkpoints.rowcount > 0
            )

    def delete_thread(self, thread_id: str) -> None:
        self.delete_session(thread_id)

    def has_thread(self, thread_id: str) -> bool:
        with self._db() as conn:
            row = conn.execute(
                "SELECT 1 FROM checkpoints WHERE thread_id = ? LIMIT 1",
                (thread_id,),
            ).fetchone()
        return row is not None

    def has_session(self, thread_id: str) -> bool:
        """Return whether the thread has checkpoints or session metadata."""
        with self._db() as conn:
            row = conn.execute(
                """
                SELECT 1 FROM checkpoints WHERE thread_id = ? LIMIT 1
                """,
                (thread_id,),
            ).fetchone()
            if row is not None:
                return True
            row = conn.execute(
                "SELECT 1 FROM session_metadata WHERE session_id = ? LIMIT 1",
                (thread_id,),
            ).fetchone()
        return row is not None

    def list_thread_ids(self) -> list[str]:
        with self._db() as conn:
            rows = conn.execute(
                "SELECT DISTINCT thread_id FROM checkpoints ORDER BY thread_id"
            ).fetchall()
        return [str(row["thread_id"]) for row in rows]

    def list_session_ids(self) -> list[str]:
        """Return checkpoint thread IDs plus metadata-only session IDs."""
        with self._db() as conn:
            checkpoint_rows = conn.execute(
                "SELECT DISTINCT thread_id FROM checkpoints ORDER BY thread_id"
            ).fetchall()
            metadata_rows = conn.execute(
                f"SELECT session_id FROM session_metadata ORDER BY updated_at DESC, session_id"
            ).fetchall()
        checkpoint_ids = [str(row["thread_id"]) for row in checkpoint_rows]
        seen = set(checkpoint_ids)
        ordered = list(checkpoint_ids)
        for row in metadata_rows:
            session_id = str(row["session_id"])
            if session_id not in seen:
                seen.add(session_id)
                ordered.append(session_id)
        return ordered

    def get_next_version(self, current: str | None, channel: None) -> str:
        if current is None:
            current_v = 0
        elif isinstance(current, int):
            current_v = current
        else:
            current_v = int(current.split(".")[0])
        next_v = current_v + 1
        next_h = random.random()
        return f"{next_v:032}.{next_h:016}"
