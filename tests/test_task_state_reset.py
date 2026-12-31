"""T-003 regression tests for centralized per-task state reset."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
import uuid
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from coding_agent.cli import create_initial_state
from coding_agent.graph import edges, nodes
from coding_agent.state import (
    SESSION_SCOPED_FIELDS,
    TASK_SCOPED_FIELDS,
    AgentState,
    reset_task_state,
)
from coding_agent.tools.change_tracker import ChangeJournal


def _populate_task_fields(state: AgentState) -> None:
    """Assign a non-default value to every per-task state field."""
    fresh = AgentState()
    for name in TASK_SCOPED_FIELDS:
        default = getattr(fresh, name)
        if name == "agent_loop_outcome":
            value = "failed"
        elif name == "proposal_outcome":
            value = "failed"
        elif name == "apply_outcome":
            value = "failed"
        elif isinstance(default, bool):
            value = not default
        elif isinstance(default, int):
            value = default + 7
        elif isinstance(default, list):
            value = ["stale"]
        elif isinstance(default, dict):
            value = {"stale": True}
        else:
            value = "stale-value"
        setattr(state, name, value)


class StateInventoryAndResetTests(unittest.TestCase):
    def test_field_inventory_classifies_every_agent_state_field(self) -> None:
        fields = set(AgentState.model_fields)
        self.assertFalse(SESSION_SCOPED_FIELDS & set(TASK_SCOPED_FIELDS))
        self.assertEqual(
            set(TASK_SCOPED_FIELDS),
            fields - SESSION_SCOPED_FIELDS,
        )
        self.assertEqual(
            SESSION_SCOPED_FIELDS,
            {
                "project_directory",
                "agent_mode",
                "permission_mode",
                "max_retries",
                "session_allowlist",
                "change_journal",
                "change_summary",
                "pending_tasks",
            },
        )
        for name in (
            "dependency_info",
            "current_file",
            "approval_status",
            "task_summary",
            "created_files",
            "rejected_operations",
            "skipped_operations",
            "retry_count",
            "agent_loop_outcome",
            "proposal_outcome",
            "apply_outcome",
        ):
            self.assertIn(name, TASK_SCOPED_FIELDS)

    def test_reset_task_state_clears_all_task_fields_and_preserves_session_fields(
        self,
    ) -> None:
        state = AgentState()
        _populate_task_fields(state)
        journal = ChangeJournal()
        change_summary = [{"action": "modified", "path": "app.py"}]
        allowlist = ["create_file"]
        pending_tasks = ["next task"]
        state.change_journal = journal
        state.change_summary = change_summary
        state.session_allowlist = allowlist
        state.pending_tasks = pending_tasks
        state.agent_mode = "review"
        state.permission_mode = "auto"
        state.max_retries = 9
        state.project_directory = "C:/session-project"

        result = reset_task_state(state)

        self.assertIs(result, state)
        fresh = AgentState()
        for name in TASK_SCOPED_FIELDS:
            self.assertEqual(
                getattr(state, name),
                getattr(fresh, name),
                f"{name} was not reset",
            )
        self.assertIs(state.change_journal, journal)
        self.assertIs(state.change_summary, change_summary)
        self.assertIs(state.session_allowlist, allowlist)
        self.assertIs(state.pending_tasks, pending_tasks)
        self.assertEqual(state.agent_mode, "review")
        self.assertEqual(state.permission_mode, "auto")
        self.assertEqual(state.max_retries, 9)
        self.assertEqual(state.project_directory, "C:/session-project")

    def test_prepare_next_task_clears_stale_discovery_and_task_state(self) -> None:
        state = AgentState()
        _populate_task_fields(state)
        journal = ChangeJournal()
        change_summary = [{"action": "created", "path": "one.py"}]
        allowlist = ["create_file"]
        state.pending_tasks = ["Summarize the repository", "Third task"]
        state.change_journal = journal
        state.change_summary = change_summary
        state.session_allowlist = allowlist
        state.agent_mode = "review"
        state.permission_mode = "auto"
        state.max_retries = 9
        state.validation_status = "passed"
        state.current_file = "C:/project/first.py"
        state.project_directory = "C:/project"
        state.dependency_info = {
            "input_category": "error",
            "target_file": "C:/project/first.py",
            "structure": {"stale": True},
            "project_summary": "STALE_DISCOVERY",
            "config_files": {"stale.toml": "stale"},
            "project_profile": {"stale": True},
        }
        state.approval_status = "approved"
        state.created_files = ["one.py"]
        state.rejected_operations = ["CREATE_FILE bad.py"]
        state.skipped_operations = ["DELETE_FILE old.py: denied"]
        state.retry_count = 4
        state.task_summary = "STALE SUMMARY"
        state.modified_files = ["first.py"]
        state.deleted_paths = ["old.py"]

        nodes.prepare_next_task(state)

        self.assertEqual(state.user_request, "Summarize the repository")
        self.assertEqual(state.pending_tasks, ["Third task"])
        self.assertEqual(state.execution_status, "running_next_task")
        self.assertEqual(
            state.task_summary,
            "Completed previous sub-task; starting next sub-task: "
            "Summarize the repository",
        )
        self.assertEqual(state.dependency_info, {})
        self.assertIsNone(state.current_file)
        self.assertEqual(state.project_directory, "C:/project")
        self.assertEqual(state.approval_status, "pending")
        self.assertEqual(state.created_files, [])
        self.assertEqual(state.rejected_operations, [])
        self.assertEqual(state.skipped_operations, [])
        self.assertEqual(state.modified_files, [])
        self.assertEqual(state.deleted_paths, [])
        self.assertEqual(state.retry_count, 0)
        self.assertEqual(state.agent_loop_outcome, "pending")
        self.assertEqual(state.proposal_outcome, "pending")
        self.assertEqual(state.apply_outcome, "pending")
        self.assertNotIn("STALE", state.task_summary)

        fresh = AgentState()
        for name in TASK_SCOPED_FIELDS:
            if name in {"user_request", "execution_status", "task_summary"}:
                continue
            self.assertEqual(
                getattr(state, name),
                getattr(fresh, name),
                f"{name} was not reset by prepare_next_task",
            )
        self.assertIs(state.change_journal, journal)
        self.assertEqual(state.change_summary, change_summary)
        self.assertEqual(state.session_allowlist, allowlist)
        self.assertEqual(state.agent_mode, "review")
        self.assertEqual(state.permission_mode, "auto")
        self.assertEqual(state.max_retries, 9)


class MultiTaskValidationLoopTests(unittest.TestCase):
    def test_second_subtask_does_not_inherit_target_file_or_discovery(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            target = project / "first.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            next_task = str(project)
            state = AgentState(
                user_request=f"fix {target}",
                pending_tasks=[next_task],
                current_file=str(target),
                project_directory=str(project),
                dependency_info={
                    "input_category": "request",
                    "target_file": str(target),
                    "structure": {"stale": True},
                    "project_summary": "STALE_DISCOVERY",
                    "config_files": {"stale.toml": "stale"},
                    "project_profile": {"stale": True},
                },
                project_profile={"stale": True},
                project_languages=["StaleLang"],
                retrieved_code=[{"path": "stale.py", "content": "stale"}],
                inspected_files=[str(target)],
                validation_status="passed",
                modified_files=["first.py"],
            )
            fresh_profile = {
                "languages": ["Python"],
                "frameworks": [],
                "package_managers": [],
                "important_directories": [],
                "test_commands": [],
                "build_commands": [],
                "git_status": {"summary": "clean"},
                "structure": {"fresh": True},
                "config_files": {"pyproject.toml": "fresh config"},
                "summary": "FRESH_DISCOVERY",
            }

            self.assertEqual(edges.route_after_validate(state), "prepare_next_task")
            nodes.prepare_next_task(state)
            self.assertEqual(state.user_request, next_task)
            self.assertIsNone(state.current_file)
            self.assertEqual(state.dependency_info, {})

            with (
                patch.object(
                    nodes, "discover_project", return_value=fresh_profile
                ) as discover,
                patch.object(nodes, "retrieve_relevant_code", return_value=[]),
                patch.object(nodes, "load_project_instructions", return_value=""),
                patch.object(nodes, "resolve_mentions", return_value=[]),
                patch.object(nodes, "emit_event"),
                patch.object(nodes, "status"),
                redirect_stdout(io.StringIO()),
            ):
                nodes.inspect_project(state)

            discover.assert_called_once()
            self.assertIsNone(state.current_file)
            self.assertNotIn("target_file", state.dependency_info)
            self.assertNotIn("input_category", state.dependency_info)
            self.assertEqual(state.dependency_info["structure"], {"fresh": True})
            self.assertEqual(
                state.dependency_info["project_summary"], "FRESH_DISCOVERY"
            )
            self.assertEqual(
                state.dependency_info["config_files"],
                {"pyproject.toml": "fresh config"},
            )
            self.assertEqual(state.project_profile, fresh_profile)
            self.assertEqual(state.project_languages, ["Python"])
            self.assertEqual(state.retrieved_code, [])
            self.assertEqual(state.inspected_files, [])
            self.assertNotIn(
                "STALE_DISCOVERY", json.dumps(state.dependency_info)
            )


class InitialStateTests(unittest.TestCase):
    def test_cli_initial_state_matches_authoritative_task_defaults(self) -> None:
        initial = create_initial_state()
        self.assertEqual(
            set(initial),
            set(AgentState.model_fields) - {"change_journal"},
        )
        fresh = AgentState()
        for name in TASK_SCOPED_FIELDS:
            self.assertEqual(
                initial[name],
                getattr(fresh, name),
                f"initial state drifted for {name}",
            )
        self.assertEqual(initial["agent_loop_outcome"], "pending")
        self.assertEqual(initial["proposal_outcome"], "pending")
        self.assertEqual(initial["apply_outcome"], "pending")
        self.assertEqual(initial["session_allowlist"], [])
        self.assertEqual(initial["pending_tasks"], [])
        self.assertEqual(initial["change_summary"], [])

    def test_cli_initial_state_has_independent_mutable_containers(self) -> None:
        first = create_initial_state()
        first["dependency_info"]["stale"] = True
        first["session_allowlist"].append("create_file")
        first["pending_tasks"].append("leak")

        second = create_initial_state()

        self.assertEqual(second["dependency_info"], {})
        self.assertEqual(second["session_allowlist"], [])
        self.assertEqual(second["pending_tasks"], [])


class _ScriptedLoopLLM:
    def __init__(self, loop_replies: list[object]) -> None:
        self.loop_replies = list(loop_replies)
        self.tool_requests = 0
        self.chat_calls = 0

    def chat_with_tools(self, messages, tools, **kwargs):
        self.tool_requests += 1
        if not self.loop_replies:
            raise AssertionError("unexpected extra agent-loop LLM request")
        reply = self.loop_replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def chat(self, messages, **kwargs):
        self.chat_calls += 1
        return "unexpected proposal chat response"


class MultiTaskGraphTests(unittest.TestCase):
    def test_full_graph_second_subtask_has_no_stale_target_or_discovery(
        self,
    ) -> None:
        from coding_agent.graph.builder import graph

        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            target = project / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            request = f"first fix {target} second {project}"
            fake = _ScriptedLoopLLM(
                [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "name": "create_file",
                                "arguments": json.dumps(
                                    {"path": "new.py", "content": "VALUE = 2\n"}
                                ),
                            }
                        ],
                    },
                    {"content": "Created new.py.", "tool_calls": []},
                    {"content": "Repository summary.", "tool_calls": []},
                ]
            )
            initial = create_initial_state()
            initial["agent_mode"] = "build"
            initial["permission_mode"] = "auto"
            initial["session_allowlist"] = ["read_file"]

            with ExitStack() as stack:
                stack.enter_context(
                    patch.object(nodes, "LLMClient", return_value=fake)
                )
                stack.enter_context(
                    patch.object(
                        nodes,
                        "prompt_input",
                        side_effect=[request, "yes"],
                    )
                )
                stack.enter_context(
                    patch.object(nodes, "has_prompt_mode_override", return_value=False)
                )
                stack.enter_context(patch.object(nodes, "reset_events"))
                stack.enter_context(patch.object(nodes, "emit_event"))
                stack.enter_context(redirect_stdout(io.StringIO()))
                result = graph.invoke(
                    initial,
                    config={
                        "configurable": {
                            "thread_id": f"test-t003-{uuid.uuid4().hex}"
                        }
                    },
                )

            if not isinstance(result, dict):
                result = result.model_dump()
            self.assertTrue((project / "new.py").is_file())
            self.assertEqual(result["pending_tasks"], [])
            self.assertEqual(result["agent_findings"], "Repository summary.")
            self.assertEqual(result["modified_files"], [])
            self.assertEqual(result["created_files"], [])
            self.assertEqual(result["current_file"], None)
            self.assertEqual(result["project_directory"], str(project))
            self.assertNotIn("target_file", result["dependency_info"])
            self.assertNotIn("input_category", result["dependency_info"])
            self.assertEqual(result["session_allowlist"], ["read_file"])
            self.assertTrue(
                any(
                    entry.get("action") == "created"
                    and str(entry.get("path", "")).endswith("new.py")
                    for entry in result["change_summary"]
                )
            )
            self.assertEqual(fake.tool_requests, 3)
            self.assertEqual(fake.chat_calls, 0)

    def test_subtasks_share_session_journal_and_combined_report(self) -> None:
        from coding_agent.graph.builder import graph

        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            request = (
                "first create alpha.py with print('alpha') "
                "second create beta.py with print('beta')"
            )
            fake = _ScriptedLoopLLM(
                [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "name": "create_file",
                                "arguments": json.dumps(
                                    {"path": "alpha.py", "content": "print('alpha')\n"}
                                ),
                            }
                        ],
                    },
                    {"content": "Created alpha.py.", "tool_calls": []},
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-2",
                                "name": "create_file",
                                "arguments": json.dumps(
                                    {"path": "beta.py", "content": "print('beta')\n"}
                                ),
                            }
                        ],
                    },
                    {"content": "Created beta.py.", "tool_calls": []},
                ]
            )
            emitted: list[tuple[str, dict]] = []

            def record_event(event_type: str, **payload) -> None:
                emitted.append((event_type, payload))

            initial = create_initial_state()
            initial["agent_mode"] = "build"
            initial["permission_mode"] = "auto"
            old_cwd = Path.cwd()
            os.chdir(project)
            try:
                with ExitStack() as stack:
                    stack.enter_context(
                        patch.object(nodes, "LLMClient", return_value=fake)
                    )
                    stack.enter_context(
                        patch.object(
                            nodes, "prompt_input", side_effect=[request, "yes"]
                        )
                    )
                    stack.enter_context(
                        patch.object(
                            nodes, "has_prompt_mode_override", return_value=False
                        )
                    )
                    stack.enter_context(patch.object(nodes, "reset_events"))
                    stack.enter_context(
                        patch.object(nodes, "emit_event", side_effect=record_event)
                    )
                    stack.enter_context(redirect_stdout(io.StringIO()))
                    raw_result = graph.invoke(
                        initial,
                        config={
                            "configurable": {
                                "thread_id": f"test-t003-shared-{uuid.uuid4().hex}"
                            }
                        },
                    )
            finally:
                os.chdir(old_cwd)

            self.assertTrue((project / "alpha.py").is_file())
            self.assertTrue((project / "beta.py").is_file())
            result = (
                raw_result
                if isinstance(raw_result, dict)
                else raw_result.model_dump()
            )
            journal = (
                raw_result.get("change_journal")
                if isinstance(raw_result, dict)
                else raw_result.change_journal
            )
            self.assertEqual(result["pending_tasks"], [])
            self.assertEqual(
                [Path(path).name for path in result["created_files"]],
                ["beta.py"],
            )
            self.assertEqual(
                [
                    (entry["action"], Path(entry["path"]).name)
                    for entry in result["change_summary"]
                ],
                [("created", "alpha.py"), ("created", "beta.py")],
            )
            final_event = next(
                payload for event_type, payload in emitted
                if event_type == "final_report"
            )
            self.assertEqual(
                [
                    Path(entry["path"]).name
                    for entry in final_event["change_summary"]
                ],
                ["alpha.py", "beta.py"],
            )
            self.assertCountEqual(
                [Path(path).name for path in final_event["created_files"]],
                ["alpha.py", "beta.py"],
            )
            self.assertEqual(fake.tool_requests, 4)
            self.assertEqual(fake.chat_calls, 0)

            journal = journal or result.get("change_journal")
            self.assertIsInstance(journal, ChangeJournal)
            self.assertEqual(len(journal.changes), 2)
            rollback = journal.rollback()
            self.assertTrue(rollback["success"])
            self.assertFalse((project / "alpha.py").exists())
            self.assertFalse((project / "beta.py").exists())


if __name__ == "__main__":
    unittest.main()
