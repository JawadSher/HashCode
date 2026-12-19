"""T-007 regression tests for bounded classic proposal prompts."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from coding_agent import config
from coding_agent.context import assemble_bounded_prompt
from coding_agent.graph import nodes
from coding_agent.graph.nodes import (
    generate_edit_operations,
    investigate_error,
    propose_solution,
)
from coding_agent.state import AgentState

_TRUNCATION_MARKER = "... [truncated to fit context budget]"


class _CaptureLLM:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.messages: list[dict[str, str]] | None = None

    def chat(self, messages, **kwargs):
        self.messages = messages
        return self.reply


def _prompt_from(fake: _CaptureLLM) -> str:
    assert fake.messages is not None
    return "\n".join(str(message.get("content") or "") for message in fake.messages)


class BoundedPromptHelperTests(unittest.TestCase):
    def test_small_prompt_is_returned_unchanged(self) -> None:
        prompt = assemble_bounded_prompt(
            "Preamble.",
            [("Heading A:", "content a"), ("Heading B:", "content b", 2.0)],
            max_tokens=100,
        )

        self.assertEqual(
            prompt,
            "Preamble.\n\nHeading A:\ncontent a\n\nHeading B:\ncontent b",
        )

    def test_weighted_sections_fit_budget_with_markers(self) -> None:
        prompt = assemble_bounded_prompt(
            "Fixed preamble.",
            [
                ("Important:", "A" * 2000, 3.0),
                ("Secondary:", "B" * 2000, 1.0),
            ],
            max_tokens=100,
        )

        self.assertLessEqual(len(prompt), 100 * 4)
        self.assertIn("Fixed preamble.", prompt)
        self.assertIn("Important:", prompt)
        self.assertIn("Secondary:", prompt)
        self.assertIn(_TRUNCATION_MARKER, prompt)
        self.assertGreater(prompt.count("A"), prompt.count("B"))


class ClassicPromptBoundsTests(unittest.TestCase):
    def test_operation_generation_prompt_is_bounded_and_scripted_parse_works(
        self,
    ) -> None:
        operations = [
            {
                "operation": "CREATE_FILE",
                "path": "created.py",
                "content": "VALUE = 1\n",
                "approval_stage": "create_file",
                "approval_reason": "Create the requested module",
            }
        ]
        fake = _CaptureLLM(json.dumps(operations))

        with tempfile.TemporaryDirectory() as temp_dir:
            state = AgentState(
                project_directory=temp_dir,
                task_summary="Inspected project.\n" + ("TASK_SUMMARY " * 10000),
                current_file="/project/target.py",
                dependency_info={
                    "target_file": "/project/target.py",
                    "input_category": "request",
                },
                relevant_code_snippets=[
                    "TARGET_EXACT_HEAD\n" + ("T" * 250_000),
                    "SECOND_SNIPPET_HEAD\n" + ("S" * 150_000),
                ],
                agent_findings="FINDINGS_HEAD\n" + ("F" * 150_000),
                project_instructions="INSTRUCTIONS_HEAD\n" + ("I" * 150_000),
                proposed_changes="SOLUTION_HEAD\n" + ("P" * 150_000),
            )

            with (
                patch.object(nodes, "LLMClient", return_value=fake),
                patch.object(nodes, "emit_event"),
            ):
                planned = generate_edit_operations(state)

        prompt = _prompt_from(fake)
        self.assertLessEqual(len(prompt), config.CONTEXT_TOKEN_BUDGET * 4)
        self.assertIn(_TRUNCATION_MARKER, prompt)
        self.assertIn("Generate a JSON array of exact file operations", prompt)
        self.assertIn("TARGET_EXACT_HEAD", prompt)
        self.assertEqual(len(planned), 1)
        self.assertEqual(planned[0]["operation"], "CREATE_FILE")
        self.assertEqual(planned[0]["path"], "created.py")
        self.assertEqual(state.operation_status, "generated")

    def test_exact_target_content_survives_alongside_oversized_sections(self) -> None:
        operations = [
            {
                "operation": "CREATE_FILE",
                "path": "created.py",
                "content": "VALUE = 1\n",
                "approval_stage": "create_file",
                "approval_reason": "Create the requested module",
            }
        ]
        fake = _CaptureLLM(json.dumps(operations))
        target_content = "TARGET_HEAD\n" + ("T" * 60_000) + "\nTARGET_EXACT_TAIL"

        with tempfile.TemporaryDirectory() as temp_dir:
            state = AgentState(
                project_directory=temp_dir,
                relevant_code_snippets=[target_content],
                agent_findings="F" * 200_000,
                project_instructions="I" * 200_000,
                proposed_changes="P" * 200_000,
            )
            with (
                patch.object(nodes, "LLMClient", return_value=fake),
                patch.object(nodes, "emit_event"),
            ):
                planned = generate_edit_operations(state)

        prompt = _prompt_from(fake)
        self.assertLessEqual(len(prompt), config.CONTEXT_TOKEN_BUDGET * 4)
        self.assertIn("TARGET_HEAD", prompt)
        self.assertIn("TARGET_EXACT_TAIL", prompt)
        self.assertIn(_TRUNCATION_MARKER, prompt)
        self.assertEqual(len(planned), 1)

    def test_operation_generation_respects_patched_config_budget(self) -> None:
        operations = [
            {
                "operation": "CREATE_FILE",
                "path": "created.py",
                "content": "VALUE = 1\n",
                "approval_stage": "create_file",
                "approval_reason": "Create the requested module",
            }
        ]
        fake = _CaptureLLM(json.dumps(operations))

        with tempfile.TemporaryDirectory() as temp_dir:
            state = AgentState(
                project_directory=temp_dir,
                relevant_code_snippets=["TARGET_HEAD\n" + ("X" * 50_000)],
                project_instructions="INSTRUCTIONS_HEAD\n" + ("I" * 50_000),
                proposed_changes="SOLUTION_HEAD\n" + ("P" * 50_000),
            )
            with (
                patch.object(config, "CONTEXT_TOKEN_BUDGET", 1000),
                patch.object(nodes, "LLMClient", return_value=fake),
                patch.object(nodes, "emit_event"),
            ):
                planned = generate_edit_operations(state)

        prompt = _prompt_from(fake)
        self.assertLessEqual(len(prompt), 1000 * 4)
        self.assertIn(_TRUNCATION_MARKER, prompt)
        self.assertEqual(len(planned), 1)

    def test_proposal_correction_prompt_is_bounded_and_keeps_evidence(self) -> None:
        fake = _CaptureLLM("Proposed correction.")
        with tempfile.TemporaryDirectory() as temp_dir:
            state = AgentState(
                user_request="Fix the failing parser",
                agent_mode="build",
                project_directory=temp_dir,
                current_file="/project/parser.py",
                dependency_info={
                    "target_file": "/project/parser.py",
                    "input_category": "request",
                },
                relevant_code_snippets=["TARGET_HEAD\n" + ("T" * 200_000)],
                agent_findings="FINDINGS_HEAD\n" + ("F" * 150_000),
                project_instructions="INSTRUCTIONS_HEAD\n" + ("I" * 150_000),
                validation_errors=[
                    "CORRECTION_ERROR_HEAD\n" + ("E" * 120_000),
                ],
                verification_steps=[
                    {"name": "tests", "status": "failed", "detail": "D" * 100_000}
                ],
                verification_diff="DIFF_HEAD\n" + ("D" * 100_000),
                retry_count=1,
                execution_status="validation_failed",
            )

            with (
                patch.object(nodes, "LLMClient", return_value=fake),
                patch.object(nodes, "emit_event"),
                redirect_stdout(io.StringIO()),
            ):
                result = propose_solution(state)

        prompt = _prompt_from(fake)
        self.assertLessEqual(len(prompt), config.CONTEXT_TOKEN_BUDGET * 4)
        self.assertIn(_TRUNCATION_MARKER, prompt)
        self.assertIn("Active agent mode: build", prompt)
        self.assertIn("correction attempt", prompt)
        self.assertIn("CORRECTION_ERROR_HEAD", prompt)
        self.assertIn("TARGET_HEAD", prompt)
        self.assertEqual(result.proposal_outcome, "proposed")
        self.assertEqual(result.execution_status, "solution_proposed")

    def test_error_investigation_prompt_is_bounded(self) -> None:
        fake = _CaptureLLM("Root cause identified.")
        state = AgentState(
            user_request="Fix the error",
            error_message="ERROR_HEAD\n" + ("E" * 250_000),
            task_summary="SUMMARY_HEAD\n" + ("S" * 50_000),
        )

        with (
            patch.object(nodes, "LLMClient", return_value=fake),
            patch.object(nodes, "emit_event"),
            redirect_stdout(io.StringIO()),
        ):
            result = investigate_error(state)

        prompt = _prompt_from(fake)
        self.assertLessEqual(len(prompt), config.CONTEXT_TOKEN_BUDGET * 4)
        self.assertIn(_TRUNCATION_MARKER, prompt)
        self.assertIn("ERROR_HEAD", prompt)
        self.assertEqual(result.root_cause, "Root cause identified.")


if __name__ == "__main__":
    unittest.main()
