"""TASK-008 tests: session metadata, migration, isolation and restart recovery."""

from __future__ import annotations

import gc
import io
import json
import os
import sqlite3
import tempfile
import time
import unittest
import uuid
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import TypedDict
from unittest.mock import patch

from langgraph.graph import END, StateGraph


@contextmanager
def _temp_sqlite_dir():
    """Temporary directory that ensures SQLite handles are released on Windows."""
    temp_dir = tempfile.mkdtemp()
    try:
        yield Path(temp_dir)
    finally:
        gc.collect()
        time.sleep(0.02)
        import shutil
        shutil.rmtree(temp_dir, ignore_errors=True)

from coding_agent import cli, llm
from coding_agent.backend import runtime as backend_runtime
from coding_agent.backend.presentation import JsonlPresentation
from coding_agent.backend.protocol import (
    PROTOCOL_VERSION,
    validate_backend_event,
)
from coding_agent.backend.runtime import (
    BackendOptions,
    BackendRuntime,
    _make_session_handler,
    _resume_interrupted,
    run_backend,
)
from coding_agent.backend.transport import JsonlWriter
from coding_agent.graph.builder import build_checkpoint_saver, build_graph
from coding_agent.runtime.tool_lifecycle import (
    ToolLifecycleLedger,
    ToolLifecycleStates,
)
from coding_agent.session_metadata import (
    SESSION_STORE_SCHEMA_VERSION,
    SessionMetadataError,
    SessionMetadataStore,
    SessionSchemaError,
)
from coding_agent.session_service import (
    SessionStoreError,
    build_session_recovery,
    create_session_metadata,
    delete_session,
    delete_session_metadata,
    get_session_metadata,
    has_session,
    list_sessions,
    prepare_session,
    record_session_activity,
    rename_session,
    resolve_session_settings,
    update_session_metadata,
)
from coding_agent.ui import prompts


@contextmanager
def _cwd(path: Path):
    previous = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(previous)


class _FakePresenter:
    def __init__(self) -> None:
        self.headers: list[tuple[str, str]] = []
        self.outputs: list[tuple[str, str]] = []

    def render_header(
        self, project: str, mode: str, *, centered: bool = False
    ) -> None:
        self.headers.append((project, mode))

    def command_output(self, text: str, style: str = "") -> None:
        self.outputs.append((text, style))


class _FakeGraph:
    def __init__(
        self,
        *,
        next_nodes: tuple[str, ...] = (),
        values: dict | None = None,
        resume_result: dict | None = None,
        task_result: dict | None = None,
        on_invoke=None,
    ) -> None:
        self.next_nodes = tuple(next_nodes)
        self.values = dict(values or {})
        self.resume_result = dict(
            resume_result
            or {
                "execution_status": "completed",
                "task_summary": "Resumed task complete.",
            }
        )
        self.task_result = dict(
            task_result
            or {
                "execution_status": "exited",
                "agent_mode": "build",
                "permission_mode": "ask",
            }
        )
        self.on_invoke = on_invoke
        self.invocations: list[tuple[object, object]] = []
        self.snapshot_calls = 0

    def get_state(self, config):
        self.snapshot_calls += 1
        if self.snapshot_calls == 1:
            return SimpleNamespace(
                next=self.next_nodes, values=dict(self.values)
            )
        return SimpleNamespace(next=(), values=dict(self.values))

    def invoke(self, state, config=None):
        self.invocations.append((state, config))
        if self.on_invoke is not None:
            self.on_invoke(state, config)
        if state is None:
            return dict(self.resume_result)
        return dict(self.task_result)


def _record_running(
    ledger: ToolLifecycleLedger,
    session_id: str,
    call_id: str,
    *,
    tool: str = "write_file",
    arguments: dict | None = None,
    side_effect: bool = True,
) -> None:
    ledger.record_requested(
        session_id=session_id,
        call_id=call_id,
        attempt=1,
        tool=tool,
        arguments=arguments or {"path": "demo.py"},
        side_effect=side_effect,
    )
    ledger.transition(
        session_id=session_id,
        call_id=call_id,
        attempt=1,
        from_state=ToolLifecycleStates.REQUESTED,
        to_state=ToolLifecycleStates.AUTHORIZED,
    )
    ledger.transition(
        session_id=session_id,
        call_id=call_id,
        attempt=1,
        from_state=ToolLifecycleStates.AUTHORIZED,
        to_state=ToolLifecycleStates.RUNNING,
    )


def _record_awaiting(
    ledger: ToolLifecycleLedger,
    session_id: str,
    call_id: str,
    *,
    tool: str = "write_file",
    arguments: dict | None = None,
    side_effect: bool = True,
) -> None:
    ledger.record_requested(
        session_id=session_id,
        call_id=call_id,
        attempt=1,
        tool=tool,
        arguments=arguments or {"path": "demo.py"},
        side_effect=side_effect,
    )
    ledger.transition(
        session_id=session_id,
        call_id=call_id,
        attempt=1,
        from_state=ToolLifecycleStates.REQUESTED,
        to_state=ToolLifecycleStates.AWAITING_APPROVAL,
        approval_receipt="approval:edit",
    )


def _record_completed(
    ledger: ToolLifecycleLedger,
    session_id: str,
    call_id: str,
    *,
    tool: str = "write_file",
    side_effect: bool = True,
) -> None:
    _record_running(
        ledger,
        session_id,
        call_id,
        tool=tool,
        side_effect=side_effect,
    )
    ledger.transition(
        session_id=session_id,
        call_id=call_id,
        attempt=1,
        from_state=ToolLifecycleStates.RUNNING,
        to_state=ToolLifecycleStates.COMPLETED,
        result={"success": True},
    )


