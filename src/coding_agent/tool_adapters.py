"""LangChain adapters for HashCode's registry-backed tools.

Every model-visible tool is derived from a :class:`ToolSpec` in the existing
registry.  Adapters only expose the registry schema/metadata and delegate all
execution to :class:`ToolExecutionService`, which routes through the existing
runtime validator, permission engine, approval flow, evidence cache, change
journal and result normalization.  No adapter calls a registry handler
directly.

The middleware answers a model's pending tool calls as one ordered batch
through the same trusted service.  This preserves exact call order and
correlation IDs while keeping the runtime's safe-read concurrency and
mutation-barrier semantics (``create_agent`` would otherwise dispatch each
call as an independent concurrent tool task).
"""

from __future__ import annotations

import asyncio
import copy
import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import StructuredTool
from pydantic import ConfigDict, Field

from .modes import mode_tool_names
from .runtime.tool_executor import (
    ToolCall,
    ToolExecutionService,
    parse_tool_call,
    serialize_tool_envelope,
)
from .tools.registry import REGISTRY, ToolRegistry, ToolSpec, tool_error_result

_TOOL_INPUT_KWARG = "__hashcode_tool_input__"
_TOOL_CALL_ID_KWARG = "__hashcode_tool_call_id__"


def _generated_call_id() -> str:
    return f"call_{uuid.uuid4().hex[:12]}"


def tool_call_from_langchain(
    raw_call: Mapping[str, Any],
    *,
    index: int = 0,
) -> ToolCall:
    """Convert one LangChain normalized tool-call dict into a ``ToolCall``.

    Correlation IDs are preserved exactly.  Missing IDs receive a generated
    fallback; malformed arguments are passed through ``parse_tool_call`` so the
    trusted executor returns its normal structured parse error instead of the
    adapter raising.
    """
    if isinstance(raw_call, Mapping):
        call_id = raw_call.get("id")
        name = raw_call.get("name")
        if "args" in raw_call:
            arguments = raw_call.get("args")
        else:
            arguments = raw_call.get("arguments", {})
    else:
        call_id = None
        name = None
        arguments = {}
    return parse_tool_call(
        {
            "id": str(call_id) if call_id not in (None, "") else (
                f"call_{index}" if index else _generated_call_id()
            ),
            "name": str(name or ""),
            "arguments": arguments,
        }
    )


def tool_call_from_tool_input(
    spec: ToolSpec,
    tool_input: Any,
    *,
    tool_call_id: str | None = None,
) -> ToolCall:
    """Convert a LangChain tool invocation input into a ``ToolCall``."""
    return parse_tool_call(
        {
            "id": str(tool_call_id) if tool_call_id not in (None, "") else _generated_call_id(),
            "name": spec.name,
            "arguments": tool_input,
        }
    )


def tool_message_for_result(
    call: ToolCall,
    envelope: Mapping[str, Any],
    *,
    max_chars: int,
) -> ToolMessage:
    """Map one executor envelope to a bounded model-visible ``ToolMessage``."""
    content = serialize_tool_envelope(dict(envelope), max_chars)
    return ToolMessage(
        content=content,
        name=call.name,
        tool_call_id=call.id,
        status="success" if envelope.get("success") else "error",
    )


def offered_registry_tool_names(
    service: ToolExecutionService,
    *,
    mode: str | None = None,
    registry: ToolRegistry | None = None,
) -> tuple[str, ...]:
    """Return registered names offered by both the service mode and registry."""
    active_registry = registry if registry is not None else service.registry
    if not isinstance(active_registry, ToolRegistry):
        active_registry = getattr(service, "registry", REGISTRY)
    service_names = set(service.offered_tool_names())
    if mode is not None:
        ordered = mode_tool_names(mode)
    else:
        # ``offered_tool_names`` already intersects policy and session modes.
        ordered = service.offered_tool_names()
    names: list[str] = []
    seen: set[str] = set()
    for name in ordered:
        if name in seen or name not in service_names:
            continue
        if active_registry.get(name) is None:
            continue
        seen.add(name)
        names.append(name)
    return tuple(names)


