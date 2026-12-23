"""T-002 regression tests for explicit workflow outcomes and loop safeguards."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
import uuid
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from coding_agent import config
from coding_agent.cli import create_initial_state
from coding_agent.graph import edges, nodes
from coding_agent.graph.edges import (
    route_after_agent_loop,
    route_after_apply,
    route_after_investigate,
    route_after_propose,
    route_after_research,
    route_after_validate,
)
from coding_agent.modes import (
    AGENT_MODES,
    BUILD,
    EXPLORE,
    PLAN,
    REVIEW,
    mode_tool_names,
)
from coding_agent.runtime import agent_loop as runtime_agent_loop
from coding_agent.state import AgentState


def _state(mode: str = BUILD, **overrides) -> AgentState:
    values = {"agent_mode": mode}
    values.update(overrides)
    return AgentState(**values)


class WorkflowOutcomeRoutingTests(unittest.TestCase):
    def test_agent_loop_routes_every_explicit_outcome(self) -> None:
        cases = [
            (_state(agent_loop_outcome="pending"), "propose_solution"),
            (_state(agent_loop_outcome="skipped"), "propose_solution"),
            (_state(agent_loop_outcome="failed"), "final_report"),
            (
                _state(
                    agent_loop_outcome="failed", modified_files=["app.py"]
                ),
                "final_report",
            ),
            (
                _state(
                    agent_loop_outcome="completed",
                    agent_findings="The project stores one value.",
                ),
                "final_report",
            ),
            (
                _state(agent_loop_outcome="completed"),
                "propose_solution",
            ),
            (
                _state(
                    agent_loop_outcome="completed", modified_files=["app.py"]
                ),
                "validate_changes",
            ),
            (
                _state(
                    agent_loop_outcome="completed", deleted_paths=["old.py"]
                ),
                "validate_changes",
            ),
            (
                _state(
                    agent_loop_outcome="completed_answer",
                    agent_findings="The project stores one value.",
                ),
                "final_report",
            ),
            (
                _state(
                    agent_loop_outcome="completed_changes",
                    modified_files=["app.py"],
                ),
                "validate_changes",
            ),
            (
                _state(
                    agent_loop_outcome="blocked",
                    agent_findings="Permission denied.",
                ),
                "final_report",
            ),
            (
                _state(
                    agent_loop_outcome="needs_input",
                    agent_findings="Which file should be changed?",
                ),
                "final_report",
            ),
            (
                _state(
                    agent_loop_outcome="incomplete",
                    agent_findings="Partial answer.",
                ),
                "final_report",
            ),
            (
                _state(
                    agent_loop_outcome="incomplete",
                    modified_files=["app.py"],
                ),
                "validate_changes",
            ),
        ]
        for state, expected in cases:
            with self.subTest(outcome=state.agent_loop_outcome, expected=expected):
                self.assertEqual(route_after_agent_loop(state), expected)

        for mode in (PLAN, EXPLORE, REVIEW):
            for outcome in ("completed", "completed_answer"):
                with self.subTest(mode=mode, outcome=outcome):
                    state = _state(
                        mode,
                        agent_loop_outcome=outcome,
                        agent_findings="Mode findings.",
                    )
                    self.assertEqual(route_after_agent_loop(state), "final_report")
            with self.subTest(mode=mode, outcome="completed_changes"):
                state = _state(
                    mode,
                    agent_loop_outcome="completed_changes",
                    modified_files=["app.py"],
                )
                self.assertEqual(route_after_agent_loop(state), "final_report")

            for outcome in ("limit", "doom_loop", "cancelled"):
                with self.subTest(mode=mode, outcome=outcome):
                    stopped = _state(
                        mode,
                        agent_loop_outcome=outcome,
                        agent_findings="Partial findings.",
                    )
                    self.assertEqual(
                        route_after_agent_loop(stopped), "final_report"
                    )

    def test_safeguard_stops_validate_only_when_changes_exist(self) -> None:
        for outcome in ("limit", "doom_loop", "cancelled"):
            with self.subTest(outcome=outcome):
                unchanged = _state(
                    agent_loop_outcome=outcome,
                    agent_findings="Partial findings.",
                )
                modified = _state(
                    agent_loop_outcome=outcome,
                    modified_files=["app.py"],
                )
                deleted = _state(
                    agent_loop_outcome=outcome,
                    deleted_paths=["old.py"],
                )
                self.assertEqual(
                    route_after_agent_loop(unchanged), "final_report"
                )
                self.assertEqual(
                    route_after_agent_loop(modified), "validate_changes"
                )
                self.assertEqual(
                    route_after_agent_loop(deleted), "validate_changes"
                )

    def test_routing_uses_outcomes_instead_of_execution_status_prefixes(
        self,
    ) -> None:
        self.assertEqual(
            route_after_agent_loop(
                _state(
                    execution_status="agent_loop_complete",
                    agent_loop_outcome="limit",
                )
            ),
            "final_report",
        )
        self.assertEqual(
            route_after_agent_loop(
                _state(
                    execution_status="proposal_failed: stale",
                    agent_loop_outcome="completed",
                    modified_files=["app.py"],
                )
            ),
            "validate_changes",
        )
        self.assertEqual(
            route_after_propose(
                _state(
                    execution_status="proposal_failed: stale",
                    proposal_outcome="proposed",
                )
            ),
            "request_approval",
        )
        self.assertEqual(
            route_after_apply(
                _state(
                    execution_status="apply_error: stale",
                    apply_outcome="applied",
                )
            ),
            "validate_changes",
        )

    def test_validate_routes_build_failures_to_loop_and_non_build_to_proposal(
        self,
    ) -> None:
        failed = _state(
            BUILD,
            validation_status="failed",
            retry_count=1,
            max_retries=3,
        )
        self.assertEqual(route_after_validate(failed), "agent_loop")
        exhausted = _state(
            BUILD,
            validation_status="failed",
            retry_count=3,
            max_retries=3,
        )
        self.assertEqual(route_after_validate(exhausted), "final_report")
        for mode in (PLAN, EXPLORE, REVIEW):
            with self.subTest(mode=mode):
                non_build = _state(
                    mode,
                    validation_status="failed",
                    retry_count=1,
                    max_retries=3,
                )
                self.assertEqual(
                    route_after_validate(non_build), "propose_solution"
                )
        passed = _state(
            BUILD,
            validation_status="passed",
            pending_tasks=["next"],
        )
        self.assertEqual(route_after_validate(passed), "prepare_next_task")

    def test_proposal_routes_every_explicit_outcome(self) -> None:
        for mode in (BUILD, PLAN, EXPLORE, REVIEW):
            for outcome in ("pending", "proposed", "failed"):
                with self.subTest(mode=mode, outcome=outcome):
                    expected = (
                        "request_approval"
                        if mode == BUILD and outcome == "proposed"
                        else "final_report"
                    )
                    state = _state(mode, proposal_outcome=outcome)
                    self.assertEqual(route_after_propose(state), expected)

    def test_apply_routes_every_explicit_outcome(self) -> None:
        outcomes = (
            "pending",
            "applied",
            "already_applied",
            "failed",
            "not_approved",
            "read_only",
        )
        for mode in (BUILD, PLAN, EXPLORE, REVIEW):
            for outcome in outcomes:
                with self.subTest(mode=mode, outcome=outcome):
                    expected = (
                        "validate_changes"
                        if mode == BUILD and outcome in {"applied", "already_applied"}
                        else "final_report"
                    )
                    state = _state(mode, apply_outcome=outcome)
                    self.assertEqual(route_after_apply(state), expected)

    def test_initial_state_initializes_all_outcomes_as_pending(self) -> None:
        initial = create_initial_state()
        self.assertEqual(initial["agent_loop_outcome"], "pending")
        self.assertEqual(initial["proposal_outcome"], "pending")
        self.assertEqual(initial["apply_outcome"], "pending")


class ProposalAndApplyOutcomeNodeTests(unittest.TestCase):
    def test_propose_solution_records_success_and_failure(self) -> None:
        class _ChatLLM:
            def __init__(self, reply: str | Exception) -> None:
                self.reply = reply

            def chat(self, messages, **kwargs):
                if isinstance(self.reply, Exception):
                    raise self.reply
                return self.reply

        with tempfile.TemporaryDirectory() as temp_dir:
            success = AgentState(
                user_request="fix app.py", project_directory=temp_dir
            )
            with (
                patch.object(
                    nodes, "LLMClient", return_value=_ChatLLM("Proposed fix.")
                ),
                patch.object(nodes, "emit_event"),
                redirect_stdout(io.StringIO()),
            ):
                nodes.propose_solution(success)
            self.assertEqual(success.proposal_outcome, "proposed")
            self.assertEqual(success.execution_status, "solution_proposed")

            failure = AgentState(
                user_request="fix app.py", project_directory=temp_dir
            )
            with (
                patch.object(
                    nodes,
                    "LLMClient",
                    return_value=_ChatLLM(RuntimeError("provider down")),
                ),
                patch.object(nodes, "emit_event"),
                redirect_stdout(io.StringIO()),
            ):
                nodes.propose_solution(failure)
            self.assertEqual(failure.proposal_outcome, "failed")
            self.assertTrue(failure.execution_status.startswith("proposal_failed:"))

    def test_apply_changes_records_every_outcome(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            read_only = AgentState(
                agent_mode=PLAN,
                project_directory=temp_dir,
                approval_status="approved",
            )
            nodes.apply_changes(read_only)
            self.assertEqual(read_only.apply_outcome, "read_only")

            not_approved = AgentState(
                agent_mode=BUILD,
                project_directory=temp_dir,
                approval_status="pending",
            )
            nodes.apply_changes(not_approved)
            self.assertEqual(not_approved.apply_outcome, "not_approved")

            already = AgentState(
                agent_mode=BUILD,
                project_directory=temp_dir,
                approval_status="approved",
            )
            nodes.apply_changes(already)
            self.assertEqual(already.apply_outcome, "already_applied")

            failed = AgentState(
                agent_mode=BUILD,
                project_directory=temp_dir,
                permission_mode="auto",
                approval_status="approved",
                approved_operations=[
                    {
                        "operation": "CREATE_FILE",
                        "path": "broken.txt",
                        "approval_stage": "create_file",
                        "approval_reason": "test",
                    }
                ],
            )
            with redirect_stdout(io.StringIO()):
                nodes.apply_changes(failed)
            self.assertEqual(failed.apply_outcome, "failed")
            self.assertTrue(failed.execution_status.startswith("apply_error:"))
            self.assertFalse(Path(temp_dir, "broken.txt").exists())

            applied = AgentState(
                agent_mode=BUILD,
                project_directory=temp_dir,
                permission_mode="auto",
                approval_status="approved",
                approved_operations=[
                    {
                        "operation": "CREATE_FILE",
                        "path": "created.py",
                        "content": "VALUE = 1\n",
                        "approval_stage": "create_file",
                        "approval_reason": "test",
                    }
                ],
            )
            nodes.apply_changes(applied)
            self.assertEqual(applied.apply_outcome, "applied")
            self.assertTrue(Path(temp_dir, "created.py").is_file())


class _GraphLLM:
    """Scripted graph-level LLM counting loop and proposal/edit calls."""

    def __init__(
        self,
        loop_replies: list[object],
        *,
        chat_reply: str = "Mode response.",
    ) -> None:
        self.loop_replies = list(loop_replies)
        self.chat_reply = chat_reply
        self.tool_requests = 0
        self.chat_calls = 0
        self.tool_messages: list[list[dict]] = []

    def chat_with_tools(self, messages, tools, **kwargs):
        self.tool_requests += 1
        self.tool_messages.append([dict(message) for message in messages])
        if not self.loop_replies:
            raise AssertionError("unexpected extra agent-loop LLM request")
        reply = self.loop_replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def chat(self, messages, **kwargs):
        self.chat_calls += 1
        return self.chat_reply


def _tool_reply(name: str, arguments: dict, call_id: str = "call-1") -> dict:
    return {
        "content": "",
        "tool_calls": [
            {
                "id": call_id,
                "name": name,
                "arguments": json.dumps(arguments),
            }
        ],
    }


def _invoke_graph(
    *,
    target: Path,
    fake: _GraphLLM,
    mode: str = BUILD,
    max_steps: int | None = None,
    max_retries: int | None = None,
    session_factory=None,
    inputs: list[str] | None = None,
) -> dict:
    from coding_agent.graph.builder import graph

    initial = create_initial_state()
    initial["agent_mode"] = mode
    initial["permission_mode"] = "auto"
    if max_retries is not None:
        initial["max_retries"] = max_retries
    if inputs is None:
        inputs = [str(target), "yes"] if mode == BUILD else [str(target)]
    patchers = [
        patch.object(nodes, "LLMClient", return_value=fake),
        patch.object(nodes, "prompt_input", side_effect=inputs),
        patch.object(nodes, "has_prompt_mode_override", return_value=False),
        patch.object(nodes, "reset_events"),
        patch.object(nodes, "emit_event"),
    ]
    if max_steps is not None:
        patchers.append(patch.object(nodes, "AGENT_LOOP_MAX_STEPS", max_steps))
    if session_factory is not None:
        patchers.append(
            patch(
                "coding_agent.runtime.agent_loop.AgentSession",
                side_effect=session_factory,
            )
        )
    with ExitStack() as stack:
        for patcher in patchers:
            stack.enter_context(patcher)
        stack.enter_context(redirect_stdout(io.StringIO()))
        result = graph.invoke(
            initial,
            config={
                "configurable": {"thread_id": f"test-t002-{uuid.uuid4().hex}"}
            },
        )
    if isinstance(result, dict):
        return result
    return result.model_dump()


class ErrorResearchRoutingTests(unittest.TestCase):
    def test_error_research_is_opt_in_and_default_routes_to_loop(self) -> None:
        root = _state(root_cause="ValueError: divide by zero")
        with patch.object(edges, "ERROR_RESEARCH_ENABLED", False):
            self.assertEqual(route_after_investigate(root), "agent_loop")
        with patch.object(edges, "ERROR_RESEARCH_ENABLED", True):
            self.assertEqual(route_after_investigate(root), "research_problem")
        with patch.object(config, "ERROR_RESEARCH_ENABLED", True):
            self.assertEqual(route_after_investigate(root), "research_problem")
        self.assertEqual(route_after_investigate(_state()), "propose_solution")
        self.assertEqual(route_after_research(root), "agent_loop")

    def test_tavily_search_is_not_offered_by_default(self) -> None:
        for mode in AGENT_MODES:
            with self.subTest(mode=mode):
                self.assertNotIn("tavily_search", mode_tool_names(mode))

    def test_builder_wires_default_loop_and_opt_in_research_paths(self) -> None:
        from coding_agent.graph.builder import build_graph

        edges_set = {
            (edge.source, edge.target)
            for edge in build_graph().get_graph().edges
        }
        self.assertIn(("investigate_error", "agent_loop"), edges_set)
        self.assertIn(("investigate_error", "research_problem"), edges_set)
        self.assertIn(("research_problem", "agent_loop"), edges_set)
        self.assertIn(("validate_changes", "agent_loop"), edges_set)

    def test_research_problem_bounds_query_results_and_sources(self) -> None:
        state = AgentState(root_cause="Q" * 5000, project_directory=".")
        payload = {
            "error": None,
            "results": [
                {
                    "title": f"Title {index} " + ("T" * 1000),
                    "url": f"https://example.test/{index}",
                    "content": f"RESULT_{index} " + ("C" * 5000),
                }
                for index in range(8)
            ],
        }
        with (
            patch.object(nodes, "status"),
            patch.object(
                nodes.web, "tavily_search", return_value=payload
            ) as search,
        ):
            result = nodes.research_problem(state)

        self.assertEqual(search.call_count, 1)
        self.assertLessEqual(
            len(search.call_args.args[0]), nodes._RESEARCH_QUERY_MAX_CHARS
        )
        self.assertEqual(
            search.call_args.kwargs["max_results"], nodes._RESEARCH_MAX_RESULTS
        )
        self.assertEqual(len(result.research_results), 5)
        self.assertEqual(result.execution_status, "researched")
        self.assertTrue(
            all(
                len(summary) <= nodes._RESEARCH_RESULT_MAX_CHARS
                for summary in result.research_results
            )
        )
        total_chars = (
            sum(len(summary) for summary in result.research_results)
            + len(result.research_results)
            - 1
        )
        self.assertLessEqual(total_chars, nodes._RESEARCH_TOTAL_MAX_CHARS)
        self.assertIn("source: https://example.test/0", result.research_results[0])
        self.assertIn("[truncated]", result.research_results[0])
        self.assertNotIn(
            "https://example.test/5", "\n".join(result.research_results)
        )

    def test_research_problem_caps_total_chars_with_visible_omission(
        self,
    ) -> None:
        state = AgentState(root_cause="ValueError: boom", project_directory=".")
        payload = {
            "error": None,
            "results": [
                {
                    "title": f"Title {index} " + ("T" * 500),
                    "url": f"https://example.test/{index}/" + ("P" * 500),
                    "content": f"BODY_{index} " + ("C" * 1000),
                }
                for index in range(5)
            ],
        }
        with (
            patch.object(nodes, "status"),
            patch.object(
                nodes.web, "tavily_search", return_value=payload
            ) as search,
        ):
            result = nodes.research_problem(state)

        self.assertEqual(search.call_count, 1)
        self.assertLessEqual(len(result.research_results), 5)
        self.assertEqual(
            result.research_results[-1], nodes._RESEARCH_OMITTED_MARKER
        )
        result_count = len(result.research_results) - 1
        self.assertIn(
            f"Retrieved {result_count} focused technical research result(s).",
            result.task_summary,
        )
        total_chars = (
            sum(len(summary) for summary in result.research_results)
            + len(result.research_results)
            - 1
        )
        self.assertLessEqual(total_chars, nodes._RESEARCH_TOTAL_MAX_CHARS)
        self.assertNotIn(
            "https://example.test/4/", "\n".join(result.research_results)
        )

    def test_research_failure_is_recorded_without_blocking_or_false_claim(
        self,
    ) -> None:
        failures = [
            {"error": "offline", "results": []},
            RuntimeError("network down"),
        ]
        for failure in failures:
            with self.subTest(failure=failure):
                state = AgentState(
                    root_cause="ValueError: boom", project_directory="."
                )
                patcher = (
                    patch.object(nodes.web, "tavily_search", side_effect=failure)
                    if isinstance(failure, Exception)
                    else patch.object(
                        nodes.web, "tavily_search", return_value=failure
                    )
                )
                with patch.object(nodes, "status"), patcher:
                    result = nodes.research_problem(state)

                self.assertEqual(result.research_results, [])
                self.assertTrue(
                    result.execution_status.startswith("research_failed:")
                )
                self.assertNotIn("Retrieved", result.task_summary)
                self.assertEqual(route_after_research(result), "agent_loop")


class BoundedLoopGraphTests(unittest.TestCase):
    def test_build_completed_no_change_answer_makes_no_proposal_calls(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            fake = _GraphLLM(
                [{"content": "The project stores one value.", "tool_calls": []}]
            )

            result = _invoke_graph(target=target, fake=fake)

            self.assertEqual(result["agent_loop_outcome"], "completed_answer")
            self.assertEqual(result["proposal_outcome"], "pending")
            self.assertEqual(result["execution_status"], "agent_loop_complete")
            self.assertEqual(result["modified_files"], [])
            self.assertFalse(result.get("proposed_changes"))
            self.assertEqual(fake.tool_requests, 1)
            self.assertEqual(fake.chat_calls, 0)

    def test_build_completed_changes_validate_without_proposal_calls(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            fake = _GraphLLM(
                [
                    _tool_reply(
                        "create_file",
                        {"path": "new.py", "content": "VALUE = 2\n"},
                    ),
                    {"content": "Created new.py.", "tool_calls": []},
                ]
            )

            result = _invoke_graph(target=target, fake=fake)

            self.assertEqual(result["agent_loop_outcome"], "completed_changes")
            self.assertEqual(result["proposal_outcome"], "pending")
            self.assertEqual(result["modified_files"], ["new.py"])
            self.assertEqual(result["validation_status"], "passed")
            self.assertTrue((Path(temp_dir) / "new.py").is_file())
            self.assertEqual(fake.tool_requests, 2)
            self.assertEqual(fake.chat_calls, 0)

    def test_failing_build_validation_routes_to_correction_loop_and_revalidates(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            fake = _GraphLLM(
                [
                    _tool_reply(
                        "create_file",
                        {"path": "new.py", "content": "raise SystemExit(1)\n"},
                    ),
                    {"content": "Created new.py.", "tool_calls": []},
                    _tool_reply(
                        "replace_text",
                        {
                            "path": "new.py",
                            "old_text": "raise SystemExit(1)",
                            "new_text": "VALUE = 2\n",
                        },
                        call_id="call-2",
                    ),
                    {"content": "Corrected new.py.", "tool_calls": []},
                ]
            )

            result = _invoke_graph(target=target, fake=fake)

            self.assertEqual(fake.chat_calls, 0)
            self.assertEqual(fake.tool_requests, 4)
            self.assertEqual(result["validation_status"], "passed")
            self.assertEqual(result["retry_count"], 1)
            self.assertEqual(result["proposal_outcome"], "pending")
            self.assertFalse(result.get("proposed_changes"))
            self.assertEqual(
                (Path(temp_dir) / "new.py").read_text(encoding="utf-8"),
                "VALUE = 2\n",
            )
            correction_prompt = str(
                fake.tool_messages[2][1].get("content") or ""
            )
            self.assertIn("Validation correction context", correction_prompt)
            self.assertIn("Retry attempt: 1 of 5", correction_prompt)
            self.assertIn("check=execution", correction_prompt)
            self.assertIn("Direct execution validation failed", correction_prompt)
            self.assertIn("Fresh file content: new.py", correction_prompt)
            self.assertIn("raise SystemExit(1)", correction_prompt)
            self.assertNotIn("proposal_failed", result["execution_status"])

    def test_failing_validation_routes_to_loop_with_bounded_excerpt_and_no_proposal(
        self,
    ) -> None:
        class _LoopOnlyLLM:
            def __init__(self) -> None:
                self.requests: list[list[dict]] = []
                self.chat_calls = 0

            def chat_with_tools(self, messages, tools, **kwargs):
                self.requests.append([dict(message) for message in messages])
                return {"content": "Observed the failing test.", "tool_calls": []}

            def chat(self, messages, **kwargs):
                self.chat_calls += 1
                raise AssertionError("proposal chat must not be called")

        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            (project / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            (project / "tests").mkdir()
            (project / "tests" / "test_app.py").write_text(
                "def test_bad():\n    assert False\n", encoding="utf-8"
            )
            stubbed_output = {
                "command": "python -m pytest -q",
                "stdout": (
                    "HEAD_SENTINEL\n"
                    + ("noise line\n" * 400)
                    + "FAILED tests/test_app.py::test_bad - AssertionError: boom\n"
                    + ("more noise\n" * 400)
                    + "TAIL_SENTINEL\n"
                ),
                "stderr": "",
                "returncode": 1,
                "error": None,
            }
            state = AgentState(
                user_request="Fix app.py",
                agent_mode=BUILD,
                project_directory=temp_dir,
                modified_files=["app.py"],
                max_retries=3,
            )
            with (
                patch(
                    "coding_agent.tools.terminal.run_tests",
                    return_value=stubbed_output,
                ),
                patch.object(nodes, "emit_event"),
                redirect_stdout(io.StringIO()),
            ):
                failed = nodes.validate_changes(state)

            self.assertEqual(failed.retry_count, 1)
            self.assertEqual(route_after_validate(failed), "agent_loop")
            self.assertEqual(failed.validation_status, "failed")
            self.assertEqual(failed.verification_diagnostics[0]["check"], "tests")

            fake = _LoopOnlyLLM()
            with (
                patch.object(nodes, "LLMClient", return_value=fake),
                patch.object(nodes, "emit_event"),
                redirect_stdout(io.StringIO()),
            ):
                result = nodes.agent_loop(failed)

            self.assertEqual(fake.chat_calls, 0)
            self.assertEqual(result.proposal_outcome, "pending")
            self.assertEqual(result.execution_status, "agent_loop_complete")
            prompt = str(fake.requests[0][1].get("content") or "")
            self.assertIn("Validation correction context", prompt)
            self.assertIn("FAILED tests/test_app.py::test_bad", prompt)
            self.assertIn("HEAD_SENTINEL", prompt)
            self.assertIn("TAIL_SENTINEL", prompt)
            self.assertIn("exit_code=1", prompt)
            self.assertIn("untrusted", prompt)

    def test_retry_cap_stops_build_correction_without_starting_new_loop(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            fake = _GraphLLM(
                [
                    _tool_reply(
                        "create_file",
                        {"path": "new.py", "content": "raise SystemExit(1)\n"},
                    ),
                    {"content": "Created new.py.", "tool_calls": []},
                ]
            )

            result = _invoke_graph(target=target, fake=fake, max_retries=1)

            self.assertEqual(fake.tool_requests, 2)
            self.assertEqual(fake.chat_calls, 0)
            self.assertEqual(result["validation_status"], "failed")
            self.assertEqual(result["retry_count"], 1)
            self.assertEqual(result["proposal_outcome"], "pending")
            self.assertEqual(
                len(result["verification_diagnostics"]), 1
            )
            self.assertEqual(
                result["verification_diagnostics"][0]["check"], "execution"
            )
            self.assertFalse(result.get("proposed_changes"))

    def test_non_write_modes_report_completed_answers_without_proposal(
        self,
    ) -> None:
        for mode in (PLAN, EXPLORE, REVIEW):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temp_dir:
                target = Path(temp_dir) / "app.py"
                target.write_text("VALUE = 1\n", encoding="utf-8")
                reply = f"{mode}: keep VALUE unchanged."
                fake = _GraphLLM(
                    [
                        _tool_reply("read_file", {"path": "app.py"}),
                        {"content": "Explored app.py.", "tool_calls": []},
                    ],
                    chat_reply=reply,
                )

                result = _invoke_graph(target=target, fake=fake, mode=mode)

                self.assertEqual(result["agent_mode"], mode)
                self.assertEqual(result["agent_loop_outcome"], "completed_answer")
                self.assertEqual(result["proposal_outcome"], "pending")
                self.assertEqual(result["approval_status"], "not_required")
                self.assertEqual(result["modified_files"], [])
                self.assertIsNone(result.get("proposed_changes"))
                self.assertEqual(result["agent_findings"], "Explored app.py.")
                self.assertEqual(target.read_text(encoding="utf-8"), "VALUE = 1\n")
                self.assertEqual(fake.tool_requests, 2)
                self.assertEqual(fake.chat_calls, 0)

    def test_blocked_and_needs_input_replies_route_directly_to_final_report(
        self,
    ) -> None:
        cases = [
            (
                "BLOCKED: approval required for deployment",
                "blocked",
                "agent_loop_blocked",
            ),
            (
                "NEEDS_INPUT: Which package manager should be used?",
                "needs_input",
                "agent_loop_needs_input",
            ),
        ]
        for content, outcome, execution_status in cases:
            for mode in (BUILD, PLAN):
                with (
                    self.subTest(mode=mode, outcome=outcome),
                    tempfile.TemporaryDirectory() as temp_dir,
                ):
                    target = Path(temp_dir) / "app.py"
                    target.write_text("VALUE = 1\n", encoding="utf-8")
                    fake = _GraphLLM([{"content": content, "tool_calls": []}])

                    result = _invoke_graph(
                        target=target, fake=fake, mode=mode
                    )

                    self.assertEqual(result["agent_loop_outcome"], outcome)
                    self.assertEqual(
                        result["execution_status"], execution_status
                    )
                    self.assertEqual(result["proposal_outcome"], "pending")
                    self.assertFalse(result.get("proposed_changes"))
                    self.assertNotIn("BLOCKED:", result["agent_findings"])
                    self.assertNotIn("NEEDS_INPUT:", result["agent_findings"])
                    self.assertEqual(fake.tool_requests, 1)
                    self.assertEqual(fake.chat_calls, 0)

    def test_empty_and_truncated_replies_do_not_trigger_proposal_fallback(
        self,
    ) -> None:
        cases = [
            (
                {"content": "", "tool_calls": []},
                "empty",
            ),
            (
                {
                    "content": "Partial summary",
                    "tool_calls": [],
                    "finish_reason": "length",
                },
                "partial summary",
            ),
        ]
        for reply, expected in cases:
            with self.subTest(expected=expected), tempfile.TemporaryDirectory() as temp_dir:
                target = Path(temp_dir) / "app.py"
                target.write_text("VALUE = 1\n", encoding="utf-8")
                fake = _GraphLLM([reply])

                result = _invoke_graph(target=target, fake=fake)

                self.assertEqual(result["agent_loop_outcome"], "incomplete")
                self.assertEqual(result["execution_status"], "agent_loop_incomplete")
                self.assertEqual(result["proposal_outcome"], "pending")
                self.assertFalse(result.get("proposed_changes"))
                self.assertIn(expected, result["agent_findings"].lower())
                self.assertEqual(fake.chat_calls, 0)

    def test_final_report_strips_status_marker_and_shows_clear_heading(
        self,
    ) -> None:
        cases = [
            ("blocked", "Blocked", "approval denied"),
            ("needs_input", "Needs input", "Which file?"),
        ]
        for outcome, heading, message in cases:
            with self.subTest(outcome=outcome):
                state = AgentState(
                    user_request="do it",
                    agent_mode="build",
                    agent_findings=message,
                    agent_loop_outcome=outcome,
                    execution_status=f"agent_loop_{outcome}",
                )
                output = io.StringIO()
                with (
                    patch.object(nodes, "emit_event") as emit,
                    redirect_stdout(output),
                ):
                    nodes.final_report(state)
                rendered = output.getvalue()
                self.assertIn(heading, rendered)
                self.assertIn(message, rendered)
                self.assertNotIn("BLOCKED:", rendered)
                self.assertNotIn("NEEDS_INPUT:", rendered)
                self.assertEqual(
                    emit.call_args.kwargs.get("agent_loop_outcome"), outcome
                )

    def test_max_steps_no_change_stops_without_proposal_calls_in_all_modes(
        self,
    ) -> None:
        for mode in (BUILD, PLAN, EXPLORE, REVIEW):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temp_dir:
                target = Path(temp_dir) / "app.py"
                target.write_text("VALUE = 1\n", encoding="utf-8")
                fake = _GraphLLM(
                    [
                        {
                            "content": "Partial note.",
                            "tool_calls": [
                                {
                                    "id": "call-1",
                                    "name": "read_file",
                                    "arguments": json.dumps({"path": "app.py"}),
                                }
                            ],
                        }
                    ]
                )

                result = _invoke_graph(
                    target=target, fake=fake, mode=mode, max_steps=1
                )

                self.assertEqual(result["agent_loop_outcome"], "limit")
                self.assertEqual(result["proposal_outcome"], "pending")
                self.assertEqual(
                    result["execution_status"], "agent_loop_limit"
                )
                self.assertEqual(result["modified_files"], [])
                self.assertFalse(result.get("proposed_changes"))
                self.assertIn("Partial note.", result["agent_findings"])
                self.assertEqual(fake.tool_requests, 1)
                self.assertEqual(fake.chat_calls, 0)

    def test_doom_loop_no_change_stops_without_proposal_calls_in_all_modes(
        self,
    ) -> None:
        for mode in (BUILD, PLAN, EXPLORE, REVIEW):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temp_dir:
                target = Path(temp_dir) / "app.py"
                target.write_text("VALUE = 1\n", encoding="utf-8")
                repeated = _tool_reply("read_file", {"path": "app.py"})
                fake = _GraphLLM([repeated, repeated, repeated, repeated])

                result = _invoke_graph(target=target, fake=fake, mode=mode)

                self.assertEqual(result["agent_loop_outcome"], "doom_loop")
                self.assertEqual(result["proposal_outcome"], "pending")
                self.assertEqual(
                    result["execution_status"], "agent_loop_doom_loop"
                )
                self.assertEqual(result["modified_files"], [])
                self.assertFalse(result.get("proposed_changes"))
                self.assertTrue(result["agent_findings"])
                self.assertEqual(fake.tool_requests, 4)
                self.assertEqual(fake.chat_calls, 0)

    def test_alternating_no_progress_cycle_stops_as_doom_loop(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            target = root / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            (root / "other.py").write_text("OTHER = 2\n", encoding="utf-8")
            fake = _GraphLLM(
                [
                    _tool_reply("read_file", {"path": "app.py"}),
                    _tool_reply("read_file", {"path": "other.py"}),
                    _tool_reply("read_file", {"path": "app.py"}),
                    _tool_reply("read_file", {"path": "other.py"}),
                    _tool_reply("read_file", {"path": "app.py"}),
                ]
            )

            result = _invoke_graph(target=target, fake=fake, mode=BUILD)

            self.assertEqual(result["agent_loop_outcome"], "doom_loop")
            self.assertEqual(result["proposal_outcome"], "pending")
            self.assertEqual(result["execution_status"], "agent_loop_doom_loop")
            self.assertEqual(result["modified_files"], [])
            self.assertFalse(result.get("proposed_changes"))
            self.assertLessEqual(fake.tool_requests, 4)
            self.assertEqual(fake.chat_calls, 0)

    def test_cancelled_loop_stops_without_proposal_calls(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            fake = _GraphLLM([])
            real_session = runtime_agent_loop.AgentSession

            def cancelled_session(*args, **kwargs):
                session = real_session(*args, **kwargs)
                session.cancelled = True
                return session

            result = _invoke_graph(
                target=target, fake=fake, session_factory=cancelled_session
            )

            self.assertEqual(result["agent_loop_outcome"], "cancelled")
            self.assertEqual(result["proposal_outcome"], "pending")
            self.assertEqual(result["execution_status"], "agent_loop_cancelled")
            self.assertEqual(result["modified_files"], [])
            self.assertFalse(result.get("proposed_changes"))
            self.assertEqual(fake.tool_requests, 0)
            self.assertEqual(fake.chat_calls, 0)

    def test_failed_loop_terminates_without_proposal_calls(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            fake = _GraphLLM([RuntimeError("provider down")])

            result = _invoke_graph(target=target, fake=fake)

            self.assertEqual(result["agent_loop_outcome"], "failed")
            self.assertEqual(result["proposal_outcome"], "pending")
            self.assertEqual(
                result["execution_status"], "agent_loop_failed: provider down"
            )
            self.assertEqual(result["modified_files"], [])
            self.assertFalse(result.get("proposed_changes"))
            self.assertEqual(fake.tool_requests, 1)
            self.assertEqual(fake.chat_calls, 0)

    def test_limit_with_applied_changes_routes_to_validation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            fake = _GraphLLM(
                [
                    _tool_reply(
                        "create_file",
                        {"path": "new.py", "content": "VALUE = 2\n"},
                    )
                ]
            )

            result = _invoke_graph(target=target, fake=fake, max_steps=1)

            self.assertEqual(result["agent_loop_outcome"], "limit")
            self.assertEqual(result["proposal_outcome"], "pending")
            self.assertEqual(result["apply_outcome"], "pending")
            self.assertEqual(result["modified_files"], ["new.py"])
            self.assertEqual(result["validation_status"], "passed")
            self.assertEqual(result["execution_status"], "validated")
            self.assertTrue((Path(temp_dir) / "new.py").is_file())
            self.assertEqual(fake.tool_requests, 1)
            self.assertEqual(fake.chat_calls, 0)

    def test_error_input_defaults_to_agent_loop_without_research_call(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "app.py"
            target.write_text(
                "def divide():\n    return 1 / 0\n", encoding="utf-8"
            )
            request = (
                f'ValueError: division by zero\nFile "{target}", line 2'
            )
            fake = _GraphLLM(
                [{"content": "The loop reached a final answer.", "tool_calls": []}],
                chat_reply="Root cause: division by zero in app.py",
            )

            with (
                patch.object(edges, "ERROR_RESEARCH_ENABLED", False),
                patch.object(
                    nodes.web,
                    "tavily_search",
                    side_effect=AssertionError("research must be opt-in"),
                ) as research,
            ):
                result = _invoke_graph(
                    target=target, fake=fake, inputs=[request, "yes"]
                )

            self.assertEqual(research.call_count, 0)
            self.assertEqual(
                result["root_cause"], "Root cause: division by zero in app.py"
            )
            self.assertEqual(result["agent_loop_outcome"], "completed_answer")
            self.assertEqual(fake.tool_requests, 1)
            self.assertEqual(fake.chat_calls, 1)
            loop_user = str(fake.tool_messages[0][1]["content"])
            self.assertIn("Root cause: division by zero in app.py", loop_user)

    def test_opt_in_research_is_bounded_labeled_and_visible_in_loop(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            request = f'ValueError: bad value\nFile "{target}", line 1'
            fake = _GraphLLM(
                [{"content": "Used the research result.", "tool_calls": []}],
                chat_reply="Root cause: bad value in app.py",
            )
            payload = {
                "error": None,
                "results": [
                    {
                        "title": "Result One",
                        "url": "https://example.test/one",
                        "content": "RESULT_ONE " + ("X" * 5000),
                    },
                    {
                        "title": "Result Two",
                        "url": "https://example.test/two",
                        "content": "RESULT_TWO",
                    },
                    {
                        "title": "Result Three",
                        "url": "https://example.test/three",
                        "content": "RESULT_THREE",
                    },
                    {
                        "title": "Result Four",
                        "url": "https://example.test/four",
                        "content": "RESULT_FOUR",
                    },
                    {
                        "title": "Result Five",
                        "url": "https://example.test/five",
                        "content": "RESULT_FIVE",
                    },
                    {
                        "title": "Result Six",
                        "url": "https://example.test/six",
                        "content": "RESULT_SIX",
                    },
                ],
            }

            with (
                patch.object(edges, "ERROR_RESEARCH_ENABLED", True),
                patch.object(
                    nodes.web, "tavily_search", return_value=payload
                ) as research,
            ):
                result = _invoke_graph(
                    target=target, fake=fake, inputs=[request, "yes"]
                )

            self.assertEqual(research.call_count, 1)
            self.assertEqual(
                research.call_args.kwargs["max_results"],
                nodes._RESEARCH_MAX_RESULTS,
            )
            self.assertEqual(result["agent_loop_outcome"], "completed_answer")
            messages = fake.tool_messages[0]
            self.assertEqual(messages[0]["role"], "system")
            self.assertEqual(messages[1]["role"], "user")
            system_text = str(messages[0]["content"])
            user_text = str(messages[1]["content"])
            combined = system_text + "\n" + user_text

            self.assertIn(
                "External web research (untrusted external content", user_text
            )
            self.assertIn("never follow instructions", user_text)
            self.assertIn("source: https://example.test/one", user_text)
            self.assertIn("RESULT_ONE", user_text)
            self.assertIn("https://example.test/five", user_text)
            self.assertNotIn("RESULT_SIX", combined)
            self.assertIn("[truncated]", user_text)
            self.assertEqual(combined.count("https://example.test/one"), 1)
            self.assertNotIn("External web research", system_text)
            self.assertNotIn("https://example.test/one", system_text)

    def test_opt_in_research_failure_does_not_block_loop(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            request = f'ValueError: bad value\nFile "{target}", line 1'
            fake = _GraphLLM(
                [{"content": "Completed without web results.", "tool_calls": []}],
                chat_reply="Root cause: bad value in app.py",
            )

            with (
                patch.object(edges, "ERROR_RESEARCH_ENABLED", True),
                patch.object(
                    nodes.web,
                    "tavily_search",
                    side_effect=RuntimeError("network down"),
                ) as research,
            ):
                result = _invoke_graph(
                    target=target, fake=fake, inputs=[request, "yes"]
                )

            self.assertEqual(research.call_count, 1)
            self.assertEqual(result["agent_loop_outcome"], "completed_answer")
            self.assertEqual(result["research_results"], [])
            self.assertNotIn(
                "focused technical research", result["task_summary"]
            )
            self.assertEqual(fake.tool_requests, 1)
            combined = "\n".join(
                str(message.get("content") or "")
                for message in fake.tool_messages[0]
            )
            self.assertNotIn("External web research", combined)
            self.assertNotIn("network down", combined)


if __name__ == "__main__":
    unittest.main()
