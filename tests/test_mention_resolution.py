"""T-006 regression tests for project-relative mention resolution."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from coding_agent.context import resolve_mentions
from coding_agent.graph import nodes
from coding_agent.graph.nodes import extract_mentioned_file, inspect_project
from coding_agent.state import AgentState


@contextmanager
def _working_directory(path: Path):
    previous = Path.cwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(previous)


class ProjectMentionResolutionTests(unittest.TestCase):
    def test_mentions_resolve_from_project_dir_not_launch_cwd(self) -> None:
        with (
            tempfile.TemporaryDirectory() as project_dir,
            tempfile.TemporaryDirectory() as launch_dir,
            tempfile.TemporaryDirectory() as outside_dir,
        ):
            project = Path(project_dir)
            launch = Path(launch_dir)
            outside = Path(outside_dir)
            (project / "pyproject.toml").write_text(
                '[project]\nname = "mentions"\n', encoding="utf-8"
            )
            (project / "src").mkdir()
            app = project / "src" / "app.py"
            app.write_text("def app():\n    return 'PROJECT_APP'\n", encoding="utf-8")
            notes = project / "notes.txt"
            notes.write_text("PROJECT_NOTES\n", encoding="utf-8")
            (project / ".env").write_text("TOKEN=PROJECT_SECRET\n", encoding="utf-8")
            outside_file = outside / "outside.txt"
            outside_file.write_text("OUTSIDE_CONTENT\n", encoding="utf-8")

            # Decoys in the launch directory must never be resolved or loaded.
            (launch / "src").mkdir()
            (launch / "src" / "app.py").write_text(
                "WRONG_CWD_APP\n", encoding="utf-8"
            )
            (launch / "notes.txt").write_text("WRONG_CWD_NOTES\n", encoding="utf-8")

            state = AgentState(
                user_request=(
                    "Fix @src/app.py and read @notes.txt @.env "
                    f"@../{outside.name}/outside.txt @{outside_file.as_posix()}"
                ),
                project_directory=str(project),
                dependency_info={"input_category": "request"},
            )

            with (
                _working_directory(launch),
                patch.object(nodes, "emit_event"),
                redirect_stdout(io.StringIO()),
            ):
                result = inspect_project(state)

            self.assertEqual(result.project_directory, str(project.resolve()))
            self.assertEqual(result.current_file, str(app.resolve()))
            self.assertEqual(result.dependency_info["target_file"], str(app.resolve()))
            self.assertEqual(
                set(result.mentioned_files),
                {str(app.resolve()), str(notes.resolve())},
            )
            snippets = "\n".join(result.relevant_code_snippets)
            self.assertIn("PROJECT_APP", snippets)
            self.assertIn("PROJECT_NOTES", snippets)
            self.assertNotIn("WRONG_CWD", snippets)
            self.assertNotIn("PROJECT_SECRET", snippets)
            self.assertNotIn("OUTSIDE_CONTENT", snippets)
            self.assertNotIn("WRONG_CWD", result.task_summary)

    def test_explicit_target_file_outside_cwd_resolves_project_mentions(self) -> None:
        with (
            tempfile.TemporaryDirectory() as project_dir,
            tempfile.TemporaryDirectory() as launch_dir,
        ):
            project = Path(project_dir)
            launch = Path(launch_dir)
            (project / "pyproject.toml").write_text(
                '[project]\nname = "target"\n', encoding="utf-8"
            )
            (project / "src").mkdir()
            app = project / "src" / "app.py"
            app.write_text("def target():\n    return 1\n", encoding="utf-8")
            notes = project / "notes.txt"
            notes.write_text("TARGET_PROJECT_NOTES\n", encoding="utf-8")
            (launch / "notes.txt").write_text(
                "WRONG_CWD_NOTES\n", encoding="utf-8"
            )

            state = AgentState(
                user_request=f'Fix "{app}" and inspect @notes.txt',
                dependency_info={"input_category": "request"},
            )

            with (
                _working_directory(launch),
                patch.object(nodes, "emit_event"),
                redirect_stdout(io.StringIO()),
            ):
                result = inspect_project(state)

            self.assertEqual(result.project_directory, str(project.resolve()))
            self.assertEqual(result.current_file, str(app.resolve()))
            self.assertEqual(result.mentioned_files, [str(notes.resolve())])
            snippets = "\n".join(result.relevant_code_snippets)
            self.assertIn("TARGET_PROJECT_NOTES", snippets)
            self.assertNotIn("WRONG_CWD_NOTES", snippets)

    def test_mentions_and_target_extraction_keep_boundary_and_secret_skips(
        self,
    ) -> None:
        with (
            tempfile.TemporaryDirectory() as project_dir,
            tempfile.TemporaryDirectory() as launch_dir,
            tempfile.TemporaryDirectory() as outside_dir,
        ):
            project = Path(project_dir)
            launch = Path(launch_dir)
            outside = Path(outside_dir)
            notes = project / "notes.txt"
            notes.write_text("INSIDE_NOTES\n", encoding="utf-8")
            (project / ".env").write_text("TOKEN=INSIDE_SECRET\n", encoding="utf-8")
            (project / "secrets.json").write_text(
                '{"token": "SECRET_JSON"}\n', encoding="utf-8"
            )
            outside_file = outside / "notes.txt"
            outside_file.write_text("OUTSIDE_NOTES\n", encoding="utf-8")

            mentions = (
                f"read @notes.txt @.env @secrets.json "
                f"@../{outside.name}/notes.txt @{outside_file.as_posix()}"
            )
            resolved = resolve_mentions(mentions, project)

            self.assertEqual(len(resolved), 1)
            self.assertEqual(resolved[0]["path"], str(notes.resolve()))
            self.assertIn("INSIDE_NOTES", resolved[0]["content"])
            serialized = str(resolved)
            self.assertNotIn("INSIDE_SECRET", serialized)
            self.assertNotIn("SECRET_JSON", serialized)
            self.assertNotIn("OUTSIDE_NOTES", serialized)

            listing = resolve_mentions("@./", project)
            self.assertEqual(len(listing), 1)
            self.assertEqual(listing[0]["kind"], "directory")
            self.assertIn("notes.txt", listing[0]["content"])
            self.assertNotIn(".env", listing[0]["content"])
            self.assertNotIn("secrets.json", listing[0]["content"])

            with _working_directory(launch):
                self.assertEqual(
                    extract_mentioned_file(
                        "read @notes.txt @.env "
                        f"@../{outside.name}/notes.txt",
                        project,
                    ),
                    notes.resolve(),
                )
                self.assertIsNone(
                    extract_mentioned_file(
                        "read @.env @secrets.json "
                        f"@../{outside.name}/notes.txt",
                        project,
                    )
                )

            secret_state = AgentState(
                user_request=f'Fix "{project / ".env"}" and check @secrets.json',
                project_directory=str(project),
                dependency_info={"input_category": "request"},
            )
            with (
                _working_directory(launch),
                patch.object(nodes, "emit_event"),
                redirect_stdout(io.StringIO()),
            ):
                result = inspect_project(secret_state)

            self.assertEqual(result.project_directory, str(project.resolve()))
            self.assertIsNone(result.current_file)
            self.assertEqual(result.mentioned_files, [])
            self.assertNotIn("INSIDE_SECRET", "\n".join(result.relevant_code_snippets))
            self.assertNotIn("SECRET_JSON", "\n".join(result.relevant_code_snippets))


if __name__ == "__main__":
    unittest.main()
