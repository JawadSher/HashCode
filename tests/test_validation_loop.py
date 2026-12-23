"""Regression tests for validation and retry finalization."""

from __future__ import annotations

import unittest
import tempfile
import json
from pathlib import Path
from unittest.mock import patch

from coding_agent.graph.edges import route_after_validate
from coding_agent.graph.nodes import apply_changes, request_approval, validate_changes
from coding_agent.state import AgentState
from coding_agent.graph.nodes import prepare_next_task


class ValidationLoopTests(unittest.TestCase):
    def test_prepare_next_task_switches_to_next_subtask(self) -> None:
        state = AgentState(
            user_request="Fix calculator.py",
            pending_tasks=["Create a Python ten table file"],
            modified_files=["dummy-project/src/calculator.py"],
            validation_status="passed",
        )

        result = prepare_next_task(state)

        self.assertEqual(result.user_request, "Create a Python ten table file")
        self.assertEqual(result.pending_tasks, [])
        self.assertEqual(result.modified_files, [])
        self.assertEqual(result.validation_status, "pending")

    def test_valid_python_passes_without_pytest_or_test_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            target = project / "calculator.py"
            target.write_text(
                "def add(a, b):\n    return a + b\n\nprint(add(1, 2))\n",
                encoding="utf-8",
            )

            state = AgentState(
                project_directory=str(project),
                modified_files=["calculator.py"],
                approval_status="approved",
                retry_count=0,
                max_retries=5,
            )
            with patch(
                "coding_agent.tools.terminal.run_tests",
                return_value={
                    "stdout": "",
                    "stderr": "pytest is not installed.",
                    "returncode": None,
                    "error": "Test runner unavailable",
                },
            ):
                result = validate_changes(state)

            self.assertEqual(result.validation_status, "passed")
            self.assertEqual(result.execution_status, "validated")
            self.assertLessEqual(result.retry_count, 5)

    def test_broken_python_execution_fails_validation(self) -> None:
        project = Path(__file__).resolve().parents[1] / "dummy-project"
        target = project / "src" / "utils.py"
        if not target.is_file():
            self.skipTest("dummy-project utils not available")

        state = AgentState(
            project_directory=str(project),
            modified_files=["src/utils.py"],
            approval_status="approved",
        )
        result = validate_changes(state)

        self.assertEqual(result.validation_status, "failed")
        self.assertEqual(result.execution_status, "validation_failed")

    def test_each_failed_validation_increments_retry_once_and_replaces_diagnostics(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            (project / "broken.py").write_text("def broken(:\n", encoding="utf-8")
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["broken.py"],
                max_retries=3,
            )

            first = validate_changes(state)
            self.assertEqual(first.retry_count, 1)
            self.assertEqual(len(first.verification_diagnostics), 1)
            self.assertEqual(first.verification_diagnostics[0]["check"], "syntax")

            second = validate_changes(first)
            self.assertEqual(second.retry_count, 2)
            self.assertEqual(len(second.verification_diagnostics), 1)
            self.assertIn("Syntax error", second.verification_diagnostics[0]["excerpt"])

    def test_successful_validation_clears_failure_flow_and_honors_pending_tasks(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            (project / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            state = AgentState(
                user_request="Fix app.py",
                project_directory=temp_dir,
                modified_files=["app.py"],
                pending_tasks=["Follow up task"],
                validation_status="failed",
                execution_status="validation_failed",
                validation_errors=["previous failure"],
                retry_count=2,
                max_retries=3,
                verification_diagnostics=[
                    {
                        "check": "syntax",
                        "command": "syntax-check",
                        "profile": "syntax",
                        "exit_code": None,
                        "excerpt": "old diagnostic",
                        "untrusted": True,
                    }
                ],
            )

            result = validate_changes(state)

            self.assertEqual(result.validation_status, "passed")
            self.assertEqual(result.execution_status, "validated")
            self.assertEqual(result.validation_errors, [])
            self.assertEqual(result.verification_diagnostics, [])
            self.assertEqual(route_after_validate(result), "prepare_next_task")

            next_state = prepare_next_task(result)
            self.assertEqual(next_state.user_request, "Follow up task")
            self.assertEqual(next_state.retry_count, 0)
            self.assertEqual(next_state.validation_status, "pending")
            self.assertEqual(next_state.verification_diagnostics, [])

    def test_llm_planned_file_creation_requires_stage_approval(self) -> None:
        operations = [
            {
                "operation": "CREATE_FILE",
                "path": "src/new_module.py",
                "content": 'def hello():\n    return "hello"\n',
                "approval_stage": "create_file",
                "approval_reason": "Create the module required by the solution",
            }
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            state = AgentState(
                user_request="Create a hello module",
                project_directory=temp_dir,
                proposed_changes="Create src/new_module.py",
                approval_status="approved",
            )

            with (
                patch(
                    "coding_agent.graph.nodes.LLMClient.chat",
                    return_value=json.dumps(operations),
                ),
                patch("builtins.input", return_value="yes"),
            ):
                request_approval(state)

            self.assertEqual(state.approval_status, "approved")
            self.assertEqual(len(state.approved_operations), 1)

            result = apply_changes(state)

            created = Path(temp_dir) / "src" / "new_module.py"
            self.assertTrue(created.is_file())
            self.assertIn("def hello", created.read_text(encoding="utf-8"))
            self.assertIn("src/new_module.py", result.modified_files)

    def test_rejected_file_creation_stage_creates_nothing(self) -> None:
        operations = [
            {
                "operation": "CREATE_FILE",
                "path": "src/rejected.py",
                "content": "VALUE = 1\n",
                "approval_stage": "create_file",
                "approval_reason": "Create a requested configuration module",
            }
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            state = AgentState(
                project_directory=temp_dir,
                proposed_changes="Create src/rejected.py",
                approval_status="approved",
            )

            with (
                patch(
                    "coding_agent.graph.nodes.LLMClient.chat",
                    return_value=json.dumps(operations),
                ),
                patch("builtins.input", return_value="no"),
            ):
                request_approval(state)

            result = apply_changes(state)

            self.assertEqual(result.approval_status, "rejected")
            self.assertFalse((Path(temp_dir) / "src" / "rejected.py").exists())


if __name__ == "__main__":
    unittest.main()