class RegistryToolAdapter(StructuredTool):
    """A ``StructuredTool`` whose schema comes from the HashCode registry.

    The raw JSON schema is preserved exactly for model-facing tool binding.
    Parsing/validation is deliberately not reimplemented here: the adapter
    forwards the raw input to the trusted executor, which owns validation,
    policy, approvals and bounded result envelopes.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    service: ToolExecutionService = Field(exclude=True)
    spec: ToolSpec = Field(exclude=True)

    def _to_args_and_kwargs(
        self, tool_input: str | dict[str, Any], tool_call_id: str | None
    ) -> tuple[tuple[str, ...], dict[str, Any]]:
        # Bypass schema/Pydantic validation so malformed model input reaches
        # the executor and becomes a structured invalid-arguments envelope.
        return (), {
            _TOOL_INPUT_KWARG: tool_input,
            _TOOL_CALL_ID_KWARG: tool_call_id,
        }

    def _run(self, *args: Any, **kwargs: Any) -> Any:
        if _TOOL_INPUT_KWARG in kwargs:
            tool_input = kwargs.pop(_TOOL_INPUT_KWARG)
            tool_call_id = kwargs.pop(_TOOL_CALL_ID_KWARG, None)
        elif args:
            tool_input = args[0] if len(args) == 1 else list(args)
            tool_call_id = kwargs.pop(_TOOL_CALL_ID_KWARG, None)
        else:
            tool_input = {}
            tool_call_id = kwargs.pop(_TOOL_CALL_ID_KWARG, None)
        call = tool_call_from_tool_input(
            self.spec,
            tool_input,
            tool_call_id=tool_call_id,
        )
        envelope = self.service.execute(call)
        content = serialize_tool_envelope(
            envelope, self.service.max_output_chars
        )
        if tool_call_id:
            return ToolMessage(
                content=content,
                name=self.spec.name,
                tool_call_id=str(tool_call_id),
                status="success" if envelope.get("success") else "error",
            )
        return content


def build_registry_tool(
    spec: ToolSpec,
    service: ToolExecutionService,
) -> RegistryToolAdapter:
    """Build one registry-backed adapter for ``spec``."""
    metadata: dict[str, Any] = {
        "hashcode_tool": spec.name,
        "category": spec.category,
        "permission": spec.permission,
        "risk": spec.risk,
        "read_only": bool(spec.read_only),
    }
    if spec.operation:
        metadata["operation"] = spec.operation
    if spec.approval_stage:
        metadata["approval_stage"] = spec.approval_stage
    return RegistryToolAdapter(
        name=spec.name,
        description=f"[{spec.category}] {spec.description}",
        args_schema=copy.deepcopy(spec.parameters),
        service=service,
        spec=spec,
        metadata=metadata,
    )


def build_registry_tools(
    service: ToolExecutionService,
    *,
    mode: str | None = None,
    registry: ToolRegistry | None = None,
) -> list[RegistryToolAdapter]:
    """Build adapters for exactly the mode-offered registered tools."""
    active_registry = registry if registry is not None else service.registry
    if not isinstance(active_registry, ToolRegistry):
        active_registry = getattr(service, "registry", REGISTRY)
    tools: list[RegistryToolAdapter] = []
    for name in offered_registry_tool_names(
        service, mode=mode, registry=active_registry
    ):
        spec = active_registry.get(name)
        if spec is not None:
            tools.append(build_registry_tool(spec, service))
    return tools


def _is_ai_message(message: Any) -> bool:
    if isinstance(message, (AIMessage,)):
        return True
    return str(getattr(message, "type", "") or "") in {"ai", "AIMessage"}


def _pending_tool_calls(messages: Sequence[Any]) -> list[ToolCall]:
    """Return unanswered calls from the last AI message, in model order."""
    last_index = -1
    last_ai = None
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        if _is_ai_message(message):
            last_index = index
            last_ai = message
            break
    if last_ai is None:
        return []
    raw_calls = getattr(last_ai, "tool_calls", None) or []
    if not isinstance(raw_calls, (list, tuple)) or not raw_calls:
        return []
    answered_ids = {
        str(getattr(message, "tool_call_id", ""))
        for message in messages[last_index + 1 :]
        if isinstance(message, ToolMessage)
    }
    pending: list[ToolCall] = []
    for raw_call in raw_calls:
        if not isinstance(raw_call, Mapping):
            continue
        raw_id = raw_call.get("id")
        call_id = str(raw_id) if raw_id not in (None, "") else ""
        if call_id and call_id in answered_ids:
            continue
        pending.append(
            tool_call_from_langchain(
                raw_call, index=len(pending)
            )
        )
    return pending


class ToolExecutionMiddleware(AgentMiddleware):
    """Execute pending tool calls through the trusted service in model order.

    Returning ``ToolMessage`` state updates for every pending call prevents
    ``create_agent`` from dispatching them as independent concurrent
    ``ToolNode`` tasks and routes directly back to the model.  Calls already
    answered by matching ``ToolMessage`` IDs are skipped, matching
    ``create_agent``'s pending-call filter.
    """

    def __init__(self, service: ToolExecutionService) -> None:
        super().__init__()
        self.service = service
        self.tools: list[Any] = []

    def _execute_state(self, state: Any) -> dict[str, Any] | None:
        if not isinstance(state, Mapping):
            return None
        messages = state.get("messages")
        if not isinstance(messages, (list, tuple)):
            return None
        calls = _pending_tool_calls(list(messages))
        if not calls:
            return None

        session = getattr(self.service, "session", None)
        limit = getattr(session, "max_tool_calls_per_turn", None)
        if isinstance(limit, int) and not isinstance(limit, bool) and limit >= 0:
            allowed_calls = calls[:limit]
            extra_calls = calls[limit:]
        else:
            allowed_calls = calls
            extra_calls = []

        envelopes = (
            list(self.service.execute_many(allowed_calls)) if allowed_calls else []
        )
        # Every pending call must receive exactly one ToolMessage so the model
        # can always correlate outcomes and ``create_agent`` never dispatches an
        # unanswered call concurrently through a fallback ToolNode.
        produced: list[dict[str, Any]] = []
        for index, call in enumerate(allowed_calls):
            if index < len(envelopes):
                produced.append(envelopes[index])
            else:
                produced.append(
                    tool_error_result(
                        call.name,
                        f"Tool '{call.name}' returned no execution result.",
                        error_type="execution_error",
                    )
                )
        for call in extra_calls:
            produced.append(
                tool_error_result(
                    call.name,
                    (
                        f"Too many tool calls in one turn; only the first "
                        f"{limit} were considered."
                    ),
                    error_type="tool_call_limit",
                    limit_exceeded=True,
                )
            )

        tool_messages = [
            tool_message_for_result(
                call,
                envelope,
                max_chars=self.service.max_output_chars,
            )
            for call, envelope in zip(calls, produced)
        ]
        return {"messages": tool_messages}

    def after_model(self, state: Any, runtime: Any = None) -> dict[str, Any] | None:
        return self._execute_state(state)

    async def aafter_model(
        self, state: Any, runtime: Any = None
    ) -> dict[str, Any] | None:
        return await asyncio.to_thread(self._execute_state, state)


__all__ = [
    "RegistryToolAdapter",
    "ToolExecutionMiddleware",
    "build_registry_tool",
    "build_registry_tools",
    "offered_registry_tool_names",
    "tool_call_from_langchain",
    "tool_call_from_tool_input",
    "tool_message_for_result",
]
