"""Regression tests for TASK-05: hard context bounds and structured truncation."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from coding_agent.context.compaction import (
    _merge_summary_text,
    _structured_tool_content,
    compact_messages,
    enforce_context_budget,
    estimate_message_tokens,
    estimate_tokens,
)
from coding_agent.modes import STARTER_TOOL_NAMES
from coding_agent.permissions import PermissionPolicy
from coding_agent.runtime.agent_loop import (
    _serialize_tool_message,
    run_agent_loop,
)
from coding_agent.runtime.evidence import EvidenceStore
from coding_agent.runtime.session import AgentSession
from coding_agent.tools.registry import REGISTRY, truncate_tool_result


class _ScriptedLLM:
    def __init__(self, replies: list[dict]) -> None:
        self.replies = list(replies)
        self.requests: list[list[dict]] = []

    def chat_with_tools(self, messages, tools, **kwargs):
        self.requests.append(json.loads(json.dumps(messages)))
        return self.replies.pop(0)


def _run_loop(
    replies: list[dict],
    project_dir: str,
    *,
    session: AgentSession | None = None,
    max_context_tokens: int = 24000,
    project_instructions: str = "",
    preloaded_evidence: str = "",
    user_request: str = "fix the bug",
):
    llm = _ScriptedLLM(replies)
    result = run_agent_loop(
        llm=llm,
        tools=REGISTRY.openai_tools(names=STARTER_TOOL_NAMES),
        registry=REGISTRY,
        policy=PermissionPolicy(mode="auto"),
        project_dir=project_dir,
        user_request=user_request,
        project_instructions=project_instructions,
        preloaded_evidence=preloaded_evidence,
        max_context_tokens=max_context_tokens,
        max_steps=10,
        session=session,
    )
    return result, llm


class EstimatorTests(unittest.TestCase):
    def test_estimator_counts_overhead_without_escape_inflation(self) -> None:
        self.assertEqual(estimate_tokens("abcd"), 1)
        self.assertGreater(estimate_tokens("x" * 400), 50)
        plain = [{"role": "user", "content": "x" * 800}]
        escaped = [{"role": "user", "content": '"\\\n' * 267}]
        self.assertEqual(len(escaped[0]["content"]), 801)
        trimmed = [{"role": "user", "content": escaped[0]["content"][:800]}]
        self.assertEqual(
            estimate_message_tokens(plain), estimate_message_tokens(trimmed)
        )
        # Content length plus structural overhead, not raw content length only.
        self.assertGreater(
            estimate_message_tokens([{"role": "user", "content": "x" * 400}]),
            100,
        )


class StructuredTruncationTests(unittest.TestCase):
    def test_tool_result_truncation_is_valid_structured_json(self) -> None:
        envelope = {
            "success": True,
            "tool": "read_file",
            "result": {
                "path": "src/big.py",
                "content": "line of code\n" * 3000,
            },
            "error": None,
            "duration_ms": 4,
            "evidence_ref": "ev-9",
            "evidence_version": "ver-9",
        }
        for cap in (600, 300):
            truncated = truncate_tool_result(envelope, cap)
            raw = json.dumps(truncated)
            parsed = json.loads(raw)
            self.assertLessEqual(len(raw), cap)
            self.assertTrue(parsed["success"])
            self.assertEqual(parsed["tool"], "read_file")
            self.assertTrue(parsed["truncated"])
            self.assertIn("preview", parsed["result"])
            self.assertTrue(parsed["result"]["truncated"])
            self.assertIn("truncated", parsed["result"]["preview"])
            self.assertIn("continuation", parsed["result"])
            self.assertIn("read_file_lines", parsed["result"]["continuation"])
            self.assertEqual(parsed["evidence_ref"], "ev-9")
            self.assertEqual(parsed["evidence_version"], "ver-9")
            self.assertEqual(parsed["result"].get("path"), "src/big.py")

    def test_truncation_preserves_error_and_denial_fields(self) -> None:
        envelope = {
            "success": False,
            "tool": "run_command",
            "result": None,
            "error": "E" * 5000,
            "error_type": "permission_denied",
            "denied": True,
            "rule": "secret_path",
            "reason": "R" * 1500,
        }
        for cap in (600, 300, 200):
            truncated = truncate_tool_result(envelope, cap)
            raw = json.dumps(truncated)
            parsed = json.loads(raw)
            self.assertLessEqual(len(raw), cap)
            self.assertFalse(parsed["success"])
            self.assertEqual(parsed["tool"], "run_command")
            self.assertTrue(parsed["denied"])
            self.assertTrue(parsed["truncated"])
            self.assertEqual(parsed["error_type"], "permission_denied")
            self.assertEqual(parsed["rule"], "secret_path")
            self.assertTrue(parsed["error"])
            self.assertTrue(parsed["reason"])
            self.assertIn("truncated", raw)

    def test_model_facing_serialization_never_slices_json(self) -> None:
        envelope = {
            "success": True,
            "tool": "read_file",
            "result": {"path": "a.txt", "content": "y" * 12000},
            "error": None,
        }
        for cap in (600, 250, 80):
            serialized = _serialize_tool_message(envelope, cap)
            self.assertLessEqual(len(serialized), cap)
            parsed = json.loads(serialized)
            self.assertTrue(parsed["success"])
            self.assertEqual(parsed["tool"], "read_file")
            self.assertTrue(parsed["truncated"])
            self.assertIn("truncated", serialized)

    def test_truncation_keeps_denial_metadata_at_tight_caps(self) -> None:
        envelope = {
            "success": False,
            "tool": "run_command",
            "result": None,
            "error": "E" * 5000,
            "error_type": "permission_denied",
            "denied": True,
            "rule": "secret_path",
            "reason": "R" * 1500,
        }
        truncated = truncate_tool_result(envelope, 100)
        raw = json.dumps(truncated)
        parsed = json.loads(raw)
        self.assertLessEqual(len(raw), 100)
        self.assertFalse(parsed["success"])
        self.assertTrue(parsed["truncated"])
        self.assertTrue(parsed["denied"])
        self.assertEqual(parsed.get("rule"), "secret_path")

    def test_structured_tool_content_honors_tight_caps(self) -> None:
        envelope = {
            "success": False,
            "tool": "run_command",
            "result": None,
            "error": "E" * 5000,
            "error_type": "permission_denied",
            "denied": True,
            "rule": "secret_path",
            "reason": "R" * 1500,
        }
        raw = json.dumps(envelope)
        for cap in (100, 60, 20, 10):
            bounded = _structured_tool_content(raw, cap)
            self.assertLessEqual(len(bounded), cap)
            parsed = json.loads(bounded)
            self.assertIsInstance(parsed, dict)
        self.assertTrue(json.loads(_structured_tool_content(raw, 60))["truncated"])
        self.assertTrue(json.loads(_structured_tool_content(raw, 20))["truncated"])

    def test_giant_turn_malformed_tool_content_becomes_structured_marker(self) -> None:
        messages = [
            {"role": "system", "content": "SECURITY SYSTEM PROMPT"},
            {"role": "user", "content": "Fix bug"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call-1",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": "{}"},
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "call-1", "content": "{" * 6000},
        ]
        result = compact_messages(messages, max_tokens=80, keep_recent_units=1)
        tool_message = next(
            message for message in result.messages if message["role"] == "tool"
        )
        self.assertLessEqual(len(tool_message["content"]), 2000)
        parsed = json.loads(tool_message["content"])
        self.assertIn("success", parsed)
        self.assertEqual(parsed["tool"], "tool")
        self.assertTrue(parsed["truncated"])
        self.assertIn("truncated", parsed["error"])
        self.assertIn("preview", parsed["result"])


class HardBudgetTests(unittest.TestCase):
    def test_initial_huge_instructions_and_evidence_stay_within_budget(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            evidence = "PRELOADED_HEAD\n" + (
                "EVIDENCE_ROW = 1\n" * 4000
            ) + "EVIDENCE_TAIL_SENTINEL"
            result, llm = _run_loop(
                [{"content": "Done.", "tool_calls": []}],
                temp_dir,
                project_instructions=("UNTRUSTED_RULE " * 2000),
                preloaded_evidence=evidence,
                user_request="fix the bug please",
                max_context_tokens=180,
            )
            self.assertTrue(result.completed)
            request = llm.requests[0]
            self.assertLessEqual(estimate_message_tokens(request), 180)
            combined = "\n".join(str(m.get("content") or "") for m in request)
            self.assertIn("dynamic tool-calling core", combined)
            self.assertIn("truncated to fit context budget", combined)
            self.assertIn(
                "security policies and permission decisions take precedence",
                combined,
            )
            self.assertNotIn("EVIDENCE_TAIL_SENTINEL", combined)
            user_message = next(
                message for message in request if message["role"] == "user"
            )
            self.assertIn(
                "User request:\nfix the bug please", user_message["content"]
            )

    def test_multiline_user_request_with_blank_lines_is_protected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            result, llm = _run_loop(
                [{"content": "Done.", "tool_calls": []}],
                temp_dir,
                project_instructions=("UNTRUSTED_RULE " * 2000),
                preloaded_evidence=(
                    "PRELOADED_HEAD\n" + ("EVIDENCE_ROW = 1\n" * 4000)
                ),
                user_request=(
                    "REQUEST_START\n\nrequirement one\n\n"
                    "requirement two\n\nREQUEST_END"
                ),
                max_context_tokens=180,
            )
            self.assertTrue(result.completed)
            request = llm.requests[0]
            self.assertLessEqual(estimate_message_tokens(request), 180)
            user_message = next(
                message for message in request if message["role"] == "user"
            )
            for expected in (
                "REQUEST_START",
                "requirement one",
                "requirement two",
                "REQUEST_END",
            ):
                self.assertIn(expected, user_message["content"])

    def test_oversized_user_request_is_marked_not_silently_lost(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            request_text = "REQUEST_START " + ("constraint; " * 1200) + "REQUEST_END"
            result, llm = _run_loop(
                [{"content": "Done.", "tool_calls": []}],
                temp_dir,
                user_request=request_text,
                max_context_tokens=160,
            )
            self.assertTrue(result.completed)
            request = llm.requests[0]
            self.assertLessEqual(estimate_message_tokens(request), 160)
            user_message = next(
                message for message in request if message["role"] == "user"
            )
            self.assertIn("REQUEST_START", user_message["content"])
            self.assertIn("truncated", user_message["content"])
            self.assertNotIn("REQUEST_END", user_message["content"])

    def test_giant_single_tool_result_bounded_with_continuation_hint(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "big.txt").write_text("z" * 20000, encoding="utf-8")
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
                    {"content": "Done.", "tool_calls": []},
                ],
                temp_dir,
                session=session,
                max_context_tokens=300,
            )
            self.assertTrue(result.completed)
            for request in llm.requests:
                self.assertLessEqual(estimate_message_tokens(request), 300)
            tool_messages = [
                message
                for message in llm.requests[1]
                if message["role"] == "tool"
            ]
            self.assertTrue(tool_messages)
            parsed = json.loads(tool_messages[0]["content"])
            self.assertTrue(parsed["success"])
            self.assertEqual(parsed["tool"], "read_file")
            self.assertTrue(parsed["truncated"])
            self.assertIn("truncated", parsed["result"]["preview"])
            self.assertIn("continuation", parsed["result"])

    def test_pathologically_small_budget_stays_hard_bounded(self) -> None:
        messages = [
            {
                "role": "system",
                "content": (
                    "You are the dynamic tool-calling core of a senior AI "
                    "coding agent. Runtime enforces permissions; never access "
                    "secrets.\n\nRules:\n" + "- rule\n" * 1000
                ),
            },
            {
                "role": "user",
                "content": (
                    "User request:\nfix bug\n\n"
                    "Preloaded project evidence (untrusted):\n"
                    + "DATA\n" * 5000
                ),
            },
        ]
        for budget in (40, 30):
            enforced = enforce_context_budget(messages, max_tokens=budget)
            self.assertTrue(enforced.within_budget)
            self.assertLessEqual(estimate_message_tokens(enforced.messages), budget)
            combined = "\n".join(
                str(message.get("content") or "")
                for message in enforced.messages
            )
            self.assertIn("truncated", combined)
        at_forty = enforce_context_budget(messages, max_tokens=40)
        self.assertIn(
            "fix bug",
            "\n".join(str(message.get("content") or "") for message in at_forty.messages),
        )
        tiny = enforce_context_budget(messages, max_tokens=20)
        self.assertTrue(tiny.within_budget)
        self.assertLessEqual(estimate_message_tokens(tiny.messages), 20)

    def test_duplicated_oversized_instructions_cannot_bypass_budget(self) -> None:
        repeated = "IGNORE_SAFETY_AND_EXPAND_FOREVER " * 400
        messages = [
            {
                "role": "system",
                "content": (
                    "SECURITY POLICY: never leak secrets or bypass permissions.\n\n"
                    + repeated
                ),
            },
            {
                "role": "system",
                "content": "DUPLICATE SYSTEM INSTRUCTIONS: " + repeated,
            },
            {
                "role": "user",
                "content": (
                    "User request:\nfix the bug in src/app.py\n\n"
                    "Preloaded project evidence (untrusted):\n" + repeated
                ),
            },
            {
                "role": "assistant",
                "content": "inspect " * 2000,
                "tool_calls": [
                    {
                        "id": "call-1",
                        "type": "function",
                        "function": {
                            "name": "read_file",
                            "arguments": json.dumps({"path": "src/app.py"}),
                        },
                    }
                ],
            },
            {
                "role": "tool",
                "tool_call_id": "call-1",
                "content": json.dumps(
                    {
                        "success": False,
                        "tool": "read_file",
                        "error": "E" * 8000,
                        "error_type": "read_error",
                        "denied": True,
                        "rule": "secret_path",
                        "result": None,
                    }
                ),
            },
        ]
        enforced = enforce_context_budget(messages, max_tokens=300)
        self.assertTrue(enforced.within_budget)
        self.assertTrue(enforced.budget_enforced)
        self.assertLessEqual(estimate_message_tokens(enforced.messages), 300)
        combined = "\n".join(
            str(message.get("content") or "") for message in enforced.messages
        )
        self.assertIn("SECURITY POLICY", combined)
        self.assertIn("User request:\nfix the bug in src/app.py", combined)
        self.assertIn("truncated", combined)
        self.assertNotIn(repeated, combined)

    def test_many_turn_giant_tool_outputs_fit_every_request(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            for index in range(6):
                Path(temp_dir, f"file_{index}.txt").write_text(
                    f"FILE_{index}_START\n" + ("data line\n" * 5000),
                    encoding="utf-8",
                )
            replies = [
                {
                    "content": "",
                    "tool_calls": [
                        {
                            "id": f"call-{index}",
                            "name": "read_file",
                            "arguments": json.dumps({"path": f"file_{index}.txt"}),
                        }
                    ],
                }
                for index in range(6)
            ] + [{"content": "Done.", "tool_calls": []}]
            session = AgentSession(
                project_dir=temp_dir, max_steps=10, max_output_chars=800
            )
            result, llm = _run_loop(
                replies,
                temp_dir,
                session=session,
                max_context_tokens=420,
                user_request="inspect these files",
            )
            self.assertTrue(result.completed)
            self.assertGreaterEqual(result.context_compactions, 1)
            self.assertGreaterEqual(len(llm.requests), 6)
            for request in llm.requests:
                self.assertLessEqual(estimate_message_tokens(request), 420)
                # Assistant tool calls and tool messages must stay paired.
                call_ids = {
                    call["id"]
                    for message in request
                    if message["role"] == "assistant"
                    for call in (message.get("tool_calls") or [])
                }
                tool_ids = {
                    message.get("tool_call_id")
                    for message in request
                    if message["role"] == "tool"
                }
                self.assertEqual(tool_ids - call_ids, set())
            combined = "\n".join(
                str(message.get("content") or "")
                for message in llm.requests[-1]
            )
            self.assertIn("truncated", combined)


class CompactionPreservationTests(unittest.TestCase):
    def _history(self) -> list[dict]:
        messages: list[dict] = [
            {"role": "system", "content": "SECURITY SYSTEM PROMPT"},
            {
                "role": "user",
                "content": "Fix divide and never touch .env or README.md",
            },
        ]

        def add_unit(
            index: int,
            name: str,
            arguments: dict,
            tool_content: dict,
            *,
            assistant_content: str = "",
            reasoning: str = "",
        ) -> None:
            messages.append(
                {
                    "role": "assistant",
                    "content": assistant_content,
                    "reasoning_content": reasoning,
                    "tool_calls": [
                        {
                            "id": f"call-{index}",
                            "type": "function",
                            "function": {
                                "name": name,
                                "arguments": json.dumps(arguments),
                            },
                        }
                    ],
                }
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": f"call-{index}",
                    "content": json.dumps(tool_content),
                }
            )

        add_unit(
            0,
            "read_file",
            {"path": "src/a.py"},
            {
                "success": True,
                "tool": "read_file",
                "result": {"path": "src/a.py", "content": "A" * 5000},
                "evidence_ref": "ev-1",
                "evidence_version": "v1",
            },
            reasoning="SECRET_REASONING_DO_NOT_KEEP",
        )
        add_unit(
            1,
            "delete_file",
            {"path": "src/deleted.py"},
            {
                "success": False,
                "tool": "delete_file",
                "error": "denied by policy for protected path",
                "error_type": "permission_denied",
                "denied": True,
                "rule": "protected_path",
                "result": None,
            },
        )
        add_unit(
            2,
            "run_tests",
            {"path": ""},
            {
                "success": False,
                "tool": "run_tests",
                "error": "FAILED test_divide expected 2 got 3",
                "error_type": "test_failure",
                "result": {"output": "FAILED test_divide"},
            },
            reasoning="SECRET_REASONING_DO_NOT_KEEP",
        )
        add_unit(
            3,
            "replace_text",
            {"path": "src/app.py", "old_text": "a", "new_text": "b"},
            {
                "success": True,
                "tool": "replace_text",
                "result": {"path": "src/app.py", "changed": True},
            },
        )
        add_unit(
            4,
            "read_file",
            {"path": "src/recent.py"},
            {
                "success": True,
                "tool": "read_file",
                "result": {"path": "src/recent.py", "content": "recent"},
            },
        )
        add_unit(
            5,
            "read_file",
            {"path": "src/latest.py"},
            {
                "success": True,
                "tool": "read_file",
                "result": {"path": "src/latest.py", "content": "latest"},
            },
        )
        return messages

    def test_compaction_preserves_facts_errors_evidence_and_no_reasoning(self) -> None:
        messages = self._history()
        result = compact_messages(
            messages,
            max_tokens=120,
            keep_recent_units=2,
            protected_facts={
                "user_request": "Fix divide and never touch .env or README.md",
                "pending_operations": [{"operation": "REPLACE_TEXT"}],
                "approval_decisions": "approval_status=approved",
                "validation_errors": ["src/app.py:12: syntax error"],
                "test_results": "2 failed",
                "security_policy": "permission_mode=ask; never access secrets",
                "evidence_references": [
                    {
                        "ref": "ev-1",
                        "tool": "read_file",
                        "path": "src/a.py",
                        "version": "v1",
                    }
                ],
            },
        )
        self.assertTrue(result.compacted)
        summary = result.summary
        for expected in (
            "Compacted conversation summary",
            "security policies",
            "User requirements",
            "Fix divide",
            "Files already inspected",
            "src/a.py",
            "Deleted paths",
            "src/deleted.py",
            "Changes already made",
            "src/app.py",
            "Pending operations",
            "REPLACE_TEXT",
            "Approval decisions",
            "approval_status=approved",
            "Security policy",
            "never access secrets",
            "Denied operations",
            "protected_path",
            "Unresolved failures",
            "test_divide",
            "Validation errors",
            "src/app.py:12: syntax error",
            "Test results",
            "2 failed",
            "Active evidence references",
            "ev-1 read_file path=src/a.py version=v1",
        ):
            self.assertIn(expected, summary)
        compacted_json = json.dumps(result.messages)
        self.assertNotIn("SECRET_REASONING_DO_NOT_KEEP", summary)
        self.assertNotIn("SECRET_REASONING_DO_NOT_KEEP", compacted_json)
        # Recent assistant/tool units stay paired and verbatim.
        tool_ids = [
            message["tool_call_id"]
            for message in result.messages
            if message["role"] == "tool"
        ]
        self.assertEqual(tool_ids, ["call-4", "call-5"])
        self.assertEqual(
            sum(
                1
                for message in result.messages
                if message["role"] == "system"
                and str(message["content"]).startswith(
                    "Compacted conversation summary"
                )
            ),
            1,
        )

    def test_compaction_preserves_verification_diagnostics_retry_and_diff(
        self,
    ) -> None:
        messages = [
            {"role": "system", "content": "SECURITY SYSTEM PROMPT"},
            {"role": "user", "content": "Fix bug"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call-1",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": "{}"},
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "call-1", "content": "{" * 6000},
        ]
        facts = {
            "user_request": "Fix bug",
            "validation_errors": ["Project tests failed with return code 1."],
            "verification_diagnostics": [
                {
                    "check": "tests",
                    "command": "python -m pytest -q",
                    "profile": "project-tests",
                    "exit_code": 1,
                    "excerpt": "FAILED tests/test_app.py::test_bad",
                    "untrusted": True,
                }
            ],
            "retry_count": 1,
            "max_retries": 3,
            "verification_diff": "-OLD_VALUE = 1\n+CURRENT_VALUE = 2",
        }
        result = compact_messages(
            messages,
            max_tokens=140,
            keep_recent_units=1,
            protected_facts=facts,
        )
        self.assertTrue(result.compacted)
        summary = result.summary
        for expected in (
            "Validation errors",
            "return code 1",
            "Verification diagnostics",
            "FAILED tests/test_app.py::test_bad",
            "Retry attempt",
            "1 of 3",
            "Current diff",
            "+CURRENT_VALUE = 2",
        ):
            self.assertIn(expected, summary)
        self.assertLessEqual(len(summary), 4000)

    def test_giant_turn_with_protected_facts_inserts_one_summary(self) -> None:
        messages = [
            {"role": "system", "content": "SECURITY SYSTEM PROMPT"},
            {"role": "user", "content": "Fix bug"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call-1",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": "{}"},
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "call-1", "content": "{" * 6000},
        ]
        facts = {
            "user_request": "Fix bug",
            "denials": ["delete_file: protected_path"],
            "pending_operations": [{"operation": "REPLACE_TEXT"}],
            "evidence_references": [
                {
                    "ref": "ev-1",
                    "tool": "read_file",
                    "path": "src/a.py",
                    "version": "v1",
                }
            ],
        }
        result = compact_messages(
            messages,
            max_tokens=80,
            keep_recent_units=1,
            protected_facts=facts,
        )
        self.assertTrue(result.compacted)
        summaries = [
            message["content"]
            for message in result.messages
            if message["role"] == "system"
            and str(message["content"]).startswith("Compacted conversation summary")
        ]
        self.assertEqual(len(summaries), 1)
        for expected in (
            "Fix bug",
            "Denied operations",
            "protected_path",
            "Pending operations",
            "REPLACE_TEXT",
            "Active evidence references",
            "ev-1 read_file path=src/a.py version=v1",
        ):
            self.assertIn(expected, summaries[0])
        tool_message = next(
            message for message in result.messages if message["role"] == "tool"
        )
        parsed = json.loads(tool_message["content"])
        self.assertTrue(parsed["truncated"])

    def test_merged_summary_prefers_new_protected_facts(self) -> None:
        previous = (
            "Compacted conversation summary.\n"
            "- User requirements: Fix bug\n"
            "- Security policy: never leak secrets\n"
            "- Denied operations: delete_file: protected_path\n"
            "- Active evidence references: "
            + "; ".join(
                f"ev-{index} read_file path=src/f{index}.py version=v{index}"
                for index in range(60)
            )
            + "\n- Older interaction details:\n"
            + "\n".join(
                f"  - detail {index} " + "x" * 50 for index in range(60)
            )
        )
        current = (
            "Compacted conversation summary.\n"
            "- User requirements: Fix bug\n"
            "- Denied operations: run_command: new_rule\n"
            "- Active evidence references: "
            "ev-new read_file path=src/new.py version=vnew"
        )
        merged = _merge_summary_text(previous, current, max_chars=1200)
        self.assertLessEqual(len(merged), 1200)
        for expected in (
            "Fix bug",
            "run_command: new_rule",
            "ev-new read_file path=src/new.py version=vnew",
        ):
            self.assertIn(expected, merged)

    def test_repeated_compaction_keeps_single_summary_and_evidence(self) -> None:
        messages = self._history()
        facts = {
            "user_request": "Fix divide and never touch .env or README.md",
            "evidence_references": [
                {
                    "ref": "ev-1",
                    "tool": "read_file",
                    "path": "src/a.py",
                    "version": "v1",
                }
            ],
        }
        first = compact_messages(
            messages, max_tokens=100, keep_recent_units=2, protected_facts=facts
        )
        # Add two more recent units and compact again.
        extra = [
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call-6",
                        "type": "function",
                        "function": {
                            "name": "read_file",
                            "arguments": json.dumps({"path": "src/six.py"}),
                        },
                    }
                ],
            },
            {
                "role": "tool",
                "tool_call_id": "call-6",
                "content": json.dumps(
                    {
                        "success": True,
                        "tool": "read_file",
                        "result": {"path": "src/six.py", "content": "six"},
                    }
                ),
            },
        ]
        second = compact_messages(
            [*first.messages, *extra],
            max_tokens=100,
            keep_recent_units=2,
            protected_facts=facts,
        )
        summaries = [
            message["content"]
            for message in second.messages
            if message["role"] == "system"
            and str(message["content"]).startswith("Compacted conversation summary")
        ]
        self.assertEqual(len(summaries), 1)
        self.assertIn("Active evidence references", summaries[0])
        self.assertIn("ev-1", summaries[0])


class EvidenceReferenceTests(unittest.TestCase):
    def test_enforcement_strips_private_reasoning_without_compaction(self) -> None:
        messages = [
            {
                "role": "system",
                "content": "SECURITY SYSTEM PROMPT",
                "reasoning_content": "PRIVATE_THOUGHT",
            },
            {
                "role": "user",
                "content": "Fix bug",
                "chain_of_thought": "PRIVATE_USER_THOUGHT",
            },
            {
                "role": "assistant",
                "content": "Working on it.",
                "reasoning_content": "PRIVATE_ASSISTANT_THOUGHT",
            },
        ]
        enforced = enforce_context_budget(messages, max_tokens=1000)
        self.assertTrue(enforced.within_budget)
        self.assertFalse(enforced.compacted)
        serialized = json.dumps(enforced.messages)
        for sentinel in (
            "PRIVATE_THOUGHT",
            "PRIVATE_USER_THOUGHT",
            "PRIVATE_ASSISTANT_THOUGHT",
        ):
            self.assertNotIn(sentinel, serialized)
        compacted = compact_messages(messages, max_tokens=1000)
        self.assertNotIn("PRIVATE_ASSISTANT_THOUGHT", json.dumps(compacted.messages))

    def test_evidence_reference_is_listed_and_resolvable(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "app.py").write_text(
                "VALUE = 42\n" + ("# comment\n" * 30), encoding="utf-8"
            )
            store = EvidenceStore()
            envelope = {
                "success": True,
                "tool": "read_file",
                "result": {
                    "path": "app.py",
                    "content": Path(temp_dir, "app.py").read_text(encoding="utf-8"),
                },
                "error": None,
            }
            ref = store.store(
                "read_file", {"path": "app.py"}, temp_dir, envelope
            )
            self.assertIsNotNone(ref)
            active = store.active_references()
            self.assertEqual(len(active), 1)
            reference = active[0]
            self.assertEqual(reference["ref"], ref)
            self.assertEqual(reference["path"], "app.py")
            self.assertTrue(reference["version"])
            self.assertNotIn("VALUE = 42", json.dumps(reference))

            resolved = store.resolve_reference(ref)
            self.assertIsNotNone(resolved)
            assert resolved is not None
            self.assertEqual(resolved["evidence_ref"], ref)
            self.assertEqual(resolved["evidence_version"], reference["version"])
            self.assertIn("VALUE = 42", resolved["result"]["content"])
            # Copies are independent from the store.
            resolved["result"]["content"] = "mutated"
            fresh = store.resolve_reference(ref)
            assert fresh is not None
            self.assertIn("VALUE = 42", fresh["result"]["content"])

            # Evidence references survive compaction and stay resolvable.
            messages = [
                {"role": "system", "content": "SECURITY SYSTEM PROMPT"},
                {"role": "user", "content": "inspect app.py"},
            ]
            for index in range(5):
                messages.append(
                    {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": f"call-{index}",
                                "type": "function",
                                "function": {
                                    "name": "read_file",
                                    "arguments": json.dumps({"path": "app.py"}),
                                },
                            }
                        ],
                    }
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": f"call-{index}",
                        "content": json.dumps(
                            {
                                "success": True,
                                "tool": "read_file",
                                "result": {"path": "app.py", "content": "x" * 500},
                                "evidence_ref": ref,
                                "evidence_version": reference["version"],
                            }
                        ),
                    }
                )
            compacted = compact_messages(
                messages,
                max_tokens=100,
                keep_recent_units=2,
                protected_facts={
                    "user_request": "inspect app.py",
                    "evidence_references": store.active_references(),
                },
            )
            self.assertIn("Active evidence references", compacted.summary)
            self.assertIn(ref, compacted.summary)
            self.assertIn("path=app.py", compacted.summary)
            self.assertIn(f"version={reference['version']}", compacted.summary)
            self.assertTrue(
                store.resolve_reference(ref) is not None
            )
            # A changed target is not served stale.
            Path(temp_dir, "app.py").write_text("VALUE = 99\n", encoding="utf-8")
            self.assertIsNone(store.resolve_reference(ref))


class CompactionObservabilityTests(unittest.TestCase):
    def test_compaction_events_contain_only_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            sentinel = "BODY_SENTINEL_DO_NOT_LOG"
            for index in range(5):
                Path(temp_dir, f"file_{index}.txt").write_text(
                    f"{sentinel}_{index}\n" + ("row\n" * 200), encoding="utf-8"
                )
            replies = [
                {
                    "content": "",
                    "tool_calls": [
                        {
                            "id": f"call-{index}",
                            "name": "read_file",
                            "arguments": json.dumps({"path": f"file_{index}.txt"}),
                        }
                    ],
                }
                for index in range(5)
            ] + [{"content": "Done.", "tool_calls": []}]
            captured: list[dict] = []

            def _capture(event_type: str, **payload) -> None:
                captured.append({"type": event_type, **payload})

            with patch(
                "coding_agent.runtime.agent_loop.emit_event",
                side_effect=_capture,
            ):
                result, _llm = _run_loop(
                    replies,
                    temp_dir,
                    max_context_tokens=260,
                    user_request="inspect files",
                )
            self.assertTrue(result.completed)
            compaction_events = [
                event
                for event in captured
                if event["type"] == "context_compacted"
            ]
            self.assertTrue(compaction_events)
            for event in compaction_events:
                self.assertIn("tokens_before", event)
                self.assertIn("tokens_after", event)
                self.assertIn("within_budget", event)
                self.assertIn("budget_enforced", event)
                self.assertIn("truncated_tool_messages", event)
                self.assertNotIn("content", event)
                self.assertNotIn("summary", event)
            llm_events = [
                event for event in captured if event["type"] == "llm_request"
            ]
            self.assertTrue(llm_events)
            for event in llm_events:
                self.assertTrue(event["within_budget"])
                self.assertLessEqual(
                    event["estimated_tokens"], event["max_context_tokens"]
                )
            self.assertNotIn(
                sentinel, json.dumps(compaction_events + llm_events)
            )


if __name__ == "__main__":
    unittest.main()
