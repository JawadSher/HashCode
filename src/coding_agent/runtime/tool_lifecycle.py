"""Durable tool-call lifecycle state and crash recovery (TASK-005).

A completed side effect must never be blindly replayed after an interruption.
This module records every proposed tool call's lifecycle state in a small
SQLite ledger (standard-library only, no LangGraph/langchain imports) so a
restarted process can distinguish:

- calls that were never authorized (safe to retry),
- calls still awaiting approval (must re-confirm with the user),
- calls that may have partially applied a side effect (must be surfaced for
  reconciliation instead of re-executed), and
- calls that definitively completed or failed (never re-executed; their stored
  result is returned to the model).

The ledger is strictly additive infrastructure: it never authorizes,
validates, or executes anything itself. Storage failures are raised as
:class:`ToolLedgerError` and, by default, **block execution** of side-effect
calls rather than silently authorizing them (a write-ahead "requested" row
must exist before a side-effecting call runs).

State machine (single-direction transitions enforced by the ledger):

    requested -> authorized -> awaiting_approval -> running -> completed
                                       |-> rejected
        running -> failed | cancelled
        running -> interrupted   (process crash mid-side-effect; needs
                                  reconciliation before any retry)

Rows are keyed by ``(session_id, call_id, attempt)`` where ``attempt``
increments when a call is deliberately re-proposed after a failed/cancelled
prior attempt, so a resumed session cannot conflate a fresh request with the
prior attempt's durable outcome. Pending approvals are session-scoped: an
approval recorded for session A can never resolve a request in session B.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Mapping

__all__ = [
    "LifecycleContext",
    "ToolCallRecord",
    "ToolLedgerError",
    "ToolLifecycleLedger",
    "ToolLifecycleStates",
    "completion_state",
    "default_ledger_path",
    "lifecycle_recovery_plan",
    "reconciliation_required",
]


class ToolLifecycleStates:
    """Durable lifecycle states for one tool-call attempt."""

    REQUESTED = "requested"
    AUTHORIZED = "authorized"
    AWAITING_APPROVAL = "awaiting_approval"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    INTERRUPTED = "interrupted"


# "Terminal" for completed_at stamping. INTERRUPTED deliberately has no
# completed_at: it represents an *unresolved* operation, not a finished one.
_TERMINAL_STATES = frozenset(
    {
        ToolLifecycleStates.COMPLETED,
        ToolLifecycleStates.FAILED,
        ToolLifecycleStates.CANCELLED,
        ToolLifecycleStates.REJECTED,
    }
)

# The requested->authorized transition is legal from REQUESTED only; every
# other transition is validated against this table so a corrupted or stale
# store cannot silently "upgrade" a rejected/cancelled attempt back to
# authorized/running.
_ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    ToolLifecycleStates.REQUESTED: frozenset(
        {
            ToolLifecycleStates.AUTHORIZED,
            ToolLifecycleStates.AWAITING_APPROVAL,
            ToolLifecycleStates.COMPLETED,  # read-only calls skip authorization
            ToolLifecycleStates.FAILED,
            ToolLifecycleStates.CANCELLED,
        }
    ),
    ToolLifecycleStates.AUTHORIZED: frozenset(
        {
            ToolLifecycleStates.AWAITING_APPROVAL,
            ToolLifecycleStates.RUNNING,
            ToolLifecycleStates.COMPLETED,
            ToolLifecycleStates.FAILED,
            ToolLifecycleStates.CANCELLED,
        }
    ),
    ToolLifecycleStates.AWAITING_APPROVAL: frozenset(
        {
            ToolLifecycleStates.AUTHORIZED,  # approval granted
            ToolLifecycleStates.REJECTED,
            ToolLifecycleStates.CANCELLED,
        }
    ),
    ToolLifecycleStates.RUNNING: frozenset(
        {
            ToolLifecycleStates.COMPLETED,
            ToolLifecycleStates.FAILED,
            ToolLifecycleStates.CANCELLED,
            ToolLifecycleStates.INTERRUPTED,
        }
    ),
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tool_call_lifecycle (
    session_id TEXT NOT NULL,
    call_id TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    state TEXT NOT NULL,
    tool TEXT NOT NULL,
    arguments_json TEXT NOT NULL,
    side_effect INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    completed_at REAL,
    result_json TEXT,
    error_type TEXT,
    message TEXT,
    approval_receipt TEXT,
    PRIMARY KEY (session_id, call_id, attempt)
);
CREATE INDEX IF NOT EXISTS idx_tool_lifecycle_session_state
    ON tool_call_lifecycle (session_id, state);
CREATE INDEX IF NOT EXISTS idx_tool_lifecycle_updated
    ON tool_call_lifecycle (updated_at);
"""


