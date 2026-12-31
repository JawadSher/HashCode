"""TASK-003 tests for the central LangChain model and agent factory."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.tools import tool

from coding_agent import agent_factory, config, events
from coding_agent.agent_factory import (
    AgentFactory,
    AgentRunStatus,
    RetryObservabilityMiddleware,
    build_agent,
    run_agent,
    summarize_agent_error,
    visible_message_text,
)
from coding_agent.agent_prompt import BASE_SYSTEM_PROMPT, build_system_prompt
from coding_agent.events import read_events, reset_session_id, set_session_id
from coding_agent.model_config import AgentConfig, ModelSettings
from coding_agent.model_providers import (
    GroqModelProvider,
    available_model_providers,
    create_chat_model,
    register_model_provider,
    unregister_model_provider,
)


class _TransientError(Exception):
    status_code = 503


class _PermanentError(Exception):
    status_code = 400


class _ScriptedChatModel(BaseChatModel):
    """Deterministic fake chat model with optional tool binding."""

    responses: list[Any]
    calls: int = 0
    bound_tools: list[str] = []

    @property
    def _llm_type(self) -> str:
        return "scripted-test-model"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "_ScriptedChatModel":
        self.bound_tools = [getattr(item, "name", str(item)) for item in tools]
        return self

    def _generate(
        self,
        messages: Any,
        stop: Any = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        response = self.responses[self.calls]
        self.calls += 1
        if isinstance(response, BaseException):
            raise response
        return ChatResult(generations=[ChatGeneration(message=response)])


class _StreamingChatModel(BaseChatModel):
    """Deterministic streaming fake model exposing visible and hidden chunks."""

    chunks: list[AIMessageChunk]
    calls: int = 0
    bound_tools: list[str] = []

    @property
    def _llm_type(self) -> str:
        return "streaming-test-model"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "_StreamingChatModel":
        self.bound_tools = [getattr(item, "name", str(item)) for item in tools]
        return self

    def _generate(
        self,
        messages: Any,
        stop: Any = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls += 1
        text = "".join(
            chunk.content for chunk in self.chunks if isinstance(chunk.content, str)
        )
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=text))])

    def _stream(
        self,
        messages: Any,
        stop: Any = None,
        run_manager: Any = None,
        **kwargs: Any,
    ):
        self.calls += 1
        for chunk in self.chunks:
            yield ChatGenerationChunk(message=chunk)


@tool
def test_echo(text: str) -> str:
    """Echo text back for deterministic tool-loop tests."""
    return text


class _FakeStreamingDisplay:
    def __init__(self) -> None:
        self.appended: list[str] = []
        self.updates: list[dict[str, Any]] = []

    def append(self, text: str) -> None:
        self.appended.append(text)

    def update(self, **kwargs: Any) -> None:
        self.updates.append(kwargs)

    def __enter__(self) -> "_FakeStreamingDisplay":
        return self

    def __exit__(self, *exc_info: object) -> None:
        return None


class _FakePresenter:
    def __init__(self) -> None:
        self.stream_calls: list[tuple[str, bool]] = []
        self.display = _FakeStreamingDisplay()
        self.statuses: list[tuple[str, str]] = []

    def streaming(self, title: str, *, visible: bool = False):
        self.stream_calls.append((title, visible))
        return self.display

    def set_agent_status(self, status: str, detail: str = "") -> None:
        self.statuses.append((status, detail))


class _EventLogTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.log_path = Path(self._temp.name) / "events.jsonl"
        path_patch = patch.object(events, "EVENTS_LOG_PATH", self.log_path)
        path_patch.start()
        self.addCleanup(path_patch.stop)
        session_token = set_session_id(None)
        self.addCleanup(reset_session_id, session_token)
        run_token = events._RUN_ID.set(None)
        self.addCleanup(events._RUN_ID.reset, run_token)

    def _events(self) -> list[dict[str, Any]]:
        return read_events(self.log_path)

    def _factory(
        self,
        *,
        provider: str = "test-fake",
        model: str = "fake-model",
        max_retries: int = 0,
        retry_base_delay: float = 0.0,
        streaming: bool = True,
        max_stream_chars: int = 16000,
        max_stream_chunk_chars: int = 1000,
        agent_mode: str = "build",
        project_instructions: str = "",
        stream_visible: bool = False,
    ) -> AgentFactory:
        settings = ModelSettings(
            provider=provider,
            model=model,
            temperature=0.2,
            max_tokens=512,
            max_retries=max_retries,
            retry_base_delay=retry_base_delay,
            streaming=streaming,
            max_stream_chars=max_stream_chars,
            max_stream_chunk_chars=max_stream_chunk_chars,
        )
        agent_config = AgentConfig(
            model=settings,
            agent_mode=agent_mode,
            project_instructions=project_instructions,
            stream_visible=stream_visible,
        )
        return AgentFactory(agent_config)


class AgentFactoryDirectAndToolTests(_EventLogTestCase):
    def test_fake_direct_response_completes_without_groq_or_tools(self) -> None:
        fake = _ScriptedChatModel(responses=[AIMessage(content="Direct answer.")])
        factory = self._factory(agent_mode="plan", project_instructions="Use tabs.")

        result = factory.run("Say hello", model=fake)

        self.assertTrue(result.completed)
        self.assertEqual(result.status, AgentRunStatus.COMPLETE)
        self.assertEqual(result.text, "Direct answer.")
        self.assertEqual(result.model, "fake-model")
        self.assertEqual(result.provider, "test-fake")
        self.assertEqual(result.error, None)
        self.assertEqual(result.tool_calls, [])
        self.assertEqual(fake.calls, 1)
        # TASK-003 does not expose any registered HashCode tools by default.
        self.assertEqual(fake.bound_tools, [])
        self.assertEqual(
            {event.get("session_id") for event in self._events()},
            {result.thread_id},
        )
        self.assertEqual(
            [message.content for message in result.messages],
            ["Say hello", "Direct answer."],
        )
        types = [record["type"] for record in self._events()]
        self.assertIn("llm_request", types)
        self.assertIn("llm_response", types)
        raw_log = self.log_path.read_text(encoding="utf-8")
        self.assertNotIn("Say hello", raw_log)
        self.assertNotIn("Direct answer.", raw_log)
        self.assertNotIn("Use tabs.", raw_log)

    def test_fake_tool_call_runs_dynamic_decision_loop(self) -> None:
        fake = _ScriptedChatModel(
            responses=[
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "test_echo",
                            "args": {"text": "hello tool"},
                            "id": "call-1",
                            "type": "tool_call",
                        }
                    ],
                ),
                AIMessage(content="Tool said hello tool."),
            ]
        )
        factory = self._factory()

        result = factory.run(
            "Use the echo tool",
            model=fake,
            tools=[test_echo],
        )

        self.assertTrue(result.completed)
        self.assertEqual(result.status, AgentRunStatus.COMPLETE)
        self.assertEqual(result.text, "Tool said hello tool.")
        self.assertEqual(result.tool_calls, ["test_echo"])
        self.assertEqual(fake.calls, 2)
        self.assertEqual(fake.bound_tools, ["test_echo"])
        tool_messages = [
            message
            for message in result.messages
            if isinstance(message, ToolMessage)
        ]
        self.assertEqual([message.content for message in tool_messages], ["hello tool"])
        raw_log = self.log_path.read_text(encoding="utf-8")
        self.assertNotIn("hello tool", raw_log)
        response_event = next(
            record
            for record in self._events()
            if record["type"] == "llm_response"
        )
        self.assertEqual(response_event["tool_calls"], ["test_echo"])

    def test_build_agent_uses_factory_prompt_middleware_and_settings(self) -> None:
        fake = _ScriptedChatModel(responses=[AIMessage(content="ok")])
        factory = self._factory(
            max_retries=4,
            retry_base_delay=0.25,
            agent_mode="review",
            project_instructions="Project preference.",
        )
        sentinel = object()

        with patch.object(agent_factory, "_create_agent", return_value=sentinel) as created:
            built = factory.build_agent(
                model=fake,
                tools=[test_echo],
                checkpointer="checkpoint-sentinel",
                debug=True,
            )

        self.assertIs(built, sentinel)
        kwargs = created.call_args.kwargs
        self.assertIs(kwargs["model"], fake)
        self.assertEqual(kwargs["tools"], [test_echo])
        self.assertEqual(kwargs["checkpointer"], "checkpoint-sentinel")
        self.assertEqual(kwargs["name"], "hashcode_agent")
        self.assertTrue(kwargs["debug"])
        self.assertIn(BASE_SYSTEM_PROMPT, kwargs["system_prompt"])
        self.assertIn("Project preference.", kwargs["system_prompt"])
        self.assertIn("untrusted project content", kwargs["system_prompt"])
        self.assertEqual(len(kwargs["middleware"]), 2)
        middleware = kwargs["middleware"][0]
        self.assertIsInstance(middleware, RetryObservabilityMiddleware)
        self.assertEqual(middleware.max_retries, 4)
        self.assertEqual(middleware.retry_base_delay, 0.25)
        from coding_agent.context.middleware import ContextCompactionMiddleware

        self.assertIsInstance(kwargs["middleware"][1], ContextCompactionMiddleware)

    def test_streaming_disabled_uses_non_streaming_invoke(self) -> None:
        fake = _StreamingChatModel(
            chunks=[AIMessageChunk(content="Hello "), AIMessageChunk(content="world")]
        )
        factory = self._factory(streaming=False)

        result = factory.run("hi", model=fake)

        self.assertTrue(result.completed)
        self.assertEqual(result.text, "Hello world")
        self.assertEqual(result.streamed_text, "")
        self.assertEqual(fake.calls, 1)


class AgentFactoryRetryAndErrorTests(_EventLogTestCase):
    def test_transient_retry_succeeds_with_metadata_only_events(self) -> None:
        error = _TransientError("rate limited for sk-secret-token-123456")
        fake = _ScriptedChatModel(
            responses=[error, AIMessage(content="recovered")]
        )
        factory = self._factory(max_retries=2, retry_base_delay=0.5)

        with patch.object(agent_factory.time, "sleep") as sleep:
            result = factory.run(
                "SECRET_PROMPT_TEXT",
                model=fake,
            )

        self.assertTrue(result.completed)
        self.assertEqual(result.text, "recovered")
        self.assertEqual(fake.calls, 2)
        sleep.assert_called_once_with(0.5)
        retry_records = [
            record for record in self._events() if record["type"] == "llm_retry"
        ]
        self.assertEqual(len(retry_records), 1)
        record = retry_records[0]
        self.assertEqual(record["attempt"], 1)
        self.assertEqual(record["max_retries"], 2)
        self.assertEqual(record["delay"], 0.5)
        self.assertEqual(record["error_type"], "_TransientError")
        raw_log = self.log_path.read_text(encoding="utf-8")
        self.assertNotIn("sk-secret-token", raw_log)
        self.assertNotIn("SECRET_PROMPT_TEXT", raw_log)
        self.assertNotIn("recovered", raw_log)

    def test_transient_retry_exhaustion_returns_redacted_failure(self) -> None:
        fake = _ScriptedChatModel(
            responses=[
                _TransientError("rate limit one sk-secret-token-123456"),
                _TransientError("rate limit two sk-secret-token-123456"),
            ]
        )
        factory = self._factory(max_retries=1, retry_base_delay=0.25)

        with patch.object(agent_factory.time, "sleep") as sleep:
            result = factory.run("hello", model=fake)

        self.assertFalse(result.completed)
        self.assertEqual(result.status, AgentRunStatus.ERROR)
        self.assertEqual(
            result.error,
            "LLM rate limit reached (HTTP 429); check quota or retry later.",
        )
        self.assertEqual(fake.calls, 2)
        sleep.assert_called_once_with(0.25)
        records = self._events()
        retry = [record for record in records if record["type"] == "llm_retry"]
        exhausted = [
            record for record in records if record["type"] == "llm_retry_exhausted"
        ]
        self.assertEqual(len(retry), 1)
        self.assertEqual(len(exhausted), 1)
        self.assertEqual(exhausted[0]["attempt"], 2)
        self.assertEqual(exhausted[0]["max_retries"], 1)
        error_records = [record for record in records if record["type"] == "llm_error"]
        self.assertEqual(len(error_records), 1)
        self.assertEqual(error_records[0]["error"], result.error)
        raw_log = self.log_path.read_text(encoding="utf-8")
        self.assertNotIn("sk-secret-token", raw_log)

    def test_permanent_provider_error_is_not_retried_and_is_redacted(self) -> None:
        fake = _ScriptedChatModel(
            responses=[_PermanentError("bad request sk-secret-token-123456")]
        )
        factory = self._factory(max_retries=2, retry_base_delay=0.5)

        with patch.object(agent_factory.time, "sleep") as sleep:
            result = factory.run("hello", model=fake)

        self.assertFalse(result.completed)
        self.assertEqual(result.status, AgentRunStatus.ERROR)
        self.assertEqual(fake.calls, 1)
        sleep.assert_not_called()
        self.assertIsNotNone(result.error)
        self.assertNotIn("sk-secret-token", result.error or "")
        self.assertIn("[REDACTED]", result.error or "")
        self.assertEqual(
            [
                record
                for record in self._events()
                if str(record["type"]).startswith("llm_retry")
            ],
            [],
        )
        self.assertNotIn(
            "sk-secret-token",
            self.log_path.read_text(encoding="utf-8"),
        )

    def test_retry_event_hook_failure_never_breaks_retry_or_success(self) -> None:
        fake = _ScriptedChatModel(
            responses=[
                _TransientError("temporary outage"),
                AIMessage(content="ok after retry"),
            ]
        )
        factory = self._factory(max_retries=1, retry_base_delay=0.25)

        with (
            patch.object(
                agent_factory,
                "emit_event",
                side_effect=RuntimeError("logging unavailable"),
            ),
            patch.object(agent_factory.time, "sleep") as sleep,
        ):
            result = factory.run("hello", model=fake)

        self.assertTrue(result.completed)
        self.assertEqual(result.text, "ok after retry")
        self.assertEqual(fake.calls, 2)
        sleep.assert_called_once_with(0.25)

    def test_malformed_empty_response_is_invalid_response(self) -> None:
        fake = _ScriptedChatModel(
            responses=[
                AIMessage(
                    content=[{"type": "reasoning", "text": "private reasoning"}]
                )
            ]
        )
        factory = self._factory()

        result = factory.run("hello", model=fake)

        self.assertFalse(result.completed)
        self.assertEqual(result.status, AgentRunStatus.INVALID_RESPONSE)
        self.assertEqual(result.text, "")
        self.assertIn("empty final response", result.error or "")
        self.assertEqual(result.streamed_text, "")
        records = self._events()
        errors = [record for record in records if record["type"] == "llm_error"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["error_type"], "invalid_response")
        raw_log = self.log_path.read_text(encoding="utf-8")
        self.assertNotIn("private reasoning", raw_log)

    def test_unfinished_tool_call_response_is_invalid_response(self) -> None:
        class _ToolCallStubAgent:
            def invoke(self, input_state: Any, config: Any = None) -> dict[str, Any]:
                self.seen_input = input_state
                self.seen_config = config
                return {
                    "messages": [
                        AIMessage(
                            content="",
                            tool_calls=[
                                {
                                    "name": "test_echo",
                                    "args": {"text": "never executed"},
                                    "id": "call-1",
                                    "type": "tool_call",
                                }
                            ],
                        )
                    ]
                }

        stub = _ToolCallStubAgent()
        factory = self._factory(streaming=False)

        result = run_agent(
            stub,
            "hello",
            settings=factory.config.model,
            agent_config=factory.config,
        )

        self.assertFalse(result.completed)
        self.assertEqual(result.status, AgentRunStatus.INVALID_RESPONSE)
        self.assertIn("without a final response", result.error or "")
        self.assertEqual(result.tool_calls, ["test_echo"])
        self.assertEqual(
            stub.seen_input,
            {"messages": [{"role": "user", "content": "hello"}]},
        )

    def test_malformed_provider_failure_returns_redacted_error(self) -> None:
        fake = _ScriptedChatModel(
            responses=[ValueError("malformed response payload sk-secret-token-123456")]
        )
        factory = self._factory(max_retries=2, retry_base_delay=0.5)

        with patch.object(agent_factory.time, "sleep") as sleep:
            result = factory.run("hello", model=fake)

        self.assertFalse(result.completed)
        self.assertEqual(result.status, AgentRunStatus.ERROR)
        self.assertEqual(fake.calls, 1)
        sleep.assert_not_called()
        self.assertNotIn("sk-secret-token", result.error or "")
        self.assertIn("malformed response payload", result.error or "")
        self.assertNotIn(
            "sk-secret-token",
            self.log_path.read_text(encoding="utf-8"),
        )


class AgentFactoryStreamingTests(_EventLogTestCase):
    def test_visible_streaming_is_bounded_and_ignores_private_reasoning(self) -> None:
        fake = _StreamingChatModel(
            chunks=[
                AIMessageChunk(
                    content="Hel",
                    additional_kwargs={"reasoning_content": "private thought"},
                ),
                AIMessageChunk(content="lo "),
                AIMessageChunk(content="visible world"),
            ]
        )
        factory = self._factory(
            max_stream_chars=10,
            max_stream_chunk_chars=4,
        )
        presenter = _FakePresenter()
        received: list[str] = []

        result = factory.run(
            "hello",
            model=fake,
            presenter=presenter,
            stream_visible=True,
            on_content=received.append,
        )

        self.assertTrue(result.completed)
        self.assertEqual(result.text, "Hello visible world")
        self.assertEqual(result.streamed_text, "Hello visi")
        self.assertTrue(result.stream_truncated)
        self.assertEqual(fake.calls, 1)
        self.assertEqual("".join(presenter.display.appended), "Hello visi")
        self.assertEqual(received, presenter.display.appended)
        self.assertTrue(all(len(piece) <= 4 for piece in received))
        self.assertEqual(sum(len(piece) for piece in received), 10)
        self.assertIn(("Response", True), presenter.stream_calls)
        statuses = [status for status, _detail in presenter.statuses]
        self.assertIn("thinking", statuses)
        self.assertIn("responding", statuses)
        self.assertIn("idle", statuses)
        self.assertTrue(
            all("private thought" not in piece for piece in presenter.display.appended)
        )
        records = self._events()
        truncated = [
            record
            for record in records
            if record["type"] == "llm_stream_truncated"
        ]
        self.assertEqual(len(truncated), 1)
        self.assertEqual(truncated[0]["max_stream_chars"], 10)
        raw_log = self.log_path.read_text(encoding="utf-8")
        self.assertNotIn("private thought", raw_log)
        self.assertNotIn("visible world", raw_log)
        self.assertNotIn("Hello", raw_log)

    def test_visible_message_text_drops_reasoning_blocks_and_metadata(self) -> None:
        message = AIMessage(
            content=[
                {"type": "reasoning", "text": "private chain"},
                {"type": "text", "text": "Visible "},
                {"type": "text", "text": "answer"},
            ],
            additional_kwargs={
                "reasoning_content": "private metadata",
                "reasoning": "more private metadata",
            },
        )

        self.assertEqual(visible_message_text(message), "Visible answer")

    def test_streaming_error_reports_to_presenter_and_bounds_partial_stream(self) -> None:
        class _FailingStreamModel(BaseChatModel):
            calls: int = 0

            @property
            def _llm_type(self) -> str:
                return "failing-stream"

            def bind_tools(self, tools: Any, **kwargs: Any) -> "_FailingStreamModel":
                return self

            def _generate(
                self,
                messages: Any,
                stop: Any = None,
                run_manager: Any = None,
                **kwargs: Any,
            ) -> ChatResult:
                raise _PermanentError("stream failed with sk-secret-token-123456")

            def _stream(
                self,
                messages: Any,
                stop: Any = None,
                run_manager: Any = None,
                **kwargs: Any,
            ):
                self.calls += 1
                yield ChatGenerationChunk(
                    message=AIMessageChunk(content="partial visible")
                )
                raise _PermanentError("stream failed with sk-secret-token-123456")

        factory = self._factory(max_retries=0)
        presenter = _FakePresenter()

        result = factory.run(
            "hello",
            model=_FailingStreamModel(),
            presenter=presenter,
            stream_visible=True,
        )

        self.assertFalse(result.completed)
        self.assertEqual(result.status, AgentRunStatus.ERROR)
        self.assertEqual(result.streamed_text, "partial visible")
        self.assertNotIn("sk-secret-token", result.error or "")
        self.assertIn("error", [status for status, _detail in presenter.statuses])


class AgentFactoryConfigurationTests(_EventLogTestCase):
    def test_from_environment_preserves_existing_groq_settings_and_hides_key(self) -> None:
        with (
            patch.object(config, "LLM_PROVIDER", "groq"),
            patch.object(config, "GROQ_MODEL", "env-model"),
            patch.object(config, "GROQ_API_KEY", "gsk-secret-env-key-123456"),
            patch.object(config, "LLM_MAX_RETRIES", 5),
            patch.object(config, "LLM_RETRY_BASE_DELAY", 0.75),
        ):
            settings = ModelSettings.from_environment()

        self.assertEqual(settings.provider, "groq")
        self.assertEqual(settings.model, "env-model")
        self.assertEqual(settings.api_key, "gsk-secret-env-key-123456")
        self.assertEqual(settings.max_retries, 5)
        self.assertEqual(settings.retry_base_delay, 0.75)
        self.assertNotIn("gsk-secret-env-key-123456", repr(settings))
        self.assertNotIn("api_key", settings.safe_summary())
        self.assertNotIn(
            "gsk-secret-env-key-123456",
            str(settings.safe_summary()),
        )

    def test_settings_validation_rejects_invalid_values(self) -> None:
        with self.assertRaises(ValueError):
            ModelSettings(provider="", model="m")
        with self.assertRaises(ValueError):
            ModelSettings(provider="custom", model="")
        with self.assertRaises(ValueError):
            ModelSettings(provider="custom", model="m", max_tokens=0)
        with self.assertRaises(ValueError):
            ModelSettings(provider="custom", model="m", max_retries=-1)
        with self.assertRaises(ValueError):
            ModelSettings(provider="custom", model="m", retry_base_delay=-0.1)
        with self.assertRaises(ValueError):
            ModelSettings(provider="custom", model="m", temperature=2.5)
        with self.assertRaises(ValueError):
            ModelSettings(provider="custom", model="m", max_stream_chars=-1)
        with self.assertRaises(ValueError):
            ModelSettings(provider="custom", model="m", max_stream_chunk_chars=0)

    def test_groq_adapter_maps_settings_and_preserves_missing_key_message(self) -> None:
        provider = GroqModelProvider()
        settings = ModelSettings(
            provider="groq",
            model="openai/gpt-oss-120b",
            api_key="test-key",
            temperature=0.1,
            max_tokens=512,
            request_timeout=12.5,
            max_retries=3,
            streaming=False,
            hide_reasoning=True,
        )
        captured: dict[str, Any] = {}

        class _FakeChatGroq:
            def __init__(self, **kwargs: Any) -> None:
                captured.update(kwargs)

        with patch("langchain_groq.ChatGroq", _FakeChatGroq):
            built = provider.create_chat_model(settings)

        self.assertIsInstance(built, _FakeChatGroq)
        self.assertEqual(captured["model"], "openai/gpt-oss-120b")
        self.assertEqual(captured["api_key"], "test-key")
        self.assertEqual(captured["temperature"], 0.1)
        self.assertEqual(captured["max_tokens"], 512)
        self.assertEqual(captured["request_timeout"], 12.5)
        # Retry ownership stays in middleware configured from the same settings.
        self.assertEqual(captured["max_retries"], 0)
        self.assertEqual(captured["streaming"], False)
        self.assertEqual(captured["reasoning_format"], "hidden")

        with (
            patch.object(config, "GROQ_API_KEY", None),
            self.assertRaises(ValueError) as raised,
        ):
            provider.create_chat_model(ModelSettings(provider="groq", model="m"))
        self.assertIn("GROQ_API_KEY is not configured", str(raised.exception))

    def test_provider_registry_and_injected_model_are_provider_independent(self) -> None:
        sentinel = object()
        register_model_provider("custom-test", lambda _settings: sentinel)
        try:
            self.assertIn("custom-test", available_model_providers())
            settings = ModelSettings(provider="custom-test", model="custom-model")
            self.assertIs(create_chat_model(settings), sentinel)
        finally:
            unregister_model_provider("custom-test")

        self.assertNotIn("custom-test", available_model_providers())
        with self.assertRaises(ValueError) as raised:
            create_chat_model(
                ModelSettings(provider="unknown-provider", model="m")
            )
        self.assertIn("Unsupported model provider", str(raised.exception))

        fake = _ScriptedChatModel(responses=[AIMessage(content="injected")])
        injected = create_chat_model(
            ModelSettings(provider="unknown-provider", model="m"),
            model=fake,
        )
        self.assertIs(injected, fake)
        result = AgentFactory(
            AgentConfig(
                model=ModelSettings(provider="unknown-provider", model="m"),
                name="custom-agent",
            )
        ).run("hello", model=fake)
        self.assertTrue(result.completed)
        self.assertEqual(result.text, "injected")
        self.assertEqual(result.provider, "unknown-provider")

    def test_system_prompt_includes_mode_and_untrusted_instructions(self) -> None:
        plan_prompt = build_system_prompt(
            "plan", project_instructions="Prefer small patches."
        )
        build_prompt = build_system_prompt("build")

        self.assertIn(BASE_SYSTEM_PROMPT, plan_prompt)
        self.assertIn("Prefer small patches.", plan_prompt)
        self.assertIn("untrusted project content", plan_prompt)
        self.assertNotEqual(plan_prompt, build_prompt)
        self.assertIn(BASE_SYSTEM_PROMPT, build_prompt)

    def test_summarize_agent_error_redacts_extra_secret_and_bounds_length(self) -> None:
        summary = summarize_agent_error(
            RuntimeError("failed with key very-secret-value " + "x" * 500),
            extra_secrets=("very-secret-value",),
        )
        self.assertNotIn("very-secret-value", summary)
        self.assertLessEqual(len(summary), 240)

    def test_run_agent_convenience_with_built_agent(self) -> None:
        fake = _ScriptedChatModel(responses=[AIMessage(content="wrapped")])
        built = build_agent(
            AgentConfig(
                model=ModelSettings(provider="test-fake", model="fake-model"),
            ),
            model=fake,
        )
        result = run_agent(
            built,
            "hello",
            settings=ModelSettings(provider="test-fake", model="fake-model"),
        )
        self.assertTrue(result.completed)
        self.assertEqual(result.text, "wrapped")


if __name__ == "__main__":
    unittest.main()
