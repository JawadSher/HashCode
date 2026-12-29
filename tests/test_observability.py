"""Tests for session-scoped structured events, redaction, and debug mode."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from coding_agent.cli import _run_interactive_agent
from coding_agent.events import (
    emit_debug,
    emit_event,
    read_events,
    reset_session_id,
    set_session_id,
)
from coding_agent.graph.nodes import inspect_project, user_input
from coding_agent.permissions import PermissionPolicy
from coding_agent.runtime import (
    AgentSession,
    ToolCall,
    execute_tool_call,
    run_agent_loop,
)
from coding_agent.state import AgentState
from coding_agent.tools.registry import REGISTRY, STARTER_TOOL_NAMES


class EventLogTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.log_path = Path(self._temp.name) / "events.jsonl"
        patcher = patch("coding_agent.events.EVENTS_LOG_PATH", self.log_path)
        patcher.start()
        self.addCleanup(patcher.stop)
        token = set_session_id(None)
        self.addCleanup(reset_session_id, token)

    def _events(self) -> list[dict]:
        return read_events(self.log_path)

    def test_session_id_is_attached_and_reset(self) -> None:
        token = set_session_id("session-123")
        emit_event("user_request", request_chars=5)
        reset_session_id(token)
        emit_event("after_reset")

        events = self._events()

        self.assertEqual(events[0]["session_id"], "session-123")
        self.assertNotIn("session_id", events[1])
        self.assertEqual(events[0]["type"], "user_request")

    def test_secret_values_keys_and_long_text_are_redacted(self) -> None:
        emit_event(
            "tool_result",
            api_key="gsk_supersecret123456",
            nested={"password": "hunter2", "path": "app.py"},
            command="curl -H 'Authorization: Bearer abcdef123456'",
            message="token=abcd1234",
            long_text="x" * 5000,
        )

        record = self._events()[0]

        self.assertEqual(record["api_key"], "[REDACTED]")
        self.assertEqual(record["nested"]["password"], "[REDACTED]")
        self.assertEqual(record["nested"]["path"], "app.py")
        self.assertNotIn("abcdef123456", record["command"])
        self.assertNotIn("abcd1234", record["message"])
        self.assertTrue(record["long_text"].endswith("[truncated]"))
        self.assertLess(len(record["long_text"]), 5000)

    def test_debug_events_only_when_debug_mode_is_enabled(self) -> None:
        emit_debug("tool_selection", tool="read_file")
        self.assertEqual(self._events(), [])

        with patch("coding_agent.events.DEBUG_MODE", True):
            emit_debug(
                "tool_selection",
                tool="read_file",
                argument_preview={"content": "<10 chars>"},
            )

        events = self._events()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["type"], "debug.tool_selection")
        self.assertEqual(events[0]["tool"], "read_file")

    def test_user_input_records_request_and_run_approval(self) -> None:
        with (
            patch("builtins.input", side_effect=["fix app.py", "yes"]),
            patch("coding_agent.graph.nodes.reset_events"),
        ):
            user_input(AgentState())

        events = self._events()
        request = next(event for event in events if event["type"] == "user_request")
        self.assertEqual(request["request_chars"], len("fix app.py"))
        self.assertEqual(request["agent_mode"], "build")
        approval = next(
            event
            for event in events
            if event["type"] == "approval_result" and event["stage"] == "run"
        )
        self.assertTrue(approval["approved"])

    def test_inspect_project_records_loaded_context(self) -> None:
        project = Path(__file__).resolve().parents[1] / "dummy-project"
        target = project / "src" / "calculator.py"
        if not target.is_file():
            self.skipTest("dummy-project calculator not available")
        state = AgentState(
            user_request=f'"{target}" fix the bugs',
            dependency_info={"input_category": "request"},
        )

        inspect_project(state)

        context = next(
            event
            for event in self._events()
            if event["type"] == "project_context_loaded"
        )
        self.assertEqual(context["target_file"], str(target.resolve()))
        self.assertTrue(context["project_directory"])
        self.assertIn("languages", context)
        self.assertGreaterEqual(context["retrieved_files"], 0)
        self.assertNotIn("VALUE", json.dumps(context))

    def test_cli_emits_final_completion_event(self) -> None:
        with (
            patch(
                "coding_agent.cli.graph.invoke",
                side_effect=[
                    {
                        "execution_status": "completed",
                        "validation_status": "passed",
                        "agent_mode": "build",
                        "modified_files": [],
                        "deleted_paths": [],
                    },
                    {"execution_status": "exited"},
                ],
            ),
            redirect_stdout(io.StringIO()),
        ):
            _run_interactive_agent()

        completions = [
            event for event in self._events() if event["type"] == "final_completion"
        ]
        self.assertEqual(len(completions), 1)
        self.assertEqual(completions[0]["execution_status"], "completed")
        self.assertEqual(completions[0]["validation_status"], "passed")


class ToolLifecycleEventTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.project = Path(self._temp.name)
        self.log_path = self.project / "events.jsonl"
        patcher = patch("coding_agent.events.EVENTS_LOG_PATH", self.log_path)
        patcher.start()
        self.addCleanup(patcher.stop)
        token = set_session_id(None)
        self.addCleanup(reset_session_id, token)

    def _events(self) -> list[dict]:
        return read_events(self.log_path)

    def test_tool_execution_records_the_full_lifecycle(self) -> None:
        (self.project / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
        session = AgentSession(project_dir=self.project)

        execute_tool_call(
            ToolCall(id="1", name="read_file", arguments={"path": "app.py"}),
            registry=REGISTRY,
            policy=PermissionPolicy(mode="auto"),
            project_dir=str(self.project),
            session=session,
        )

        types = [event["type"] for event in self._events()]
        for expected in (
            "tool_selected",
            "arguments_validated",
            "permission_decision",
            "tool_execution",
            "tool_result",
        ):
            self.assertIn(expected, types)
        selected = next(
            event for event in self._events() if event["type"] == "tool_selected"
        )
        self.assertEqual(selected["tool"], "read_file")
        self.assertEqual(selected["category"], "files")
        self.assertTrue(selected["read_only"])

    def test_agent_loop_debug_mode_logs_observable_tool_selection(self) -> None:
        secret_content = "SECRET_CONTENT = 'hunter2'\n"

        class _ScriptedLLM:
            def __init__(self) -> None:
                self.replies = [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "name": "create_file",
                                "arguments": json.dumps(
                                    {"path": "new.py", "content": secret_content}
                                ),
                            }
                        ],
                        "finish_reason": "tool_calls",
                    },
                    {"content": "done", "tool_calls": [], "finish_reason": "stop"},
                ]

            def chat_with_tools(self, messages, tools, **kwargs):
                return self.replies.pop(0)

        session = AgentSession(project_dir=self.project)
        with patch("coding_agent.events.DEBUG_MODE", True):
            result = run_agent_loop(
                llm=_ScriptedLLM(),
                tools=REGISTRY.openai_tools(names=STARTER_TOOL_NAMES),
                registry=REGISTRY,
                policy=PermissionPolicy(mode="auto"),
                project_dir=self.project,
                user_request="create new.py",
                session=session,
            )

        self.assertEqual(result.session_id, session.session_id)
        events = self._events()
        types = {event["type"] for event in events}
        for expected in (
            "llm_request",
            "llm_response",
            "debug.tool_surface",
            "debug.model_output",
            "debug.tool_selection",
            "debug.tool_decision_inputs",
            "debug.permission_outcome",
            "tool_selected",
            "arguments_validated",
            "permission_decision",
            "tool_execution",
            "tool_result",
        ):
            self.assertIn(expected, types)

        selection = next(
            event for event in events if event["type"] == "debug.tool_selection"
        )
        self.assertEqual(selection["tool"], "create_file")
        content_preview = selection["argument_preview"]["content"]
        self.assertTrue(content_preview.startswith("<"))
        self.assertTrue(content_preview.endswith("chars>"))
        self.assertNotIn("hunter2", json.dumps(events))
        self.assertTrue(
            all(event.get("session_id") == session.session_id for event in events)
        )


if __name__ == "__main__":
    unittest.main()
