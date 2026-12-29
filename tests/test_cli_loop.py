"""Regression tests for continuous CLI task sessions."""

from __future__ import annotations

import unittest
import runpy
import sys
from pathlib import Path
from unittest.mock import call, patch

from coding_agent.cli import create_initial_state, main


class CliLoopTests(unittest.TestCase):
    def test_closed_input_stream_exits_cleanly(self) -> None:
        from coding_agent.graph.nodes import user_input
        from coding_agent.state import AgentState

        state = AgentState()
        with patch("builtins.input", side_effect=EOFError):
            result = user_input(state)

        self.assertEqual(result.execution_status, "exited")
        self.assertEqual(result.user_request, "")

    def test_main_py_adds_src_layout_to_import_path(self) -> None:
        main_py = Path(__file__).resolve().parents[1] / "main.py"
        original_path = list(sys.path)
        try:
            runpy.run_path(str(main_py), run_name="cli_startup_test")
            src_directory = str(Path(__file__).resolve().parents[1] / "src")
            self.assertIn(src_directory, sys.path)
        finally:
            sys.path = original_path

    def test_initial_state_is_fresh_for_each_task(self) -> None:
        first = create_initial_state()
        first["user_request"] = "Fix a bug"
        first["modified_files"] = ["src/example.py"]

        second = create_initial_state()

        self.assertEqual(second["user_request"], "")
        self.assertEqual(second["modified_files"], [])
        self.assertEqual(second["approval_status"], "pending")
        self.assertEqual(second["retry_count"], 0)
        self.assertEqual(second["task_summary"], "")

    def test_legacy_interactive_loop_returns_to_a_fresh_task(self) -> None:
        with patch(
            "coding_agent.cli.graph.invoke",
            side_effect=[
                {"execution_status": "completed"},
                {"execution_status": "exited"},
            ],
        ) as invoke:
            from coding_agent.cli import _run_interactive_agent

            _run_interactive_agent()

        self.assertEqual(invoke.call_count, 2)

    def test_main_routes_no_command_to_opentui(self) -> None:
        with patch("coding_agent.opentui_launcher.main", return_value=17) as launch:
            self.assertEqual(main([]), 17)
        launch.assert_called_once_with([])

    def test_main_passes_session_flags_to_opentui(self) -> None:
        with patch("coding_agent.opentui_launcher.main", return_value=0) as launch:
            self.assertEqual(main(["--session", "resume-1"]), 0)
            self.assertEqual(main(["--new-session"]), 0)
        self.assertEqual(
            launch.call_args_list,
            [call(["--session", "resume-1"]), call(["--new-session"])],
        )

    def test_main_startup_mode_does_not_leak_user_override(self) -> None:
        from coding_agent.ui import prompts

        old_mode = prompts.get_mode()
        old_override = prompts.has_mode_override()
        self.addCleanup(lambda: prompts.set_mode(old_mode, override=old_override))

        prompts.set_mode("plan")
        with (
            patch("coding_agent.cli.AGENT_MODE", "review"),
            patch(
                "coding_agent.cli.graph.invoke",
                return_value={"execution_status": "exited"},
            ),
        ):
            from coding_agent.cli import _run_interactive_agent

            _run_interactive_agent()
            self.assertFalse(prompts.has_mode_override())
            self.assertEqual(prompts.get_mode(), "review")
            self.assertEqual(create_initial_state()["agent_mode"], "review")


if __name__ == "__main__":
    unittest.main()
