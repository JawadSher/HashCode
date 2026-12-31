"""Regression tests for optional persistent session/checkpoint storage."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from typing import TypedDict
from unittest.mock import patch

from langgraph.graph import END, StateGraph

from coding_agent import cli, distribution, paths
from coding_agent.cli import (
    _normalize_session_id,
    _task_state_with_session_fields,
    create_initial_state,
    main,
)
from coding_agent.graph import nodes
from coding_agent.graph.builder import build_checkpoint_saver, build_graph
from coding_agent.graph.checkpoint_sqlite import SQLiteCheckpointSaver
from coding_agent.tools.change_tracker import ChangeJournal


def _invoke_exit(graph, thread_id: str) -> object:
    with (
        patch.object(nodes, "prompt_input", return_value="/exit"),
        patch.object(nodes, "emit_event"),
        redirect_stdout(io.StringIO()),
    ):
        return graph.invoke(
            create_initial_state(),
            config={"configurable": {"thread_id": thread_id}},
        )


class SQLiteCheckpointSaverTests(unittest.TestCase):
    def test_saver_persists_state_history_and_threads_across_instances(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "sessions.sqlite3"
            first_saver = build_checkpoint_saver(db_path)
            first_graph = build_graph(checkpointer=first_saver)
            _invoke_exit(first_graph, "alpha")
            _invoke_exit(first_graph, "beta")

            self.assertEqual(first_saver.list_thread_ids(), ["alpha", "beta"])

            reopened_saver = build_checkpoint_saver(db_path)
            reopened_graph = build_graph(checkpointer=reopened_saver)
            config = {"configurable": {"thread_id": "alpha"}}
            snapshot = reopened_graph.get_state(config)
            self.assertEqual(snapshot.values["execution_status"], "exited")
            self.assertEqual(reopened_graph.get_state(config).next, ())
            history = list(reopened_graph.get_state_history(config))
            self.assertGreater(len(history), 1)
            self.assertEqual(history[0].values["execution_status"], "exited")

            reopened_saver.delete_thread("alpha")
            self.assertFalse(reopened_saver.has_thread("alpha"))
            self.assertEqual(reopened_saver.list_thread_ids(), ["beta"])
            self.assertTrue(reopened_saver.has_thread("beta"))

    def test_saver_persists_change_journal_for_cross_process_undo(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            db_path = root / "sessions.sqlite3"
            project = root / "project"
            project.mkdir()
            created = project / "new.txt"
            created.write_bytes(b"new\n")

            journal = ChangeJournal()
            journal.record_create(created, b"new\n")
            config = {"configurable": {"thread_id": "undo-session"}}
            first_graph = build_graph(checkpointer=build_checkpoint_saver(db_path))
            first_graph.update_state(
                config,
                {
                    "change_journal": journal,
                    "change_summary": journal.summary(),
                },
            )

            reopened_graph = build_graph(checkpointer=build_checkpoint_saver(db_path))
            task_state = _task_state_with_session_fields(reopened_graph, config)
            restored = task_state["change_journal"]
            self.assertIsInstance(restored, ChangeJournal)
            self.assertEqual(len(restored.changes), 1)
            self.assertEqual(len(task_state["change_summary"]), 1)

            events: list[tuple[str, dict]] = []
            with (
                patch.object(
                    nodes,
                    "prompt_input",
                    side_effect=["/undo", "yes", "/exit"],
                ),
                patch.object(
                    nodes,
                    "emit_event",
                    side_effect=lambda event, **payload: events.append(
                        (event, payload)
                    ),
                ),
                redirect_stdout(io.StringIO()),
            ):
                result = reopened_graph.invoke(task_state, config=config)

            self.assertFalse(created.exists())
            self.assertEqual(result["execution_status"], "exited")
            self.assertEqual(result["change_summary"], [])
            rollback_events = [
                payload for event, payload in events if event == "rollback"
            ]
            self.assertEqual(len(rollback_events), 1)
            self.assertTrue(rollback_events[0]["success"])
            self.assertEqual(rollback_events[0]["source"], "slash_command")

            persisted = build_graph(
                checkpointer=build_checkpoint_saver(db_path)
            ).get_state(config)
            self.assertEqual(persisted.values["change_summary"], [])
            self.assertEqual(len(persisted.values["change_journal"].changes), 0)

    def test_saver_resumes_an_interrupted_graph_run(self) -> None:
        class State(TypedDict, total=False):
            count: int
            should_fail: bool

        should_fail = {"value": True}

        def work(state: State) -> State:
            if should_fail["value"]:
                raise RuntimeError("simulated crash")
            return {"count": state.get("count", 0) + 1}

        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "sessions.sqlite3"
            config = {"configurable": {"thread_id": "resume"}}

            def build_test_graph():
                builder = StateGraph(State)
                builder.add_node("work", work)
                builder.set_entry_point("work")
                builder.add_edge("work", END)
                return builder.compile(checkpointer=build_checkpoint_saver(db_path))

            first_graph = build_test_graph()
            with self.assertRaises(RuntimeError):
                first_graph.invoke({"should_fail": True}, config=config)

            reopened = build_test_graph()
            self.assertEqual(reopened.get_state(config).next, ("work",))
            should_fail["value"] = False
            result = reopened.invoke(None, config=config)
            self.assertEqual(result["count"], 1)

    def test_saver_reports_unwritable_store_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaises(OSError) as context:
                SQLiteCheckpointSaver(Path(temp_dir))
            self.assertIn(
                "Could not open persistent session store",
                str(context.exception),
            )


class CliSessionTests(unittest.TestCase):
    def test_session_id_validation(self) -> None:
        self.assertEqual(_normalize_session_id(" work-1:a.b "), "work-1:a.b")
        for invalid in ("", ".leading", "has space", "bad/id", "x" * 129):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    _normalize_session_id(invalid)
        with redirect_stderr(io.StringIO()):
            self.assertEqual(main(["--session", "bad/id"]), 2)

    def test_session_flag_persists_lists_and_deletes_session(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "sessions.sqlite3"
            with (
                patch.object(cli, "session_checkpoint_path", return_value=db_path),
                patch.object(nodes, "prompt_input", return_value="/exit"),
                patch.object(nodes, "emit_event"),
                patch.object(cli, "emit_event"),
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(cli._run_interactive_agent(session_id="work"), 0)

            self.assertTrue(db_path.is_file())
            saver = build_checkpoint_saver(db_path)
            self.assertTrue(saver.has_thread("work"))

            with (
                patch.object(cli, "session_checkpoint_path", return_value=db_path),
                redirect_stdout(io.StringIO()) as output,
            ):
                self.assertEqual(main(["--list-sessions"]), 0)
            self.assertIn("work", output.getvalue())

            with (
                patch.object(cli, "session_checkpoint_path", return_value=db_path),
                redirect_stdout(io.StringIO()) as output,
            ):
                self.assertEqual(main(["--delete-session", "work"]), 0)
            self.assertIn("Deleted session work.", output.getvalue())
            self.assertFalse(build_checkpoint_saver(db_path).has_thread("work"))

            with (
                patch.object(cli, "session_checkpoint_path", return_value=db_path),
                redirect_stdout(io.StringIO()) as output,
            ):
                self.assertEqual(main(["--list-sessions"]), 0)
                self.assertIn("No persisted sessions.", output.getvalue())
                self.assertEqual(main(["--delete-session", "work"]), 1)
                self.assertIn("Session not found: work", output.getvalue())

    def test_new_session_flag_generates_and_reports_persistent_id(self) -> None:
        fixed_id = uuid.UUID("12345678-1234-5678-1234-567812345678")
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "sessions.sqlite3"
            with (
                patch.object(cli, "session_checkpoint_path", return_value=db_path),
                patch.object(cli.uuid, "uuid4", return_value=fixed_id),
                patch.object(nodes, "prompt_input", return_value="/exit"),
                patch.object(nodes, "emit_event"),
                patch.object(cli, "emit_event"),
                redirect_stdout(io.StringIO()) as output,
            ):
                self.assertEqual(cli._run_interactive_agent(new_session=True), 0)
            captured = output.getvalue()
            self.assertIn(str(fixed_id), captured)
            self.assertIn("--session", captured)
            self.assertTrue(build_checkpoint_saver(db_path).has_thread(str(fixed_id)))

    def test_persist_sessions_config_is_opt_in(self) -> None:
        fixed_id = uuid.UUID("22345678-1234-5678-1234-567812345678")
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "sessions.sqlite3"
            with (
                patch.object(cli, "session_checkpoint_path", return_value=db_path),
                patch.object(cli, "PERSIST_SESSIONS", False),
                patch.object(cli.uuid, "uuid4", return_value=fixed_id),
                patch(
                    "coding_agent.cli.graph.invoke",
                    return_value={"execution_status": "exited"},
                ),
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(cli._run_interactive_agent(), 0)
            self.assertFalse(db_path.exists())

            with (
                patch.object(cli, "session_checkpoint_path", return_value=db_path),
                patch.object(cli, "PERSIST_SESSIONS", True),
                patch.object(cli.uuid, "uuid4", return_value=fixed_id),
                patch.object(nodes, "prompt_input", return_value="/exit"),
                patch.object(nodes, "emit_event"),
                patch.object(cli, "emit_event"),
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(cli._run_interactive_agent(), 0)
            self.assertTrue(build_checkpoint_saver(db_path).has_thread(str(fixed_id)))

    def test_task_state_carries_session_fields_and_resets_task_fields(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "sessions.sqlite3"
            config = {"configurable": {"thread_id": "carry-session"}}
            journal = ChangeJournal()
            journal.record_create(Path(temp_dir) / "tracked.txt", b"tracked\n")
            graph = build_graph(checkpointer=build_checkpoint_saver(db_path))
            graph.update_state(
                config,
                {
                    "agent_mode": "plan",
                    "project_directory": str(Path(temp_dir) / "session-project"),
                    "permission_mode": "auto",
                    "max_retries": 2,
                    "session_allowlist": ["read_file"],
                    "change_journal": journal,
                    "change_summary": journal.summary(),
                    "pending_tasks": ["stale"],
                    "user_request": "stale request",
                    "modified_files": ["stale.py"],
                    "retry_count": 3,
                    "dependency_info": {"stale": True},
                },
            )

            reopened = build_graph(checkpointer=build_checkpoint_saver(db_path))
            state = _task_state_with_session_fields(reopened, config)

            self.assertEqual(state["agent_mode"], "plan")
            self.assertEqual(
                state["project_directory"], str(Path(temp_dir) / "session-project")
            )
            self.assertEqual(state["permission_mode"], "auto")
            self.assertEqual(state["max_retries"], 2)
            self.assertEqual(state["session_allowlist"], ["read_file"])
            restored = state["change_journal"]
            self.assertIsInstance(restored, ChangeJournal)
            self.assertEqual(len(restored.changes), 1)
            self.assertEqual(
                [entry["action"] for entry in state["change_summary"]],
                ["created"],
            )
            self.assertEqual(state["pending_tasks"], [])
            self.assertEqual(state["user_request"], "")
            self.assertEqual(state["modified_files"], [])
            self.assertEqual(state["retry_count"], 0)
            self.assertEqual(state["dependency_info"], {})

    def test_interrupted_session_resumes_with_none_invocation(self) -> None:
        class FakeGraph:
            def __init__(self) -> None:
                self.invoke_calls: list[tuple[object, object]] = []
                self.snapshot_calls = 0

            def get_state(self, config):
                self.snapshot_calls += 1
                if self.snapshot_calls == 1:
                    return SimpleNamespace(next=("agent_loop",), values={})
                return SimpleNamespace(
                    next=(),
                    values={
                        "agent_mode": "plan",
                        "session_allowlist": ["read_file"],
                        "user_request": "stale",
                        "pending_tasks": ["stale"],
                    },
                )

            def invoke(self, state, config=None):
                self.invoke_calls.append((state, config))
                if state is None:
                    return {"execution_status": "completed"}
                return {"execution_status": "exited"}

        fake_graph = FakeGraph()
        events: list[tuple[str, dict]] = []
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "sessions.sqlite3"
            with (
                patch.object(cli, "session_checkpoint_path", return_value=db_path),
                patch.object(cli, "build_graph", return_value=fake_graph),
                patch.object(
                    cli,
                    "emit_event",
                    side_effect=lambda event, **payload: events.append(
                        (event, payload)
                    ),
                ),
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(
                    cli._run_interactive_agent(session_id="resume-demo"), 0
                )

        self.assertEqual(len(fake_graph.invoke_calls), 2)
        self.assertIsNone(fake_graph.invoke_calls[0][0])
        resumed_input = fake_graph.invoke_calls[1][0]
        self.assertEqual(resumed_input["agent_mode"], "plan")
        self.assertEqual(resumed_input["session_allowlist"], ["read_file"])
        self.assertEqual(resumed_input["user_request"], "")
        self.assertEqual(resumed_input["pending_tasks"], [])
        resume_events = [
            payload for event, payload in events if event == "session_resume"
        ]
        self.assertEqual(len(resume_events), 1)
        self.assertEqual(resume_events[0]["session_id"], "resume-demo")
        self.assertEqual(resume_events[0]["next_nodes"], ["agent_loop"])


class SessionConfigPurgeTests(unittest.TestCase):
    def test_purge_config_removes_session_store(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_dir = Path(temp_dir) / "hashcode"
            config_dir.mkdir()
            store = config_dir / paths.SESSION_STORE_FILENAME
            store.write_bytes(b"sqlite")
            sidecar = config_dir / f"{paths.SESSION_STORE_FILENAME}-wal"
            sidecar.write_bytes(b"wal")
            with patch.dict(
                os.environ,
                {"HASHCODE_CONFIG_DIR": str(config_dir)},
                clear=True,
            ):
                removed = distribution.purge_user_config()
            self.assertCountEqual(
                [path.name for path in removed],
                [paths.SESSION_STORE_FILENAME, sidecar.name],
            )
            self.assertFalse(config_dir.exists())


if __name__ == "__main__":
    unittest.main()
