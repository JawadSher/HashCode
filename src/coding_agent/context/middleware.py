"""Bound and compact LangChain message state before each model request."""

from __future__ import annotations

import json
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    RemoveMessage,
    SystemMessage,
    ToolMessage,
)
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from ..config import CONTEXT_TOKEN_BUDGET
from ..context.compaction import (
    ContextCompaction,
    compact_messages,
    enforce_context_budget,
    estimate_message_tokens,
)
from ..events import emit_event


def _message_dict(message: AnyMessage | dict[str, Any]) -> dict[str, Any]:
    """Convert supported LangChain message data to compactor format."""
    if isinstance(message, dict):
        data = dict(message)
        role = data.get("role", data.get("type", ""))
        data["role"] = {"human": "user", "ai": "assistant"}.get(role, role)
        return data

    role = {"human": "user", "ai": "assistant"}.get(
        getattr(message, "type", ""), getattr(message, "type", "unknown")
    )
    data: dict[str, Any] = {"role": role, "content": getattr(message, "content", "")}
    if getattr(message, "id", None):
        data["id"] = message.id
    if isinstance(message, AIMessage) and message.tool_calls:
        data["tool_calls"] = [
            {
                "id": call.get("id"),
                "type": "function",
                "function": {
                    "name": call.get("name", ""),
                    "arguments": call.get("args", {}),
                },
            }
            for call in message.tool_calls
        ]
    if isinstance(message, ToolMessage):
        data.update(
            tool_call_id=message.tool_call_id,
            name=message.name,
            status=message.status,
        )
    # Provider-private reasoning is intentionally excluded; selected metadata
    # required to reconstruct tool-call groups is kept above.
    return data


def _to_message(data: dict[str, Any]) -> AnyMessage:
    role = data.get("role")
    content = data.get("content", "")
    message_id = data.get("id")
    kwargs = {"id": message_id} if message_id else {}
    if role == "system":
        return SystemMessage(content=content, **kwargs)
    if role == "user":
        return HumanMessage(content=content, **kwargs)
    if role == "assistant":
        calls = []
        for call in data.get("tool_calls", ()):
            if not isinstance(call, dict):
                continue
            function = call.get("function", {})
            if not isinstance(function, dict):
                continue
            args = function.get("arguments", {})
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except (TypeError, ValueError):
                    args = {"_raw": args}
            calls.append(
                {
                    "id": call.get("id") or "",
                    "name": function.get("name") or "",
                    "args": args if isinstance(args, dict) else {},
                    "type": "tool_call",
                }
            )
        return AIMessage(content=content, tool_calls=calls, **kwargs)
    if role == "tool":
        return ToolMessage(
            content=content,
            tool_call_id=data.get("tool_call_id", ""),
            name=data.get("name") or "tool",
            status=data.get("status", "success"),
            **kwargs,
        )
    raise ValueError(f"Unsupported message role for context compaction: {role!r}")


def _protected_facts(state: dict[str, Any]) -> dict[str, Any]:
    """Select bounded task facts; never copy arbitrary state into summaries."""
    allowed = (
        "user_request",
        "task_summary",
        "root_cause",
        "project_directory",
        "pending_tasks",
        "planned_operations",
        "approved_operations",
        "approval_receipts",
        "pending_approvals",
        "approval_references",
        "approval_ids",
        "approval_status",
        "modified_files",
        "deleted_paths",
        "validation_errors",
        "test_results",
        "lint_results",
        "verification_diagnostics",
        "verification_steps",
        "verification_diff",
        "retry_count",
        "max_retries",
        "permission_mode",
        "agent_mode",
    )
    facts = {key: state[key] for key in allowed if state.get(key) not in (None, "", [], {})}
    pending_approval_refs = [
        facts.pop(key)
        for key in ("pending_approvals", "approval_references", "approval_ids")
        if facts.get(key) not in (None, "", [], {})
    ]
    if pending_approval_refs:
        facts["approval_decisions"] = [
            *([facts["approval_decisions"]] if facts.get("approval_decisions") else []),
            *pending_approval_refs,
        ]
    if "permission_mode" in facts:
        facts["security_policy"] = f"permission_mode={facts['permission_mode']}"
    return facts