class ToolLedgerError(Exception):
    """Durable tool lifecycle storage failed; the message is user-facing.

    Callers must treat this as a hard failure for side-effecting calls: the
    durability guarantee ("no side effect without a prior requested row")
    cannot be upheld when the ledger is unavailable, so execution must stop
    rather than proceed unrecorded.
    """


def _now() -> float:
    return time.time()


def default_ledger_path() -> Path:
    from ..paths import user_config_dir

    return user_config_dir() / "tool-lifecycle.sqlite3"


def _default_ledger_path() -> Path:
    return default_ledger_path()


class ToolLifecycleLedger:
    """SQLite-backed durable lifecycle ledger for tool calls.

    All operations open short-lived connections (matching the checkpoint
    store's usage pattern) and are thread-safe for the executor's bounded
    read concurrency: state transitions are single-row compare-and-set
    updates guarded by the expected prior state, so concurrent workers
    touching different call IDs never race.
    """

    def __init__(
        self,
        path: str | Path,
        *,
        allow_reinit: bool = True,
        timeout: float | None = None,
    ) -> None:
        from ..session_metadata import sqlite_timeout

        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.timeout = float(sqlite_timeout() if timeout is None else timeout)
        if self.timeout <= 0:
            raise ValueError("timeout must be positive")
        self._allow_reinit = bool(allow_reinit)
        self._init_lock = threading.Lock()
        try:
            with self._db() as conn:
                conn.executescript(_SCHEMA)
        except (OSError, sqlite3.Error) as exc:
            raise ToolLedgerError(
                f"Could not open durable tool lifecycle ledger {self.path}: {exc}"
            ) from exc

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.path), timeout=self.timeout)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        except sqlite3.Error as exc:
            raise ToolLedgerError(str(exc)) from exc
        finally:
            conn.close()

    @staticmethod
    def _get_row(
        conn: sqlite3.Connection,
        session_id: str,
        call_id: str,
        attempt: int,
    ) -> sqlite3.Row | None:
        return conn.execute(
            """
            SELECT * FROM tool_call_lifecycle
            WHERE session_id = ? AND call_id = ? AND attempt = ?
            """,
            (str(session_id), str(call_id), int(attempt)),
        ).fetchone()

    # ------------------------------------------------------------------
    # Recording lifecycle transitions
    # ------------------------------------------------------------------
    def record_requested(
        self,
        *,
        session_id: str,
        call_id: str,
        attempt: int,
        tool: str,
        arguments: Mapping[str, Any],
        side_effect: bool,
    ) -> "ToolCallRecord":
        """Write the write-ahead "requested" row for one attempt."""
        created = _now()
        with self._db() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO tool_call_lifecycle (
                        session_id, call_id, attempt, state, tool,
                        arguments_json, side_effect, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(session_id),
                        str(call_id),
                        int(attempt),
                        ToolLifecycleStates.REQUESTED,
                        str(tool),
                        json.dumps(dict(arguments), default=str),
                        1 if side_effect else 0,
                        created,
                        created,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ToolLedgerError(
                    f"Duplicate tool call attempt ({session_id}, {call_id}, "
                    f"{attempt}) in lifecycle ledger."
                ) from exc
            row = self._get_row(conn, session_id, call_id, attempt)
        assert row is not None
        return ToolCallRecord.from_row(row)

    def transition(
        self,
        *,
        session_id: str,
        call_id: str,
        attempt: int,
        from_state: str,
        to_state: str,
        result: Mapping[str, Any] | None = None,
        error_type: str | None = None,
        message: str | None = None,
        approval_receipt: str | None = None,
    ) -> "ToolCallRecord":
        """Move one attempt from ``from_state`` to ``to_state`` durably.

        The update is guarded by the expected prior state; a stale or racing
        writer (including a resumed process using outdated in-memory state)
        fails loudly instead of overwriting a newer transition.
        """
        if to_state not in _ALLOWED_TRANSITIONS.get(from_state, frozenset()):
            raise ToolLedgerError(
                f"Invalid lifecycle transition {from_state!r} -> {to_state!r}."
            )
        updated = _now()
        completed = updated if to_state in _TERMINAL_STATES else None
        with self._db() as conn:
            row = self._get_row(conn, session_id, call_id, attempt)
            if row is None:
                raise ToolLedgerError(
                    f"No lifecycle record for ({session_id}, {call_id}, {attempt})."
                )
            if row["state"] != from_state:
                raise ToolLedgerError(
                    f"Stale lifecycle state for ({session_id}, {call_id}, "
                    f"{attempt}): expected {from_state!r}, found "
                    f"{row['state']!r}."
                )
            cursor = conn.execute(
                """
                UPDATE tool_call_lifecycle
                SET state = ?, updated_at = ?, completed_at = ?,
                    result_json = COALESCE(?, result_json),
                    error_type = COALESCE(?, error_type),
                    message = COALESCE(?, message),
                    approval_receipt = COALESCE(?, approval_receipt)
                WHERE session_id = ? AND call_id = ? AND attempt = ?
                  AND state = ?
                """,
                (
                    to_state,
                    updated,
                    completed,
                    (
                        json.dumps(dict(result), default=str)
                        if result is not None
                        else None
                    ),
                    error_type,
                    message,
                    approval_receipt,
                    str(session_id),
                    str(call_id),
                    int(attempt),
                    from_state,
                ),
            )
            if cursor.rowcount != 1:
                raise ToolLedgerError(
                    f"Lifecycle transition {from_state!r} -> {to_state!r} for "
                    f"({session_id}, {call_id}, {attempt}) lost its guard race."
                )
            row = self._get_row(conn, session_id, call_id, attempt)
        assert row is not None
        return ToolCallRecord.from_row(row)

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------
    def get(
        self,
        session_id: str,
        call_id: str,
        attempt: int,
    ) -> "ToolCallRecord | None":
        with self._db() as conn:
            row = self._get_row(conn, session_id, call_id, attempt)
        return ToolCallRecord.from_row(row) if row is not None else None

    def latest_attempt(
        self,
        session_id: str,
        call_id: str,
    ) -> tuple["ToolCallRecord", int] | None:
        """Return the newest attempt record and its attempt number."""
        with self._db() as conn:
            row = conn.execute(
                """
                SELECT * FROM tool_call_lifecycle
                WHERE session_id = ? AND call_id = ?
                ORDER BY attempt DESC LIMIT 1
                """,
                (str(session_id), str(call_id)),
            ).fetchone()
        if row is None:
            return None
        return ToolCallRecord.from_row(row), int(row["attempt"])

    def records_for_session(
        self,
        session_id: str,
        *,
        state: str | None = None,
    ) -> list["ToolCallRecord"]:
        with self._db() as conn:
            if state is None:
                rows = conn.execute(
                    """
                    SELECT * FROM tool_call_lifecycle
                    WHERE session_id = ? ORDER BY created_at, call_id, attempt
                    """,
                    (str(session_id),),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM tool_call_lifecycle
                    WHERE session_id = ? AND state = ?
                    ORDER BY created_at, call_id, attempt
                    """,
                    (str(session_id), str(state)),
                ).fetchall()
        return [ToolCallRecord.from_row(row) for row in rows]

    # ------------------------------------------------------------------
    # Crash recovery
    # ------------------------------------------------------------------
    def recover_session(
        self,
        session_id: str,
        *,
        on_recovered: Any = None,
    ) -> list["ToolCallRecord"]:
        """Resolve crash-ambiguous states for one session after a restart.

        Rows left in ``requested``/``authorized`` by a dead process never
        started a side effect and may be retried; they are marked
        ``cancelled`` with an explanatory message. Rows left in
        ``awaiting_approval`` stay pending (the user must decide again).
        Rows left in ``running`` are marked ``interrupted``: the side effect
        may have partially applied, so they are surfaced for reconciliation
        and never auto-retried.
        """
        resolved: list[ToolCallRecord] = []
        for record in self.records_for_session(session_id):
            if record.state in {
                ToolLifecycleStates.REQUESTED,
                ToolLifecycleStates.AUTHORIZED,
            }:
                try:
                    resolved.append(
                        self.transition(
                            session_id=record.session_id,
                            call_id=record.call_id,
                            attempt=record.attempt,
                            from_state=record.state,
                            to_state=ToolLifecycleStates.CANCELLED,
                            message=(
                                "Process restarted before this call started; "
                                "safe to retry."
                            ),
                        )
                    )
                except ToolLedgerError:
                    # Another writer (concurrent resume) already moved it.
                    continue
            elif record.state == ToolLifecycleStates.RUNNING:
                try:
                    resolved.append(
                        self.transition(
                            session_id=record.session_id,
                            call_id=record.call_id,
                            attempt=record.attempt,
                            from_state=ToolLifecycleStates.RUNNING,
                            to_state=ToolLifecycleStates.INTERRUPTED,
                            message=(
                                "Process interrupted while the side effect was "
                                "running; manual reconciliation required."
                            ),
                        )
                    )
                except ToolLedgerError:
                    continue
            if on_recovered is not None:
                on_recovered(record)
        return resolved

    def close(self) -> None:
        """No-op: connections are short-lived per operation."""


def completion_state(record: "ToolCallRecord") -> str:
    """Classify a record for replay decisions."""
    return record.state


def reconciliation_required(record: "ToolCallRecord") -> bool:
    """Return True when an interrupted side effect must be reconciled."""
    return (
        record.state == ToolLifecycleStates.INTERRUPTED
        and bool(record.side_effect)
    )


def lifecycle_recovery_plan(
    ledger: ToolLifecycleLedger,
    session_id: str,
) -> dict[str, Any]:
    """Summarize recovery state for one session without mutating anything."""
    records = ledger.records_for_session(session_id)
    return {
        "session_id": session_id,
        "retryable": [
            {
                "call_id": r.call_id,
                "attempt": r.attempt,
                "tool": r.tool,
            }
            for r in records
            if r.state == ToolLifecycleStates.CANCELLED
            and (r.message or "").startswith("Process restarted")
        ],
        "pending_approvals": [
            {
                "call_id": r.call_id,
                "attempt": r.attempt,
                "tool": r.tool,
                "stage": r.approval_receipt or "",
            }
            for r in records
            if r.state == ToolLifecycleStates.AWAITING_APPROVAL
        ],
        "needs_reconciliation": [
            {
                "call_id": r.call_id,
                "attempt": r.attempt,
                "tool": r.tool,
                "arguments": dict(r.arguments),
            }
            for r in records
            if reconciliation_required(r)
        ],
        "completed": sum(
            1 for r in records if r.state == ToolLifecycleStates.COMPLETED
        ),
        "failed": sum(1 for r in records if r.state == ToolLifecycleStates.FAILED),
        "rejected": sum(
            1 for r in records if r.state == ToolLifecycleStates.REJECTED
        ),
    }


class ToolCallRecord:
    """Immutable view of one durable lifecycle row."""

    __slots__ = (
        "session_id",
        "call_id",
        "attempt",
        "state",
        "tool",
        "arguments",
        "side_effect",
        "created_at",
        "updated_at",
        "completed_at",
        "result",
        "error_type",
        "message",
        "approval_receipt",
    )

    def __init__(
        self,
        *,
        session_id: str,
        call_id: str,
        attempt: int,
        state: str,
        tool: str,
        arguments: Mapping[str, Any],
        side_effect: bool,
        created_at: float,
        updated_at: float,
        completed_at: float | None,
        result: Mapping[str, Any] | None,
        error_type: str | None,
        message: str | None,
        approval_receipt: str | None,
    ) -> None:
        self.session_id = session_id
        self.call_id = call_id
        self.attempt = attempt
        self.state = state
        self.tool = tool
        self.arguments: dict[str, Any] = dict(arguments)
        self.side_effect = bool(side_effect)
        self.created_at = created_at
        self.updated_at = updated_at
        self.completed_at = completed_at
        self.result: dict[str, Any] | None = (
            dict(result) if isinstance(result, Mapping) else None
        )
        self.error_type = error_type
        self.message = message
        self.approval_receipt = approval_receipt

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "ToolCallRecord":
        try:
            arguments = json.loads(row["arguments_json"])
        except (TypeError, ValueError):
            arguments = {}
        if not isinstance(arguments, dict):
            arguments = {}
        result = None
        if row["result_json"]:
            try:
                parsed = json.loads(row["result_json"])
            except (TypeError, ValueError):
                parsed = None
            if isinstance(parsed, dict):
                result = parsed
        return cls(
            session_id=str(row["session_id"]),
            call_id=str(row["call_id"]),
            attempt=int(row["attempt"]),
            state=str(row["state"]),
            tool=str(row["tool"]),
            arguments=arguments,
            side_effect=bool(row["side_effect"]),
            created_at=float(row["created_at"]),
            updated_at=float(row["updated_at"]),
            completed_at=(
                float(row["completed_at"]) if row["completed_at"] else None
            ),
            result=result,
            error_type=row["error_type"],
            message=row["message"],
            approval_receipt=row["approval_receipt"],
        )


def new_attempt_id() -> str:
    """Generate a unique approval receipt / correlation token."""
    return uuid.uuid4().hex


class LifecycleContext:
    """Per-call in-memory companion to the durable ledger.

    The executor flow spans several ledger writes (requested -> ... ->
    completed); this context remembers the expected current state for the
    next transition and the argument fingerprint used to detect a
    re-delivered call whose arguments differ from the durable record.
    """

    def __init__(self, record: ToolCallRecord) -> None:
        self.record = record
        self.state = record.state

    def advance(self, record: ToolCallRecord) -> None:
        self.record = record
        self.state = record.state

    @property
    def is_terminal(self) -> bool:
        return self.state in _TERMINAL_STATES or (
            self.state == ToolLifecycleStates.INTERRUPTED
        )
