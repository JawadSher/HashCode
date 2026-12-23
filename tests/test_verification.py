"""Tests for the Phase 8 verification and recovery lifecycle."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from coding_agent.graph.edges import route_after_validate
from coding_agent.graph.nodes import (
    apply_changes,
    final_report,
    request_approval,
    validate_changes,
)
from coding_agent.state import AgentState
from coding_agent.tools.change_tracker import ChangeJournal


def _write(project: Path, relative: str, content: str) -> Path:
    target = project / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def _step_statuses(state: AgentState, name: str) -> list[str]:
    return [
        str(step.get("status"))
        for step in state.verification_steps
        if step.get("name") == name
    ]


class ValidateChangesTests(unittest.TestCase):
    def test_syntax_failure_is_fatal_and_reported(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            _write(project, "broken.py", "def broken(:\n")
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["broken.py"],
            )

            result = validate_changes(state)

            self.assertEqual(result.validation_status, "failed")
            self.assertEqual(result.execution_status, "validation_failed")
            self.assertEqual(result.retry_count, 1)
            self.assertIn("failed", _step_statuses(result, "syntax"))
            self.assertTrue(result.validation_errors)
            self.assertIn("Syntax error", result.test_results)

    def test_passing_test_suite_is_recorded_as_executed_and_passed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            _write(project, "app.py", "VALUE = 1\n")
            _write(
                project,
                "tests/test_app.py",
                "import unittest\n\n"
                "class T(unittest.TestCase):\n"
                "    def test_ok(self):\n"
                "        self.assertTrue(True)\n",
            )
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["app.py"],
            )

            with patch(
                "coding_agent.tools.terminal.run_tests",
                return_value={
                    "stdout": "1 passed",
                    "stderr": "",
                    "returncode": 0,
                    "error": None,
                },
            ):
                result = validate_changes(state)

            self.assertEqual(result.validation_status, "passed")
            self.assertEqual(result.tests_status, "passed")
            self.assertTrue(result.tests_executed)
            self.assertIn("passed", _step_statuses(result, "tests"))

    def test_failing_tests_mark_validation_failed_and_consume_a_retry(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            _write(project, "app.py", "VALUE = 1\n")
            _write(project, "tests/test_app.py", "def test_bad():\n    assert False\n")
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["app.py"],
                max_retries=3,
            )

            with patch(
                "coding_agent.tools.terminal.run_tests",
                return_value={
                    "stdout": "1 failed",
                    "stderr": "",
                    "returncode": 1,
                    "error": None,
                },
            ):
                result = validate_changes(state)

            self.assertEqual(result.validation_status, "failed")
            self.assertEqual(result.tests_status, "failed")
            self.assertTrue(result.tests_executed)
            self.assertEqual(result.retry_count, 1)
            self.assertTrue(
                any("return code 1" in error for error in result.validation_errors)
            )
            self.assertEqual(len(result.verification_diagnostics), 1)
            diagnostic = result.verification_diagnostics[0]
            self.assertEqual(diagnostic["check"], "tests")
            self.assertEqual(diagnostic["exit_code"], 1)
            self.assertTrue(diagnostic["untrusted"])
            self.assertIn("1 failed", diagnostic["excerpt"])

    def test_failing_test_diagnostic_is_bounded_prefers_failing_lines_and_redacts_secrets(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            _write(project, "app.py", "VALUE = 1\n")
            _write(project, "tests/test_app.py", "def test_bad():\n    assert False\n")
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["app.py"],
                max_retries=3,
            )
            noisy = (
                "HEAD_SENTINEL\n"
                + ("noise line without useful detail\n" * 120)
                + "FAILED tests/test_app.py::test_bad - AssertionError: boom\n"
                + ("more noise line\n" * 120)
                + "TAIL_SENTINEL\n"
            )
            with patch(
                "coding_agent.tools.terminal.run_tests",
                return_value={
                    "command": "python -m pytest -q",
                    "stdout": noisy,
                    "stderr": "TOKEN=supersecretvalue123\n",
                    "returncode": 1,
                    "error": None,
                },
            ):
                result = validate_changes(state)

            self.assertEqual(len(result.verification_diagnostics), 1)
            diagnostic = result.verification_diagnostics[0]
            excerpt = diagnostic["excerpt"]
            self.assertLessEqual(len(excerpt), 1200)
            self.assertEqual(diagnostic["command"], "python -m pytest -q")
            self.assertEqual(diagnostic["profile"], "project-tests")
            self.assertIn("HEAD_SENTINEL", excerpt)
            self.assertIn("TAIL_SENTINEL", excerpt)
            self.assertIn("FAILED tests/test_app.py::test_bad", excerpt)
            self.assertNotIn("supersecretvalue123", excerpt)
            self.assertNotIn("supersecretvalue123", json.dumps(result.verification_diagnostics))

    def test_verification_diagnostics_are_capped(self) -> None:
        from coding_agent.verification import VerificationReport

        report = VerificationReport()
        for index in range(12):
            report.add_diagnostic(
                f"check-{index}",
                command="cmd",
                profile="test",
                exit_code=index,
                output=f"ERROR number {index}",
            )

        self.assertEqual(len(report.diagnostics), 8)
        self.assertEqual(report.diagnostics[0]["check"], "check-0")
        self.assertEqual(report.diagnostics[-1]["check"], "check-7")
        self.assertTrue(
            all(diagnostic["untrusted"] for diagnostic in report.diagnostics)
        )

    def test_no_tests_never_claims_test_success(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            _write(project, "app.py", "print('hello')\n")
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["app.py"],
            )

            result = validate_changes(state)

            self.assertEqual(result.validation_status, "passed")
            self.assertEqual(result.tests_status, "not_run")
            self.assertFalse(result.tests_executed)
            self.assertEqual(_step_statuses(result, "tests"), ["skipped"])
            self.assertIn("no tests were executed", result.task_summary.lower())

    def test_unavailable_test_runner_is_reported_not_passed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            _write(project, "app.py", "VALUE = 1\n")
            _write(project, "tests/test_app.py", "def test_x():\n    pass\n")
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["app.py"],
            )

            with patch(
                "coding_agent.tools.terminal.run_tests",
                return_value={
                    "stdout": "",
                    "stderr": "No runner",
                    "returncode": None,
                    "error": "Test runner unavailable",
                },
            ):
                result = validate_changes(state)

            self.assertEqual(result.validation_status, "failed")
            self.assertEqual(result.tests_status, "unavailable")
            self.assertFalse(result.tests_executed)
            self.assertEqual(result.verification_diagnostics[0]["exit_code"], None)
            self.assertIn(
                "No runner", result.verification_diagnostics[0]["excerpt"]
            )

    def test_configured_linter_failure_fails_validation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            _write(project, "app.py", "print('hi')\n")
            _write(project, "pyproject.toml", "[tool.ruff]\nline-length = 88\n")
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["app.py"],
            )

            def fake_run(command, working_directory=None, timeout=120):
                if "ruff" in command:
                    return {
                        "stdout": "app.py:1:1: E501 line too long",
                        "stderr": "",
                        "returncode": 1,
                        "error": None,
                    }
                return {
                    "stdout": "hi\n",
                    "stderr": "",
                    "returncode": 0,
                    "error": None,
                }

            with patch("coding_agent.tools.terminal.run_command", side_effect=fake_run):
                result = validate_changes(state)

            self.assertEqual(result.validation_status, "failed")
            self.assertEqual(result.lint_status, "failed")
            self.assertIn("E501", result.lint_results)
            self.assertTrue(
                any(
                    "ruff reported problems" in error
                    for error in result.validation_errors
                )
            )
            lint_diagnostic = next(
                diagnostic
                for diagnostic in result.verification_diagnostics
                if diagnostic["check"] == "lint"
            )
            self.assertEqual(lint_diagnostic["profile"], "ruff")
            self.assertIn("ruff", lint_diagnostic["command"])
            self.assertEqual(lint_diagnostic["exit_code"], 1)
            self.assertIn("E501", lint_diagnostic["excerpt"])

    def test_missing_linter_is_skipped_not_failed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            _write(project, "app.py", "print('hi')\n")
            _write(project, "pyproject.toml", "[tool.ruff]\n")
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["app.py"],
            )

            def fake_run(command, working_directory=None, timeout=120):
                if "ruff" in command:
                    return {
                        "stdout": "",
                        "stderr": "No module named ruff",
                        "returncode": 1,
                        "error": None,
                    }
                return {
                    "stdout": "hi\n",
                    "stderr": "",
                    "returncode": 0,
                    "error": None,
                }

            with patch("coding_agent.tools.terminal.run_command", side_effect=fake_run):
                result = validate_changes(state)

            self.assertEqual(result.validation_status, "passed")
            self.assertEqual(result.lint_status, "skipped")
            self.assertIn("tool not installed", result.lint_results)

    def test_diff_is_generated_from_recorded_change_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            target = _write(project, "app.py", "new = 2\n")
            journal = ChangeJournal()
            journal.record_modify(target, b"old = 1\n", b"new = 2\n")
            state = AgentState(
                project_directory=temp_dir,
                change_journal=journal,
            )

            result = validate_changes(state)

            self.assertIn("-old = 1", result.verification_diff)
            self.assertIn("+new = 2", result.verification_diff)
            self.assertIn("passed", _step_statuses(result, "diff"))

    def test_missing_modified_file_is_inspected_and_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["missing.py"],
            )

            result = validate_changes(state)

            self.assertEqual(result.validation_status, "passed")
            details = [
                step.get("detail")
                for step in result.verification_steps
                if step.get("name") == "inspect"
            ]
            self.assertTrue(any("missing.py" in detail for detail in details))
            self.assertTrue(
                any("skipped" in status for status in _step_statuses(result, "inspect"))
            )


class RecoveryLoopTests(unittest.TestCase):
    def test_repeated_failures_stop_at_the_retry_limit(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            _write(project, "broken.py", "def broken(:\n")
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["broken.py"],
                max_retries=2,
            )

            first = validate_changes(state)
            self.assertEqual(first.retry_count, 1)
            self.assertEqual(route_after_validate(first), "agent_loop")

            second = validate_changes(first)
            self.assertEqual(second.retry_count, 2)
            self.assertEqual(route_after_validate(second), "final_report")

    def test_non_write_modes_keep_proposal_retry_routing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            _write(project, "broken.py", "def broken(:\n")
            for mode in ("plan", "explore", "review"):
                with self.subTest(mode=mode):
                    state = AgentState(
                        agent_mode=mode,
                        project_directory=temp_dir,
                        modified_files=["broken.py"],
                        max_retries=2,
                    )
                    first = validate_changes(state)
                    self.assertEqual(first.retry_count, 1)
                    self.assertEqual(
                        route_after_validate(first), "propose_solution"
                    )

    def test_successful_validation_routes_to_next_task_or_final_report(self) -> None:
        state = AgentState(validation_status="passed", pending_tasks=["next"])
        self.assertEqual(route_after_validate(state), "prepare_next_task")
        state.pending_tasks = []
        self.assertEqual(route_after_validate(state), "final_report")

    def test_retry_context_is_available_to_the_next_proposal(self) -> None:
        state = AgentState(
            retry_count=1,
            validation_errors=["bad.py: Syntax error"],
            verification_steps=[
                {"name": "syntax", "status": "failed", "detail": "bad.py"}
            ],
            verification_diff="--- a/bad.py\n+++ b/bad.py\n",
        )
        self.assertEqual(state.retry_count, 1)
        self.assertTrue(state.validation_errors)
        self.assertTrue(state.verification_diff)


class FinalReportTests(unittest.TestCase):
    def _render(self, state: AgentState) -> str:
        output = io.StringIO()
        with redirect_stdout(output):
            final_report(state)
        return output.getvalue()

    def test_report_never_claims_tests_passed_when_none_ran(self) -> None:
        state = AgentState(
            validation_status="failed",
            validation_errors=["bad.py: boom"],
            tests_status="not_run",
            created_files=["new.py"],
            rejected_operations=["CREATE_FILE x.py"],
            skipped_operations=["DELETE_FILE y.py: denied"],
            change_summary=[
                {"action": "created", "path": "new.py", "backup": None},
                {
                    "action": "modified",
                    "path": "bad.py",
                    "backup": "bad.py.coding-agent.bak",
                },
            ],
        )

        text = self._render(state)

        for expected in (
            "Task summary",
            "Changed: created new.py  |  modified bad.py",
            "Validation: failed",
            "Tests executed: no (status: not_run)",
            "Issues: bad.py: boom",
            "Rejected: 1  |  Skipped: 1",
            "Full details: events.jsonl",
        ):
            self.assertIn(expected, text)
        self.assertNotIn("Full details: response.md", text)
        self.assertNotIn("Tests passed", text)

    def test_report_shows_passed_tests_only_when_executed(self) -> None:
        state = AgentState(
            validation_status="passed",
            tests_status="passed",
            tests_executed=True,
            test_results="STDOUT:\n2 passed\nReturn code: 0",
        )

        text = self._render(state)

        self.assertIn("Tests executed: yes", text)
        self.assertIn("status: passed", text)
        self.assertIn("2 passed", text)

    def test_report_lists_lint_failure_and_rollback_conflicts(self) -> None:
        state = AgentState(
            validation_status="failed",
            lint_status="failed",
            lint_results="ruff: failed (E501 line too long)",
            rollback_result={
                "success": False,
                "conflicts": [{"path": "app.py", "reason": "user edited later"}],
                "errors": [],
            },
        )

        text = self._render(state)

        self.assertIn("Lint/format: failed", text)
        self.assertIn("Rollback conflict: app.py (user edited later)", text)
        self.assertIn("Rollback: incomplete", text)


class OperationTrackingTests(unittest.TestCase):
    def test_rejected_operation_is_recorded(self) -> None:
        operations = [
            {
                "operation": "CREATE_FILE",
                "path": "src/x.py",
                "content": "VALUE = 1\n",
                "approval_stage": "create_file",
                "approval_reason": "Create a module",
            }
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            state = AgentState(
                project_directory=temp_dir,
                proposed_changes="Create src/x.py",
            )
            with (
                patch(
                    "coding_agent.graph.nodes.LLMClient.chat",
                    return_value=json.dumps(operations),
                ),
                patch("builtins.input", return_value="no"),
            ):
                request_approval(state)

            self.assertEqual(state.approval_status, "rejected")
            self.assertEqual(state.rejected_operations, ["CREATE_FILE src/x.py"])

    def test_applied_creation_is_recorded_in_created_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            state = AgentState(
                project_directory=temp_dir,
                permission_mode="auto",
                approval_status="approved",
                approved_operations=[
                    {
                        "operation": "CREATE_FILE",
                        "path": "src/new.py",
                        "content": "VALUE = 1\n",
                        "approval_stage": "create_file",
                        "approval_reason": "Create a module",
                    }
                ],
            )

            result = apply_changes(state)

            self.assertEqual(result.execution_status, "changes_applied")
            self.assertIn("src/new.py", result.created_files)
            self.assertTrue((Path(temp_dir) / "src" / "new.py").is_file())


if __name__ == "__main__":
    unittest.main()
