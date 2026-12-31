"""TASK-004 tests for registry-backed LangChain tool adapters."""

from __future__ import annotations

import asyncio
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool

from coding_agent import tool_adapters
from coding_agent.agent_factory import AgentFactory
from coding_agent.model_config import AgentConfig, ModelSettings
from coding_agent.modes import mode_tool_names
from coding_agent.permissions import PermissionPolicy
from coding_agent.runtime import tool_executor as tool_executor_module
from coding_agent.runtime.session import AgentSession
from coding_agent.runtime.tool_executor import (
    ToolCall,
    ToolExecutionService,
    execute_tool_calls,
)
from coding_agent.tool_adapters import (
    ToolExecutionMiddleware,
    build_registry_tools,
    offered_registry_tool_names,
)
from coding_agent.tools.registry import (
    REGISTRY,
    ToolRegistry,
    ToolSpec,
)

_PATH_SCHEMA = {
    "type": "object",
    "properties": {"path": {"type": "string"}},
    "required": ["path"],
    "additionalProperties": False,
}


class _ScriptedChatModel(BaseChatModel):
    responses: list[Any]
    calls: int = 0
    bound_tools: list[str] = []
    seen_messages: list[list[Any]] = []

    @property
    def _llm_type(self) -> str:
        return "task004-fake"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "_ScriptedChatModel":
        self.bound_tools = [getattr(tool, "name", "") for tool in tools]
        return self

    def _generate(
        self,
        messages: Any,
        stop: Any = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.seen_messages.append(list(messages))
        self.calls += 1
        if not self.responses:
            raise RuntimeError("no scripted response")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, type) and issubclass(item, BaseException):
            raise item("raised by script")
        return ChatResult(generations=[ChatGeneration(message=item)])


def _config(mode: str = "build") -> AgentConfig:
    return AgentConfig(
        model=ModelSettings(
            provider="test-fake",
            model="fake-model",
            streaming=False,
            max_retries=0,
        ),
        agent_mode=mode,
    )


def _service(
    temp_dir: str,
    *,
    policy_mode: str = "auto",
    agent_mode: str = "build",
    answer: str = "yes",
    session: AgentSession | None = None,
    registry: ToolRegistry | None = None,
    timeout: float = 120,
    cancel_event: threading.Event | None = None,
) -> tuple[PermissionPolicy, AgentSession, ToolExecutionService]:
    policy = PermissionPolicy(
        mode=policy_mode,
        agent_mode=agent_mode,
        input_fn=lambda _prompt: answer,
    )
    active_session = session or AgentSession(
        project_dir=temp_dir, agent_mode=agent_mode
    )
    service = ToolExecutionService(
        registry=registry or REGISTRY,
        policy=policy,
        project_dir=temp_dir,
        session=active_session,
        timeout=timeout,
        cancel_event=cancel_event,
    )
    return policy, active_session, service


def _tool_call(name: str, args: dict[str, Any], call_id: str) -> dict[str, Any]:
    return {"name": name, "args": args, "id": call_id, "type": "tool_call"}


def _tool_messages(messages: list[Any]) -> list[ToolMessage]:
    return [message for message in messages if isinstance(message, ToolMessage)]


def _decode(message: ToolMessage) -> dict[str, Any]:
    parsed = json.loads(str(message.content))
    if not isinstance(parsed, dict):
        raise AssertionError("tool envelope must be a JSON object")
    return parsed


def _custom_read_registry(handler: Any) -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(
        ToolSpec(
            name="read_file",
            description="Read a file.",
            parameters=_PATH_SCHEMA,
            risk="read",
            permission="read",
            category="files",
            read_only=True,
            handler=handler,
        )
    )
    return registry


