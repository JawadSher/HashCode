"""Unit tests for the reusable persistent-session service (TASK-009)."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace

from coding_agent import session_service
from coding_agent.graph.builder import build_checkpoint_saver, build_graph
from coding_agent.session_service import (
    SessionStoreError,
    delete_session,
    has_session,
    list_sessions,
    new_session_id,
    normalize_session_id,
    prepare_session,
    session_snapshot,
    task_state_with_session_fields,
)
from coding_agent.state import SESSION_SCOPED_FIELDS
from coding_agent.tools.change_tracker import ChangeJournal


class _FailingSaver:
    def list_thread_ids(self):
        raise sqlite3.OperationalError("store is locked")

    def has_thread(self, session_id):
        raise sqlite3.OperationalError("store is locked")

    def delete_thread(self, session_id):
        raise sqlite3.OperationalError("store is locked")


class _FakeGraph:
    def __init__(self) -> None:
        self.update_state_calls = 0

    def update_state(self, config, values):
        self.update_state_calls += 1

    def get_state(self, config):
        return SimpleNamespace(next=("agent_loop",), values={"agent_mode": "plan"})


class SessionIdTests(unittest.TestCase):
    def test_normalize_strips_and_accepts_valid_ids(self) -> None:
        self.assertEqual(normalize_session_id(" work-1:a.b "), "work-1:a.b")
        self.assertEqual(normalize_session_id("a" * 128), "a" * 128)

    def test_normalize_rejects_invalid_ids_with_exact_message(self) -> None:
        for invalid in ("", ".leading", "has space", "bad/id", "x" * 129):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError) as context:
                    normalize_session_id(invalid)
                self.assertEqual(
                    str(context.exception),
                    "Invalid session id. Use 1-128 letters, digits, '.', '_', "
                    "':', or '-', starting with a letter or digit.",
                )

    def test_new_session_id_is_uuid_shaped(self) -> None:
        value = new_session_id()
        self.assertEqual(str(uuid.UUID(value)), value)

    def test_carry_fields_exclude_pending_tasks(self) -> None:
        self.assertNotIn("pending_tasks", session_service.SESSION_CARRY_FIELDS)
        self.assertEqual(
            set(session_service.SESSION_CARRY_FIELDS),
            set(SESSION_SCOPED_FIELDS) - {"pending_tasks"},
        )


class SessionStoreOperationsTests(unittest.TestCase):
    def test_missing_store_returns_empty_and_false(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            missing = Path(temp_dir) / "missing.sqlite3"
            self.assertEqual(list_sessions(missing), [])
            self.assertFalse(has_session(missing, "work"))
            self.assertFalse(delete_session(missing, "work"))
            self.assertFalse(missing.exists())

    def test_list_has_delete_with_temporary_sqlite_store(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "sessions.sqlite3"
            graph = build_graph(checkpointer=build_checkpoint_saver(db_path))
            config = {"configurable": {"thread_id": "alpha"}}
            graph.update_state(config, {"agent_mode": "plan"})

            sessions = list_sessions(db_path)
            self.assertEqual([s.session_id for s in sessions], ["alpha"])
            self.assertTrue(has_session(db_path, "alpha"))
            self.assertFalse(has_session(db_path, "missing"))

            self.assertTrue(delete_session(db_path, "alpha"))
            self.assertFalse(has_session(db_path, "alpha"))
            self.assertFalse(delete_session(db_path, "alpha"))
            self.assertEqual(list_sessions(db_path), [])

    def test_storage_errors_become_user_facing_session_store_error(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "broken.sqlite3"
            db_path.write_text("not sqlite", encoding="utf-8")
            failing = lambda _path: _FailingSaver()
            for call in (
                lambda: list_sessions(db_path, saver_factory=failing),
                lambda: has_session(db_path, "work", saver_factory=failing),
                lambda: delete_session(db_path, "work", saver_factory=failing),
                lambda: prepare_session(
                    session_id="work",
                    store_path=db_path,
                    saver_factory=failing,
                    graph_factory=lambda checkpointer: _FakeGraph(),
                ),
            ):
                with self.subTest(call=call):
                    with self.assertRaises(SessionStoreError) as context:
                        call()
                    self.assertIn("store is locked", str(context.exception))


class PrepareSessionTests(unittest.TestCase):
    def test_non_persistent_uses_in_memory_graph_and_lazy_store_path(self) -> None:
        graph = _FakeGraph()
        calls: list[str] = []

        def store_path() -> Path:
            calls.append("resolved")
            raise AssertionError("store path must not resolve without persistence")

        session = prepare_session(
            graph=graph,
            store_path=store_path,
            new_id_factory=lambda: "generated-id",
            saver_factory=lambda _path: (_ for _ in ()).throw(
                AssertionError("saver must not open without persistence")
            ),
            graph_factory=lambda **kwargs: (_ for _ in ()).throw(
                AssertionError("graph must not rebuild without persistence")
            ),
        )
        self.assertFalse(session.persist)
        self.assertFalse(session.existing_session)
        self.assertIs(session.active_graph, graph)
        self.assertEqual(session.thread_id, "generated-id")
        self.assertEqual(
            session.config, {"configurable": {"thread_id": "generated-id"}}
        )
        self.assertEqual(calls, [])

    def test_explicit_session_id_enables_persistence_and_detects_resume(self) -> None:
        created: list[object] = []
        saver = SimpleNamespace(has_thread=lambda session_id: session_id == "existing")
        rebuilt = _FakeGraph()
        seen: list[object] = []

        def graph_factory(*, checkpointer):
            seen.append(checkpointer)
            return rebuilt

        session = prepare_session(
            session_id="existing",
            store_path=lambda: Path("ignored.sqlite3"),
            saver_factory=lambda path: (created.append(path), saver)[1],
            graph_factory=graph_factory,
        )
        self.assertTrue(session.persist)
        self.assertTrue(session.existing_session)
        self.assertIs(session.active_graph, rebuilt)
        self.assertEqual(session.thread_id, "existing")
        self.assertEqual(created, [Path("ignored.sqlite3")])
        self.assertEqual(seen, [saver])

        fresh = prepare_session(
            session_id="brand-new",
            store_path=Path("ignored.sqlite3"),
            saver_factory=lambda path: saver,
            graph_factory=graph_factory,
        )
        self.assertTrue(fresh.persist)
        self.assertFalse(fresh.existing_session)

    def test_new_session_and_persist_flag_enable_persistence(self) -> None:
        saver = SimpleNamespace(has_thread=lambda session_id: False)
        rebuilt = _FakeGraph()
        for kwargs in (
            {"new_session": True, "new_id_factory": lambda: "fresh-id"},
            {"persist_sessions": True, "new_id_factory": lambda: "fresh-id"},
        ):
            with self.subTest(kwargs=kwargs):
                session = prepare_session(
                    store_path=Path("store.sqlite3"),
                    saver_factory=lambda path: saver,
                    graph_factory=lambda *, checkpointer: rebuilt,
                    **kwargs,
                )
                self.assertTrue(session.persist)
                self.assertEqual(session.thread_id, "fresh-id")
                self.assertIs(session.active_graph, rebuilt)

    def test_persistent_run_requires_store_path_and_wraps_oserror(self) -> None:
        with self.assertRaises(ValueError):
            prepare_session(session_id="work")

        def failing_saver(_path):
            raise OSError("Could not open persistent session store")

        with self.assertRaises(SessionStoreError) as context:
            prepare_session(
                session_id="work",
                store_path=Path("store.sqlite3"),
                saver_factory=failing_saver,
                graph_factory=lambda *, checkpointer: _FakeGraph(),
            )
        self.assertIn("Could not open persistent session store", str(context.exception))

    def test_real_sqlite_store_round_trip_resume_snapshot_and_state_carry(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "sessions.sqlite3"
            first = prepare_session(
                new_session=True, store_path=db_path, new_id_factory=lambda: "demo"
            )
            self.assertTrue(first.persist)
            self.assertFalse(first.existing_session)

            journal = ChangeJournal()
            journal.record_create(Path(temp_dir) / "tracked.txt", b"tracked\n")
            first.active_graph.update_state(
                first.config,
                {
                    "agent_mode": "plan",
                    "permission_mode": "auto",
                    "max_retries": 2,
                    "session_allowlist": ["read_file"],
                    "change_journal": journal,
                    "change_summary": journal.summary(),
                    "pending_tasks": ["stale"],
                    "user_request": "stale request",
                    "modified_files": ["stale.py"],
                },
            )

            resumed = prepare_session(session_id="demo", store_path=db_path)
            self.assertTrue(resumed.existing_session)
            snapshot = session_snapshot(resumed.active_graph, resumed.config)
            self.assertIn("user_input", snapshot.next_nodes)
            self.assertEqual(snapshot.values["agent_mode"], "plan")
            self.assertEqual(snapshot.values["session_allowlist"], ["read_file"])

            base_state = {"agent_mode": "build", "user_request": "", "pending_tasks": []}
            state = task_state_with_session_fields(
                resumed.active_graph, resumed.config, base_state=base_state
            )
            self.assertEqual(state["agent_mode"], "plan")
            self.assertEqual(state["permission_mode"], "auto")
            self.assertEqual(state["max_retries"], 2)
            self.assertEqual(state["session_allowlist"], ["read_file"])
            self.assertIsInstance(state["change_journal"], ChangeJournal)
            self.assertEqual(len(state["change_journal"].changes), 1)
            self.assertEqual(
                [entry["action"] for entry in state["change_summary"]], ["created"]
            )
            self.assertEqual(state["pending_tasks"], [])
            self.assertEqual(state["user_request"], "")
            self.assertNotIn("modified_files", base_state)


class SnapshotAndCarryTests(unittest.TestCase):
    def test_snapshot_reports_next_nodes_and_values(self) -> None:
        graph = SimpleNamespace(
            get_state=lambda config: SimpleNamespace(
                next=["agent_loop", "tools"], values={"agent_mode": "plan"}
            )
        )
        snapshot = session_snapshot(graph, {"configurable": {"thread_id": "x"}})
        self.assertEqual(snapshot.next_nodes, ("agent_loop", "tools"))
        self.assertEqual(snapshot.values, {"agent_mode": "plan"})

    def test_snapshot_tolerates_missing_next_and_non_dict_values(self) -> None:
        graph = SimpleNamespace(
            get_state=lambda config: SimpleNamespace(next=None, values=None)
        )
        snapshot = session_snapshot(graph, {})
        self.assertEqual(snapshot.next_nodes, ())
        self.assertEqual(snapshot.values, {})

    def test_snapshot_wraps_storage_errors(self) -> None:
        def failing_get_state(config):
            raise sqlite3.OperationalError("database is locked")

        graph = SimpleNamespace(get_state=failing_get_state)
        with self.assertRaises(SessionStoreError) as context:
            session_snapshot(graph, {})
        self.assertIn("database is locked", str(context.exception))

    def test_task_state_copies_list_fields_and_ignores_unknown_graphs(self) -> None:
        allowlist = ["read_file"]
        graph = SimpleNamespace(
            get_state=lambda config: SimpleNamespace(
                values={
                    "session_allowlist": allowlist,
                    "pending_tasks": ["stale"],
                    "user_request": "stale",
                }
            )
        )
        state = task_state_with_session_fields(
            graph,
            {},
            base_state={"session_allowlist": [], "pending_tasks": [], "user_request": ""},
        )
        self.assertEqual(state["session_allowlist"], ["read_file"])
        self.assertIsNot(state["session_allowlist"], allowlist)
        self.assertEqual(state["pending_tasks"], [])
        self.assertEqual(state["user_request"], "")

        no_snapshot = SimpleNamespace()
        fallback = task_state_with_session_fields(
            no_snapshot, {}, base_state={"agent_mode": "build"}
        )
        self.assertEqual(fallback, {"agent_mode": "build"})

    def test_task_state_wraps_storage_errors(self) -> None:
        def failing_get_state(config):
            raise OSError("disk I/O error")

        graph = SimpleNamespace(get_state=failing_get_state)
        with self.assertRaises(SessionStoreError):
            task_state_with_session_fields(graph, {}, base_state={})


if __name__ == "__main__":
    unittest.main()