class SchemaAndStorageTests(unittest.TestCase):
    def test_fresh_store_creates_versioned_schema(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            db_path = Path(temp_dir) / "sessions.sqlite3"
            store = SessionMetadataStore(db_path)
            self.assertEqual(store.schema_version(), 1)
            self.assertEqual(SESSION_STORE_SCHEMA_VERSION, 1)
            with sqlite3.connect(db_path) as conn:
                tables = {
                    row[0]
                    for row in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    )
                }
                version = conn.execute(
                    "SELECT version FROM session_store_schema WHERE id = 1"
                ).fetchone()[0]
            self.assertIn("session_store_schema", tables)
            self.assertIn("session_metadata", tables)
            self.assertEqual(version, 1)

    def test_legacy_checkpoint_only_store_migrates_without_losing_state(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            root = Path(temp_dir)
            db_path = root / "sessions.sqlite3"
            project = root / "project"
            project.mkdir()
            config = {"configurable": {"thread_id": "legacy"}}
            graph = build_graph(checkpointer=build_checkpoint_saver(db_path))
            graph.update_state(
                config,
                {
                    "agent_mode": "plan",
                    "permission_mode": "auto",
                    "project_directory": str(project),
                },
            )
            # Simulate a pre-metadata checkpoint database.
            with sqlite3.connect(db_path) as conn:
                conn.execute("DROP TABLE session_metadata")
                conn.execute("DROP TABLE session_store_schema")
                conn.commit()

            saver = build_checkpoint_saver(db_path)
            self.assertTrue(saver.has_thread("legacy"))
            self.assertIsNone(saver.get_session_metadata("legacy"))
            self.assertEqual(SessionMetadataStore(db_path).schema_version(), 1)

            with _cwd(project):
                session = prepare_session(
                    session_id="legacy",
                    store_path=db_path,
                    cwd=project,
                    model="model-default",
                    provider="groq",
                    agent_mode="build",
                    permission_mode="ask",
                )
            self.assertTrue(session.existing_session)
            self.assertIsNotNone(session.metadata)
            self.assertEqual(session.metadata.cwd, str(project))
            self.assertEqual(session.metadata.model, "model-default")
            reopened = build_graph(
                checkpointer=build_checkpoint_saver(db_path)
            ).get_state(config)
            self.assertEqual(reopened.values["agent_mode"], "plan")
            self.assertEqual(reopened.values["permission_mode"], "auto")

    def test_preversioned_metadata_table_adds_missing_columns(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            db_path = Path(temp_dir) / "sessions.sqlite3"
            with sqlite3.connect(db_path) as conn:
                conn.execute(
                    """
                    CREATE TABLE session_metadata (
                        session_id TEXT PRIMARY KEY,
                        title TEXT,
                        cwd TEXT,
                        model TEXT,
                        provider TEXT,
                        agent_mode TEXT,
                        permission_mode TEXT
                    )
                    """
                )
                conn.execute(
                    """
                    INSERT INTO session_metadata (
                        session_id, title, cwd, model, provider,
                        agent_mode, permission_mode
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    ("old", "Old title", "/old", "old-model", "groq", "plan", "auto"),
                )
                conn.commit()

            store = SessionMetadataStore(db_path)
            self.assertEqual(store.schema_version(), 1)
            metadata = store.get("old")
            self.assertIsNotNone(metadata)
            self.assertEqual(metadata.title, "Old title")
            self.assertEqual(metadata.agent_mode, "plan")
            self.assertEqual(metadata.message_count, 0)
            self.assertIsNone(metadata.model_settings)
            updated = store.update(
                "old",
                model_settings={
                    "temperature": 0.3,
                    "max_tokens": 128,
                    "api_key": "secret",
                },
                message_count=2,
            )
            self.assertEqual(
                updated.model_settings,
                {"temperature": 0.3, "max_tokens": 128},
            )
            self.assertEqual(updated.message_count, 2)

    def test_newer_schema_version_is_rejected_before_mutation(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            db_path = Path(temp_dir) / "sessions.sqlite3"
            with sqlite3.connect(db_path) as conn:
                conn.execute(
                    """
                    CREATE TABLE session_store_schema (
                        id INTEGER PRIMARY KEY CHECK (id = 1),
                        version INTEGER NOT NULL
                    )
                    """
                )
                conn.execute(
                    "INSERT INTO session_store_schema (id, version) VALUES (1, 2)"
                )
                conn.execute("CREATE TABLE sentinel (value TEXT)")
                conn.execute("INSERT INTO sentinel (value) VALUES ('keep')")
                conn.commit()

            with self.assertRaises(SessionSchemaError) as context:
                SessionMetadataStore(db_path)
            self.assertIn("newer", str(context.exception))
            with self.assertRaises(OSError) as saver_context:
                build_checkpoint_saver(db_path)
            self.assertIn("newer", str(saver_context.exception))
            with self.assertRaises(SessionStoreError) as service_context:
                list_sessions(db_path)
            self.assertIn("newer", str(service_context.exception))

            with sqlite3.connect(db_path) as conn:
                version = conn.execute(
                    "SELECT version FROM session_store_schema WHERE id = 1"
                ).fetchone()[0]
                tables = {
                    row[0]
                    for row in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    )
                }
                sentinel = conn.execute(
                    "SELECT value FROM sentinel"
                ).fetchone()[0]
            self.assertEqual(version, 2)
            self.assertEqual(sentinel, "keep")
            self.assertIn("sentinel", tables)
            self.assertNotIn("session_metadata", tables)
            self.assertNotIn("checkpoints", tables)

    def test_v1_metadata_table_missing_required_columns_is_rejected(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            db_path = Path(temp_dir) / "sessions.sqlite3"
            with sqlite3.connect(db_path) as conn:
                conn.execute(
                    """
                    CREATE TABLE session_store_schema (
                        id INTEGER PRIMARY KEY CHECK (id = 1),
                        version INTEGER NOT NULL
                    )
                    """
                )
                conn.execute(
                    "INSERT INTO session_store_schema (id, version) VALUES (1, 1)"
                )
                conn.execute(
                    "CREATE TABLE session_metadata (session_id TEXT PRIMARY KEY)"
                )
                conn.commit()

            with self.assertRaises(SessionSchemaError) as context:
                SessionMetadataStore(db_path)
            self.assertIn("missing required columns", str(context.exception))
            with self.assertRaises(OSError) as saver_context:
                build_checkpoint_saver(db_path)
            self.assertIn(
                "missing required columns", str(saver_context.exception)
            )

    def test_invalid_schema_version_rows_are_rejected(self) -> None:
        for raw_sql, value in (
            ("INSERT INTO session_store_schema (id, version) VALUES (1, -1)", -1),
            (
                "INSERT INTO session_store_schema (id, version) VALUES (1, 'bad')",
                "bad",
            ),
        ):
            with self.subTest(value=value):
                with _temp_sqlite_dir() as temp_dir:
                    db_path = temp_dir / "sessions.sqlite3"
                    with sqlite3.connect(db_path) as conn:
                        conn.execute(
                            """
                            CREATE TABLE session_store_schema (
                                id INTEGER PRIMARY KEY CHECK (id = 1),
                                version
                            )
                            """
                        )
                        conn.execute(raw_sql)
                        conn.commit()
                    with self.assertRaises(SessionSchemaError):
                        SessionMetadataStore(db_path)

    def test_corrupt_store_reports_user_facing_session_store_error(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            db_path = Path(temp_dir) / "broken.sqlite3"
            db_path.write_text("not a sqlite database", encoding="utf-8")
            calls = (
                lambda: list_sessions(db_path),
                lambda: has_session(db_path, "work"),
                lambda: delete_session(db_path, "work"),
                lambda: create_session_metadata(db_path, "work", title="T"),
                lambda: get_session_metadata(db_path, "work"),
                lambda: prepare_session(
                    session_id="work",
                    store_path=db_path,
                    graph_factory=lambda **kwargs: _FakeGraph(),
                ),
            )
            for call in calls:
                with self.subTest(call=call):
                    with self.assertRaises(SessionStoreError) as context:
                        call()
                    message = str(context.exception).lower()
                    self.assertTrue(
                        "not a database" in message
                        or "could not open" in message
                        or "database" in message,
                        message,
                    )

    def test_locked_database_fails_bounded_for_all_operations(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            db_path = Path(temp_dir) / "sessions.sqlite3"
            create_session_metadata(
                db_path,
                "s1",
                title="Locked",
                cwd=temp_dir,
                model="model-a",
                provider="groq",
                agent_mode="build",
                permission_mode="ask",
            )
            locker = sqlite3.connect(str(db_path), isolation_level=None)
            try:
                locker.execute("PRAGMA locking_mode=EXCLUSIVE")
                locker.execute("BEGIN EXCLUSIVE")
                fake_graph = _FakeGraph()
                calls = (
                    lambda: list_sessions(db_path),
                    lambda: has_session(db_path, "s1"),
                    lambda: get_session_metadata(db_path, "s1"),
                    lambda: create_session_metadata(db_path, "s2", title="T"),
                    lambda: delete_session(db_path, "s1"),
                    lambda: prepare_session(
                        session_id="s1",
                        store_path=db_path,
                        graph_factory=lambda **kwargs: fake_graph,
                    ),
                )
                with patch.dict(
                    os.environ, {"CODING_AGENT_SQLITE_TIMEOUT": "0.05"}
                ):
                    for call in calls:
                        with self.subTest(call=call):
                            started = time.monotonic()
                            with self.assertRaises(SessionStoreError) as context:
                                call()
                            elapsed = time.monotonic() - started
                            self.assertLess(elapsed, 5.0)
                            self.assertIn("locked", str(context.exception).lower())
            finally:
                try:
                    locker.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                locker.close()


class MetadataOperationTests(unittest.TestCase):
    def test_create_list_update_rename_activity_and_delete_metadata(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            root = Path(temp_dir)
            db_path = root / "sessions.sqlite3"
            project = root / "project"
            project.mkdir()
            session_id = str(uuid.uuid4())

            created = create_session_metadata(
                db_path,
                session_id,
                title="Initial",
                cwd=project,
                model="model-a",
                provider="groq",
                agent_mode="plan",
                permission_mode="auto",
                model_settings={
                    "temperature": 0.2,
                    "max_tokens": 512,
                    "api_key": "should-not-persist",
                    "nested": {"access_token": "secret", "keep": 1},
                    "token_budget": 2048,
                },
                message_count=1,
            )
            self.assertEqual(created.session_id, session_id)
            self.assertEqual(created.title, "Initial")
            self.assertEqual(created.cwd, str(project))
            self.assertEqual(created.model, "model-a")
            self.assertEqual(created.agent_mode, "plan")
            self.assertEqual(created.permission_mode, "auto")
            self.assertEqual(
                created.model_settings,
                {
                    "max_tokens": 512,
                    "nested": {"keep": 1},
                    "temperature": 0.2,
                    "token_budget": 2048,
                },
            )
            self.assertEqual(created.message_count, 1)

            # Also verify the raw database contains no secret values.
            with sqlite3.connect(db_path) as conn:
                raw = conn.execute(
                    "SELECT model_settings_json FROM session_metadata WHERE session_id = ?",
                    (session_id,),
                ).fetchone()[0]
            self.assertNotIn("should-not-persist", raw)
            self.assertNotIn('"secret"', raw)

            fetched = get_session_metadata(db_path, session_id)
            self.assertEqual(fetched, created)

            updated = update_session_metadata(
                db_path, session_id, title="Updated", message_count=4
            )
            self.assertEqual(updated.title, "Updated")
            self.assertEqual(updated.model, "model-a")
            self.assertEqual(updated.model_settings, created.model_settings)
            self.assertEqual(updated.message_count, 4)

            renamed = rename_session(db_path, session_id, "Renamed")
            self.assertEqual(renamed.title, "Renamed")
            with self.assertRaises(ValueError):
                rename_session(db_path, session_id, "   ")
            with self.assertRaises(SessionStoreError):
                rename_session(db_path, "missing", "Title")

            time.sleep(0.002)
            active = record_session_activity(
                db_path, session_id, increment_messages=2
            )
            self.assertIsNotNone(active)
            self.assertEqual(active.message_count, 6)
            self.assertNotEqual(active.updated_at, created.updated_at)
            with self.assertRaises(ValueError):
                record_session_activity(
                    db_path, session_id, increment_messages=-1
                )
            with self.assertRaises(ValueError):
                update_session_metadata(db_path, session_id, message_count=-1)

            summaries = list_sessions(db_path)
            self.assertEqual([item.session_id for item in summaries], [session_id])
            summary = summaries[0]
            self.assertEqual(summary.title, "Renamed")
            self.assertEqual(summary.cwd, str(project))
            self.assertEqual(summary.model, "model-a")
            self.assertEqual(summary.provider, "groq")
            self.assertEqual(summary.agent_mode, "plan")
            self.assertEqual(summary.permission_mode, "auto")
            self.assertEqual(summary.message_count, 6)
            self.assertTrue(summary.updated_at)

            self.assertTrue(delete_session_metadata(db_path, session_id))
            self.assertIsNone(get_session_metadata(db_path, session_id))
            self.assertFalse(delete_session_metadata(db_path, session_id))
            self.assertEqual(list_sessions(db_path), [])

    def test_delete_session_removes_only_target_checkpoints_and_metadata(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            root = Path(temp_dir)
            db_path = root / "sessions.sqlite3"
            target_id = str(uuid.uuid4())
            keep_id = str(uuid.uuid4())
            for session_id, title in ((target_id, "Delete me"), (keep_id, "Keep me")):
                create_session_metadata(
                    db_path,
                    session_id,
                    title=title,
                    cwd=root,
                    model="model-a",
                    provider="groq",
                    agent_mode="plan",
                    permission_mode="ask",
                )
            graph = build_graph(checkpointer=build_checkpoint_saver(db_path))
            graph.update_state(
                {"configurable": {"thread_id": target_id}},
                {"agent_mode": "plan", "user_request": "target task"},
            )
            graph.update_state(
                {"configurable": {"thread_id": keep_id}},
                {"agent_mode": "review", "user_request": "keep task"},
            )
            with sqlite3.connect(db_path) as conn:
                before = {
                    table: conn.execute(
                        f"SELECT COUNT(*) FROM {table} WHERE thread_id = ?",
                        (keep_id,),
                    ).fetchone()[0]
                    for table in ("checkpoints", "writes")
                }
                self.assertGreater(before["checkpoints"], 0)

            self.assertTrue(delete_session(db_path, target_id))
            self.assertFalse(delete_session(db_path, target_id))
            self.assertFalse(has_session(db_path, target_id))
            self.assertIsNone(get_session_metadata(db_path, target_id))
            self.assertTrue(has_session(db_path, keep_id))
            kept_metadata = get_session_metadata(db_path, keep_id)
            self.assertIsNotNone(kept_metadata)
            self.assertEqual(kept_metadata.title, "Keep me")

            with sqlite3.connect(db_path) as conn:
                for table in ("checkpoints", "writes", "session_metadata"):
                    id_column = (
                        "session_id" if table == "session_metadata" else "thread_id"
                    )
                    self.assertEqual(
                        conn.execute(
                            f"SELECT COUNT(*) FROM {table} WHERE {id_column} = ?",
                            (target_id,),
                        ).fetchone()[0],
                        0,
                    )
                after = {
                    table: conn.execute(
                        f"SELECT COUNT(*) FROM {table} WHERE thread_id = ?",
                        (keep_id,),
                    ).fetchone()[0]
                    for table in ("checkpoints", "writes")
                }
            self.assertEqual(after, before)
            self.assertEqual(
                [item.session_id for item in list_sessions(db_path)], [keep_id]
            )
            kept_state = build_graph(
                checkpointer=build_checkpoint_saver(db_path)
            ).get_state({"configurable": {"thread_id": keep_id}})
            self.assertEqual(kept_state.values["agent_mode"], "review")
            self.assertEqual(kept_state.values["user_request"], "keep task")

            metadata_only_id = str(uuid.uuid4())
            create_session_metadata(db_path, metadata_only_id, title="Metadata only")
            self.assertTrue(has_session(db_path, metadata_only_id))
            self.assertTrue(delete_session(db_path, metadata_only_id))
            self.assertFalse(has_session(db_path, metadata_only_id))
            self.assertFalse(delete_session(db_path, metadata_only_id))

    def test_multi_session_metadata_restore_and_cwd_isolation(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            root = Path(temp_dir)
            project_a = root / "project-a"
            project_b = root / "project-b"
            project_a.mkdir()
            project_b.mkdir()
            db_path = root / "sessions.sqlite3"
            id_a = str(uuid.uuid4())
            id_b = str(uuid.uuid4())

            with _cwd(root):
                first_a = prepare_session(
                    new_session=True,
                    store_path=db_path,
                    new_id_factory=lambda: id_a,
                    title="Alpha",
                    cwd=project_a,
                    model="model-a",
                    provider="groq",
                    agent_mode="plan",
                    permission_mode="auto",
                    model_settings={"temperature": 0.1, "max_tokens": 256},
                )
                first_b = prepare_session(
                    new_session=True,
                    store_path=db_path,
                    new_id_factory=lambda: id_b,
                    title="Beta",
                    cwd=project_b,
                    model="model-b",
                    provider="groq",
                    agent_mode="review",
                    permission_mode="readonly",
                    model_settings={"temperature": 0.7, "max_tokens": 512},
                )
                self.assertTrue(first_a.existing_session is False)
                self.assertTrue(first_b.existing_session is False)
                first_a.active_graph.update_state(
                    first_a.config,
                    {"agent_mode": "plan", "user_request": "alpha task"},
                )
                first_b.active_graph.update_state(
                    first_b.config,
                    {"agent_mode": "review", "user_request": "beta task"},
                )

                # Supplied defaults on resume must not overwrite persisted metadata.
                resumed_a = prepare_session(
                    session_id=id_a,
                    store_path=db_path,
                    title="Overwritten?",
                    cwd=project_b,
                    model="default-model",
                    provider="other",
                    agent_mode="build",
                    permission_mode="ask",
                )
                self.assertTrue(resumed_a.existing_session)
                self.assertEqual(resumed_a.metadata.title, "Alpha")
                self.assertEqual(resumed_a.metadata.cwd, str(project_a))
                self.assertEqual(resumed_a.metadata.model, "model-a")
                self.assertEqual(resumed_a.metadata.agent_mode, "plan")
                self.assertEqual(resumed_a.metadata.permission_mode, "auto")

                settings_a = resolve_session_settings(
                    resumed_a.metadata,
                    cwd=root,
                    model="default-model",
                    provider="other",
                    agent_mode="build",
                    permission_mode="ask",
                )
                self.assertTrue(settings_a.cwd_restored)
                self.assertEqual(
                    Path.cwd().resolve(), project_a.resolve()
                )
                self.assertEqual(settings_a.model, "model-a")
                self.assertEqual(settings_a.provider, "groq")
                self.assertEqual(settings_a.agent_mode, "plan")
                self.assertEqual(settings_a.permission_mode, "auto")
                self.assertEqual(
                    settings_a.model_settings,
                    {"temperature": 0.1, "max_tokens": 256},
                )

                resumed_b = prepare_session(
                    session_id=id_b, store_path=db_path
                )
                settings_b = resolve_session_settings(
                    resumed_b.metadata,
                    cwd=root,
                    model="default-model",
                    provider="groq",
                    agent_mode="build",
                    permission_mode="ask",
                )
                self.assertTrue(settings_b.cwd_restored)
                self.assertEqual(
                    Path.cwd().resolve(), project_b.resolve()
                )
                self.assertEqual(settings_b.model, "model-b")
                self.assertEqual(settings_b.agent_mode, "review")
                self.assertEqual(settings_b.permission_mode, "readonly")
                self.assertEqual(
                    settings_b.model_settings,
                    {"temperature": 0.7, "max_tokens": 512},
                )

                self.assertTrue(delete_session(db_path, id_a))
                remaining = list_sessions(db_path)
                self.assertEqual([item.session_id for item in remaining], [id_b])
                self.assertIsNone(get_session_metadata(db_path, id_a))
                reopened_b = prepare_session(
                    session_id=id_b, store_path=db_path
                )
                self.assertTrue(reopened_b.existing_session)
                self.assertEqual(reopened_b.metadata.title, "Beta")
                state_b = build_graph(
                    checkpointer=build_checkpoint_saver(db_path)
                ).get_state(reopened_b.config)
                self.assertEqual(state_b.values["user_request"], "beta task")

    def test_resolve_settings_falls_back_when_persisted_cwd_is_missing(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            root = Path(temp_dir)
            db_path = root / "sessions.sqlite3"
            project = root / "deleted-project"
            project.mkdir()
            session_id = str(uuid.uuid4())
            create_session_metadata(
                db_path,
                session_id,
                cwd=project,
                model="model-a",
                provider="groq",
                agent_mode="plan",
                permission_mode="auto",
            )
            project.rmdir()
            metadata = get_session_metadata(db_path, session_id)
            with _cwd(root):
                settings = resolve_session_settings(
                    metadata,
                    cwd=root,
                    model="default-model",
                    provider="groq",
                    agent_mode="build",
                    permission_mode="ask",
                )
                self.assertFalse(settings.cwd_restored)
                self.assertEqual(settings.cwd, str(root))
                self.assertEqual(Path.cwd().resolve(), root.resolve())
                self.assertEqual(settings.model, "model-a")
                self.assertEqual(settings.agent_mode, "plan")
                self.assertEqual(settings.permission_mode, "auto")


class RestartSettingsIntegrationTests(unittest.TestCase):
    def test_llm_client_uses_and_resets_restored_active_model(self) -> None:
        class _FakeGroq:
            def __init__(self, api_key=None) -> None:
                self.api_key = api_key

        llm.set_active_model(None)
        try:
            with patch.object(llm, "Groq", _FakeGroq):
                llm.set_active_model("model-restored")
                client = llm.LLMClient(api_key="test-key")
                self.assertEqual(client.model, "model-restored")
                explicit = llm.LLMClient(
                    api_key="test-key", model="explicit-model"
                )
                self.assertEqual(explicit.model, "explicit-model")
                llm.set_active_model(None)
                default_client = llm.LLMClient(api_key="test-key")
                self.assertEqual(default_client.model, llm.GROQ_MODEL)
                llm.set_active_model("model-restored")
                llm.set_active_model("")
                self.assertIsNone(llm.get_active_model())
        finally:
            llm.set_active_model(None)

    def test_composer_metadata_reflects_restored_values_and_resets(self) -> None:
        original_mode = prompts.get_mode()
        original_override = prompts.has_mode_override()
        prompts.reset_session_display_metadata()
        try:
            prompts.set_session_display_metadata(
                model="restored-model",
                provider="openai",
                permission_mode="auto",
            )
            prompts.set_mode("plan", override=True)
            text = "".join(
                item[1] for item in prompts._metadata_line(120)
            )
            self.assertIn("Plan", text)
            self.assertIn("restored-model", text)
            self.assertIn("Openai", text)
            self.assertIn("auto", text)
            prompts.reset_session_display_metadata()
            prompts.set_mode(original_mode, override=original_override)
            default_text = "".join(
                item[1] for item in prompts._metadata_line(200)
            )
            self.assertIn(str(prompts.GROQ_MODEL), default_text)
            self.assertNotIn("restored-model", default_text)
        finally:
            prompts.reset_session_display_metadata()
            prompts.set_mode(original_mode, override=original_override)

    def test_cli_resume_restores_cwd_model_modes_and_prompt_metadata(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            root = Path(temp_dir)
            project = root / "restored-project"
            project.mkdir()
            db_path = root / "sessions.sqlite3"
            session_id = str(uuid.uuid4())
            create_session_metadata(
                db_path,
                session_id,
                title="Restored CLI",
                cwd=project,
                model="restored-model",
                provider="groq",
                agent_mode="plan",
                permission_mode="auto",
                model_settings={"temperature": 0.25, "max_tokens": 300},
            )
            presenter = _FakePresenter()
            captured: dict[str, object] = {}

            def on_invoke(state, config):
                captured["active_model"] = llm.get_active_model()
                captured["cwd"] = str(Path.cwd())
                captured["state"] = state
                captured["prompt_permission"] = prompts._runtime_permission

            fake_graph = _FakeGraph(
                task_result={
                    "execution_status": "exited",
                    "agent_mode": "plan",
                    "permission_mode": "auto",
                },
                on_invoke=on_invoke,
            )
            original_cwd = Path.cwd()
            try:
                with (
                    patch.object(cli, "session_checkpoint_path", return_value=db_path),
                    patch.object(cli, "build_graph", lambda **kwargs: fake_graph),
                    patch.object(
                        cli, "_recovery_ledger_path", return_value=root / "no-ledger.sqlite3"
                    ),
                    patch.object(cli, "emit_event"),
                    patch(
                        "coding_agent.presentation.get_presenter",
                        return_value=presenter,
                    ),
                    patch("builtins.print"),
                ):
                    exit_code = cli._run_interactive_agent(session_id=session_id)
            finally:
                os.chdir(original_cwd)

            self.assertEqual(exit_code, 0)
            self.assertEqual(len(presenter.headers), 1)
            self.assertEqual(
                Path(presenter.headers[0][0]).resolve(), project.resolve()
            )
            self.assertEqual(presenter.headers[0][1], "plan")
            self.assertEqual(len(fake_graph.invocations), 1)
            self.assertEqual(
                Path(str(captured["cwd"])).resolve(), project.resolve()
            )
            self.assertEqual(captured["active_model"], "restored-model")
            self.assertEqual(captured["prompt_permission"], "auto")
            state = captured["state"]
            self.assertIsInstance(state, dict)
            self.assertEqual(state["agent_mode"], "plan")
            self.assertEqual(state["permission_mode"], "auto")
            self.assertIsNone(llm.get_active_model())
            self.assertIsNone(prompts._runtime_permission)
            text = "\n".join(item[0] for item in presenter.outputs)
            self.assertIn("Resuming session", text)
            # Exit-only bookkeeping preserves metadata without incrementing count.
            metadata = get_session_metadata(db_path, session_id)
            self.assertEqual(metadata.message_count, 0)
            self.assertEqual(metadata.agent_mode, "plan")
            self.assertEqual(metadata.permission_mode, "auto")

    def test_backend_run_restores_hello_and_initial_state(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            root = Path(temp_dir)
            project = root / "backend-project"
            project.mkdir()
            db_path = root / "sessions.sqlite3"
            session_id = str(uuid.uuid4())
            create_session_metadata(
                db_path,
                session_id,
                title="Restored backend",
                cwd=project,
                model="restored-backend-model",
                provider="groq",
                agent_mode="plan",
                permission_mode="auto",
                model_settings={"temperature": 0.15, "max_tokens": 400},
            )
            captured: dict[str, object] = {}

            def on_invoke(state, config):
                captured["active_model"] = llm.get_active_model()
                captured["cwd"] = str(Path.cwd())
                captured["state"] = state

            fake_graph = _FakeGraph(
                task_result={
                    "execution_status": "exited",
                    "agent_mode": "plan",
                    "permission_mode": "auto",
                },
                on_invoke=on_invoke,
            )
            protocol_stream = io.StringIO()
            diagnostics = io.StringIO()
            original_cwd = Path.cwd()
            try:
                with (
                    patch.object(
                        backend_runtime,
                        "_build_graph",
                        lambda **kwargs: fake_graph,
                    ),
                    patch.object(
                        backend_runtime,
                        "_recovery_ledger_path",
                        return_value=root / "no-ledger.sqlite3",
                    ),
                    patch.object(
                        BackendRuntime, "read_loop", lambda self: None
                    ),
                ):
                    exit_code = run_backend(
                        protocol_stream=protocol_stream,
                        input_stream=io.StringIO(""),
                        diagnostic_stream=diagnostics,
                        options=BackendOptions(
                            session_id=session_id,
                            store_path=db_path,
                            graph=fake_graph,
                        ),
                    )
            finally:
                os.chdir(original_cwd)

            self.assertEqual(exit_code, 0)
            events = [
                json.loads(line)
                for line in protocol_stream.getvalue().splitlines()
                if line.strip()
            ]
            hello = next(
                event for event in events if event["payload"]["type"] == "hello"
            )
            self.assertTrue(validate_backend_event(hello["payload"]).ok)
            payload = hello["payload"]
            self.assertEqual(payload["sessionId"], session_id)
            self.assertEqual(
                Path(payload["cwd"]).resolve(), project.resolve()
            )
            self.assertEqual(payload["model"], "restored-backend-model")
            self.assertEqual(payload["provider"], "groq")
            self.assertEqual(payload["mode"], "plan")
            self.assertEqual(
                Path(str(captured["cwd"])).resolve(), project.resolve()
            )
            self.assertEqual(
                captured["active_model"], "restored-backend-model"
            )
            state = captured["state"]
            self.assertIsInstance(state, dict)
            self.assertEqual(state["agent_mode"], "plan")
            self.assertEqual(state["permission_mode"], "auto")
            self.assertIsNone(llm.get_active_model())
            self.assertIsNone(prompts._runtime_permission)
            metadata = get_session_metadata(db_path, session_id)
            self.assertEqual(metadata.title, "Restored backend")
            self.assertEqual(metadata.message_count, 0)


class RestartRecoveryTests(unittest.TestCase):
    def test_safe_interrupted_stream_checkpoint_auto_resumes(self) -> None:
        class State(TypedDict, total=False):
            count: int

        should_fail = {"value": True}

        def work(state: State) -> State:
            if should_fail["value"]:
                raise RuntimeError("simulated stream interruption")
            return {"count": state.get("count", 0) + 1}

        with _temp_sqlite_dir() as temp_dir:
            root = Path(temp_dir)
            db_path = root / "sessions.sqlite3"
            config = {"configurable": {"thread_id": "interrupted-stream"}}

            def build_test_graph():
                builder = StateGraph(State)
                builder.add_node("work", work)
                builder.set_entry_point("work")
                builder.add_edge("work", END)
                return builder.compile(
                    checkpointer=build_checkpoint_saver(db_path)
                )

            first = build_test_graph()
            with self.assertRaises(RuntimeError):
                first.invoke({"count": 0}, config=config)

            reopened = build_test_graph()
            recovery = build_session_recovery(
                reopened,
                config,
                session_id="interrupted-stream",
                ledger_path=root / "missing-ledger.sqlite3",
            )
            self.assertTrue(recovery.has_interrupted_task)
            self.assertEqual(recovery.next_nodes, ("work",))
            self.assertFalse(recovery.needs_user_action)
            self.assertTrue(recovery.can_auto_resume)

            should_fail["value"] = False
            result = reopened.invoke(None, config=config)
            self.assertEqual(result["count"], 1)

    def test_checkpoint_approval_and_apply_changes_gate_resume(self) -> None:
        config = {"configurable": {"thread_id": "checkpoint-gate"}}
        with _temp_sqlite_dir() as temp_dir:
            ledger_path = Path(temp_dir) / "missing-ledger.sqlite3"
            approval_graph = _FakeGraph(next_nodes=("request_approval",))
            approval = build_session_recovery(
                approval_graph,
                config,
                session_id="checkpoint-gate",
                ledger_path=ledger_path,
            )
            self.assertTrue(approval.has_interrupted_task)
            self.assertTrue(approval.needs_user_action)
            self.assertFalse(approval.can_auto_resume)
            self.assertEqual(
                [item["call_id"] for item in approval.pending_approvals],
                ["checkpoint:request_approval"],
            )
            message = approval.blocker_message()
            self.assertIn("confirmed again", message)
            self.assertIn("checkpoint:request_approval", message)

            apply_graph = _FakeGraph(next_nodes=("apply_changes",))
            apply_recovery = build_session_recovery(
                apply_graph,
                config,
                session_id="checkpoint-gate",
                ledger_path=ledger_path,
            )
            self.assertTrue(apply_recovery.needs_user_action)
            self.assertFalse(apply_recovery.can_auto_resume)
            self.assertEqual(
                [item["call_id"] for item in apply_recovery.needs_reconciliation],
                ["checkpoint:apply_changes"],
            )
            apply_message = apply_recovery.blocker_message()
            self.assertIn("reconciliation", apply_message)
            self.assertIn("checkpoint:apply_changes", apply_message)

            safe_graph = _FakeGraph(next_nodes=("agent_loop",))
            safe = build_session_recovery(
                safe_graph,
                config,
                session_id="checkpoint-gate",
                ledger_path=ledger_path,
            )
            self.assertTrue(safe.has_interrupted_task)
            self.assertFalse(safe.needs_user_action)
            self.assertTrue(safe.can_auto_resume)

    def test_ledger_running_side_effect_blocks_reconciliation(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            root = Path(temp_dir)
            ledger_path = root / "ledger.sqlite3"
            ledger = ToolLifecycleLedger(ledger_path)
            _record_running(
                ledger,
                "recovery-session",
                "call-running",
                tool="write_file",
                arguments={"path": "danger.py"},
            )
            _record_completed(
                ledger,
                "recovery-session",
                "call-completed",
                tool="edit_file",
            )
            graph = _FakeGraph(next_nodes=("agent_loop",))
            recovery = build_session_recovery(
                graph,
                {"configurable": {"thread_id": "recovery-session"}},
                session_id="recovery-session",
                ledger_path=ledger_path,
            )
            self.assertTrue(recovery.needs_user_action)
            self.assertFalse(recovery.can_auto_resume)
            self.assertEqual(recovery.completed_tools, 1)
            self.assertEqual(recovery.failed_tools, 0)
            self.assertEqual(
                [item["call_id"] for item in recovery.needs_reconciliation],
                ["call-running"],
            )
            self.assertEqual(
                recovery.needs_reconciliation[0]["arguments"],
                {"path": "danger.py"},
            )
            message = recovery.blocker_message()
            self.assertIn("reconciliation", message)
            self.assertIn("write_file:call-running", message)
            self.assertEqual(
                ledger.get("recovery-session", "call-running", 1).state,
                ToolLifecycleStates.INTERRUPTED,
            )
            self.assertEqual(
                ledger.get("recovery-session", "call-completed", 1).state,
                ToolLifecycleStates.COMPLETED,
            )

    def test_ledger_requested_authorized_retryable_and_awaiting_approval(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            root = Path(temp_dir)
            ledger_path = root / "ledger.sqlite3"
            ledger = ToolLifecycleLedger(ledger_path)
            ledger.record_requested(
                session_id="retryable-session",
                call_id="call-requested",
                attempt=1,
                tool="write_file",
                arguments={"path": "a.py"},
                side_effect=True,
            )
            ledger.record_requested(
                session_id="retryable-session",
                call_id="call-authorized",
                attempt=1,
                tool="write_file",
                arguments={"path": "b.py"},
                side_effect=True,
            )
            ledger.transition(
                session_id="retryable-session",
                call_id="call-authorized",
                attempt=1,
                from_state=ToolLifecycleStates.REQUESTED,
                to_state=ToolLifecycleStates.AUTHORIZED,
            )
            graph = _FakeGraph(next_nodes=("agent_loop",))
            retryable = build_session_recovery(
                graph,
                {"configurable": {"thread_id": "retryable-session"}},
                session_id="retryable-session",
                ledger_path=ledger_path,
            )
            self.assertFalse(retryable.needs_user_action)
            self.assertTrue(retryable.can_auto_resume)
            self.assertEqual(
                {item["call_id"] for item in retryable.retryable},
                {"call-requested", "call-authorized"},
            )
            for call_id in ("call-requested", "call-authorized"):
                self.assertEqual(
                    ledger.get("retryable-session", call_id, 1).state,
                    ToolLifecycleStates.CANCELLED,
                )

            _record_awaiting(
                ledger,
                "approval-session",
                "call-awaiting",
                tool="delete_path",
                arguments={"path": "old.py"},
            )
            awaiting = build_session_recovery(
                graph,
                {"configurable": {"thread_id": "approval-session"}},
                session_id="approval-session",
                ledger_path=ledger_path,
            )
            self.assertTrue(awaiting.needs_user_action)
            self.assertFalse(awaiting.can_auto_resume)
            self.assertEqual(
                [item["call_id"] for item in awaiting.pending_approvals],
                ["call-awaiting"],
            )
            self.assertIn("confirmed again", awaiting.blocker_message())
            self.assertEqual(
                ledger.get("approval-session", "call-awaiting", 1).state,
                ToolLifecycleStates.AWAITING_APPROVAL,
            )

    def test_recovery_isolated_by_session_id(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            root = Path(temp_dir)
            ledger_path = root / "ledger.sqlite3"
            ledger = ToolLifecycleLedger(ledger_path)
            _record_running(ledger, "session-a", "call-a")
            _record_awaiting(ledger, "session-b", "call-b")
            _record_completed(ledger, "session-b", "call-b-done")
            graph = _FakeGraph(next_nodes=("agent_loop",))

            recovery_b = build_session_recovery(
                graph,
                {"configurable": {"thread_id": "session-b"}},
                session_id="session-b",
                ledger_path=ledger_path,
            )
            self.assertEqual(recovery_b.needs_reconciliation, ())
            self.assertEqual(
                [item["call_id"] for item in recovery_b.pending_approvals],
                ["call-b"],
            )
            self.assertEqual(recovery_b.completed_tools, 1)

            recovery_a = build_session_recovery(
                graph,
                {"configurable": {"thread_id": "session-a"}},
                session_id="session-a",
                ledger_path=ledger_path,
            )
            self.assertEqual(
                [item["call_id"] for item in recovery_a.needs_reconciliation],
                ["call-a"],
            )
            self.assertEqual(recovery_a.pending_approvals, ())
            self.assertEqual(
                ledger.get("session-a", "call-a", 1).state,
                ToolLifecycleStates.INTERRUPTED,
            )
            self.assertEqual(
                ledger.get("session-b", "call-b", 1).state,
                ToolLifecycleStates.AWAITING_APPROVAL,
            )

    def test_recovery_ledger_locked_fails_bounded(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            root = Path(temp_dir)
            ledger_path = root / "ledger.sqlite3"
            ToolLifecycleLedger(ledger_path)
            locker = sqlite3.connect(str(ledger_path), isolation_level=None)
            try:
                locker.execute("PRAGMA locking_mode=EXCLUSIVE")
                locker.execute("BEGIN EXCLUSIVE")
                with patch.dict(
                    os.environ, {"CODING_AGENT_SQLITE_TIMEOUT": "0.05"}
                ):
                    started = time.monotonic()
                    with self.assertRaises(SessionStoreError):
                        build_session_recovery(
                            _FakeGraph(next_nodes=("agent_loop",)),
                            {"configurable": {"thread_id": "locked"}},
                            session_id="locked",
                            ledger_path=ledger_path,
                        )
                    self.assertLess(time.monotonic() - started, 5.0)
            finally:
                try:
                    locker.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                locker.close()

    def test_cli_blocks_unsafe_recovery_without_invoking_graph(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            root = Path(temp_dir)
            project = root / "project"
            project.mkdir()
            db_path = root / "sessions.sqlite3"
            ledger_path = root / "ledger.sqlite3"
            session_id = str(uuid.uuid4())
            create_session_metadata(
                db_path,
                session_id,
                title="Unsafe recovery",
                cwd=project,
                model="model-a",
                provider="groq",
                agent_mode="build",
                permission_mode="ask",
            )
            ledger = ToolLifecycleLedger(ledger_path)
            _record_running(ledger, session_id, "call-cli-running")
            presenter = _FakePresenter()
            fake_graph = _FakeGraph(next_nodes=("agent_loop",))
            original_cwd = Path.cwd()
            try:
                with (
                    patch.object(cli, "session_checkpoint_path", return_value=db_path),
                    patch.object(cli, "build_graph", lambda **kwargs: fake_graph),
                    patch.object(
                        cli, "_recovery_ledger_path", return_value=ledger_path
                    ),
                    patch.object(cli, "emit_event"),
                    patch(
                        "coding_agent.presentation.get_presenter",
                        return_value=presenter,
                    ),
                    patch("builtins.print"),
                ):
                    exit_code = cli._run_interactive_agent(session_id=session_id)
            finally:
                os.chdir(original_cwd)

            self.assertEqual(exit_code, 1)
            self.assertEqual(fake_graph.invocations, [])
            messages = "\n".join(text for text, _style in presenter.outputs)
            self.assertIn("cannot be resumed safely", messages)
            self.assertIn("reconciliation", messages)
            self.assertIn("write_file:call-cli-running", messages)

    def test_cli_blocks_checkpoint_approval_recovery(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            root = Path(temp_dir)
            project = root / "project"
            project.mkdir()
            db_path = root / "sessions.sqlite3"
            session_id = str(uuid.uuid4())
            create_session_metadata(
                db_path,
                session_id,
                cwd=project,
                model="model-a",
                provider="groq",
                agent_mode="build",
                permission_mode="ask",
            )
            presenter = _FakePresenter()
            fake_graph = _FakeGraph(next_nodes=("request_approval",))
            original_cwd = Path.cwd()
            try:
                with (
                    patch.object(cli, "session_checkpoint_path", return_value=db_path),
                    patch.object(cli, "build_graph", lambda **kwargs: fake_graph),
                    patch.object(
                        cli,
                        "_recovery_ledger_path",
                        return_value=root / "no-ledger.sqlite3",
                    ),
                    patch.object(cli, "emit_event"),
                    patch(
                        "coding_agent.presentation.get_presenter",
                        return_value=presenter,
                    ),
                    patch("builtins.print"),
                ):
                    exit_code = cli._run_interactive_agent(session_id=session_id)
            finally:
                os.chdir(original_cwd)

            self.assertEqual(exit_code, 1)
            self.assertEqual(fake_graph.invocations, [])
            messages = "\n".join(text for text, _style in presenter.outputs)
            self.assertIn("cannot be resumed safely", messages)
            self.assertIn("confirmed again", messages)

    def test_backend_resume_interrupted_gates_unsafe_and_resumes_safe(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            root = Path(temp_dir)
            ledger_path = root / "ledger.sqlite3"
            ledger = ToolLifecycleLedger(ledger_path)
            _record_running(ledger, "backend-session", "call-backend-running")

            def run_resume(graph, *, path):
                stream = io.StringIO()
                adapter = JsonlPresentation(JsonlWriter(stream))
                with patch.object(
                    backend_runtime,
                    "_recovery_ledger_path",
                    return_value=path,
                ):
                    returned = _resume_interrupted(
                        adapter,
                        graph,
                        {"configurable": {"thread_id": "backend-session"}},
                        "backend-session",
                    )
                events = [
                    json.loads(line)
                    for line in stream.getvalue().splitlines()
                    if line.strip()
                ]
                return returned, graph.invocations, events

            blocked_apply = _FakeGraph(next_nodes=("apply_changes",))
            returned, invocations, events = run_resume(
                blocked_apply, path=root / "missing-ledger.sqlite3"
            )
            self.assertFalse(returned)
            self.assertEqual(invocations, [])
            self.assertEqual(events[-1]["payload"]["type"], "error")
            self.assertIn(
                "reconciliation", events[-1]["payload"]["message"].lower()
            )

            blocked_ledger = _FakeGraph(next_nodes=("agent_loop",))
            returned, invocations, events = run_resume(
                blocked_ledger, path=ledger_path
            )
            self.assertFalse(returned)
            self.assertEqual(invocations, [])
            self.assertEqual(events[-1]["payload"]["type"], "error")
            self.assertIn("write_file:call-backend-running", events[-1]["payload"]["message"])

            safe_graph = _FakeGraph(next_nodes=("agent_loop",))
            returned, invocations, events = run_resume(
                safe_graph, path=root / "missing-ledger.sqlite3"
            )
            self.assertTrue(returned)
            self.assertEqual(len(invocations), 1)
            self.assertIsNone(invocations[0][0])
            event_types = [event["payload"]["type"] for event in events]
            self.assertIn("final_report", event_types)
            self.assertIn("session_updated", event_types)
            self.assertNotIn("error", event_types)


class ProtocolCompatibilityTests(unittest.TestCase):
    def test_protocol_version_remains_v1_and_session_metadata_is_optional(self) -> None:
        self.assertEqual(PROTOCOL_VERSION, 1)
        legacy = {
            "type": "session_list",
            "sessions": [{"id": "s1", "active": True}],
        }
        enriched = {
            "type": "session_list",
            "sessions": [
                {
                    "id": "s1",
                    "active": True,
                    "title": "Demo",
                    "cwd": "D:\\project",
                    "updatedAt": "2026-01-01T00:00:00Z",
                    "messageCount": 3,
                }
            ],
        }
        self.assertTrue(validate_backend_event(legacy).ok)
        self.assertTrue(validate_backend_event(enriched).ok)

    def test_backend_session_list_emits_metadata_only_when_present(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            root = Path(temp_dir)
            db_path = root / "sessions.sqlite3"
            saved_id = str(uuid.uuid4())
            create_session_metadata(
                db_path,
                saved_id,
                title="Saved session",
                cwd=root,
                model="model-a",
                provider="groq",
                agent_mode="plan",
                permission_mode="auto",
            )
            record_session_activity(db_path, saved_id, increment_messages=2)
            stream = io.StringIO()
            adapter = JsonlPresentation(JsonlWriter(stream))
            handler = _make_session_handler(
                adapter,
                store_path=db_path,
                active_session_id="active-session",
            )
            backend = BackendRuntime(adapter, session_handler=handler)
            backend._dispatch(
                {
                    "version": 1,
                    "sequence": 0,
                    "messageId": "list-metadata",
                    "payload": {"type": "list_sessions"},
                }
            )
            event = json.loads(stream.getvalue().splitlines()[0])
            self.assertTrue(validate_backend_event(event["payload"]).ok)
            sessions = event["payload"]["sessions"]
            by_id = {item["id"]: item for item in sessions}
            self.assertEqual(by_id["active-session"], {"id": "active-session", "active": True})
            saved = by_id[saved_id]
            self.assertTrue(saved["active"] is False)
            self.assertEqual(saved["title"], "Saved session")
            self.assertEqual(saved["cwd"], str(root))
            self.assertEqual(saved["messageCount"], 2)
            self.assertTrue(saved["updatedAt"])

    def test_backend_delete_session_removes_only_target_store_records(self) -> None:
        with _temp_sqlite_dir() as temp_dir:
            root = Path(temp_dir)
            db_path = root / "sessions.sqlite3"
            keep_id = str(uuid.uuid4())
            delete_id = str(uuid.uuid4())
            for session_id in (keep_id, delete_id):
                create_session_metadata(
                    db_path,
                    session_id,
                    title=session_id,
                    cwd=root,
                    model="model-a",
                    provider="groq",
                    agent_mode="build",
                    permission_mode="ask",
                )
            graph = build_graph(checkpointer=build_checkpoint_saver(db_path))
            graph.update_state(
                {"configurable": {"thread_id": delete_id}},
                {"user_request": "delete me"},
            )
            graph.update_state(
                {"configurable": {"thread_id": keep_id}},
                {"user_request": "keep me"},
            )
            stream = io.StringIO()
            adapter = JsonlPresentation(JsonlWriter(stream))
            handler = _make_session_handler(
                adapter, store_path=db_path, active_session_id=keep_id
            )
            backend = BackendRuntime(adapter, session_handler=handler)
            backend._dispatch(
                {
                    "version": 1,
                    "sequence": 0,
                    "messageId": "delete-request",
                    "payload": {
                        "type": "delete_session",
                        "sessionId": delete_id,
                    },
                }
            )
            event = json.loads(stream.getvalue().splitlines()[0])
            self.assertTrue(validate_backend_event(event["payload"]).ok)
            self.assertEqual(event["payload"]["type"], "session_deleted")
            self.assertEqual(event["payload"]["sessionId"], delete_id)
            self.assertIsNone(get_session_metadata(db_path, delete_id))
            self.assertFalse(has_session(db_path, delete_id))
            self.assertTrue(has_session(db_path, keep_id))
            self.assertIsNotNone(get_session_metadata(db_path, keep_id))


if __name__ == "__main__":
    unittest.main(verbosity=2)
