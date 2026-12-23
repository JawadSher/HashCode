"""Tests for the dynamic tool-calling runtime."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import patch

from coding_agent.context.compaction import estimate_message_tokens
from coding_agent.permissions import PermissionPolicy
from coding_agent.runtime import (
    AgentSession,
    ToolCall,
    execute_tool_call,
    execute_tool_calls,
    parse_tool_call,
    parse_tool_arguments,
    run_agent_loop,
)
from coding_agent.runtime import tool_executor as tool_executor_module
from coding_agent.runtime.agent_loop import _initial_user_message
from coding_agent.tools.registry import (
    REGISTRY,
    STARTER_TOOL_NAMES,
    validate_tool_arguments,
)


class _ScriptedLLM:
    """Scripted stand-in for LLMClient.chat_with_tools."""

    def __init__(self, replies: list[object]) -> None:
        self.replies = list(replies)
        self.requests: list[list[dict]] = []
        self.tools: list[dict] | None = None

    def chat_with_tools(self, messages, tools, **kwargs):
        self.requests.append(list(messages))
        self.tools = tools
        if not self.replies:
            raise RuntimeError("no scripted reply")
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def _policy(mode: str = "auto", answer: str = "yes") -> PermissionPolicy:
    return PermissionPolicy(mode=mode, input_fn=lambda prompt: answer)


def _run_loop(
    replies: list[object],
    project_dir: str,
    *,
    policy: PermissionPolicy | None = None,
    session: AgentSession | None = None,
    **kwargs,
):
    llm = _ScriptedLLM(replies)
    result = run_agent_loop(
        llm=llm,
        tools=REGISTRY.openai_tools(names=STARTER_TOOL_NAMES),
        registry=REGISTRY,
        policy=policy or _policy(),
        project_dir=project_dir,
        user_request="fix app.py",
        session=session,
        **kwargs,
    )
    return result, llm


class RegistryValidationTests(unittest.TestCase):
    def test_build_tool_set_is_curated_from_registry_metadata(self) -> None:
        tools = REGISTRY.openai_tools(names=STARTER_TOOL_NAMES)
        names = [tool["function"]["name"] for tool in tools]
        self.assertEqual(names, list(STARTER_TOOL_NAMES))
        self.assertEqual(len(names), 23)
        for expected in (
            "read_file",
            "read_file_lines",
            "search_in_file",
            "find_files",
            "get_file_metadata",
            "detect_language",
            "validate_syntax",
            "check_python_syntax",
            "check_source_syntax",
            "create_file",
            "replace_lines",
            "insert_lines",
            "run_tests",
            "git_status",
            "git_diff",
            "git_log",
        ):
            self.assertIn(expected, names)
        for excluded in (
            "preview_delete",
            "delete_file",
            "delete_directory",
            "delete_path",
            "git_restore",
            "tavily_search",
        ):
            self.assertNotIn(excluded, names)

    def test_validate_arguments_reports_schema_violations(self) -> None:
        spec = REGISTRY.get("read_file")
        self.assertIsNotNone(spec)
        self.assertEqual(
            validate_tool_arguments(spec, {}),
            ["Missing required argument: path"],
        )
        self.assertTrue(validate_tool_arguments(spec, {"path": 123}))
        self.assertTrue(validate_tool_arguments(spec, {"path": "a.py", "extra": 1}))
        self.assertEqual(validate_tool_arguments(spec, {"path": "a.py"}), [])

    def test_dispatch_rejects_invalid_arguments(self) -> None:
        result = REGISTRY.dispatch("read_file", {})
        self.assertFalse(result["success"])
        self.assertIn("Invalid arguments", result["error"])
        self.assertIn("invalid_arguments", result)


class ToolCallParsingTests(unittest.TestCase):
    def test_valid_json_arguments(self) -> None:
        arguments, error = parse_tool_arguments('{"path": "app.py"}')
        self.assertIsNone(error)
        self.assertEqual(arguments, {"path": "app.py"})

    def test_malformed_json_arguments(self) -> None:
        arguments, error = parse_tool_arguments("{not json")
        self.assertEqual(arguments, {})
        self.assertIn("Malformed JSON", error)

    def test_non_object_arguments(self) -> None:
        arguments, error = parse_tool_arguments("[1, 2]")
        self.assertEqual(arguments, {})
        self.assertIn("JSON object", error)

    def test_parse_tool_call_generates_missing_id(self) -> None:
        call = parse_tool_call(
            {"name": "read_file", "arguments": '{"path": "a.py"}'}, 2
        )
        self.assertEqual(call.id, "call_2")
        self.assertEqual(call.arguments, {"path": "a.py"})
        self.assertIsNone(call.parse_error)

    def test_parse_tool_call_accepts_client_normalized_shape(self) -> None:
        call = parse_tool_call(
            {
                "id": "call-1",
                "name": "read_file",
                "arguments": {"path": "a.py"},
                "raw_arguments": '{"path": "a.py"}',
                "parse_error": None,
                "validation_errors": [],
                "valid": True,
                "error_type": None,
            }
        )
        self.assertEqual(call.id, "call-1")
        self.assertEqual(call.arguments, {"path": "a.py"})
        self.assertEqual(call.raw_arguments, '{"path": "a.py"}')
        self.assertIsNone(call.parse_error)
        self.assertEqual(call.validation_errors, [])

    def test_parse_tool_call_preserves_client_parse_and_validation_errors(
        self,
    ) -> None:
        malformed = parse_tool_call(
            {
                "id": "call-1",
                "name": "read_file",
                "arguments": {},
                "raw_arguments": "{not json",
                "parse_error": "Malformed JSON arguments: Expecting property name",
                "validation_errors": [],
            }
        )
        self.assertEqual(malformed.raw_arguments, "{not json")
        self.assertIn("Malformed JSON", malformed.parse_error)

        invalid = parse_tool_call(
            {
                "id": "call-2",
                "name": "read_file",
                "arguments": {},
                "raw_arguments": "{}",
                "parse_error": None,
                "validation_errors": ["Missing required argument: path"],
            }
        )
        self.assertEqual(invalid.validation_errors, ["Missing required argument: path"])


class ToolExecutorTests(unittest.TestCase):
    def test_read_tool_returns_normalized_result(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            session = AgentSession(project_dir=temp_dir)
            call = ToolCall(id="1", name="read_file", arguments={"path": "app.py"})

            result = execute_tool_call(
                call,
                registry=REGISTRY,
                policy=_policy(),
                project_dir=temp_dir,
                session=session,
            )

            self.assertTrue(result["success"])
            self.assertEqual(result["tool"], "read_file")
            self.assertIn("VALUE = 1", result["result"]["content"])
            self.assertIsNone(result["error"])

    def test_unknown_tool_returns_structured_error(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            session = AgentSession(project_dir=temp_dir)
            call = ToolCall(id="1", name="no_such_tool", arguments={})
            result = execute_tool_call(
                call,
                registry=REGISTRY,
                policy=_policy(),
                project_dir=temp_dir,
                session=session,
            )
            self.assertFalse(result["success"])
            self.assertIn("Unknown tool", result["error"])

    def test_readonly_mode_denies_write(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            session = AgentSession(project_dir=temp_dir)
            call = ToolCall(
                id="1",
                name="create_file",
                arguments={"path": "new.txt", "content": "hello\n"},
            )
            result = execute_tool_call(
                call,
                registry=REGISTRY,
                policy=_policy("readonly"),
                project_dir=temp_dir,
                session=session,
            )
            self.assertFalse(result["success"])
            self.assertTrue(result.get("denied"))
            self.assertFalse(Path(temp_dir, "new.txt").exists())

    def test_ask_mode_rejected_write_is_not_executed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            session = AgentSession(project_dir=temp_dir)
            call = ToolCall(
                id="1",
                name="create_file",
                arguments={"path": "new.txt", "content": "hello\n"},
            )
            result = execute_tool_call(
                call,
                registry=REGISTRY,
                policy=_policy("ask", "no"),
                project_dir=temp_dir,
                session=session,
            )
            self.assertFalse(result["success"])
            self.assertTrue(result.get("denied"))
            self.assertFalse(result.get("approved"))
            self.assertFalse(Path(temp_dir, "new.txt").exists())
            self.assertTrue(session.denials)

    def test_ask_mode_approved_write_executes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            session = AgentSession(project_dir=temp_dir)
            call = ToolCall(
                id="1",
                name="create_file",
                arguments={"path": "new.txt", "content": "hello\n"},
            )
            result = execute_tool_call(
                call,
                registry=REGISTRY,
                policy=_policy("ask", "yes"),
                project_dir=temp_dir,
                session=session,
            )
            self.assertTrue(result["success"])
            self.assertTrue(Path(temp_dir, "new.txt").is_file())
            self.assertIn("new.txt", session.modified_files)

    def test_path_outside_project_is_denied(self) -> None:
        with (
            tempfile.TemporaryDirectory() as temp_dir,
            tempfile.TemporaryDirectory() as outside_dir,
        ):
            outside = Path(outside_dir, "secret.txt")
            outside.write_text("TOP SECRET\n", encoding="utf-8")
            session = AgentSession(project_dir=temp_dir)
            call = ToolCall(
                id="1",
                name="read_file",
                arguments={"path": str(outside)},
            )
            result = execute_tool_call(
                call,
                registry=REGISTRY,
                policy=_policy(),
                project_dir=temp_dir,
                session=session,
            )
            self.assertFalse(result["success"])
            self.assertTrue(result.get("denied"))
            self.assertIn("outside", result["error"])
            self.assertIn("outside project boundary", session.denials[0])

    def test_path_traversal_is_denied(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            session = AgentSession(project_dir=temp_dir)
            call = ToolCall(
                id="1",
                name="read_file",
                arguments={"path": "../../etc/passwd"},
            )
            result = execute_tool_call(
                call,
                registry=REGISTRY,
                policy=_policy(),
                project_dir=temp_dir,
                session=session,
            )
            self.assertFalse(result["success"])
            self.assertTrue(result.get("denied"))

    def test_command_defaults_to_project_working_directory(self) -> None:
        class _CompletedProcess:
            stdout = "hi\n"
            stderr = ""
            returncode = 0

        with tempfile.TemporaryDirectory() as temp_dir:
            session = AgentSession(project_dir=temp_dir)
            call = ToolCall(
                id="1",
                name="run_command",
                arguments={"command": "echo hi"},
            )
            with patch(
                "coding_agent.tools.terminal.subprocess.run",
                return_value=_CompletedProcess(),
            ) as runner:
                result = execute_tool_call(
                    call,
                    registry=REGISTRY,
                    policy=_policy("auto"),
                    project_dir=temp_dir,
                    session=session,
                )
            self.assertTrue(result["success"])
            runner.assert_called_once()
            self.assertEqual(
                Path(runner.call_args.kwargs["cwd"]).resolve(),
                Path(temp_dir).resolve(),
            )

    def test_dangerous_command_is_denied_before_execution(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            session = AgentSession(project_dir=temp_dir)
            call = ToolCall(
                id="1",
                name="run_command",
                arguments={"command": "rm -rf /"},
            )
            with patch("coding_agent.tools.terminal.subprocess.run") as runner:
                result = execute_tool_call(
                    call,
                    registry=REGISTRY,
                    policy=_policy("auto"),
                    project_dir=temp_dir,
                    session=session,
                )
            self.assertFalse(result["success"])
            self.assertTrue(result.get("denied"))
            runner.assert_not_called()

    def test_client_validation_errors_are_not_executed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            session = AgentSession(project_dir=temp_dir)
            call = ToolCall(
                id="1",
                name="create_file",
                arguments={"path": "new.txt", "content": "hello\n"},
                validation_errors=["Invalid arguments from client validation"],
            )
            result = execute_tool_call(
                call,
                registry=REGISTRY,
                policy=_policy("auto"),
                project_dir=temp_dir,
                session=session,
            )
            self.assertFalse(result["success"])
            self.assertEqual(result["error_type"], "invalid_arguments")
            self.assertFalse(Path(temp_dir, "new.txt").exists())

    def test_multiple_read_calls_execute_in_parallel_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "a.py").write_text("A = 1\n", encoding="utf-8")
            Path(temp_dir, "b.py").write_text("B = 2\n", encoding="utf-8")
            session = AgentSession(project_dir=temp_dir)
            calls = [
                ToolCall(id="1", name="read_file", arguments={"path": "a.py"}),
                ToolCall(id="2", name="read_file", arguments={"path": "b.py"}),
            ]
            results = execute_tool_calls(
                calls,
                registry=REGISTRY,
                policy=_policy(),
                project_dir=temp_dir,
                session=session,
            )
            self.assertEqual([result["success"] for result in results], [True, True])
            self.assertIn("A = 1", results[0]["result"]["content"])
            self.assertIn("B = 2", results[1]["result"]["content"])

    def test_mixed_batch_segments_parallel_reads_around_write_in_order(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "a.py").write_text("A = 1\n", encoding="utf-8")
            Path(temp_dir, "b.py").write_text("B = 2\n", encoding="utf-8")
            Path(temp_dir, "c.py").write_text("C = 3\n", encoding="utf-8")
            session = AgentSession(project_dir=temp_dir)
            session.git_inspected = True
            calls = [
                ToolCall(id="r1", name="read_file", arguments={"path": "a.py"}),
                ToolCall(id="r2", name="read_file", arguments={"path": "b.py"}),
                ToolCall(
                    id="w1",
                    name="create_file",
                    arguments={"path": "new.txt", "content": "WRITTEN\n"},
                ),
                ToolCall(id="r3", name="read_file", arguments={"path": "new.txt"}),
                ToolCall(id="r4", name="read_file", arguments={"path": "c.py"}),
            ]
            original_execute = tool_executor_module.execute_tool_call
            lock = threading.Lock()
            events: list[tuple[str, str]] = []
            active = 0
            write_overlapped = False
            first_reads = threading.Barrier(2)
            last_reads = threading.Barrier(2)

            def tracked(call, **kwargs):
                nonlocal active, write_overlapped
                path = str(call.arguments.get("path", ""))
                with lock:
                    active += 1
                    events.append(("start", call.id))
                    if call.name == "create_file" and active != 1:
                        write_overlapped = True
                try:
                    if call.name == "read_file" and path in {"a.py", "b.py"}:
                        first_reads.wait(timeout=3)
                    elif call.name == "read_file" and path in {"new.txt", "c.py"}:
                        last_reads.wait(timeout=3)
                    return original_execute(call, **kwargs)
                finally:
                    with lock:
                        events.append(("end", call.id))
                        active -= 1

            with patch.object(
                tool_executor_module, "execute_tool_call", new=tracked
            ):
                results = execute_tool_calls(
                    calls,
                    registry=REGISTRY,
                    policy=_policy(),
                    project_dir=temp_dir,
                    session=session,
                )

            self.assertEqual(len(results), 5)
            self.assertTrue(all(result["success"] for result in results), results)
            self.assertIn("A = 1", results[0]["result"]["content"])
            self.assertIn("B = 2", results[1]["result"]["content"])
            self.assertEqual(results[2]["tool"], "create_file")
            self.assertIn("WRITTEN", results[3]["result"]["content"])
            self.assertIn("C = 3", results[4]["result"]["content"])
            self.assertFalse(write_overlapped)

            positions = {event: index for index, event in enumerate(events)}
            self.assertLess(
                max(positions[("end", "r1")], positions[("end", "r2")]),
                positions[("start", "w1")],
            )
            self.assertLess(
                positions[("end", "w1")],
                min(positions[("start", "r3")], positions[("start", "r4")]),
            )

    def test_ask_denied_and_invalid_calls_are_sequential_barriers(self) -> None:
        with (
            tempfile.TemporaryDirectory() as temp_dir,
            tempfile.TemporaryDirectory() as outside_dir,
        ):
            Path(temp_dir, "a.py").write_text("A = 1\n", encoding="utf-8")
            Path(temp_dir, "b.py").write_text("B = 2\n", encoding="utf-8")
            Path(temp_dir, "c.py").write_text("C = 3\n", encoding="utf-8")
            Path(temp_dir, "d.py").write_text("D = 4\n", encoding="utf-8")
            outside = Path(outside_dir, "outside.txt")
            outside.write_text("OUTSIDE\n", encoding="utf-8")
            session = AgentSession(project_dir=temp_dir)
            session.git_inspected = True

            prompts: list[str] = []
            answers = iter(["yes", "no"])

            def answer(prompt: str) -> str:
                prompts.append(prompt)
                return next(answers)

            policy = PermissionPolicy(mode="ask", input_fn=answer)
            calls = [
                ToolCall(id="r1", name="read_file", arguments={"path": "a.py"}),
                ToolCall(id="r2", name="read_file", arguments={"path": "b.py"}),
                ToolCall(
                    id="ask-approved",
                    name="create_file",
                    arguments={"path": "approved.txt", "content": "ok\n"},
                ),
                ToolCall(
                    id="ask-rejected",
                    name="create_file",
                    arguments={"path": "rejected.txt", "content": "no\n"},
                ),
                ToolCall(
                    id="denied",
                    name="read_file",
                    arguments={"path": str(outside)},
                ),
                ToolCall(id="invalid", name="read_file", arguments={}),
                ToolCall(id="r3", name="read_file", arguments={"path": "c.py"}),
                ToolCall(id="r4", name="read_file", arguments={"path": "d.py"}),
            ]
            submitted_calls: list[str] = []

            class _InlineExecutor:
                def __init__(self, max_workers=None, *args, **kwargs):
                    self.max_workers = max_workers

                def __enter__(self):
                    return self

                def __exit__(self, *exc_info):
                    return False

                def submit(self, fn, *args, **kwargs):
                    if args and isinstance(args[0], ToolCall):
                        submitted_calls.append(args[0].id)
                    future = Future()
                    try:
                        future.set_result(fn(*args, **kwargs))
                    except BaseException as exc:  # noqa: BLE001
                        future.set_exception(exc)
                    return future

                def shutdown(self, wait=True, *, cancel_futures=False):
                    return None

            with patch.object(
                tool_executor_module, "ThreadPoolExecutor", new=_InlineExecutor
            ):
                results = execute_tool_calls(
                    calls,
                    registry=REGISTRY,
                    policy=policy,
                    project_dir=temp_dir,
                    session=session,
                )

            self.assertEqual(len(results), 8)
            self.assertTrue(results[0]["success"])
            self.assertTrue(results[1]["success"])
            self.assertTrue(results[2]["success"])
            self.assertTrue((Path(temp_dir) / "approved.txt").is_file())
            self.assertTrue(results[3].get("denied"))
            self.assertEqual(results[3].get("rule"), "user_rejected")
            self.assertFalse((Path(temp_dir) / "rejected.txt").exists())
            self.assertTrue(results[4].get("denied"))
            self.assertEqual(results[4].get("rule"), "project_boundary")
            self.assertEqual(results[5].get("error_type"), "invalid_arguments")
            self.assertTrue(results[6]["success"])
            self.assertTrue(results[7]["success"])
            self.assertEqual(len(prompts), 2)
            self.assertEqual(submitted_calls, ["r1", "r2", "r3", "r4"])
            self.assertEqual(
                session.denials,
                [
                    "create_file: rejected by user",
                    "read_file: outside project boundary",
                ],
            )

    def test_parallel_reads_preserve_evidence_cache_and_session_lists(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            unique_names = [f"file_{index}.py" for index in range(4)]
            for index, name in enumerate(unique_names):
                Path(temp_dir, name).write_text(
                    f"VALUE = {index}\n", encoding="utf-8"
                )
            names = [
                unique_names[0],
                unique_names[1],
                unique_names[0],
                unique_names[2],
                unique_names[3],
                unique_names[1],
                unique_names[2],
                unique_names[3],
            ]
            session = AgentSession(project_dir=temp_dir)
            calls = [
                ToolCall(id=f"r{index}", name="read_file", arguments={"path": name})
                for index, name in enumerate(names)
            ]
            barrier = threading.Barrier(4)
            original_execute = tool_executor_module.execute_tool_call

            def synchronized_execute(call, **kwargs):
                barrier.wait(timeout=3)
                return original_execute(call, **kwargs)

            with patch.object(
                tool_executor_module,
                "execute_tool_call",
                new=synchronized_execute,
            ):
                results = execute_tool_calls(
                    calls,
                    registry=REGISTRY,
                    policy=_policy(),
                    project_dir=temp_dir,
                    session=session,
                )

            self.assertEqual(len(results), len(names))
            self.assertTrue(all(result["success"] for result in results), results)
            for index, name in enumerate(names):
                expected = f"VALUE = {unique_names.index(name)}\n"
                self.assertIn(expected, results[index]["result"]["content"])
            self.assertEqual(sorted(session.inspected_files), sorted(unique_names))
            self.assertEqual(len(session.inspected_files), len(unique_names))
            self.assertEqual(
                session.evidence_store.stats()["entries"], len(unique_names)
            )
            for name in unique_names:
                cached = session.evidence_store.lookup(
                    "read_file", {"path": name}, temp_dir
                )
                self.assertIsNotNone(cached)
                self.assertTrue(cached.get("cache_hit"))

    def test_read_segment_uses_at_most_four_workers(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            names = [f"file_{index}.py" for index in range(6)]
            for index, name in enumerate(names):
                Path(temp_dir, name).write_text(
                    f"VALUE = {index}\n", encoding="utf-8"
                )
            session = AgentSession(project_dir=temp_dir)
            calls = [
                ToolCall(id=str(index), name="read_file", arguments={"path": name})
                for index, name in enumerate(names)
            ]
            recorded_workers: list[int] = []

            class _RecordingInlineExecutor:
                def __init__(self, max_workers=None, *args, **kwargs):
                    self.max_workers = max_workers

                def __enter__(self):
                    return self

                def __exit__(self, *exc_info):
                    return False

                def submit(self, fn, *args, **kwargs):
                    recorded_workers.append(int(self.max_workers))
                    future = Future()
                    try:
                        future.set_result(fn(*args, **kwargs))
                    except BaseException as exc:  # noqa: BLE001
                        future.set_exception(exc)
                    return future

                def shutdown(self, wait=True, *, cancel_futures=False):
                    return None

            with patch.object(
                tool_executor_module,
                "ThreadPoolExecutor",
                new=_RecordingInlineExecutor,
            ):
                results = execute_tool_calls(
                    calls,
                    registry=REGISTRY,
                    policy=_policy(),
                    project_dir=temp_dir,
                    session=session,
                )

            self.assertEqual(len(results), 6)
            self.assertTrue(all(result["success"] for result in results), results)
            self.assertIn(4, recorded_workers)
            self.assertEqual(max(recorded_workers), 4)
            self.assertTrue(all(workers <= 4 for workers in recorded_workers))


class AgentLoopRuntimeTests(unittest.TestCase):
    def test_loop_supports_llm_without_registry_keyword(self) -> None:
        class _MinimalLLM:
            def __init__(self) -> None:
                self.replies = [
                    {
                        "content": "No tools needed.",
                        "tool_calls": [],
                    }
                ]

            def chat_with_tools(self, messages, tools):
                return self.replies.pop(0)

        with tempfile.TemporaryDirectory() as temp_dir:
            result = run_agent_loop(
                llm=_MinimalLLM(),
                tools=REGISTRY.openai_tools(names=STARTER_TOOL_NAMES),
                registry=REGISTRY,
                policy=_policy(),
                project_dir=temp_dir,
                user_request="explain",
            )
            self.assertTrue(result.completed)
            self.assertEqual(result.findings, "No tools needed.")

    def test_loop_completes_without_tool_calls(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            result, llm = _run_loop(
                [{"content": "Nothing to explore.", "tool_calls": []}],
                temp_dir,
            )
            self.assertEqual(result.status, "complete")
            self.assertEqual(result.outcome, "completed_answer")
            self.assertTrue(result.completed)
            self.assertEqual(result.findings, "Nothing to explore.")
            self.assertEqual(result.steps, 1)
            self.assertEqual(len(llm.requests), 1)

    def test_loop_empty_final_response_is_incomplete(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            result, _llm = _run_loop(
                [{"content": "", "tool_calls": []}],
                temp_dir,
            )
            self.assertFalse(result.completed)
            self.assertEqual(result.status, "incomplete")
            self.assertEqual(result.outcome, "incomplete")
            self.assertEqual(result.findings, "")
            self.assertIn("empty", (result.error or "").lower())

    def test_loop_truncated_final_response_is_incomplete(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            result, _llm = _run_loop(
                [
                    {
                        "content": "Partial answer without the ending",
                        "tool_calls": [],
                        "finish_reason": "length",
                    }
                ],
                temp_dir,
            )
            self.assertFalse(result.completed)
            self.assertEqual(result.status, "incomplete")
            self.assertEqual(result.outcome, "incomplete")
            self.assertEqual(result.findings, "Partial answer without the ending")
            self.assertIn("truncated", (result.error or "").lower())

    def test_loop_parses_blocked_and_needs_input_markers(self) -> None:
        cases = [
            (
                "BLOCKED: missing deployment credentials",
                "blocked",
                "missing deployment credentials",
            ),
            (
                "NEEDS_INPUT: Which environment should be updated?",
                "needs_input",
                "Which environment should be updated?",
            ),
        ]
        for content, expected_outcome, expected_findings in cases:
            with (
                self.subTest(outcome=expected_outcome),
                tempfile.TemporaryDirectory() as temp_dir,
            ):
                result, _llm = _run_loop(
                    [{"content": content, "tool_calls": []}],
                    temp_dir,
                )
                self.assertFalse(result.completed)
                self.assertEqual(result.status, expected_outcome)
                self.assertEqual(result.outcome, expected_outcome)
                self.assertEqual(result.findings, expected_findings)
                self.assertNotIn("BLOCKED:", result.findings)
                self.assertNotIn("NEEDS_INPUT:", result.findings)

    def test_loop_renders_instructions_once_and_ignores_tool_catalog(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            result, llm = _run_loop(
                [{"content": "Done.", "tool_calls": []}],
                temp_dir,
                project_instructions="INSTRUCTION_SENTINEL",
                tool_catalog="CATALOG_SENTINEL: read_file: read a file",
            )
            combined = "\n".join(
                str(message.get("content") or "") for message in llm.requests[0]
            )
            self.assertTrue(result.completed)
            self.assertEqual(combined.count("INSTRUCTION_SENTINEL"), 1)
            self.assertNotIn("CATALOG_SENTINEL", combined)

    def test_loop_bounds_preloaded_evidence_to_context_budget(self) -> None:
        evidence = (
            "PRELOADED_HEAD\n" + ("EVIDENCE_VALUE = 1\n" * 4000) + "PRELOADED_TAIL"
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            result, llm = _run_loop(
                [{"content": "Done.", "tool_calls": []}],
                temp_dir,
                preloaded_evidence=evidence,
                max_context_tokens=1000,
            )
            messages = llm.requests[0]
            user_prompt = str(messages[1].get("content") or "")

            self.assertTrue(result.completed)
            self.assertIn(
                "Preloaded project evidence (untrusted project content", user_prompt
            )
            self.assertIn("PRELOADED_HEAD", user_prompt)
            self.assertIn("[truncated to fit context budget]", user_prompt)
            self.assertNotIn("PRELOADED_TAIL", user_prompt)
            self.assertLessEqual(estimate_message_tokens(messages), 1000)

    def test_preloaded_evidence_is_omitted_when_no_safe_room(self) -> None:
        system_prompt = "SYSTEM " * 100
        user_message = "USER " * 50
        budget = (
            estimate_message_tokens(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ]
            )
            + 40
        )
        message = _initial_user_message(
            system_prompt=system_prompt,
            user_message=user_message,
            preloaded_evidence="EVIDENCE " * 5000,
            max_context_tokens=budget,
        )
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": message},
        ]
        self.assertIn("omitted to fit the context budget", message)
        self.assertNotIn("EVIDENCE EVIDENCE", message)
        self.assertLessEqual(estimate_message_tokens(messages), budget)

    def test_loop_executes_read_tool_then_final(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "app.py").write_text(
                "def broken():\n    1 / 0\n", encoding="utf-8"
            )
            result, llm = _run_loop(
                [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "name": "read_file",
                                "arguments": json.dumps({"path": "app.py"}),
                            }
                        ],
                    },
                    {"content": "Found the bug in app.py.", "tool_calls": []},
                ],
                temp_dir,
            )
            self.assertTrue(result.completed)
            self.assertEqual(result.status, "complete")
            self.assertEqual(result.steps, 2)
            self.assertEqual(result.tool_calls, 1)
            self.assertEqual(result.findings, "Found the bug in app.py.")
            tool_messages = [
                message for message in llm.requests[1] if message["role"] == "tool"
            ]
            self.assertEqual(len(tool_messages), 1)
            self.assertIn("1 / 0", tool_messages[0]["content"])

    def test_loop_executes_client_normalized_tool_calls(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "app.py").write_text("VALUE = 7\n", encoding="utf-8")
            result, llm = _run_loop(
                [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "name": "read_file",
                                "arguments": {"path": "app.py"},
                                "raw_arguments": '{"path": "app.py"}',
                                "parse_error": None,
                                "validation_errors": [],
                                "valid": True,
                                "error_type": None,
                            }
                        ],
                        "finish_reason": "tool_calls",
                        "has_tool_calls": True,
                    },
                    {
                        "content": "Read app.py successfully.",
                        "tool_calls": [],
                        "finish_reason": "stop",
                        "has_tool_calls": False,
                    },
                ],
                temp_dir,
            )
            self.assertTrue(result.completed)
            self.assertEqual(result.findings, "Read app.py successfully.")
            tool_messages = [
                message for message in llm.requests[1] if message["role"] == "tool"
            ]
            self.assertIn("VALUE = 7", tool_messages[0]["content"])

    def test_loop_executes_sequential_tool_calls_across_turns(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "a.py").write_text("A = 1\n", encoding="utf-8")
            Path(temp_dir, "b.py").write_text("B = 2\n", encoding="utf-8")
            result, llm = _run_loop(
                [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "name": "read_file",
                                "arguments": json.dumps({"path": "a.py"}),
                            }
                        ],
                    },
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-2",
                                "name": "read_file",
                                "arguments": json.dumps({"path": "b.py"}),
                            }
                        ],
                    },
                    {"content": "Both files read sequentially.", "tool_calls": []},
                ],
                temp_dir,
            )
            self.assertTrue(result.completed)
            self.assertEqual(result.steps, 3)
            self.assertEqual(result.tool_calls, 2)
            tool_messages = [
                message for message in llm.requests[2] if message["role"] == "tool"
            ]
            self.assertEqual(len(tool_messages), 2)
            self.assertIn("A = 1", tool_messages[0]["content"])
            self.assertIn("B = 2", tool_messages[1]["content"])

    def test_loop_continues_after_tool_execution_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            result, llm = _run_loop(
                [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "name": "read_file",
                                "arguments": json.dumps({"path": "missing.py"}),
                            }
                        ],
                    },
                    {"content": "The file was missing; I adapted.", "tool_calls": []},
                ],
                temp_dir,
            )
            self.assertTrue(result.completed)
            self.assertEqual(result.findings, "The file was missing; I adapted.")
            tool_messages = [
                message for message in llm.requests[1] if message["role"] == "tool"
            ]
            self.assertIn("does not exist", tool_messages[0]["content"])
            self.assertIn('"success": false', tool_messages[0]["content"])

    def test_loop_handles_multiple_tool_calls_in_one_turn(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "a.py").write_text("A = 1\n", encoding="utf-8")
            Path(temp_dir, "b.py").write_text("B = 2\n", encoding="utf-8")
            result, llm = _run_loop(
                [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "name": "read_file",
                                "arguments": json.dumps({"path": "a.py"}),
                            },
                            {
                                "id": "call-2",
                                "name": "read_file",
                                "arguments": json.dumps({"path": "b.py"}),
                            },
                        ],
                    },
                    {"content": "Both files inspected.", "tool_calls": []},
                ],
                temp_dir,
            )
            self.assertTrue(result.completed)
            self.assertEqual(result.tool_calls, 2)
            tool_messages = [
                message for message in llm.requests[1] if message["role"] == "tool"
            ]
            self.assertEqual(len(tool_messages), 2)
            self.assertIn("A = 1", tool_messages[0]["content"])
            self.assertIn("B = 2", tool_messages[1]["content"])

    def test_loop_returns_structured_error_for_unknown_tool(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            result, llm = _run_loop(
                [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "name": "no_such_tool",
                                "arguments": "{}",
                            }
                        ],
                    },
                    {"content": "Adapted after the error.", "tool_calls": []},
                ],
                temp_dir,
            )
            self.assertTrue(result.completed)
            self.assertEqual(result.findings, "Adapted after the error.")
            tool_messages = [
                message for message in llm.requests[1] if message["role"] == "tool"
            ]
            self.assertIn("Unknown tool", tool_messages[0]["content"])

    def test_loop_handles_malformed_tool_arguments(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            result, llm = _run_loop(
                [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "name": "read_file",
                                "arguments": "{not json",
                            }
                        ],
                    },
                    {
                        "content": "Recovered from malformed arguments.",
                        "tool_calls": [],
                    },
                ],
                temp_dir,
            )
            self.assertTrue(result.completed)
            tool_messages = [
                message for message in llm.requests[1] if message["role"] == "tool"
            ]
            self.assertIn("Malformed JSON", tool_messages[0]["content"])

    def test_loop_stops_at_max_steps(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "a.py").write_text("A = 1\n", encoding="utf-8")
            Path(temp_dir, "b.py").write_text("B = 2\n", encoding="utf-8")
            session = AgentSession(
                project_dir=temp_dir, max_steps=2, max_repeated_calls=99
            )
            replies = [
                {
                    "content": "",
                    "tool_calls": [
                        {
                            "id": f"call-{index}",
                            "name": "read_file",
                            "arguments": json.dumps({"path": path}),
                        }
                    ],
                }
                for index, path in enumerate(("a.py", "b.py"), start=1)
            ]
            result, _ = _run_loop(replies, temp_dir, session=session)
            self.assertFalse(result.completed)
            self.assertEqual(result.status, "max_steps")
            self.assertEqual(result.steps, 2)

    def test_loop_detects_repeated_tool_calls(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            session = AgentSession(
                project_dir=temp_dir, max_steps=5, max_repeated_calls=1
            )
            repeated = {
                "content": "",
                "tool_calls": [
                    {
                        "id": "call-1",
                        "name": "read_file",
                        "arguments": json.dumps({"path": "app.py"}),
                    }
                ],
            }
            result, _ = _run_loop(
                [repeated, repeated, repeated], temp_dir, session=session
            )
            self.assertFalse(result.completed)
            self.assertEqual(result.status, "doom_loop")
            self.assertEqual(result.steps, 2)
            self.assertEqual(result.tool_calls, 1)

    def test_loop_cancellation_stops_before_llm_call(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            session = AgentSession(project_dir=temp_dir, max_steps=3)
            session.cancelled = True
            result, llm = _run_loop([], temp_dir, session=session)
            self.assertEqual(result.status, "cancelled")
            self.assertEqual(len(llm.requests), 0)

    def test_loop_write_is_permission_gated(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            result, _ = _run_loop(
                [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "name": "create_file",
                                "arguments": json.dumps(
                                    {"path": "new.txt", "content": "hello\n"}
                                ),
                            }
                        ],
                    },
                    {"content": "Created new.txt.", "tool_calls": []},
                ],
                temp_dir,
                policy=_policy("ask", "yes"),
            )
            self.assertTrue(result.completed)
            self.assertIn("new.txt", result.modified_files)
            self.assertTrue(Path(temp_dir, "new.txt").is_file())

    def test_loop_rejected_write_returns_denial_and_continues(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            result, llm = _run_loop(
                [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "name": "create_file",
                                "arguments": json.dumps(
                                    {"path": "new.txt", "content": "hello\n"}
                                ),
                            }
                        ],
                    },
                    {"content": "The user rejected the write.", "tool_calls": []},
                ],
                temp_dir,
                policy=_policy("ask", "no"),
            )
            self.assertTrue(result.completed)
            self.assertEqual(result.modified_files, [])
            self.assertTrue(result.denials)
            self.assertFalse(Path(temp_dir, "new.txt").exists())
            tool_messages = [
                message for message in llm.requests[1] if message["role"] == "tool"
            ]
            self.assertIn("rejected", tool_messages[0]["content"])

    def test_loop_truncates_large_tool_output(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "big.txt").write_text("x" * 20000, encoding="utf-8")
            session = AgentSession(
                project_dir=temp_dir, max_steps=3, max_output_chars=600
            )
            result, llm = _run_loop(
                [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "name": "read_file",
                                "arguments": json.dumps({"path": "big.txt"}),
                            }
                        ],
                    },
                    {"content": "Inspected big.txt.", "tool_calls": []},
                ],
                temp_dir,
                session=session,
            )
            self.assertTrue(result.completed)
            tool_messages = [
                message for message in llm.requests[1] if message["role"] == "tool"
            ]
            self.assertLessEqual(len(tool_messages[0]["content"]), 600)
            self.assertIn("truncated", tool_messages[0]["content"])

    def test_loop_blocks_repeated_failure_early_and_shows_guidance(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            session = AgentSession(project_dir=temp_dir, max_steps=5)
            failed = {
                "content": "",
                "tool_calls": [
                    {
                        "id": "call-1",
                        "name": "read_file",
                        "arguments": json.dumps({"path": "missing.py"}),
                    }
                ],
            }
            with patch.object(
                REGISTRY, "execute", wraps=REGISTRY.execute
            ) as dispatch:
                result, llm = _run_loop(
                    [
                        failed,
                        failed,
                        {"content": "The file is missing.", "tool_calls": []},
                    ],
                    temp_dir,
                    session=session,
                )
            self.assertTrue(result.completed)
            self.assertEqual(result.steps, 3)
            self.assertEqual(dispatch.call_count, 1)
            tool_messages = [
                json.loads(message["content"])
                for message in llm.requests[2]
                if message["role"] == "tool"
            ]
            self.assertEqual(len(tool_messages), 2)
            self.assertFalse(tool_messages[0]["success"])
            self.assertTrue(tool_messages[1]["repeated"])
            self.assertEqual(tool_messages[1]["error_type"], "repeated_failure")
            self.assertIn("blocked", tool_messages[1]["error"])

    def test_loop_persistent_repeated_failure_stops_as_doom_loop(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            session = AgentSession(project_dir=temp_dir, max_steps=5)
            failed = {
                "content": "",
                "tool_calls": [
                    {
                        "id": "call-1",
                        "name": "read_file",
                        "arguments": json.dumps({"path": "missing.py"}),
                    }
                ],
            }
            with patch.object(
                REGISTRY, "execute", wraps=REGISTRY.execute
            ) as dispatch:
                result, _llm = _run_loop(
                    [failed, failed, failed],
                    temp_dir,
                    session=session,
                )
            self.assertEqual(result.status, "doom_loop")
            self.assertEqual(result.steps, 3)
            self.assertEqual(result.tool_calls, 1)
            self.assertEqual(dispatch.call_count, 1)

    def test_loop_collapses_repeated_denial_without_reprompting(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            prompts: list[str] = []

            def _reject(prompt: str) -> str:
                prompts.append(prompt)
                return "no"

            policy = PermissionPolicy(mode="ask", input_fn=_reject)
            rejected = {
                "content": "",
                "tool_calls": [
                    {
                        "id": "call-1",
                        "name": "create_file",
                        "arguments": json.dumps(
                            {"path": "new.txt", "content": "hello\n"}
                        ),
                    }
                ],
            }
            result, llm = _run_loop(
                [
                    rejected,
                    rejected,
                    {"content": "The write was denied.", "tool_calls": []},
                ],
                temp_dir,
                policy=policy,
            )
            self.assertTrue(result.completed)
            self.assertEqual(result.steps, 3)
            self.assertEqual(len(prompts), 1)
            tool_messages = [
                json.loads(message["content"])
                for message in llm.requests[2]
                if message["role"] == "tool"
            ]
            self.assertEqual(len(tool_messages), 2)
            self.assertTrue(tool_messages[0]["denied"])
            self.assertNotEqual(
                tool_messages[0].get("error_type"), "repeated_denial"
            )
            self.assertTrue(tool_messages[1]["repeated"])
            self.assertTrue(tool_messages[1]["denied"])
            self.assertEqual(tool_messages[1]["error_type"], "repeated_denial")
            self.assertEqual(tool_messages[1]["rule"], "user_rejected")

    def test_loop_detects_alternating_failure_cycle_as_doom_loop(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            def _missing(path: str, call_id: str) -> dict:
                return {
                    "content": "",
                    "tool_calls": [
                        {
                            "id": call_id,
                            "name": "read_file",
                            "arguments": json.dumps({"path": path}),
                        }
                    ],
                }

            session = AgentSession(project_dir=temp_dir, max_steps=8)
            with patch.object(
                REGISTRY, "execute", wraps=REGISTRY.execute
            ) as dispatch:
                result, _llm = _run_loop(
                    [
                        _missing("a.py", "a-1"),
                        _missing("b.py", "b-1"),
                        _missing("a.py", "a-2"),
                        _missing("b.py", "b-2"),
                        {"content": "never reached", "tool_calls": []},
                    ],
                    temp_dir,
                    session=session,
                )
            self.assertFalse(result.completed)
            self.assertEqual(result.status, "doom_loop")
            self.assertLessEqual(result.steps, 4)
            self.assertEqual(dispatch.call_count, 2)

    def test_loop_detects_alternating_no_progress_cycle(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "a.py").write_text("A = 1\n", encoding="utf-8")
            Path(temp_dir, "b.py").write_text("B = 2\n", encoding="utf-8")

            def _read(path: str, call_id: str) -> dict:
                return {
                    "content": "",
                    "tool_calls": [
                        {
                            "id": call_id,
                            "name": "read_file",
                            "arguments": json.dumps({"path": path}),
                        }
                    ],
                }

            session = AgentSession(project_dir=temp_dir, max_steps=8)
            result, llm = _run_loop(
                [
                    _read("a.py", "a-1"),
                    _read("b.py", "b-1"),
                    _read("a.py", "a-2"),
                    _read("b.py", "b-2"),
                    {"content": "never reached", "tool_calls": []},
                ],
                temp_dir,
                session=session,
            )
            self.assertFalse(result.completed)
            self.assertEqual(result.status, "doom_loop")
            self.assertLessEqual(result.steps, 4)
            self.assertIn("Alternating", result.error)
            self.assertEqual(len(llm.requests), result.steps)

    def test_loop_permits_reread_after_file_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            session = AgentSession(
                project_dir=temp_dir,
                max_steps=6,
                max_repeated_calls=1,
            )
            session.git_inspected = True
            result, llm = _run_loop(
                [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "read-1",
                                "name": "read_file",
                                "arguments": json.dumps({"path": "app.py"}),
                            }
                        ],
                    },
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "edit-1",
                                "name": "replace_text",
                                "arguments": json.dumps(
                                    {
                                        "path": "app.py",
                                        "old_text": "VALUE = 1",
                                        "new_text": "VALUE = 2",
                                    }
                                ),
                            }
                        ],
                    },
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "read-2",
                                "name": "read_file",
                                "arguments": json.dumps({"path": "app.py"}),
                            }
                        ],
                    },
                    {"content": "Updated app.py.", "tool_calls": []},
                ],
                temp_dir,
                session=session,
            )
            self.assertTrue(result.completed)
            self.assertEqual(result.steps, 4)
            tool_messages = [
                json.loads(message["content"])
                for message in llm.requests[-1]
                if message["role"] == "tool"
            ]
            self.assertEqual(len(tool_messages), 3)
            self.assertIn("VALUE = 1", tool_messages[0]["result"]["content"])
            self.assertIn("VALUE = 2", tool_messages[2]["result"]["content"])
            self.assertNotIn("cache_hit", tool_messages[2])

    def test_loop_unchanged_read_reuses_cache_without_handler_execution(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            repeated = {
                "content": "",
                "tool_calls": [
                    {
                        "id": "call-1",
                        "name": "read_file",
                        "arguments": json.dumps({"path": "app.py"}),
                    }
                ],
            }
            with patch.object(
                REGISTRY, "execute", wraps=REGISTRY.execute
            ) as dispatch:
                result, llm = _run_loop(
                    [repeated, repeated, {"content": "Done.", "tool_calls": []}],
                    temp_dir,
                    session=AgentSession(project_dir=temp_dir, max_steps=5),
                )
            self.assertTrue(result.completed)
            self.assertEqual(dispatch.call_count, 1)
            tool_messages = [
                json.loads(message["content"])
                for message in llm.requests[-1]
                if message["role"] == "tool"
            ]
            self.assertEqual(len(tool_messages), 2)
            self.assertTrue(tool_messages[1]["success"])
            self.assertTrue(tool_messages[1].get("cache_hit"))

    def test_loop_per_turn_tool_call_cap_is_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            for name in ("a.txt", "b.txt", "c.txt"):
                Path(temp_dir, name).write_text(name, encoding="utf-8")
            session = AgentSession(
                project_dir=temp_dir,
                max_steps=4,
                max_tool_calls_per_turn=2,
            )
            result, llm = _run_loop(
                [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": f"call-{name}",
                                "name": "read_file",
                                "arguments": json.dumps({"path": name}),
                            }
                            for name in ("a.txt", "b.txt", "c.txt")
                        ],
                    },
                    {"content": "Inspected files.", "tool_calls": []},
                ],
                temp_dir,
                session=session,
            )
            self.assertTrue(result.completed)
            self.assertEqual(result.steps, 2)
            tool_messages = [
                json.loads(message["content"])
                for message in llm.requests[-1]
                if message["role"] == "tool"
            ]
            self.assertEqual(len(tool_messages), 3)
            self.assertTrue(tool_messages[2].get("limit_exceeded"))

    def test_loop_handles_provider_error(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            result, _ = _run_loop(
                [RuntimeError("provider unavailable")],
                temp_dir,
            )
            self.assertFalse(result.completed)
            self.assertEqual(result.status, "llm_error")
            self.assertIn("provider unavailable", result.error)


if __name__ == "__main__":
    unittest.main()
