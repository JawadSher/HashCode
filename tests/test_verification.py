"""Tests for the Phase 8 verification and recovery lifecycle."""

from __future__ import annotations

import io
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from coding_agent import verification as verification_module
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
            self.assertLessEqual(len(result.test_results), 4000)
            self.assertIn("FAILED tests/test_app.py::test_bad", result.test_results)
            self.assertNotIn("supersecretvalue123", result.test_results)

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

    def test_bounded_diagnostics_include_streams_runner_and_failing_test_hints(
        self,
    ) -> None:
        report = verification_module.VerificationReport()
        stdout = (
            "HEAD_SENTINEL\n"
            + "\n".join(
                f"FAILED tests/test_{index}.py::test_bad - AssertionError: boom"
                for index in range(8)
            )
            + "\n"
            + ("noise line\n" * 200)
            + "TAIL_SENTINEL\nTOKEN=supersecretvalue123\n"
        )
        stderr = (
            "ERROR tests/test_err_a.py::test_e - RuntimeError: bad\n"
            "ERROR tests/test_err_b.py::test_c - ValueError: worse\n"
            + ("stderr noise\n" * 200)
            + "api_key=anothersecret456\n"
        )
        report.add_diagnostic(
            "tests",
            command="python -m pytest -q",
            profile="project-tests",
            runner="pytest",
            exit_code=1,
            output=f"STDOUT:\n{stdout}\nSTDERR:\n{stderr}",
            stdout=stdout,
            stderr=stderr,
        )

        self.assertEqual(len(report.diagnostics), 1)
        diagnostic = report.diagnostics[0]
        self.assertEqual(diagnostic["runner"], "pytest")
        self.assertEqual(diagnostic["exit_code"], 1)
        self.assertTrue(diagnostic["untrusted"])
        self.assertLessEqual(len(diagnostic["excerpt"]), 1200)
        self.assertLessEqual(len(diagnostic["stdout_excerpt"]), 600)
        self.assertLessEqual(len(diagnostic["stderr_excerpt"]), 600)
        self.assertIn("HEAD_SENTINEL", diagnostic["stdout_excerpt"])
        self.assertIn("[REDACTED]", diagnostic["stdout_excerpt"])
        self.assertTrue(diagnostic["stderr_excerpt"])
        self.assertLessEqual(len(diagnostic["failing_tests"]), 5)
        self.assertTrue(
            all(len(hint) <= 240 for hint in diagnostic["failing_tests"])
        )
        self.assertTrue(
            any("tests/test_0.py::test_bad" in hint for hint in diagnostic["failing_tests"])
        )
        self.assertTrue(
            any("tests/test_err_a.py::test_e" in hint for hint in diagnostic["failing_tests"])
        )
        serialized = json.dumps(report.diagnostics)
        self.assertNotIn("supersecretvalue123", serialized)
        self.assertNotIn("anothersecret456", serialized)

    def test_recognized_node_test_command_runs_through_stubbed_terminal(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            _write(
                project,
                "package.json",
                json.dumps(
                    {
                        "name": "sample",
                        "scripts": {"test": "vitest run"},
                    }
                ),
            )
            _write(project, "src/app.js", "export const value = 1;\n")
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["src/app.js"],
            )

            with patch(
                "coding_agent.tools.terminal.run_command",
                return_value={
                    "stdout": "1 test passed\n",
                    "stderr": "",
                    "returncode": 0,
                    "error": None,
                },
            ) as run_command:
                result = validate_changes(state)

            self.assertEqual(result.validation_status, "passed")
            self.assertEqual(result.tests_status, "passed")
            self.assertTrue(result.tests_executed)
            self.assertEqual(result.tests_scope, "full")
            self.assertIn("Command: npm test", result.test_results)
            run_command.assert_called_once()
            args, kwargs = run_command.call_args
            self.assertEqual(args[0], "npm test")
            self.assertEqual(kwargs.get("working_directory"), temp_dir)

    def test_unavailable_node_runner_is_skipped_not_passed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            _write(
                project,
                "package.json",
                json.dumps(
                    {
                        "name": "sample",
                        "scripts": {"test": "vitest run"},
                    }
                ),
            )
            _write(project, "src/app.js", "export const value = 1;\n")
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["src/app.js"],
            )

            with patch(
                "coding_agent.tools.terminal.run_command",
                return_value={
                    "stdout": "",
                    "stderr": (
                        "'npm' is not recognized as an internal or external "
                        "command, operable program or batch file."
                    ),
                    "returncode": 1,
                    "error": None,
                },
            ):
                result = validate_changes(state)

            self.assertEqual(result.validation_status, "failed")
            self.assertEqual(result.tests_status, "unavailable")
            self.assertFalse(result.tests_executed)
            self.assertEqual(_step_statuses(result, "tests"), ["skipped"])
            diagnostic = result.verification_diagnostics[0]
            self.assertEqual(diagnostic["check"], "tests")
            self.assertEqual(diagnostic["command"], "npm test")
            self.assertEqual(diagnostic["runner"], "npm")
            self.assertEqual(diagnostic["exit_code"], 1)
            self.assertIn("not recognized", diagnostic["stderr_excerpt"])

    def test_unsafe_configured_test_command_is_never_executed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            _write(project, "app.py", "VALUE = 1\n")
            _write(
                project,
                "tests/test_app.py",
                "def test_ok():\n    assert True\n",
            )
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["app.py"],
                test_commands=["python -m pytest -q && touch pwned.py"],
            )

            with (
                patch("coding_agent.tools.terminal.run_command") as run_command,
                patch("coding_agent.tools.terminal.run_tests") as run_tests,
            ):
                result = validate_changes(state)

            run_command.assert_not_called()
            run_tests.assert_not_called()
            self.assertFalse((project / "pwned.py").exists())
            self.assertEqual(result.validation_status, "failed")
            self.assertEqual(result.tests_status, "unavailable")
            self.assertFalse(result.tests_executed)
            self.assertEqual(_step_statuses(result, "tests"), ["skipped", "skipped"])
            diagnostic = result.verification_diagnostics[0]
            self.assertEqual(diagnostic["check"], "tests")
            self.assertEqual(diagnostic["exit_code"], None)
            self.assertIn("not recognized/safe", diagnostic["excerpt"])

    def test_targeted_python_tests_run_affected_files_only(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            _write(project, "app.py", "VALUE = 1\n")
            _write(
                project,
                "tests/test_app.py",
                "def test_ok():\n    assert True\n",
            )
            _write(
                project,
                "tests/test_unrelated.py",
                "def test_other():\n    assert True\n",
            )
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["app.py"],
            )

            with patch(
                "coding_agent.tools.terminal.run_tests",
                return_value={
                    "command": "python -m unittest -v tests.test_app",
                    "runner": "unittest",
                    "scope": "targeted",
                    "stdout": "OK\n",
                    "stderr": "",
                    "returncode": 0,
                    "error": None,
                },
            ) as run_tests:
                result = validate_changes(state)

            run_tests.assert_called_once_with(
                temp_dir, targets=["tests/test_app.py"]
            )
            self.assertEqual(result.validation_status, "passed")
            self.assertEqual(result.tests_status, "passed")
            self.assertEqual(result.tests_scope, "targeted")
            self.assertIn("Scope: targeted", result.test_results)

    def test_targeted_selection_falls_back_to_full_suite_when_nothing_collected(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            _write(project, "app.py", "VALUE = 1\n")
            _write(
                project,
                "tests/test_app.py",
                "def test_ok():\n    assert True\n",
            )
            _write(
                project,
                "tests/test_unrelated.py",
                "def test_other():\n    assert True\n",
            )
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["app.py"],
            )

            with patch(
                "coding_agent.tools.terminal.run_tests",
                side_effect=[
                    {
                        "command": "python -m unittest -v tests.test_app",
                        "runner": "unittest",
                        "scope": "targeted",
                        "stdout": "",
                        "stderr": "NO TESTS RAN\n",
                        "returncode": 5,
                        "error": None,
                    },
                    {
                        "command": "python -m unittest discover -s tests -v",
                        "runner": "unittest",
                        "scope": "full",
                        "stdout": "OK\n",
                        "stderr": "",
                        "returncode": 0,
                        "error": None,
                    },
                ],
            ) as run_tests:
                result = validate_changes(state)

            self.assertEqual(run_tests.call_count, 2)
            first_args, first_kwargs = run_tests.call_args_list[0]
            self.assertEqual(first_args, (temp_dir,))
            self.assertEqual(first_kwargs.get("targets"), ["tests/test_app.py"])
            second_args, second_kwargs = run_tests.call_args_list[1]
            self.assertEqual(second_args, (temp_dir,))
            self.assertEqual(second_kwargs, {})
            self.assertEqual(result.validation_status, "passed")
            self.assertEqual(result.tests_status, "passed")
            self.assertEqual(result.tests_scope, "full")
            self.assertIn("fallback", result.test_results)
            self.assertTrue(
                any(
                    "fell back to the full suite" in str(step.get("detail"))
                    for step in result.verification_steps
                    if step.get("name") == "tests"
                )
            )

    def test_test_discovery_skips_heavy_hidden_dirs_and_is_bounded(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            for directory in (
                "node_modules",
                ".hidden",
                ".venv",
                "build",
                "dist",
                "vendor",
                "__pycache__",
            ):
                _write(project, f"{directory}/test_ignored.py", "def test_x():\n    pass\n")
            _write(project, "tests/test_a.py", "def test_a():\n    pass\n")
            _write(project, "tests/test_b.py", "def test_b():\n    pass\n")
            _write(project, "tests/helper.py", "VALUE = 1\n")

            files, truncated = verification_module._discover_test_files(project)
            relative = {path.relative_to(project).as_posix() for path in files}
            self.assertEqual(relative, {"tests/test_a.py", "tests/test_b.py"})
            self.assertFalse(truncated)

            for index in range(8):
                _write(
                    project,
                    f"tests/test_cap_{index}.py",
                    "def test_cap():\n    pass\n",
                )
            with patch.object(verification_module, "_MAX_TEST_FILES", 3):
                capped, truncated = verification_module._discover_test_files(project)
            self.assertEqual(len(capped), 3)
            self.assertTrue(truncated)

            with patch.object(verification_module, "_MAX_TEST_SCAN_FILES", 2):
                scanned, truncated = verification_module._discover_test_files(project)
            self.assertLessEqual(len(scanned), 2)
            self.assertTrue(truncated)

            with patch.object(verification_module, "_MAX_TEST_SCAN_DIRS", 1):
                _files, truncated = verification_module._discover_test_files(project)
            self.assertTrue(truncated)

    def test_timeout_preserves_partial_output_in_terminal_result(self) -> None:
        with patch(
            "coding_agent.tools.terminal.subprocess.run",
            side_effect=subprocess.TimeoutExpired(
                cmd="python -m pytest -q",
                timeout=5,
                output="PARTIAL STDOUT\n",
                stderr="PARTIAL STDERR\n",
            ),
        ):
            result = verification_module.terminal.run_command(
                "python -m pytest -q", timeout=5
            )

        self.assertEqual(result["error"], "timeout")
        self.assertEqual(result["returncode"], -1)
        self.assertIn("PARTIAL STDOUT", result["stdout"])
        self.assertIn("PARTIAL STDERR", result["stderr"])
        self.assertIn("timed out after 5 seconds", result["stderr"])

    def test_test_runner_timeout_is_failed_with_bounded_output(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            _write(project, "app.py", "VALUE = 1\n")
            _write(
                project,
                "tests/test_app.py",
                "def test_ok():\n    assert True\n",
            )
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["app.py"],
            )

            with patch(
                "coding_agent.tools.terminal.run_tests",
                return_value={
                    "command": "python -m unittest discover -s tests -v",
                    "runner": "unittest",
                    "scope": "full",
                    "stdout": "PARTIAL STDOUT\n",
                    "stderr": (
                        "PARTIAL STDERR\nCommand timed out after 120 seconds."
                    ),
                    "returncode": -1,
                    "error": "timeout",
                },
            ):
                result = validate_changes(state)

            self.assertEqual(result.validation_status, "failed")
            self.assertEqual(result.tests_status, "failed")
            self.assertTrue(result.tests_executed)
            self.assertTrue(
                any("timed out" in error for error in result.validation_errors)
            )
            diagnostic = result.verification_diagnostics[0]
            self.assertEqual(diagnostic["check"], "tests")
            self.assertEqual(diagnostic["exit_code"], -1)
            self.assertIn("PARTIAL STDOUT", diagnostic["stdout_excerpt"])
            self.assertIn("PARTIAL STDERR", diagnostic["stderr_excerpt"])

    def test_direct_execution_timeout_records_output_and_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            _write(project, "script.py", "print('hello')\n")
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["script.py"],
            )

            with patch(
                "coding_agent.tools.terminal.run_command",
                return_value={
                    "stdout": "DIRECT STDOUT\n",
                    "stderr": "DIRECT STDERR\nCommand timed out after 120 seconds.",
                    "returncode": -1,
                    "error": "timeout",
                },
            ):
                result = validate_changes(state)

            self.assertEqual(result.validation_status, "failed")
            self.assertEqual(result.tests_status, "not_run")
            self.assertFalse(result.tests_executed)
            self.assertTrue(
                any("timed out" in error for error in result.validation_errors)
            )
            diagnostic = result.verification_diagnostics[0]
            self.assertEqual(diagnostic["check"], "execution")
            self.assertEqual(diagnostic["runner"], "python")
            self.assertIn("DIRECT STDOUT", diagnostic["stdout_excerpt"])
            self.assertIn("DIRECT STDERR", diagnostic["stderr_excerpt"])

    def test_non_python_syntax_failure_is_fatal_when_validator_reports_it(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            target = _write(project, "broken.js", "function broken( {\n")
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["broken.js"],
            )

            with patch(
                "coding_agent.tools.terminal.check_source_syntax",
                return_value={
                    "valid": False,
                    "error": "Syntax error at line 1",
                },
            ) as check_syntax:
                result = validate_changes(state)

            check_syntax.assert_called_once_with(target)
            self.assertEqual(result.validation_status, "failed")
            self.assertIn("failed", _step_statuses(result, "syntax"))
            self.assertTrue(
                any("Syntax error" in error for error in result.validation_errors)
            )

    def test_unsupported_language_syntax_is_recorded_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            _write(project, "app.js", "export const value = 1;\n")
            state = AgentState(
                project_directory=temp_dir,
                modified_files=["app.js"],
            )

            result = validate_changes(state)

            self.assertEqual(result.validation_status, "passed")
            self.assertEqual(_step_statuses(result, "syntax"), ["skipped"])
            self.assertEqual(result.tests_status, "not_run")
            self.assertFalse(result.tests_executed)
            self.assertEqual(result.lint_status, "skipped")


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
