"""Regression tests for the session-scoped ``/undo`` slash command."""

from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from coding_agent.graph import nodes
from coding_agent.state import AgentState
from coding_agent.tools.change_tracker import ChangeJournal
from coding_agent.ui import prompts


class UndoCommandTests(unittest.TestCase):
    def _run_commands(
        self, state: AgentState, responses: list[str]
    ) -> tuple[AgentState, str, list[tuple[str, dict]]]:
        events: list[tuple[str, dict]] = []
        output = io.StringIO()
        with (
            patch.object(nodes, "prompt_input", side_effect=responses),
            patch.object(
                nodes,
                "emit_event",
                side_effect=lambda event, **payload: events.append((event, payload)),
            ),
            redirect_stdout(output),
        ):
            result = nodes.user_input(state)
        return result, output.getvalue(), events

    def test_undo_command_is_listed_and_completes(self) -> None:
        from prompt_toolkit.document import Document

        completions = [
            completion.text
            for completion in prompts._SlashCommandCompleter().get_completions(
                Document("/un"), None
            )
        ]
        self.assertEqual(completions, ["/undo"])
        self.assertIn("/undo", prompts.command_help())
        self.assertEqual(prompts.parse_command("/undo").name, "undo")

    def test_undo_with_no_tracked_changes_reports_and_does_not_prompt(self) -> None:
        state = AgentState()

        result, output, events = self._run_commands(state, ["/undo", "/exit"])

        self.assertEqual(result.execution_status, "exited")
        self.assertIn("Nothing to undo", output)
        self.assertEqual(events, [])

    def test_undo_requires_confirmation_and_preserves_files_when_cancelled(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            app = project / "app.py"
            app.write_bytes(b"after\n")
            journal = ChangeJournal()
            journal.record_modify(app, b"before\n", b"after\n")
            journal.record_create(project / "new.txt", b"new\n")
            state = AgentState(
                change_journal=journal,
                change_summary=journal.summary(),
            )

            _, output, events = self._run_commands(state, ["/undo", "no", "/exit"])

            self.assertEqual(app.read_text(encoding="utf-8"), "after\n")
            self.assertIn("Tracked changes in this session (2)", output)
            self.assertEqual(len(journal.changes), 2)
            self.assertEqual(len(state.change_summary), 2)
            self.assertIn("Undo cancelled; no files were changed.", " ".join(output.split()))
            self.assertEqual(events[0][0], "rollback_cancelled")
            self.assertEqual(events[0][1]["source"], "slash_command")

    def test_undo_confirmation_restores_modified_and_removes_created_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            app = project / "app.py"
            app.write_bytes(b"after\n")
            created = project / "new.txt"
            created.write_bytes(b"new\n")
            journal = ChangeJournal()
            journal.record_modify(app, b"before\n", b"after\n")
            journal.record_create(created, b"new\n")
            state = AgentState(
                change_journal=journal,
                change_summary=journal.summary(),
            )

            _, output, events = self._run_commands(
                state, ["/undo", "yes", "/undo", "/exit"]
            )

            self.assertEqual(app.read_text(encoding="utf-8"), "before\n")
            self.assertFalse(created.exists())
            self.assertEqual(journal.changes, [])
            self.assertEqual(state.change_summary, [])
            normalized = " ".join(output.split())
            self.assertIn("Undo complete", normalized)
            self.assertIn("Nothing to undo", normalized)
            rollback_events = [
                payload for event, payload in events if event == "rollback"
            ]
            self.assertEqual(len(rollback_events), 1)
            self.assertTrue(rollback_events[0]["success"])
            self.assertEqual(rollback_events[0]["source"], "slash_command")
            self.assertCountEqual(
                [Path(path).name for path in rollback_events[0]["restored"]],
                ["app.py"],
            )
            self.assertCountEqual(
                [Path(path).name for path in rollback_events[0]["deleted"]],
                ["new.txt"],
            )

    def test_undo_reports_conflicts_without_overwriting_later_user_edits(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            app = project / "app.py"
            app.write_text("user edit\n", encoding="utf-8")
            journal = ChangeJournal()
            journal.record_modify(app, b"before\n", b"after\n")
            state = AgentState(
                change_journal=journal,
                change_summary=journal.summary(),
            )

            _, output, events = self._run_commands(state, ["/undo", "yes", "/exit"])

            self.assertEqual(app.read_text(encoding="utf-8"), "user edit\n")
            self.assertEqual(len(journal.changes), 1)
            self.assertEqual(len(state.change_summary), 1)
            normalized = " ".join(output.split())
            self.assertIn("Undo incomplete", normalized)
            self.assertIn("file changed after the agent modified it", normalized)
            rollback_events = [
                payload for event, payload in events if event == "rollback"
            ]
            self.assertEqual(len(rollback_events), 1)
            self.assertFalse(rollback_events[0]["success"])
            self.assertEqual(len(rollback_events[0]["conflicts"]), 1)


if __name__ == "__main__":
    unittest.main()
