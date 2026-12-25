"""TASK-008: live tool lifecycle and agent status events at runtime boundaries.

Recording-presenter tests verifying that the tool executor reports
start/update/end events with stable call ids and bounded, content-free
summaries for success, failure, permission denial, and approval rejection,
and that the agent loop reports observable agent status changes. Audit
logging (``events.jsonl``) is untouched by these events.
"""

from __future__ import annotations

import io
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from coding_agent.permissions import PermissionPolicy
from coding_agent.presentation import reset_presenter, set_presenter
from coding_agent.presentation.legacy import LegacyRichPresentation
from coding_agent.runtime import (
    AgentSession,
    ToolCall,
    execute_tool_call,
    execute_tool_calls,
    run_agent_loop,
)
from coding_agent.runtime.lifecycle import summarize_tool_call
from coding_agent.tools.registry import REGISTRY, STARTER_TOOL_NAMES


def _policy(mode: str = "auto", answer: str = "yes") -> PermissionPolicy:
    return PermissionPolicy(mode=mode, input_fn=lambda prompt: answer)


class RecordingPresenter:
    """Presentation double recording lifecycle/status calls only."""

    def __init__(self) -> None:
        self.events: list[tuple] = []

    def tool_start(self, call_id, name, summary="", target=""):
        self.events.append(("tool_start", call_id, name, summary, target))

    def tool_update(self, call_id, summary):
        self.events.append(("tool_update", call_id, summary))

    def tool_end(
        self,
        call_id,
        name,
        *,
        summary="",
        target="",
        outcome="completed",
        success=True,
        duration_ms=0,
    ):
        self.events.append(
            ("tool_end", call_id, name, summary, target, outcome, success, duration_ms)
        )

    def set_agent_status(self, status, detail=""):
        self.events.append(("set_agent_status", status, detail))


