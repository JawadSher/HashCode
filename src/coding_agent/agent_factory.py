"""Central LangChain model and agent factory.

This module is the construction boundary for the LangChain-backed dynamic
agent loop.  It uses the supported :func:`langchain.agents.create_agent`
API, keeps provider selection behind :mod:`coding_agent.model_providers`, and
does not cut over the legacy runtime.

TASK-003 keeps the factory usable without runtime state: callers may pass an
explicit test-only tool list.  TASK-004 adds ``execution_service``: when a
:class:`~coding_agent.runtime.tool_executor.ToolExecutionService` is supplied,
the factory offers only the active mode's registry-backed adapters and wires
the ordered tool execution middleware that delegates to the trusted runtime.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from contextlib import ExitStack
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from langchain.agents import create_agent as _create_agent
from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage, AIMessageChunk

from . import events
from .agent_prompt import build_system_prompt
from .events import emit_event
from .model_config import AgentConfig, ModelSettings
from .model_providers import create_chat_model
from .tool_adapters import ToolExecutionMiddleware, build_registry_tools
from .context.middleware import ContextCompactionMiddleware
from .runtime.lifecycle import (
    AGENT_STATUS_ERROR,
    AGENT_STATUS_IDLE,
    AGENT_STATUS_RESPONDING,
    AGENT_STATUS_THINKING,
    emit_agent_status,
    resolve_presenter,
)

_MAX_ERROR_CHARS = 240


def is_transient_error(exc: Exception) -> bool:
    """Return True for retryable provider failures (rate limit, 5xx, network)."""
    status = getattr(exc, "status_code", None) or getattr(exc, "status", None)
    if (
        isinstance(status, int)
        and not isinstance(status, bool)
        and (status == 429 or status >= 500)
    ):
        return True
    message = str(exc).lower()
    if any(
        marker in message
        for marker in (
            "429",
            "rate_limit",
            "rate limit",
            "timeout",
            "timed out",
            "connection",
            "temporarily",
            "overloaded",
            "service unavailable",
        )
    ):
        return True
    name = type(exc).__name__.lower()
    return any(marker in name for marker in ("ratelimit", "timeout", "connection"))


def _redact_error_text(text: str, extra_secrets: Sequence[str] = ()) -> str:
    value = " ".join(str(text or "").split())
    for secret in extra_secrets:
        if isinstance(secret, str) and len(secret) >= 4:
            value = value.replace(secret, "[REDACTED]")
    try:
        return events._redact_text(value, max_chars=None)
    except Exception:  # noqa: BLE001 - redaction must never break error reporting
        return value


def summarize_agent_error(
    exc: Exception, *, extra_secrets: Sequence[str] = ()
) -> str:
    """Return a concise, provider-neutral, redacted error message.

    Secrets and credential-like substrings are removed before the message can
    reach the result object, event log, or UI.  Provider-private reasoning is
    never part of an exception summary.
    """
    redacted = _redact_error_text(str(exc), extra_secrets=extra_secrets)
    lower = redacted.lower()
    if "429" in lower or "rate_limit" in lower or "rate limit" in lower:
        return "LLM rate limit reached (HTTP 429); check quota or retry later."
    if "connection" in lower or "timeout" in lower or "timed out" in lower:
        return "Could not connect to the LLM provider; check network access and retry."
    message = " ".join(redacted.split())
    if len(message) > _MAX_ERROR_CHARS:
        message = message[: _MAX_ERROR_CHARS - 3].rstrip() + "..."
    return message or exc.__class__.__name__


def _emit_metadata_event(event_type: str, **fields: Any) -> None:
    """Record metadata without ever interrupting execution."""
    try:
        emit_event(event_type, **fields)
    except Exception:  # noqa: BLE001 - observability must never break the agent
        pass


class RetryObservabilityMiddleware(AgentMiddleware):
    """Retry transient model failures with existing metadata-only events.

    Uses the supported ``AgentMiddleware.wrap_model_call`` hook.  Events
    contain only attempt numbers, delays, configured limits and exception
    class names -- never prompts, model output, or exception text/secrets.
    """

    def __init__(
        self,
        *,
        max_retries: int,
        retry_base_delay: float,
        retry_on: Callable[[Exception], bool] = is_transient_error,
    ) -> None:
        super().__init__()
        if (
            isinstance(max_retries, bool)
            or not isinstance(max_retries, int)
            or max_retries < 0
        ):
            raise ValueError("max_retries must be a non-negative integer.")
        if (
            isinstance(retry_base_delay, bool)
            or not isinstance(retry_base_delay, (int, float))
            or float(retry_base_delay) < 0
        ):
            raise ValueError("retry_base_delay must be non-negative.")
        if not callable(retry_on):
            raise TypeError("retry_on must be callable.")
        self.max_retries = max_retries
        self.retry_base_delay = float(retry_base_delay)
        self.retry_on = retry_on
        self.tools: list[Any] = []

    def _delay(self, attempt: int) -> float:
        return self.retry_base_delay * (2 ** (attempt - 1))

    def _record_retry(self, attempt: int, exc: Exception, delay: float) -> None:
        _emit_metadata_event(
            "llm_retry",
            attempt=attempt,
            max_retries=self.max_retries,
            delay=delay,
            error_type=type(exc).__name__,
        )

    def _record_exhausted(self, attempt: int, exc: Exception) -> None:
        _emit_metadata_event(
            "llm_retry_exhausted",
            attempt=attempt,
            max_retries=self.max_retries,
            error_type=type(exc).__name__,
        )

    def wrap_model_call(self, request: Any, handler: Callable[[Any], Any]) -> Any:
        attempt = 0
        while True:
            try:
                return handler(request)
            except Exception as exc:  # noqa: BLE001 - classified below
                attempt += 1
                if not self.retry_on(exc):
                    raise
                if attempt > self.max_retries:
                    self._record_exhausted(attempt, exc)
                    raise
                delay = self._delay(attempt)
                self._record_retry(attempt, exc, delay)
                if delay > 0:
                    time.sleep(delay)

    async def awrap_model_call(
        self, request: Any, handler: Callable[[Any], Any]
    ) -> Any:
        attempt = 0
        while True:
            try:
                return await handler(request)
            except Exception as exc:  # noqa: BLE001 - classified below
                attempt += 1
                if not self.retry_on(exc):
                    raise
                if attempt > self.max_retries:
                    self._record_exhausted(attempt, exc)
                    raise
                delay = self._delay(attempt)
                self._record_retry(attempt, exc, delay)
                if delay > 0:
                    await asyncio.sleep(delay)


def visible_message_text(message: Any) -> str:
    """Extract only user-visible assistant text from a LangChain message.

    Private reasoning/thinking blocks and provider reasoning metadata are
    intentionally excluded.  String content is returned directly; structured
    content contributes only text blocks (never reasoning or tool blocks).
    """
    content = getattr(message, "content", None)
    if isinstance(content, str):
        return content
    if isinstance(content, (list, tuple)):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
                continue
            if not isinstance(block, Mapping):
                continue
            block_type = str(block.get("type", "") or "").strip().lower()
            if block_type not in {"text", "output_text"}:
                continue
            text = block.get("text")
            if isinstance(text, str):
                parts.append(text)
        return "".join(parts)
    return ""


def _is_ai_message(message: Any) -> bool:
    if isinstance(message, (AIMessage, AIMessageChunk)):
        return True
    return str(getattr(message, "type", "") or "") in {"ai", "AIMessageChunk"}


def _is_visible_model_event(message: Any, metadata: Any) -> bool:
    if not _is_ai_message(message):
        return False
    if isinstance(metadata, Mapping):
        node = metadata.get("langgraph_node")
        if node not in (None, "", "model"):
            return False
    return True


@dataclass
class _BoundedStream:
    """Forward bounded visible chunks and record what was streamed."""

    max_chars: int
    max_chunk_chars: int
    on_content: Callable[[str], None] | None = None
    display: Any = None
    pieces: list[str] = field(default_factory=list)
    total_chars: int = 0
    truncated: bool = False

    @property
    def text(self) -> str:
        return "".join(self.pieces)

    def _forward_piece(self, piece: str) -> None:
        if not piece:
            return
        self.pieces.append(piece)
        self.total_chars += len(piece)
        if self.on_content is not None:
            try:
                self.on_content(piece)
            except Exception:  # noqa: BLE001 - consumer failures never break runs
                pass
        if self.display is not None:
            try:
                append = getattr(self.display, "append", None)
                if callable(append):
                    append(piece)
            except Exception:  # noqa: BLE001 - presentation failures never break runs
                pass

    def forward(self, text: str) -> None:
        if not text:
            return
        if self.max_chars <= 0:
            self.truncated = True
            return
        remaining = self.max_chars - self.total_chars
        if remaining <= 0:
            self.truncated = True
            return
        allowed = text[:remaining]
        if len(allowed) < len(text):
            self.truncated = True
        for start in range(0, len(allowed), self.max_chunk_chars):
            self._forward_piece(allowed[start : start + self.max_chunk_chars])


class AgentRunStatus(StrEnum):
    """Typed terminal status for one factory agent run."""

    COMPLETE = "complete"
    ERROR = "llm_error"
    INVALID_RESPONSE = "invalid_response"


@dataclass
class AgentRunResult:
    """Outcome of one LangChain agent run."""

    text: str = ""
    status: AgentRunStatus = AgentRunStatus.COMPLETE
    completed: bool = True
    error: str | None = None
    messages: list[Any] = field(default_factory=list)
    streamed_text: str = ""
    stream_truncated: bool = False
    tool_calls: list[str] = field(default_factory=list)
    model: str = ""
    provider: str = ""
    thread_id: str = ""


def _normalize_agent_input(user_input: Any) -> tuple[dict[str, Any], int]:
    if isinstance(user_input, str):
        return (
            {"messages": [{"role": "user", "content": user_input}]},
            1,
        )
    if isinstance(user_input, Mapping):
        if "messages" not in user_input:
            raise ValueError("Agent input mapping must contain 'messages'.")
        raw_messages = user_input.get("messages")
        count = len(raw_messages) if isinstance(raw_messages, (list, tuple)) else 1
        return dict(user_input), count
    if isinstance(user_input, (list, tuple)):
        messages = list(user_input)
        return {"messages": messages}, len(messages)
    raise TypeError(
        "user_input must be a string, a message sequence, or a state mapping."
    )


def _extract_messages(final_state: Any) -> list[Any]:
    if not isinstance(final_state, Mapping):
        return []
    raw_messages = final_state.get("messages")
    if isinstance(raw_messages, (list, tuple)):
        return list(raw_messages)
    return []


def _tool_call_names(messages: Sequence[Any]) -> list[str]:
    names: list[str] = []
    for message in messages:
        if not _is_ai_message(message):
            continue
        for call in getattr(message, "tool_calls", None) or []:
            if isinstance(call, Mapping):
                name = call.get("name")
            else:
                name = getattr(call, "name", None)
            if name:
                names.append(str(name))
    return names


def _merge_langgraph_config(
    agent_config: AgentConfig | None,
    *,
    thread_id: str | None,
    run_config: Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    merged: dict[str, Any] = dict(run_config or {})
    configurable = dict(merged.get("configurable") or {})
    resolved_thread_id = thread_id or configurable.get("thread_id")
    if not isinstance(resolved_thread_id, str) or not resolved_thread_id.strip():
        raise ValueError("thread_id must be a non-empty string.")
    configurable["thread_id"] = resolved_thread_id.strip()
    merged["configurable"] = configurable
    if (
        agent_config is not None
        and agent_config.recursion_limit is not None
        and "recursion_limit" not in merged
    ):
        merged["recursion_limit"] = agent_config.recursion_limit
    return merged or None


def _run_agent(
    agent: Any,
    user_input: Any,
    *,
    settings: ModelSettings | None = None,
    agent_config: AgentConfig | None = None,
    presenter: Any = None,
    stream_visible: bool | None = None,
    on_content: Callable[[str], None] | None = None,
    thread_id: str | None = None,
    run_config: Mapping[str, Any] | None = None,
) -> AgentRunResult:
    """Run a built agent once, streaming bounded visible output and logging metadata.

    Never logs prompts, model output, private reasoning, or exception text.
    Provider failures are retried by the factory's configured middleware and,
    if still exhausted, returned as a redacted structured failure result.
    """
    resolved_settings = (
        settings
        or (agent_config.model if agent_config is not None else None)
        or ModelSettings.from_environment()
    )
    visible = (
        bool(stream_visible)
        if stream_visible is not None
        else bool(agent_config.stream_visible if agent_config is not None else False)
    )
    extra_secrets = tuple(
        secret for secret in (resolved_settings.api_key,) if isinstance(secret, str)
    )

    input_state, message_count = _normalize_agent_input(user_input)

    pres = resolve_presenter(presenter)
    configured_thread_id = (
        (run_config.get("configurable") or {}).get("thread_id")
        if isinstance(run_config, Mapping)
        else None
    )
    resolved_thread_id = thread_id or configured_thread_id or str(uuid.uuid4())
    langgraph_config = _merge_langgraph_config(
        agent_config, thread_id=resolved_thread_id, run_config=run_config
    )

    _emit_metadata_event(
        "llm_request",
        provider=resolved_settings.provider,
        model=resolved_settings.model,
        messages=message_count,
        streaming=bool(resolved_settings.streaming),
    )
    emit_agent_status(pres, AGENT_STATUS_THINKING, "agent")

    def _base_result(**kwargs: Any) -> AgentRunResult:
        return AgentRunResult(
            model=resolved_settings.model,
            provider=resolved_settings.provider,
            thread_id=resolved_thread_id,
            **kwargs,
        )

    def _failure(
        *,
        status: AgentRunStatus,
        error: str,
        error_type: str,
        messages: Sequence[Any] | None = None,
        streamed_text: str = "",
        stream_truncated: bool = False,
        tool_calls: Sequence[str] | None = None,
    ) -> AgentRunResult:
        _emit_metadata_event(
            "llm_error",
            provider=resolved_settings.provider,
            model=resolved_settings.model,
            error=error,
            error_type=error_type,
        )
        emit_agent_status(pres, AGENT_STATUS_ERROR, error_type)
        return _base_result(
            text="",
            status=status,
            completed=False,
            error=error,
            messages=list(messages or ()),
            streamed_text=streamed_text,
            stream_truncated=stream_truncated,
            tool_calls=list(tool_calls or ()),
        )

    with ExitStack() as stack:
        display = None
        if pres is not None and resolved_settings.streaming:
            stream_method = getattr(pres, "streaming", None)
            if callable(stream_method):
                try:
                    display = stack.enter_context(
                        stream_method("Response", visible=visible)
                    )
                except Exception:  # noqa: BLE001 - presentation is best-effort
                    display = None

        bounded = _BoundedStream(
            max_chars=resolved_settings.max_stream_chars,
            max_chunk_chars=resolved_settings.max_stream_chunk_chars,
            on_content=on_content,
            display=display,
        )
        responding_emitted = False
        truncated_event_emitted = False
        final_state: Any = None
        try:
            if resolved_settings.streaming:
                stream_iter = agent.stream(
                    input_state,
                    config=langgraph_config,
                    stream_mode=["messages", "values"],
                )
                for item in stream_iter:
                    if not isinstance(item, tuple) or len(item) != 2:
                        continue
                    mode, payload = item
                    if mode == "values":
                        if isinstance(payload, Mapping) and "messages" in payload:
                            final_state = payload
                        continue
                    if mode != "messages":
                        continue
                    if isinstance(payload, tuple) and len(payload) == 2:
                        message, metadata = payload
                    else:
                        message, metadata = payload, {}
                    if not _is_visible_model_event(message, metadata):
                        continue
                    text = visible_message_text(message)
                    if not text:
                        continue
                    if not responding_emitted:
                        emit_agent_status(pres, AGENT_STATUS_RESPONDING, "response")
                        responding_emitted = True
                    was_truncated = bounded.truncated
                    bounded.forward(text)
                    if bounded.truncated and not was_truncated and not truncated_event_emitted:
                        truncated_event_emitted = True
                        _emit_metadata_event(
                            "llm_stream_truncated",
                            provider=resolved_settings.provider,
                            model=resolved_settings.model,
                            max_stream_chars=resolved_settings.max_stream_chars,
                        )
            else:
                final_state = agent.invoke(input_state, config=langgraph_config)
        except Exception as exc:  # noqa: BLE001 - provider/response failures are recoverable
            error = summarize_agent_error(exc, extra_secrets=extra_secrets)
            return _failure(
                status=AgentRunStatus.ERROR,
                error=error,
                error_type=type(exc).__name__,
                streamed_text=bounded.text,
                stream_truncated=bounded.truncated,
            )

        messages = _extract_messages(final_state)
        tool_calls = _tool_call_names(messages)
        ai_messages = [message for message in messages if _is_ai_message(message)]

        if not messages or not ai_messages:
            return _failure(
                status=AgentRunStatus.INVALID_RESPONSE,
                error="Agent returned no assistant response.",
                error_type="invalid_response",
                messages=messages,
                streamed_text=bounded.text,
                stream_truncated=bounded.truncated,
                tool_calls=tool_calls,
            )

        final_ai = ai_messages[-1]
        final_calls = getattr(final_ai, "tool_calls", None) or []
        if final_calls:
            return _failure(
                status=AgentRunStatus.INVALID_RESPONSE,
                error="Agent stopped on a tool-call request without a final response.",
                error_type="invalid_response",
                messages=messages,
                streamed_text=bounded.text,
                stream_truncated=bounded.truncated,
                tool_calls=tool_calls,
            )

        final_text = visible_message_text(final_ai).strip()
        if not final_text:
            return _failure(
                status=AgentRunStatus.INVALID_RESPONSE,
                error="LLM returned an empty final response without tool calls.",
                error_type="invalid_response",
                messages=messages,
                streamed_text=bounded.text,
                stream_truncated=bounded.truncated,
                tool_calls=tool_calls,
            )

        _emit_metadata_event(
            "llm_response",
            provider=resolved_settings.provider,
            model=resolved_settings.model,
            response_chars=len(final_text),
            tool_calls=tool_calls,
            streamed_chars=bounded.total_chars,
            stream_truncated=bounded.truncated,
        )
        emit_agent_status(pres, AGENT_STATUS_IDLE, "complete")
        return _base_result(
            text=final_text,
            status=AgentRunStatus.COMPLETE,
            completed=True,
            messages=messages,
            streamed_text=bounded.text,
            stream_truncated=bounded.truncated,
            tool_calls=tool_calls,
        )


def run_agent(
    agent: Any,
    user_input: Any,
    *,
    settings: ModelSettings | None = None,
    agent_config: AgentConfig | None = None,
    presenter: Any = None,
    stream_visible: bool | None = None,
    on_content: Callable[[str], None] | None = None,
    thread_id: str | None = None,
    run_config: Mapping[str, Any] | None = None,
) -> AgentRunResult:
    """Run one isolated thread and tag its events with the same thread ID."""
    configured_thread_id = None
    if isinstance(run_config, Mapping):
        configurable = run_config.get("configurable")
        if isinstance(configurable, Mapping):
            configured_thread_id = configurable.get("thread_id")
    resolved_thread_id = thread_id or configured_thread_id or str(uuid.uuid4())
    if not isinstance(resolved_thread_id, str) or not resolved_thread_id.strip():
        raise ValueError("thread_id must be a non-empty string.")
    resolved_thread_id = resolved_thread_id.strip()
    session_token = events.set_session_id(resolved_thread_id)
    try:
        return _run_agent(
            agent,
            user_input,
            settings=settings,
            agent_config=agent_config,
            presenter=presenter,
            stream_visible=stream_visible,
            on_content=on_content,
            thread_id=resolved_thread_id,
            run_config=run_config,
        )
    finally:
        events.reset_session_id(session_token)


class AgentFactory:
    """Build provider-neutral LangChain agents from typed settings."""

    def __init__(self, config: AgentConfig | None = None) -> None:
        self.config = config or AgentConfig.from_environment()

    def build_model(self, *, model: Any | None = None) -> Any:
        """Return the configured chat model or the injected model instance."""
        return create_chat_model(self.config.model, model=model)

    def build_agent(
        self,
        *,
        model: Any | None = None,
        tools: Sequence[Any] | None = None,
        execution_service: Any | None = None,
        checkpointer: Any = None,
        middleware: Sequence[Any] = (),
        debug: bool = False,
    ) -> Any:
        """Construct a LangChain agent using the supported ``create_agent`` API.

        Without ``execution_service`` no registered HashCode tools are exposed;
        callers may pass an explicit tool list (for tests or custom tools).
        With an ``execution_service`` and ``tools=None``, only the configured
        mode's registry-backed adapters are offered and all calls flow through
        the trusted runtime execution pipeline and its ordered batch middleware.
        """
        chat_model = self.build_model(model=model)
        system_prompt = build_system_prompt(
            self.config.agent_mode,
            project_instructions=self.config.project_instructions,
        )
        retry_middleware = RetryObservabilityMiddleware(
            max_retries=self.config.model.max_retries,
            retry_base_delay=self.config.model.retry_base_delay,
        )
        if tools is None and execution_service is not None:
            combined_tools = build_registry_tools(
                execution_service, mode=self.config.agent_mode
            )
        else:
            combined_tools = list(tools or ())

        user_middleware = list(middleware or ())
        context_middleware = next(
            (item for item in user_middleware if isinstance(item, ContextCompactionMiddleware)),
            None,
        )
        if context_middleware is None:
            context_middleware = ContextCompactionMiddleware(
                system_prompt=system_prompt,
                tools=combined_tools,
            )
            user_middleware.insert(0, context_middleware)
        has_tool_middleware = any(
            isinstance(item, ToolExecutionMiddleware) for item in user_middleware
        )
        combined_middleware: list[Any] = [retry_middleware]
        if execution_service is not None and not has_tool_middleware:
            combined_middleware.append(ToolExecutionMiddleware(execution_service))
        combined_middleware.extend(user_middleware)
        return _create_agent(
            model=chat_model,
            tools=combined_tools,
            system_prompt=system_prompt,
            middleware=combined_middleware,
            checkpointer=checkpointer,
            debug=bool(debug),
            name=self.config.name,
        )

    def run(
        self,
        user_input: Any,
        *,
        model: Any | None = None,
        tools: Sequence[Any] | None = None,
        execution_service: Any | None = None,
        checkpointer: Any = None,
        middleware: Sequence[Any] = (),
        presenter: Any = None,
        stream_visible: bool | None = None,
        on_content: Callable[[str], None] | None = None,
        thread_id: str | None = None,
        run_config: Mapping[str, Any] | None = None,
        debug: bool = False,
    ) -> AgentRunResult:
        """Build and run one agent interaction."""
        agent = self.build_agent(
            model=model,
            tools=tools,
            execution_service=execution_service,
            checkpointer=checkpointer,
            middleware=middleware,
            debug=debug,
        )
        return run_agent(
            agent,
            user_input,
            settings=self.config.model,
            agent_config=self.config,
            presenter=presenter,
            stream_visible=stream_visible,
            on_content=on_content,
            thread_id=thread_id,
            run_config=run_config,
        )


def build_agent(
    config: AgentConfig | ModelSettings | None = None,
    *,
    model: Any | None = None,
    tools: Sequence[Any] | None = None,
    execution_service: Any | None = None,
    checkpointer: Any = None,
    middleware: Sequence[Any] = (),
    debug: bool = False,
) -> Any:
    """Convenience wrapper around :class:`AgentFactory.build_agent`."""
    if isinstance(config, ModelSettings):
        agent_config = AgentConfig(model=config)
    elif config is None:
        agent_config = AgentConfig.from_environment()
    else:
        agent_config = config
    return AgentFactory(agent_config).build_agent(
        model=model,
        tools=tools,
        execution_service=execution_service,
        checkpointer=checkpointer,
        middleware=middleware,
        debug=debug,
    )


__all__ = [
    "AgentConfig",
    "AgentFactory",
    "AgentRunResult",
    "AgentRunStatus",
    "ModelSettings",
    "RetryObservabilityMiddleware",
    "build_agent",
    "create_chat_model",
    "is_transient_error",
    "run_agent",
    "summarize_agent_error",
    "visible_message_text",
]