class ToolAdapterDefinitionTests(unittest.TestCase):
    def test_registry_schema_and_metadata_are_mapped_to_langchain_tools(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            session = AgentSession(project_dir=temp_dir)
            _policy, _session, service = _service(temp_dir, session=session)
            adapters = build_registry_tools(service, mode="plan")
            by_name = {adapter.name: adapter for adapter in adapters}

            read_spec = REGISTRY.get("read_file")
            assert read_spec is not None
            read_tool = by_name["read_file"]
            definition = convert_to_openai_tool(read_tool)
            self.assertEqual(definition["function"]["name"], "read_file")
            self.assertEqual(
                definition["function"]["parameters"], read_spec.parameters
            )
            self.assertEqual(
                definition["function"]["description"],
                f"[{read_spec.category}] {read_spec.description}",
            )
            self.assertIsNot(read_tool.args_schema, read_spec.parameters)
            self.assertEqual(read_tool.args_schema, read_spec.parameters)
            self.assertEqual(read_tool.metadata["hashcode_tool"], "read_file")
            self.assertEqual(read_tool.metadata["category"], read_spec.category)
            self.assertEqual(read_tool.metadata["permission"], read_spec.permission)
            self.assertEqual(read_tool.metadata["risk"], read_spec.risk)
            self.assertTrue(read_tool.metadata["read_only"])
            self.assertEqual(len(by_name), len(adapters))

    def test_only_mode_offered_registered_tools_are_exposed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            for mode in ("build", "plan", "explore", "review"):
                _policy, _session, service = _service(
                    temp_dir, agent_mode=mode
                )
                names = offered_registry_tool_names(service)
                self.assertEqual(names, mode_tool_names(mode))
                adapters = build_registry_tools(service)
                self.assertEqual(
                    [adapter.name for adapter in adapters],
                    list(mode_tool_names(mode)),
                )
                self.assertEqual(len(adapters), len(set(adapter.name for adapter in adapters)))

            _policy, _session, build_service = _service(
                temp_dir, agent_mode="build"
            )
            build_names = offered_registry_tool_names(build_service)
            self.assertNotIn("delete_file", build_names)
            self.assertNotIn("tavily_search", build_names)
            plan_names = offered_registry_tool_names(build_service, mode="plan")
            self.assertNotIn("create_file", plan_names)
            self.assertNotIn("run_command", plan_names)
            self.assertIn("read_file", plan_names)

            # Policy and session mode mismatch exposes only the intersection.
            session = AgentSession(project_dir=temp_dir, agent_mode="explore")
            policy = PermissionPolicy(mode="auto", agent_mode="build")
            mismatch = ToolExecutionService(
                registry=REGISTRY,
                policy=policy,
                project_dir=temp_dir,
                session=session,
            )
            self.assertEqual(
                offered_registry_tool_names(mismatch),
                mode_tool_names("explore"),
            )

    def test_factory_exposes_mode_tools_only_when_service_is_provided(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            for mode in ("build", "plan", "review"):
                _policy, _session, service = _service(
                    temp_dir, agent_mode=mode
                )
                fake = _ScriptedChatModel(
                    responses=[AIMessage(content="Direct answer.")]
                )
                result = AgentFactory(_config(mode)).run(
                    "hello",
                    model=fake,
                    execution_service=service,
                )
                self.assertTrue(result.completed)
                self.assertEqual(
                    fake.bound_tools, list(mode_tool_names(mode))
                )

            # Configured mode cannot be widened by a different service mode.
            _policy, _session, build_service = _service(
                temp_dir, agent_mode="build"
            )
            fake = _ScriptedChatModel(responses=[AIMessage(content="Plan only.")])
            result = AgentFactory(_config("plan")).run(
                "plan",
                model=fake,
                execution_service=build_service,
            )
            self.assertTrue(result.completed)
            self.assertEqual(fake.bound_tools, list(mode_tool_names("plan")))
            self.assertNotIn("create_file", fake.bound_tools)


class ToolAdapterExecutionTests(unittest.TestCase):
    def test_single_call_uses_registry_executor_and_preserves_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "a.py").write_text("A = 1\n", encoding="utf-8")
            _policy, session, service = _service(temp_dir)
            fake = _ScriptedChatModel(
                responses=[
                    AIMessage(
                        content="",
                        tool_calls=[
                            _tool_call("read_file", {"path": "a.py"}, "call-read-1")
                        ],
                    ),
                    AIMessage(content="Read a.py."),
                ]
            )

            result = AgentFactory(_config()).run(
                "read a.py",
                model=fake,
                execution_service=service,
            )

            self.assertTrue(result.completed)
            self.assertEqual(result.text, "Read a.py.")
            self.assertEqual(result.tool_calls, ["read_file"])
            messages = _tool_messages(result.messages)
            self.assertEqual(len(messages), 1)
            message = messages[0]
            self.assertEqual(message.tool_call_id, "call-read-1")
            self.assertEqual(message.name, "read_file")
            self.assertEqual(message.status, "success")
            envelope = _decode(message)
            self.assertTrue(envelope["success"])
            self.assertIn("A = 1", envelope["result"]["content"])
            self.assertIn("a.py", session.inspected_files)

    def test_adapter_direct_invocation_delegates_without_handler_shortcut(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "a.py").write_text("A = 1\n", encoding="utf-8")
            _policy, session, service = _service(temp_dir)
            tools = {
                tool.name: tool
                for tool in build_registry_tools(service, mode="plan")
            }
            read_tool = tools["read_file"]

            raw = read_tool.invoke({"path": "a.py"})
            envelope = json.loads(raw)
            self.assertTrue(envelope["success"])
            self.assertIn("A = 1", envelope["result"]["content"])

            correlated = read_tool.invoke(
                _tool_call("read_file", {"path": "a.py"}, "adapter-call-7")
            )
            self.assertIsInstance(correlated, ToolMessage)
            self.assertEqual(correlated.tool_call_id, "adapter-call-7")
            self.assertEqual(correlated.name, "read_file")
            self.assertEqual(correlated.status, "success")
            self.assertTrue(_decode(correlated)["success"])
            self.assertIn("a.py", session.inspected_files)

            # Malformed and schema-invalid input becomes structured errors.
            malformed = json.loads(read_tool.invoke("{not json"))
            self.assertFalse(malformed["success"])
            self.assertEqual(malformed["error_type"], "malformed_arguments")
            invalid = json.loads(read_tool.invoke({"path": 123}))
            self.assertFalse(invalid["success"])
            self.assertEqual(invalid["error_type"], "invalid_arguments")

    def test_multiple_and_duplicate_calls_preserve_order_and_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "a.py").write_text("A = 1\n", encoding="utf-8")
            Path(temp_dir, "b.py").write_text("B = 2\n", encoding="utf-8")
            _policy, _session, service = _service(temp_dir)
            fake = _ScriptedChatModel(
                responses=[
                    AIMessage(
                        content="",
                        tool_calls=[
                            _tool_call("read_file", {"path": "a.py"}, "r1"),
                            _tool_call("read_file", {"path": "b.py"}, "r2"),
                            _tool_call("read_file", {"path": "a.py"}, "r3"),
                            _tool_call("read_file", {"path": "a.py"}, "r4"),
                        ],
                    ),
                    AIMessage(content="Done."),
                ]
            )

            result = AgentFactory(_config()).run(
                "read files",
                model=fake,
                execution_service=service,
            )

            self.assertTrue(result.completed)
            messages = _tool_messages(result.messages)
            self.assertEqual(
                [message.tool_call_id for message in messages],
                ["r1", "r2", "r3", "r4"],
            )
            self.assertIn("A = 1", _decode(messages[0])["result"]["content"])
            self.assertIn("B = 2", _decode(messages[1])["result"]["content"])
            self.assertTrue(all(_decode(message)["success"] for message in messages))

    def test_middleware_handles_duplicate_call_ids_and_skips_answered_calls(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "a.py").write_text("A = 1\n", encoding="utf-8")
            Path(temp_dir, "b.py").write_text("B = 2\n", encoding="utf-8")
            calls: list[str] = []

            def handler(path: str, **kwargs: Any) -> dict[str, Any]:
                calls.append(path)
                return {"success": True, "content": f"{path}\n"}

            registry = _custom_read_registry(handler)
            _policy, _session, service = _service(temp_dir, registry=registry)
            middleware = ToolExecutionMiddleware(service)
            ai = AIMessage(
                content="",
                tool_calls=[
                    _tool_call("read_file", {"path": "a.py"}, "dup"),
                    _tool_call("read_file", {"path": "b.py"}, "dup"),
                ],
            )
            update = middleware.after_model({"messages": [ai]})
            self.assertIsNotNone(update)
            messages = update["messages"]
            self.assertEqual(len(messages), 2)
            self.assertEqual([m.tool_call_id for m in messages], ["dup", "dup"])
            self.assertEqual(sorted(calls), ["a.py", "b.py"])

            answered = middleware.after_model(
                {
                    "messages": [
                        ai,
                        ToolMessage(
                            content="{}", tool_call_id="dup", name="read_file"
                        ),
                    ]
                }
            )
            self.assertIsNone(answered)
            self.assertEqual(len(calls), 2)

    def test_async_agent_invocation_uses_the_same_ordered_batch_service(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "a.py").write_text("A = 1\n", encoding="utf-8")
            _policy, _session, service = _service(temp_dir)
            fake = _ScriptedChatModel(
                responses=[
                    AIMessage(
                        content="",
                        tool_calls=[
                            _tool_call("read_file", {"path": "a.py"}, "async-1"),
                            _tool_call(
                                "read_file", {"path": "missing.py"}, "async-2"
                            ),
                        ],
                    ),
                    AIMessage(content="Async done."),
                ]
            )
            agent = AgentFactory(_config()).build_agent(
                model=fake,
                execution_service=service,
            )
            state = asyncio.run(
                agent.ainvoke(
                    {"messages": [{"role": "user", "content": "read"}]}
                )
            )
            messages = _tool_messages(state["messages"])
            self.assertEqual(
                [message.tool_call_id for message in messages],
                ["async-1", "async-2"],
            )
            self.assertTrue(_decode(messages[0])["success"])
            self.assertFalse(_decode(messages[1])["success"])
            self.assertEqual(messages[1].status, "error")

    def test_middleware_enforces_per_turn_call_limit(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "a.py").write_text("A = 1\n", encoding="utf-8")
            executed: list[str] = []

            def handler(path: str, **kwargs: Any) -> dict[str, Any]:
                executed.append(path)
                return {"success": True, "content": "A = 1\n"}

            registry = _custom_read_registry(handler)
            session = AgentSession(project_dir=temp_dir, max_tool_calls_per_turn=1)
            _policy, _session, service = _service(
                temp_dir, session=session, registry=registry
            )
            middleware = ToolExecutionMiddleware(service)
            update = middleware.after_model(
                {
                    "messages": [
                        AIMessage(
                            content="",
                            tool_calls=[
                                _tool_call("read_file", {"path": "a.py"}, "c1"),
                                _tool_call("read_file", {"path": "a.py"}, "c2"),
                            ],
                        )
                    ]
                }
            )
            assert update is not None
            messages = update["messages"]
            self.assertEqual([m.tool_call_id for m in messages], ["c1", "c2"])
            self.assertTrue(_decode(messages[0])["success"])
            self.assertEqual(messages[0].status, "success")
            self.assertFalse(_decode(messages[1])["success"])
            self.assertTrue(_decode(messages[1])["limit_exceeded"])
            self.assertEqual(messages[1].status, "error")
            self.assertEqual(executed, ["a.py"])