class _ScriptedLLM:
    """Scripted stand-in for LLMClient.chat_with_tools."""

    def __init__(self, replies: list[object]) -> None:
        self.replies = list(replies)

    def chat_with_tools(self, messages, tools, **kwargs):
        if not self.replies:
            raise RuntimeError("no scripted reply")
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class ToolLifecycleTests(unittest.TestCase):
    def test_success_emits_start_and_completed_end(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            presenter = RecordingPresenter()
            session = AgentSession(project_dir=temp_dir)
            result = execute_tool_call(
                ToolCall(id="call-1", name="read_file", arguments={"path": "app.py"}),
                registry=REGISTRY,
                policy=_policy(),
                project_dir=temp_dir,
                session=session,
                presenter=presenter,
            )
            self.assertTrue(result["success"])
            starts = [e for e in presenter.events if e[0] == "tool_start"]
            ends = [e for e in presenter.events if e[0] == "tool_end"]
            self.assertEqual(len(starts), 1)
            self.assertEqual(len(ends), 1)
            start, end = starts[0], ends[0]
            self.assertEqual(start, ("tool_start", "call-1", "read_file", "read file", "app.py"))
            self.assertEqual(end[1], "call-1")
            self.assertEqual(end[2], "read_file")
            self.assertEqual(end[5], "completed")
            self.assertTrue(end[6])
            self.assertIsInstance(end[7], int)
            self.assertGreaterEqual(end[7], 0)
            # Stable id correlation: start precedes its end.
            self.assertLess(presenter.events.index(start), presenter.events.index(end))

    def test_failure_emits_failed_end(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            presenter = RecordingPresenter()
            session = AgentSession(project_dir=temp_dir)
            result = execute_tool_call(
                ToolCall(
                    id="call-2", name="read_file", arguments={"path": "missing.py"}
                ),
                registry=REGISTRY,
                policy=_policy(),
                project_dir=temp_dir,
                session=session,
                presenter=presenter,
            )
            self.assertFalse(result["success"])
            end = next(e for e in presenter.events if e[0] == "tool_end")
            self.assertEqual(end[1], "call-2")
            self.assertEqual(end[5], "failed")
            self.assertFalse(end[6])

    def test_permission_denial_emits_denied_end(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            presenter = RecordingPresenter()
            session = AgentSession(project_dir=temp_dir)
            result = execute_tool_call(
                ToolCall(
                    id="call-3",
                    name="create_file",
                    arguments={"path": "new.txt", "content": "hello\n"},
                ),
                registry=REGISTRY,
                policy=_policy("readonly"),
                project_dir=temp_dir,
                session=session,
                presenter=presenter,
            )
            self.assertFalse(result["success"])
            self.assertTrue(result.get("denied"))
            end = next(e for e in presenter.events if e[0] == "tool_end")
            self.assertEqual(end[1], "call-3")
            self.assertEqual(end[5], "denied")
            self.assertFalse(end[6])

    def test_mode_denial_emits_denied_end(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            presenter = RecordingPresenter()
            session = AgentSession(project_dir=temp_dir)
            session.agent_mode = "explore"
            result = execute_tool_call(
                ToolCall(
                    id="call-4",
                    name="create_file",
                    arguments={"path": "new.txt", "content": "hello\n"},
                ),
                registry=REGISTRY,
                policy=_policy(),
                project_dir=temp_dir,
                session=session,
                presenter=presenter,
            )
            self.assertFalse(result["success"])
            end = next(e for e in presenter.events if e[0] == "tool_end")
            self.assertEqual(end[5], "denied")

    def test_unknown_tool_emits_failed_end(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            presenter = RecordingPresenter()
            session = AgentSession(project_dir=temp_dir)
            result = execute_tool_call(
                ToolCall(id="call-5", name="no_such_tool", arguments={}),
                registry=REGISTRY,
                policy=_policy(),
                project_dir=temp_dir,
                session=session,
                presenter=presenter,
            )
            self.assertFalse(result["success"])
            end = next(e for e in presenter.events if e[0] == "tool_end")
            self.assertEqual(end[1], "call-5")
            self.assertEqual(end[2], "no_such_tool")
            self.assertEqual(end[5], "failed")

    def test_invalid_arguments_emits_failed_end(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            presenter = RecordingPresenter()
            session = AgentSession(project_dir=temp_dir)
            result = execute_tool_call(
                ToolCall(id="call-6", name="read_file", arguments={}),
                registry=REGISTRY,
                policy=_policy(),
                project_dir=temp_dir,
                session=session,
                presenter=presenter,
            )
            self.assertFalse(result["success"])
            end = next(e for e in presenter.events if e[0] == "tool_end")
            self.assertEqual(end[5], "failed")

    def test_approval_rejection_emits_update_status_and_denied_end(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            presenter = RecordingPresenter()
            session = AgentSession(project_dir=temp_dir)
            result = execute_tool_call(
                ToolCall(
                    id="call-7",
                    name="create_file",
                    arguments={"path": "new.txt", "content": "hello\n"},
                ),
                registry=REGISTRY,
                policy=_policy("ask", "no"),
                project_dir=temp_dir,
                session=session,
                presenter=presenter,
            )
            self.assertFalse(result["success"])
            self.assertTrue(result.get("denied"))
            self.assertIn(("tool_update", "call-7", "approval required"), presenter.events)
            self.assertIn(("set_agent_status", "approval", "create_file"), presenter.events)
            end = next(e for e in presenter.events if e[0] == "tool_end")
            self.assertEqual(end[5], "denied")
            # The approval update/status precede the end event.
            update_index = presenter.events.index(
                ("tool_update", "call-7", "approval required")
            )
            self.assertLess(update_index, presenter.events.index(end))

    def test_summaries_never_leak_file_contents(self) -> None:
        secret = "SECRET-MARKER-" + "A" * 5000
        with tempfile.TemporaryDirectory() as temp_dir:
            presenter = RecordingPresenter()
            session = AgentSession(project_dir=temp_dir)
            execute_tool_call(
                ToolCall(
                    id="call-8",
                    name="create_file",
                    arguments={"path": "new.txt", "content": secret},
                ),
                registry=REGISTRY,
                policy=_policy("ask", "no"),
                project_dir=temp_dir,
                session=session,
                presenter=presenter,
            )
            for event in presenter.events:
                for value in event:
                    if isinstance(value, str):
                        self.assertNotIn("SECRET-MARKER", value)

    def test_target_is_bounded_to_120_chars(self) -> None:
        summary, target = summarize_tool_call(
            "run_command", {"command": "echo " + "x" * 300}
        )
        self.assertEqual(summary, "run command")
        self.assertEqual(len(target), 120)

    def test_parallel_reads_keep_per_call_start_end_order(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            for name in ("a.py", "b.py", "c.py"):
                Path(temp_dir, name).write_text("value = 1\n", encoding="utf-8")
            presenter = RecordingPresenter()
            session = AgentSession(project_dir=temp_dir)
            calls = [
                ToolCall(id=f"c{i}", name="read_file", arguments={"path": name})
                for i, name in enumerate(("a.py", "b.py", "c.py"), start=1)
            ]
            results = execute_tool_calls(
                calls,
                registry=REGISTRY,
                policy=_policy(),
                project_dir=temp_dir,
                session=session,
                presenter=presenter,
            )
            self.assertTrue(all(result["success"] for result in results))
            starts = [e for e in presenter.events if e[0] == "tool_start"]
            ends = [e for e in presenter.events if e[0] == "tool_end"]
            self.assertEqual(len(starts), 3)
            self.assertEqual(len(ends), 3)
            self.assertEqual({start[1] for start in starts}, {"c1", "c2", "c3"})
            for start in starts:
                matching = [end for end in ends if end[1] == start[1]]
                self.assertEqual(len(matching), 1)
                self.assertLess(
                    presenter.events.index(start), presenter.events.index(matching[0])
                )

    def test_execute_without_presenter_is_silent_with_default(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            session = AgentSession(project_dir=temp_dir)
            with redirect_stdout(io.StringIO()) as output:
                result = execute_tool_call(
                    ToolCall(
                        id="call-9", name="read_file", arguments={"path": "app.py"}
                    ),
                    registry=REGISTRY,
                    policy=_policy(),
                    project_dir=temp_dir,
                    session=session,
                )
            self.assertTrue(result["success"])
            self.assertEqual(output.getvalue(), "")


class AgentStatusTests(unittest.TestCase):
    def setUp(self) -> None:
        self.presenter = RecordingPresenter()
        set_presenter(self.presenter)

    def tearDown(self) -> None:
        reset_presenter()

    def _run(self, replies, *, project_dir, **kwargs):
        return run_agent_loop(
            llm=_ScriptedLLM(replies),
            tools=REGISTRY.openai_tools(names=STARTER_TOOL_NAMES),
            registry=REGISTRY,
            policy=_policy(),
            project_dir=project_dir,
            user_request="fix app.py",
            **kwargs,
        )

    def _statuses(self) -> list[str]:
        return [e[1] for e in self.presenter.events if e[0] == "set_agent_status"]

    def test_loop_emits_thinking_tool_responding_then_idle(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            result = self._run(
                [
                    {
                        "content": "",
                        "finish_reason": "tool_calls",
                        "tool_calls": [
                            {
                                "id": "t1",
                                "name": "read_file",
                                "arguments": {"path": "app.py"},
                            }
                        ],
                    },
                    {"content": "Done.", "finish_reason": "stop", "tool_calls": []},
                ],
                project_dir=temp_dir,
            )
            self.assertTrue(result.completed)
            self.assertEqual(
                self._statuses(),
                ["thinking", "tool", "thinking", "responding", "idle"],
            )
            starts = [e for e in self.presenter.events if e[0] == "tool_start"]
            self.assertEqual(len(starts), 1)
            self.assertEqual(starts[0][1], "t1")

    def test_loop_llm_error_emits_error_status(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            result = self._run([RuntimeError("boom")], project_dir=temp_dir)
            self.assertFalse(result.completed)
            self.assertEqual(self._statuses(), ["thinking", "error"])

    def test_loop_cancel_emits_cancelled_status(self) -> None:
        cancel_event = threading.Event()
        cancel_event.set()
        with tempfile.TemporaryDirectory() as temp_dir:
            result = self._run([], project_dir=temp_dir, cancel_event=cancel_event)
            self.assertFalse(result.completed)
            self.assertEqual(self._statuses(), ["cancelled"])


class LegacyLifecycleTests(unittest.TestCase):
    def test_legacy_hooks_print_nothing_without_active_activity(self) -> None:
        presenter = LegacyRichPresentation()
        with redirect_stdout(io.StringIO()) as output:
            presenter.tool_start("c1", "read_file", "read file", "app.py")
            presenter.tool_update("c1", "reading")
            presenter.tool_end(
                "c1", "read_file", outcome="completed", success=True, duration_ms=3
            )
            presenter.set_agent_status("thinking", "step 1")
        self.assertEqual(output.getvalue(), "")

    def test_legacy_hooks_update_active_spinner_in_place(self) -> None:
        from coding_agent.ui.activity import Activity

        spinner = Activity("Investigating", "agent loop")
        spinner.__enter__()
        try:
            presenter = LegacyRichPresentation()
            presenter.tool_start("c1", "read_file", "read file", "app.py")
            self.assertEqual(spinner.label, "Investigating")
            self.assertEqual(spinner.detail, "read file app.py")
            presenter.tool_update("c1", "still reading")
            self.assertEqual(spinner.detail, "still reading")
            presenter.tool_end(
                "c1", "read_file", outcome="completed", success=True, duration_ms=3
            )
            self.assertEqual(spinner.detail, "")
        finally:
            spinner.__exit__(None, None, None)


if __name__ == "__main__":
    unittest.main()
