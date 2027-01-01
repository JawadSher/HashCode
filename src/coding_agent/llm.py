"""Groq LLM client wrapper for the coding agent."""

from __future__ import annotations

import time
from typing import Any

from groq import Groq

from .config import GROQ_API_KEY, GROQ_MODEL, LLM_MAX_RETRIES, LLM_RETRY_BASE_DELAY
from .events import emit_event
from .tool_calls import normalize_raw_arguments, parse_tool_arguments
from .tools.registry import ToolRegistry, validate_schema_arguments

# Session-restored model override for the legacy Groq client. ``None`` keeps
# the configured default so non-session callers behave exactly as before.
_active_model: str | None = None


def set_active_model(model: str | None) -> None:
    """Override the model used by new ``LLMClient`` instances without an argument."""
    global _active_model
    text = str(model).strip() if model is not None else ""
    _active_model = text or None


def get_active_model() -> str | None:
    return _active_model


def _emit_retry_metadata(event_type: str, **fields: Any) -> None:
    """Record retry metadata without ever interrupting the LLM call path."""
    try:
        emit_event(event_type, **fields)
    except Exception:  # noqa: BLE001 - observability must never break retries
        pass


def _extract_tool_schemas(
    tools: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Return {function name: parameters schema} for offered tool definitions."""
    schemas: dict[str, dict[str, Any]] = {}
    for index, definition in enumerate(tools):
        if not isinstance(definition, dict):
            raise ValueError(f"Tool definition at index {index} must be an object.")
        definition_type = definition.get("type", "function")
        if definition_type != "function":
            raise ValueError(
                f"Tool definition at index {index} must have type 'function'."
            )
        function = definition.get("function")
        if not isinstance(function, dict):
            raise ValueError(
                f"Tool definition at index {index} is missing a function object."
            )
        name = function.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"Tool definition at index {index} has no name.")
        parameters = function.get("parameters")
        if not isinstance(parameters, dict):
            parameters = {"type": "object", "properties": {}}
        schemas[name] = parameters
    return schemas


def _normalize_tool_call(
    raw_call: Any,
    index: int,
    schemas: dict[str, dict[str, Any]],
    registry: ToolRegistry | None,
) -> dict[str, Any]:
    """Parse and validate one provider tool call without raising.

    The result is the normalized shape consumed by the dynamic runtime. It keeps
    both parsed arguments (for execution) and the raw JSON text (for the
    assistant message sent back to the provider), plus validation metadata so
    malformed or invalid calls can be answered with a structured error.
    """
    call_id = str(getattr(raw_call, "id", None) or f"call_{index}")
    function = getattr(raw_call, "function", None)
    raw_name = getattr(function, "name", None) if function is not None else None
    name = raw_name.strip() if isinstance(raw_name, str) else ""
    raw_value = getattr(function, "arguments", "") if function is not None else ""
    arguments, parse_error = parse_tool_arguments(raw_value)
    raw_arguments = normalize_raw_arguments(raw_value)

    validation_errors: list[str] = []
    error_type: str | None = None

    if not name:
        validation_errors = ["Tool call is missing a function name."]
        error_type = "invalid_tool_call"
    elif name not in schemas:
        validation_errors = [f"Unknown tool: {name}"]
        error_type = "unknown_tool"
    elif registry is not None and registry.get(name) is None:
        validation_errors = [f"Unknown tool: {name}"]
        error_type = "unknown_tool"
    elif parse_error:
        error_type = "malformed_arguments"
    else:
        spec = registry.get(name) if registry is not None else None
        schema = spec.parameters if spec is not None else schemas[name]
        validation_errors = validate_schema_arguments(schema, arguments)
        if validation_errors:
            error_type = "invalid_arguments"

    return {
        "id": call_id,
        "name": name,
        "arguments": arguments,
        "raw_arguments": raw_arguments,
        "parse_error": parse_error,
        "validation_errors": validation_errors,
        "valid": parse_error is None and not validation_errors,
        "error_type": error_type,
    }


def _is_transient(exc: Exception) -> bool:
    """Return True for retryable provider failures (rate limit, 5xx, network)."""
    status = getattr(exc, "status_code", None) or getattr(exc, "status", None)
    if isinstance(status, int) and (status == 429 or status >= 500):
        return True
    message = str(exc).lower()
    return any(
        marker in message
        for marker in ("429", "rate_limit", "timeout", "connection", "temporarily")
    )


class LLMClient:
    """Thin wrapper around the Groq client for chat completions."""

    def __init__(
        self, api_key: str | None = None, model: str | None = None
    ) -> None:
        if api_key is None:
            api_key = GROQ_API_KEY
        if model is None:
            model = _active_model or GROQ_MODEL
        if not api_key:
            raise ValueError(
                "GROQ_API_KEY is not configured. Run 'hashcode setup' "
                "or set it in your .env file."
            )
        self._client = Groq(api_key=api_key)
        self.model = model

    def _create_with_retry(self, **kwargs: Any) -> Any:
        """Call the completions API, retrying transient failures with backoff."""
        attempt = 0
        while True:
            try:
                return self._client.chat.completions.create(**kwargs)
            except Exception as exc:  # noqa: BLE001
                attempt += 1
                if not _is_transient(exc):
                    raise
                if attempt > LLM_MAX_RETRIES:
                    _emit_retry_metadata(
                        "llm_retry_exhausted",
                        attempt=attempt,
                        max_retries=LLM_MAX_RETRIES,
                        error_type=type(exc).__name__,
                    )
                    raise
                delay = LLM_RETRY_BASE_DELAY * (2 ** (attempt - 1))
                _emit_retry_metadata(
                    "llm_retry",
                    attempt=attempt,
                    max_retries=LLM_MAX_RETRIES,
                    delay=delay,
                    error_type=type(exc).__name__,
                )
                time.sleep(delay)

    def chat(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
        max_tokens: int = 2048,
        log_section: str = "LLM Response",
        stream: bool = False,
        on_reasoning: Any = None,
        on_content: Any = None,
    ) -> str:
        """Send a chat completion request and return the assistant's reply text.

        When streaming, ``on_content`` receives each visible content delta as
        it arrives. Provider reasoning deltas are intentionally ignored so
        private chain-of-thought is never shown or logged.
        """
        if not stream:
            response = self._create_with_retry(
                model=self.model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            content = response.choices[0].message.content or ""
            return content

        chunks: list[str] = []
        stream_response = self._create_with_retry(
            model=self.model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
        )
        for event in stream_response:
            if not event.choices:
                continue
            delta = event.choices[0].delta
            chunk = getattr(delta, "content", None)
            if not chunk:
                continue
            chunks.append(chunk)
            if callable(on_content):
                on_content(chunk)
        return "".join(chunks)

    def stream_chat(
        self,
        messages: list[dict[str, str]],
        *,
        on_reasoning: Any = None,
        on_content: Any = None,
        log_section: str = "LLM Response",
        temperature: float = 0.2,
        max_tokens: int = 2048,
    ) -> str:
        """Stream a chat completion, forwarding deltas to optional callbacks."""
        return self.chat(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            log_section=log_section,
            stream=True,
            on_reasoning=on_reasoning,
            on_content=on_content,
        )

    def structured_chat(
        self,
        messages: list[dict[str, str]],
        response_format: type[Any],
        temperature: float = 0.2,
        max_tokens: int = 2048,
    ) -> Any:
        """Send a chat completion request with a structured response format."""
        response = self._create_with_retry(
            model=self.model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            response_format=response_format,
        )
        content = response.choices[0].message.content or ""
        return content

    def chat_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 2048,
        log_section: str = "Agent Tool Loop",
        *,
        model: str | None = None,
        tool_choice: str = "auto",
        registry: ToolRegistry | None = None,
    ) -> dict[str, Any]:
        """Send a chat request with native Groq/OpenAI-style tool definitions.

        ``messages`` is the conversation, ``tools`` is a list of
        ``{"type": "function", "function": {...}}`` definitions, and model
        configuration can be overridden with ``model``, ``temperature`` and
        ``max_tokens``. When ``registry`` is supplied, returned calls are also
        checked against its registered tool schemas.

        The response is normalized as::

            {
                "content": str,
                "tool_calls": [
                    {
                        "id": str,
                        "name": str,
                        "arguments": dict,
                        "raw_arguments": str,
                        "parse_error": str | None,
                        "validation_errors": list[str],
                        "valid": bool,
                        "error_type": str | None,
                    }
                ],
                "finish_reason": str | None,
                "has_tool_calls": bool,
            }

        Malformed JSON, unknown tools, and schema-invalid arguments are reported
        in-band instead of raising. This client never executes tools and never
        checks permissions.
        """
        if not isinstance(tools, (list, tuple)):
            raise ValueError("tools must be a list of tool definitions.")
        tool_definitions = list(tools)
        schemas = _extract_tool_schemas(tool_definitions)

        request: dict[str, Any] = {
            "model": model or self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tool_definitions:
            request["tools"] = tool_definitions
            request["tool_choice"] = tool_choice

        response = self._create_with_retry(**request)
        choices = getattr(response, "choices", None) or []
        if not choices:
            raise ValueError("Groq response contained no choices.")
        choice = choices[0]
        message = getattr(choice, "message", None)
        if message is None:
            raise ValueError("Groq response did not contain an assistant message.")

        raw_content = getattr(message, "content", None)
        content = raw_content if isinstance(raw_content, str) else ""
        finish_reason = getattr(choice, "finish_reason", None)
        if finish_reason is not None:
            finish_reason = str(finish_reason)
        raw_calls = getattr(message, "tool_calls", None) or []
        tool_calls = [
            _normalize_tool_call(call, index, schemas, registry)
            for index, call in enumerate(raw_calls)
        ]

        return {
            "content": content,
            "tool_calls": tool_calls,
            "finish_reason": finish_reason,
            "has_tool_calls": bool(tool_calls),
        }