class ToolAdapterValidationAndSafetyTests(unittest.TestCase):
    def test_invalid_schema_arguments_fail_safely_without_running_handler(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            calls: list[str] = []

            def handler(path: str, **kwargs: Any) -> dict[str, Any]:
                calls.append(path)
                return {"success": True, "content": "unexpected"}

            registry = _custom_read_registry(handler)
            _policy, _session, service = _service(temp_dir, registry=registry)
            fake = _ScriptedChatModel(
                responses=[
                    AIMessage(
                        content="",
                        tool_calls=[
                            _tool_call("read_file", {}, "missing"),
                            _tool_call("read_file", {"path": 123}, "wrong-type"),
                            _tool_call(
                                "read_file",
                                {"path": "a.py", "extra": "nope"},
                                "extra",
                            ),
                        ],
                    ),
                    AIMessage(content="Adapted."),
                ]
            )

            result = AgentFactory(_config()).run(
                "bad calls",
                model=fake,
                execution_service=service,
            )

            self.assertTrue(result.completed)
            messages = _tool_messages(result.messages)
            self.assertEqual(
                [m.tool_call_id for m in messages],
                ["missing", "wrong-type", "extra"],
            )
            for message in messages:
                envelope = _decode(message)
                self.assertFalse(envelope["success"])
                self.assertEqual(envelope["error_type"], "invalid_arguments")
                self.assertEqual(message.status, "error")
                self.assertIn("invalid_arguments", envelope)
            self.assertEqual(calls, [])

    def test_unknown_tool_fails_safely_and_is_model_visible(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            _policy, _session, service = _service(temp_dir)
            fake = _ScriptedChatModel(
                responses=[
                    AIMessage(
                        content="",
                        tool_calls=[_tool_call("not_a_tool", {}, "unknown-1")],
                    ),
                    AIMessage(content="Tool unavailable."),
                ]
            )

            result = AgentFactory(_config()).run(
                "use unknown",
                model=fake,
                execution_service=service,
            )

            self.assertTrue(result.completed)
            message = _tool_messages(result.messages)[0]
            self.assertEqual(message.tool_call_id, "unknown-1")
            self.assertEqual(message.name, "not_a_tool")
            self.assertEqual(message.status, "error")
            envelope = _decode(message)
            self.assertFalse(envelope["success"])
            self.assertEqual(envelope["error_type"], "unknown_tool")
            self.assertIn("Unknown tool", envelope["error"])

    def test_unoffered_mode_tool_is_denied_even_if_model_requests_it(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            _policy, _session, service = _service(
                temp_dir, agent_mode="plan"
            )
            fake = _ScriptedChatModel(
                responses=[
                    AIMessage(
                        content="",
                        tool_calls=[
                            _tool_call(
                                "create_file",
                                {"path": "new.txt", "content": "no\n"},
                                "write-1",
                            )
                        ],
                    ),
                    AIMessage(content="Blocked by plan mode."),
                ]
            )

            result = AgentFactory(_config("plan")).run(
                "write",
                model=fake,
                execution_service=service,
            )

            self.assertTrue(result.completed)
            self.assertNotIn("create_file", fake.bound_tools)
            message = _tool_messages(result.messages)[0]
            envelope = _decode(message)
            self.assertFalse(envelope["success"])
            self.assertTrue(envelope["denied"])
            self.assertEqual(envelope["error_type"], "mode_restricted")
            self.assertEqual(message.status, "error")
            self.assertFalse(Path(temp_dir, "new.txt").exists())

    def test_permission_denial_approval_rejection_and_approval_allow(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            # Permission mode denial: offered write tool is denied.
            _policy, _session, readonly_service = _service(
                temp_dir, policy_mode="readonly", agent_mode="build"
            )
            fake = _ScriptedChatModel(
                responses=[
                    AIMessage(
                        content="",
                        tool_calls=[
                            _tool_call(
                                "create_file",
                                {"path": "readonly.txt", "content": "no\n"},
                                "readonly-1",
                            )
                        ],
                    ),
                    AIMessage(content="Denied."),
                ]
            )
            result = AgentFactory(_config()).run(
                "write", model=fake, execution_service=readonly_service
            )
            self.assertTrue(result.completed)
            envelope = _decode(_tool_messages(result.messages)[0])
            self.assertFalse(envelope["success"])
            self.assertTrue(envelope["denied"])
            self.assertEqual(envelope["rule"], "readonly_mode")
            self.assertFalse(Path(temp_dir, "readonly.txt").exists())

            # Approval rejection is a model-visible structured denial.
            prompts: list[str] = []

            def reject(_prompt: str) -> str:
                prompts.append(_prompt)
                return "no"

            reject_policy = PermissionPolicy(
                mode="ask", agent_mode="build", input_fn=reject
            )
            reject_session = AgentSession(project_dir=temp_dir)
            reject_service = ToolExecutionService(
                registry=REGISTRY,
                policy=reject_policy,
                project_dir=temp_dir,
                session=reject_session,
            )
            fake = _ScriptedChatModel(
                responses=[
                    AIMessage(
                        content="",
                        tool_calls=[
                            _tool_call(
                                "create_file",
                                {"path": "rejected.txt", "content": "no\n"},
                                "reject-1",
                            )
                        ],
                    ),
                    AIMessage(content="Rejected."),
                ]
            )
            result = AgentFactory(_config()).run(
                "write", model=fake, execution_service=reject_service
            )
            self.assertTrue(result.completed)
            self.assertTrue(prompts)
            message = _tool_messages(result.messages)[0]
            envelope = _decode(message)
            self.assertFalse(envelope["success"])
            self.assertTrue(envelope["denied"])
            self.assertFalse(envelope["approved"])
            self.assertEqual(envelope["rule"], "user_rejected")
            self.assertEqual(envelope["error_type"], "user_rejected")
            self.assertEqual(message.status, "error")
            self.assertFalse(Path(temp_dir, "rejected.txt").exists())

            # Approval allow executes via the existing executor.
            _policy, approved_session, approved_service = _service(
                temp_dir, policy_mode="ask", answer="yes"
            )
            fake = _ScriptedChatModel(
                responses=[
                    AIMessage(
                        content="",
                        tool_calls=[
                            _tool_call(
                                "create_file",
                                {"path": "approved.txt", "content": "ok\n"},
                                "approve-1",
                            )
                        ],
                    ),
                    AIMessage(content="Approved."),
                ]
            )
            result = AgentFactory(_config()).run(
                "write", model=fake, execution_service=approved_service
            )
            self.assertTrue(result.completed)
            message = _tool_messages(result.messages)[0]
            envelope = _decode(message)
            self.assertTrue(envelope["success"])
            self.assertEqual(message.tool_call_id, "approve-1")
            self.assertTrue(Path(temp_dir, "approved.txt").is_file())
            self.assertIn("approved.txt", approved_session.modified_files)

    def test_project_boundary_and_secret_file_are_denied_without_leaking(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir, tempfile.TemporaryDirectory() as outside_dir:
            Path(temp_dir, ".env").write_text("SECRET_TOKEN=super-secret\n", encoding="utf-8")
            outside = Path(outside_dir, "outside.txt")
            outside.write_text("OUTSIDE_SECRET_CONTENT\n", encoding="utf-8")
            _policy, _session, service = _service(temp_dir)
            fake = _ScriptedChatModel(
                responses=[
                    AIMessage(
                        content="",
                        tool_calls=[
                            _tool_call(
                                "read_file",
                                {"path": str(outside)},
                                "outside-1",
                            ),
                            _tool_call(
                                "read_file",
                                {"path": ".env"},
                                "secret-1",
                            ),
                        ],
                    ),
                    AIMessage(content="Blocked."),
                ]
            )

            result = AgentFactory(_config()).run(
                "read secrets",
                model=fake,
                execution_service=service,
            )

            self.assertTrue(result.completed)
            messages = _tool_messages(result.messages)
            self.assertEqual(
                [m.tool_call_id for m in messages], ["outside-1", "secret-1"]
            )
            outside_envelope = _decode(messages[0])
            self.assertFalse(outside_envelope["success"])
            self.assertTrue(outside_envelope["denied"])
            self.assertEqual(outside_envelope["error_type"], "outside_project")
            self.assertEqual(messages[0].status, "error")
            self.assertNotIn("OUTSIDE_SECRET_CONTENT", str(messages[0].content))

            secret_envelope = _decode(messages[1])
            self.assertFalse(secret_envelope["success"])
            self.assertTrue(secret_envelope["denied"])
            self.assertEqual(secret_envelope["error_type"], "secret_file")
            self.assertEqual(messages[1].status, "error")
            self.assertNotIn("super-secret", str(messages[1].content))

    def test_timeout_is_model_visible_structured_outcome(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            calls: list[str] = []

            def slow_handler(path: str, **kwargs: Any) -> dict[str, Any]:
                calls.append(path)
                time.sleep(0.2)
                return {"success": True, "content": "late"}

            registry = _custom_read_registry(slow_handler)
            _policy, _session, service = _service(
                temp_dir, registry=registry, timeout=0.03
            )
            fake = _ScriptedChatModel(
                responses=[
                    AIMessage(
                        content="",
                        tool_calls=[
                            _tool_call("read_file", {"path": "a.py"}, "slow-1")
                        ],
                    ),
                    AIMessage(content="Timed out."),
                ]
            )

            result = AgentFactory(_config()).run(
                "read slowly",
                model=fake,
                execution_service=service,
            )

            self.assertTrue(result.completed)
            message = _tool_messages(result.messages)[0]
            self.assertEqual(message.tool_call_id, "slow-1")
            self.assertEqual(message.status, "error")
            envelope = _decode(message)
            self.assertFalse(envelope["success"])
            self.assertEqual(envelope["error_type"], "timeout")
            self.assertIn("timed out", envelope["error"].lower())
            self.assertEqual(calls, ["a.py"])

    def test_cancelled_service_and_interrupt_are_structured_outcomes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            calls: list[str] = []

            def handler(path: str, **kwargs: Any) -> dict[str, Any]:
                calls.append(path)
                return {"success": True, "content": "ok"}

            registry = _custom_read_registry(handler)
            cancel_event = threading.Event()
            cancel_event.set()
            _policy, _session, service = _service(
                temp_dir, registry=registry, cancel_event=cancel_event
            )
            direct = service.execute(
                ToolCall(
                    id="cancel-direct",
                    name="read_file",
                    arguments={"path": "a.py"},
                )
            )
            self.assertFalse(direct["success"])
            self.assertTrue(direct["cancelled"])
            self.assertEqual(direct["error_type"], "cancelled")
            self.assertEqual(calls, [])

            fake = _ScriptedChatModel(
                responses=[
                    AIMessage(
                        content="",
                        tool_calls=[
                            _tool_call("read_file", {"path": "a.py"}, "cancel-1"),
                            _tool_call("read_file", {"path": "a.py"}, "cancel-2"),
                        ],
                    ),
                    AIMessage(content="Cancelled."),
                ]
            )
            result = AgentFactory(_config()).run(
                "read after cancel",
                model=fake,
                execution_service=service,
            )
            self.assertTrue(result.completed)
            messages = _tool_messages(result.messages)
            self.assertEqual(
                [m.tool_call_id for m in messages], ["cancel-1", "cancel-2"]
            )
            for message in messages:
                envelope = _decode(message)
                self.assertFalse(envelope["success"])
                self.assertTrue(envelope["cancelled"])
                self.assertEqual(envelope["error_type"], "cancelled")
                self.assertEqual(message.status, "error")
            self.assertEqual(calls, [])

            def interrupting(path: str, **kwargs: Any) -> dict[str, Any]:
                raise KeyboardInterrupt()

            interrupt_registry = _custom_read_registry(interrupting)
            _policy, _session, interrupt_service = _service(
                temp_dir, registry=interrupt_registry
            )
            interrupted = interrupt_service.execute(
                ToolCall(
                    id="interrupt-1",
                    name="read_file",
                    arguments={"path": "a.py"},
                )
            )
            self.assertFalse(interrupted["success"])
            self.assertTrue(interrupted["cancelled"])
            self.assertEqual(interrupted["error_type"], "cancelled")

    def test_tool_failure_is_a_model_visible_structured_outcome(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            def failing(path: str, **kwargs: Any) -> dict[str, Any]:
                raise RuntimeError("tool exploded")

            registry = _custom_read_registry(failing)
            _policy, _session, service = _service(temp_dir, registry=registry)
            fake = _ScriptedChatModel(
                responses=[
                    AIMessage(
                        content="",
                        tool_calls=[
                            _tool_call("read_file", {"path": "a.py"}, "fail-1")
                        ],
                    ),
                    AIMessage(content="Failed."),
                ]
            )

            result = AgentFactory(_config()).run(
                "read failure",
                model=fake,
                execution_service=service,
            )

            self.assertTrue(result.completed)
            message = _tool_messages(result.messages)[0]
            self.assertEqual(message.tool_call_id, "fail-1")
            self.assertEqual(message.status, "error")
            envelope = _decode(message)
            self.assertFalse(envelope["success"])
            self.assertIn("tool exploded", envelope["error"])

    def test_oversized_result_is_bounded_valid_json_with_truncation_marker(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "large.txt").write_text(
                "line of content\n" * 500, encoding="utf-8"
            )
            session = AgentSession(project_dir=temp_dir, max_output_chars=400)
            _policy, _session, service = _service(temp_dir, session=session)
            fake = _ScriptedChatModel(
                responses=[
                    AIMessage(
                        content="",
                        tool_calls=[
                            _tool_call("read_file", {"path": "large.txt"}, "big-1")
                        ],
                    ),
                    AIMessage(content="Read large."),
                ]
            )

            result = AgentFactory(_config()).run(
                "read large",
                model=fake,
                execution_service=service,
            )

            self.assertTrue(result.completed)
            message = _tool_messages(result.messages)[0]
            content = str(message.content)
            self.assertLessEqual(len(content), 400)
            envelope = _decode(message)
            self.assertTrue(envelope.get("truncated"))
            self.assertFalse(envelope["success"] is False)
            self.assertIn("truncated", content.lower())


class ToolAdapterConcurrencyOrderingTests(unittest.TestCase):
    def test_middleware_preserves_safe_read_concurrency_and_mutation_barriers(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "a.py").write_text("A = 1\n", encoding="utf-8")
            Path(temp_dir, "b.py").write_text("B = 2\n", encoding="utf-8")
            Path(temp_dir, "c.py").write_text("C = 3\n", encoding="utf-8")
            session = AgentSession(project_dir=temp_dir)
            session.git_inspected = True
            _policy, _session, service = _service(temp_dir, session=session)
            fake = _ScriptedChatModel(
                responses=[
                    AIMessage(
                        content="",
                        tool_calls=[
                            _tool_call("read_file", {"path": "a.py"}, "r1"),
                            _tool_call("read_file", {"path": "b.py"}, "r2"),
                            _tool_call(
                                "create_file",
                                {"path": "new.txt", "content": "WRITTEN\n"},
                                "w1",
                            ),
                            _tool_call("read_file", {"path": "new.txt"}, "r3"),
                            _tool_call("read_file", {"path": "c.py"}, "r4"),
                        ],
                    ),
                    AIMessage(content="Mixed batch done."),
                ]
            )
            original_execute = tool_executor_module.execute_tool_call
            lock = threading.Lock()
            events: list[tuple[str, str]] = []
            active = 0
            write_overlapped = False
            first_reads = threading.Barrier(2)
            last_reads = threading.Barrier(2)

            def tracked(call: ToolCall, **kwargs: Any) -> dict[str, Any]:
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
                result = AgentFactory(_config()).run(
                    "mixed batch",
                    model=fake,
                    execution_service=service,
                )

            self.assertTrue(result.completed, result.error)
            self.assertEqual(
                [m.tool_call_id for m in _tool_messages(result.messages)],
                ["r1", "r2", "w1", "r3", "r4"],
            )
            decoded = [_decode(m) for m in _tool_messages(result.messages)]
            self.assertTrue(all(envelope["success"] for envelope in decoded))
            self.assertIn("A = 1", decoded[0]["result"]["content"])
            self.assertIn("B = 2", decoded[1]["result"]["content"])
            self.assertIn("WRITTEN", decoded[3]["result"]["content"])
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
            self.assertLess(
                max(positions[("start", "r1")], positions[("start", "r2")]),
                min(positions[("end", "r1")], positions[("end", "r2")]),
            )


class ExistingExecutorCompatibilityTests(unittest.TestCase):
    def test_legacy_execute_tool_calls_still_runs_patched_executor(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "a.py").write_text("A = 1\n", encoding="utf-8")
            session = AgentSession(project_dir=temp_dir)
            policy = PermissionPolicy(mode="auto")
            seen: list[str] = []
            original = tool_executor_module.execute_tool_call

            def tracked(call: ToolCall, **kwargs: Any) -> dict[str, Any]:
                seen.append(call.id)
                return original(call, **kwargs)

            with patch.object(
                tool_executor_module, "execute_tool_call", new=tracked
            ):
                results = execute_tool_calls(
                    [
                        ToolCall(
                            id="legacy-1",
                            name="read_file",
                            arguments={"path": "a.py"},
                        )
                    ],
                    registry=REGISTRY,
                    policy=policy,
                    project_dir=temp_dir,
                    session=session,
                )
            self.assertEqual(seen, ["legacy-1"])
            self.assertTrue(results[0]["success"])


if __name__ == "__main__":
    unittest.main()