class ContextCompactionMiddleware(AgentMiddleware):
    """Compact and hard-bound the conversation immediately before model calls.

    ``system_prompt``, tool schema descriptions, and ``response_reserve`` are
    charged against the same budget as messages. Checkpointed messages are
    compacted in place via LangGraph's remove-all message reducer, so a resumed
    thread uses the same bounded summary and tool evidence references.
    """

    def __init__(
        self,
        *,
        max_tokens: int = CONTEXT_TOKEN_BUDGET,
        threshold: float = 0.8,
        keep_recent_units: int = 3,
        system_prompt: str = "",
        tools: tuple[Any, ...] | list[Any] = (),
        response_reserve: int = 1024,
    ) -> None:
        super().__init__()
        if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens < 1:
            raise ValueError("max_tokens must be a positive integer")
        if not 0 < float(threshold) <= 1:
            raise ValueError("threshold must be greater than 0 and at most 1")
        if isinstance(keep_recent_units, bool) or keep_recent_units < 1:
            raise ValueError("keep_recent_units must be a positive integer")
        if isinstance(response_reserve, bool) or response_reserve < 0:
            raise ValueError("response_reserve must be a non-negative integer")
        self.max_tokens = max_tokens
        self.threshold = float(threshold)
        self.keep_recent_units = keep_recent_units
        self.response_reserve = response_reserve
        schema_data = []
        for tool in tools:
            schema = getattr(tool, "args_schema", None)
            schema_data.append(
                {
                    "name": getattr(tool, "name", "tool"),
                    "description": getattr(tool, "description", ""),
                    "schema": schema.model_json_schema()
                    if schema is not None and hasattr(schema, "model_json_schema")
                    else str(schema or ""),
                }
            )
        fixed = estimate_message_tokens(
            [{"role": "system", "content": system_prompt}, {"role": "system", "content": schema_data}]
        ) + response_reserve
        if fixed >= max_tokens:
            raise ValueError("System prompt, tool schemas, and response reserve exceed context budget")
        self.fixed_tokens = fixed
        self.message_budget = max_tokens - fixed
        self.tools: list[Any] = []

    def before_model(self, state: dict[str, Any], runtime: Any = None) -> dict[str, Any] | None:
        messages = state.get("messages")
        if not isinstance(messages, list) or not messages:
            return None
        normalized = [_message_dict(message) for message in messages]
        before = estimate_message_tokens(normalized)
        threshold_budget = max(1, int(self.message_budget * self.threshold))
        if before <= threshold_budget:
            return None

        facts = _protected_facts(state)
        summary = compact_messages(
            normalized,
            max_tokens=self.message_budget,
            threshold=self.threshold,
            keep_recent_units=self.keep_recent_units,
            protected_facts=facts,
        )
        bounded: ContextCompaction = enforce_context_budget(
            summary.messages,
            max_tokens=self.message_budget,
            protected_facts=facts,
        )
        if not bounded.within_budget:
            # The shared deterministic estimator must never permit an oversized
            # request. This is a configuration/state error, not a model call.
            raise ValueError("Context could not be reduced below the configured hard budget")

        emit_event(
            "context_compacted" if summary.compacted else "context_usage",
            tokens_before=before + self.fixed_tokens,
            tokens_after=bounded.estimated_tokens_after + self.fixed_tokens,
            max_tokens=self.max_tokens,
            removed_messages=summary.removed_messages,
            truncated_tool_messages=summary.truncated_tool_messages + bounded.truncated_tool_messages,
            summary_truncated=bounded.summary_truncated,
            within_budget=True,
            budget_enforced=bounded.budget_enforced,
            context_compactions=state.get("context_compactions", 0) + int(summary.compacted),
        )
        compacted_messages = [_to_message(message) for message in bounded.messages]
        # add_messages is a merge reducer. Explicitly clear old checkpointed
        # messages first so messages removed by compaction do not reappear.
        return {
            "messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *compacted_messages],
            "context_tokens": bounded.estimated_tokens_after + self.fixed_tokens,
            "context_compactions": state.get("context_compactions", 0) + int(summary.compacted),
        }

    async def abefore_model(self, state: dict[str, Any], runtime: Any = None) -> dict[str, Any] | None:
        return self.before_model(state, runtime)


def build_context_middleware(**kwargs: Any) -> ContextCompactionMiddleware:
    """Build the default context compaction middleware."""
    return ContextCompactionMiddleware(**kwargs)


__all__ = ["ContextCompactionMiddleware", "build_context_middleware"]
