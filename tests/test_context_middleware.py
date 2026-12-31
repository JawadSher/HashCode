from __future__ import annotations

import json
import unittest
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph.message import add_messages

from coding_agent.context.compaction import estimate_message_tokens
from coding_agent.context.middleware import ContextCompactionMiddleware


def _tool_turn(index: int, payload: str = "result") -> list[Any]:
    call_id = f"call-{index}"
    return [
        AIMessage(
            id=f"assistant-{index}",
            content="",
            tool_calls=[{"name": "read_file", "args": {"path": f"src/{index}.py"}, "id": call_id, "type": "tool_call"}],
        ),
        ToolMessage(
            id=f"tool-{index}",
            tool_call_id=call_id,
            name="read_file",
            content=json.dumps({"success": True, "tool": "read_file", "result": {"path": f"src/{index}.py", "content": payload}}),
        ),
    ]


class ContextMiddlewareTests(unittest.TestCase):
    def _middleware(self, **kwargs: Any) -> ContextCompactionMiddleware:
        return ContextCompactionMiddleware(
            max_tokens=kwargs.pop("max_tokens", 1200),
            system_prompt="You are a safe coding assistant.",
            response_reserve=32,
            keep_recent_units=1,
            **kwargs,
        )

    def test_hard_budget_and_tool_call_pair_integrity(self) -> None:
        messages: list[Any] = [SystemMessage(content="SECURITY POLICY"), HumanMessage(content="Fix src/0.py")]
        for index in range(8):
            messages.extend(_tool_turn(index, "large output " * 120))
        middleware = self._middleware(max_tokens=720)
        update = middleware.before_model({"messages": messages, "permission_mode": "ask"})
        self.assertIsNotNone(update)
        assert update is not None
        compacted = add_messages(messages, update["messages"])
        normalized = []
        for message in compacted:
            role = {"human": "user", "ai": "assistant"}.get(message.type, message.type)
            item = {"role": role, "content": message.content}
            if isinstance(message, AIMessage):
                item["tool_calls"] = [
                    {"id": call["id"], "function": {"name": call["name"], "arguments": call["args"]}}
                    for call in message.tool_calls
                ]
            if isinstance(message, ToolMessage):
                item["tool_call_id"] = message.tool_call_id
            normalized.append(item)
        ids = {
            call["id"]
            for item in normalized if item["role"] == "assistant"
            for call in item.get("tool_calls", [])
        }
        result_ids = {item["tool_call_id"] for item in normalized if item["role"] == "tool"}
        self.assertEqual(result_ids, ids)
        self.assertLessEqual(estimate_message_tokens(normalized) + middleware.fixed_tokens, 720)
        self.assertIn("SECURITY POLICY", json.dumps(normalized))

    def test_summary_and_protected_approval_facts_survive_restart_reconstruction(self) -> None:
        messages: list[Any] = [HumanMessage(id="request", content="Make the approved change and run tests")]
        for index in range(7):
            messages.extend(_tool_turn(index, "body " * 200))
        middleware = self._middleware(max_tokens=700)
        state = {
            "messages": messages,
            "user_request": "Make the approved change and run tests",
            "approval_status": "approved",
            "approval_receipts": [{"operation": "replace_text", "approved": True}],
            "pending_approvals": [{"approval_id": "approval-42", "status": "pending"}],
            "modified_files": ["src/app.py"],
        }
        update = middleware.before_model(state)
        self.assertIsNotNone(update)
        assert update is not None
        checkpoint_messages = add_messages(messages, update["messages"])
        restarted = middleware.before_model({"messages": checkpoint_messages, **{k: v for k, v in state.items() if k != "messages"}})
        if restarted:
            checkpoint_messages = add_messages(checkpoint_messages, restarted["messages"])
        rendered = "\n".join(str(message.content) for message in checkpoint_messages)
        self.assertIn("Compacted conversation summary", rendered)
        self.assertIn("approved", rendered)
        self.assertIn("approval-42", rendered)
        self.assertIn("src/app.py", rendered)
        self.assertLessEqual(
            estimate_message_tokens([{"role": {"human": "user", "ai": "assistant"}.get(m.type, m.type), "content": m.content} for m in checkpoint_messages]) + middleware.fixed_tokens,
            middleware.max_tokens,
        )

    def test_private_reasoning_is_removed_and_events_do_not_contain_content(self) -> None:
        messages: list[Any] = [HumanMessage(content="PRIVATE_REQUEST_SENTINEL " + "x" * 3000)]
        for index in range(5):
            messages.extend(_tool_turn(index, "PRIVATE_TOOL_SENTINEL " + "y" * 300))
        messages.append(AIMessage(content="visible", additional_kwargs={"reasoning_content": "PRIVATE_REASONING_SENTINEL"}))
        observed: list[dict[str, Any]] = []

        def capture(event_type: str, **fields: Any) -> None:
            observed.append({"type": event_type, **fields})

        middleware = self._middleware(max_tokens=500)
        from unittest.mock import patch

        with patch("coding_agent.context.middleware.emit_event", side_effect=capture):
            update = middleware.before_model({"messages": messages})
        self.assertIsNotNone(update)
        self.assertNotIn("content", json.dumps(observed))
        self.assertNotIn("PRIVATE_REASONING_SENTINEL", json.dumps(update, default=str))

    def test_config_rejects_budget_consumed_by_fixed_context(self) -> None:
        with self.assertRaises(ValueError):
            ContextCompactionMiddleware(max_tokens=100, system_prompt="s" * 1000, response_reserve=10)


if __name__ == "__main__":
    unittest.main()
