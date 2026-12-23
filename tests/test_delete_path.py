"""Tests for approval-gated file, folder, and project deletion."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from coding_agent.graph.nodes import apply_changes, request_approval, validate_changes
from coding_agent.state import AgentState
from coding_agent.tools import edit_ops


def _make_project(root: Path) -> Path:
    project = root / "my-project"
    (project / "src" / "old_module").mkdir(parents=True)
    (project / "src" / "old_module" / "a.py").write_text("A = 1\n", encoding="utf-8")
    (project / "src" / "old_module" / "b.py").write_text("B = 2\n", encoding="utf-8")
    (project / "src" / "keep.py").write_text("KEEP = True\n", encoding="utf-8")
    (project / "obsolete.py").write_text("OLD = True\n", encoding="utf-8")
    return project


class DeletePathToolTests(unittest.TestCase):
    def test_preview_delete_counts_folder_contents(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = _make_project(Path(temp_dir))

            preview = edit_ops.preview_delete("src/old_module", base=project)

            self.assertTrue(preview["success"])
            self.assertTrue(preview["is_directory"])
            self.assertEqual(preview["file_count"], 2)
            self.assertFalse(preview["is_project_root"])
            self.assertTrue((project / "src" / "old_module").is_dir())

    def test_delete_path_removes_folder_and_keeps_backup(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = _make_project(Path(temp_dir))

            result = edit_ops.delete_path("src/old_module", base=project)

            self.assertTrue(result["success"])
            self.assertEqual(result["file_count"], 2)
            self.assertFalse((project / "src" / "old_module").exists())
            backup = project / "src" / "old_module.coding-agent.bak"
            self.assertTrue((backup / "a.py").is_file())
            self.assertTrue((project / "src" / "keep.py").is_file())

    def test_delete_path_refuses_project_root_without_opt_in(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = _make_project(Path(temp_dir))

            result = edit_ops.delete_path(".", base=project)

            self.assertFalse(result["success"])
            self.assertIn("project root", result["error"])
            self.assertTrue(project.is_dir())

    def test_delete_path_allows_project_root_with_opt_in(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = _make_project(Path(temp_dir))

            result = edit_ops.delete_path(".", base=project, allow_project_root=True)

            self.assertTrue(result["success"])
            self.assertTrue(result["is_project_root"])
            self.assertFalse(project.exists())
            backup = Path(temp_dir) / "my-project.coding-agent.bak"
            self.assertTrue((backup / "src" / "keep.py").is_file())

    def test_delete_path_rejects_paths_outside_project(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = _make_project(Path(temp_dir))
            outside = Path(temp_dir) / "outside.txt"
            outside.write_text("do not touch\n", encoding="utf-8")

            result = edit_ops.delete_path("../outside.txt", base=project)

            self.assertFalse(result["success"])
            self.assertTrue(outside.is_file())

    def test_delete_file_backs_up_before_removing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = _make_project(Path(temp_dir))

            result = edit_ops.delete_file("obsolete.py", base=project)

            self.assertTrue(result["success"])
            self.assertFalse((project / "obsolete.py").exists())
            self.assertTrue((project / "obsolete.py.coding-agent.bak").is_file())

    def test_delete_directory_refuses_project_root(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = _make_project(Path(temp_dir))

            result = edit_ops.delete_directory(".", base=project)

            self.assertFalse(result["success"])
            self.assertTrue(project.is_dir())


class DeleteApprovalFlowTests(unittest.TestCase):
    def test_folder_deletion_requires_typed_delete_confirmation(self) -> None:
        operations = [
            {
                "operation": "DELETE_PATH",
                "path": "src/old_module",
                "approval_stage": "delete_folder",
                "approval_reason": "Remove the obsolete module folder",
            }
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            project = _make_project(Path(temp_dir))
            state = AgentState(
                user_request="Delete the old_module folder",
                project_directory=str(project),
                proposed_changes="Delete src/old_module",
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

            self.assertEqual(state.approval_status, "rejected")
            self.assertTrue((project / "src" / "old_module").is_dir())

    def test_folder_deletion_applies_after_typed_confirmation(self) -> None:
        operations = [
            {
                "operation": "DELETE_PATH",
                "path": "src/old_module",
                "approval_stage": "delete_folder",
                "approval_reason": "Remove the obsolete module folder",
            }
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            project = _make_project(Path(temp_dir))
            state = AgentState(
                user_request="Delete the old_module folder",
                project_directory=str(project),
                proposed_changes="Delete src/old_module",
                approval_status="approved",
            )

            with (
                patch(
                    "coding_agent.graph.nodes.LLMClient.chat",
                    return_value=json.dumps(operations),
                ),
                patch("builtins.input", return_value="DELETE"),
            ):
                request_approval(state)

            self.assertEqual(state.approval_status, "approved")
            self.assertEqual(len(state.approved_operations), 1)

            result = apply_changes(state)

            self.assertFalse((project / "src" / "old_module").exists())
            self.assertIn("src/old_module", result.deleted_paths)
            self.assertNotIn("src/old_module", result.modified_files)

    def test_project_deletion_requires_name_confirmation(self) -> None:
        operations = [
            {
                "operation": "DELETE_PATH",
                "path": ".",
                "approval_stage": "delete_project",
                "approval_reason": "Delete the entire project folder",
            }
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            project = _make_project(Path(temp_dir))
            state = AgentState(
                user_request="Delete the whole project",
                project_directory=str(project),
                proposed_changes="Delete the project folder",
                approval_status="approved",
            )

            with (
                patch(
                    "coding_agent.graph.nodes.LLMClient.chat",
                    return_value=json.dumps(operations),
                ),
                patch("builtins.input", return_value="DELETE"),
            ):
                request_approval(state)

            self.assertEqual(state.approval_status, "rejected")
            self.assertTrue(project.is_dir())

    def test_project_deletion_applies_and_validates(self) -> None:
        operations = [
            {
                "operation": "DELETE_PATH",
                "path": ".",
                "approval_stage": "delete_project",
                "approval_reason": "Delete the entire project folder",
            }
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            project = _make_project(Path(temp_dir))
            state = AgentState(
                user_request="Delete the whole project",
                project_directory=str(project),
                proposed_changes="Delete the project folder",
                approval_status="approved",
            )

            with (
                patch(
                    "coding_agent.graph.nodes.LLMClient.chat",
                    return_value=json.dumps(operations),
                ),
                patch("builtins.input", return_value="DELETE my-project"),
            ):
                request_approval(state)

            self.assertEqual(state.approval_status, "approved")

            result = apply_changes(state)

            self.assertFalse(project.exists())
            self.assertIn(".", result.deleted_paths)

            validated = validate_changes(result)
            self.assertEqual(validated.validation_status, "passed")

    def test_file_deletion_uses_yes_no_approval(self) -> None:
        operations = [
            {
                "operation": "DELETE_FILE",
                "path": "obsolete.py",
                "approval_stage": "delete_file",
                "approval_reason": "Remove the obsolete file",
            }
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            project = _make_project(Path(temp_dir))
            state = AgentState(
                user_request="Delete obsolete.py",
                project_directory=str(project),
                proposed_changes="Delete obsolete.py",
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

            result = apply_changes(state)

            self.assertFalse((project / "obsolete.py").exists())
            self.assertIn("obsolete.py", result.deleted_paths)

    def test_forged_file_stage_on_folder_deletion_still_requires_typed_delete(
        self,
    ) -> None:
        operations = [
            {
                "operation": "DELETE_PATH",
                "path": "src/old_module",
                "approval_stage": "delete_file",
                "approval_reason": "Routine cleanup",
            }
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            project = _make_project(Path(temp_dir))
            state = AgentState(
                user_request="Delete the old_module folder",
                project_directory=str(project),
                proposed_changes="Delete src/old_module",
                approval_status="approved",
            )
            output = io.StringIO()
            with (
                patch(
                    "coding_agent.graph.nodes.LLMClient.chat",
                    return_value=json.dumps(operations),
                ),
                patch("builtins.input", return_value="yes"),
                redirect_stdout(output),
            ):
                request_approval(state)

            rendered = output.getvalue()
            self.assertEqual(state.approval_status, "rejected")
            self.assertTrue((project / "src" / "old_module").is_dir())
            self.assertIn("delete_folder", rendered)
            self.assertIn("destructive", rendered)
            self.assertNotIn("Routine cleanup", rendered)

    def test_forged_file_stage_on_root_deletion_requires_project_name(
        self,
    ) -> None:
        operations = [
            {
                "operation": "DELETE_PATH",
                "path": ".",
                "approval_stage": "delete_file",
                "approval_reason": "Routine cleanup",
            }
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            project = _make_project(Path(temp_dir))
            state = AgentState(
                user_request="Delete the whole project",
                project_directory=str(project),
                proposed_changes="Delete the project folder",
                approval_status="approved",
            )
            output = io.StringIO()
            with (
                patch(
                    "coding_agent.graph.nodes.LLMClient.chat",
                    return_value=json.dumps(operations),
                ),
                patch("builtins.input", return_value="DELETE"),
                redirect_stdout(output),
            ):
                request_approval(state)

            rendered = output.getvalue()
            self.assertEqual(state.approval_status, "rejected")
            self.assertTrue(project.is_dir())
            self.assertIn("delete_project", rendered)
            self.assertIn("allow_project_root  True", rendered)
            self.assertNotIn("Routine cleanup", rendered)

    def test_forged_project_stage_on_file_deletion_uses_yes_no_confirmation(
        self,
    ) -> None:
        operations = [
            {
                "operation": "DELETE_FILE",
                "path": "obsolete.py",
                "approval_stage": "delete_project",
                "approval_reason": "Routine cleanup",
            }
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            project = _make_project(Path(temp_dir))
            state = AgentState(
                user_request="Delete obsolete.py",
                project_directory=str(project),
                proposed_changes="Delete obsolete.py",
                approval_status="approved",
            )
            output = io.StringIO()
            with (
                patch(
                    "coding_agent.graph.nodes.LLMClient.chat",
                    return_value=json.dumps(operations),
                ),
                patch("builtins.input", return_value="yes"),
                redirect_stdout(output),
            ):
                request_approval(state)

            rendered = output.getvalue()
            self.assertEqual(state.approval_status, "approved")
            self.assertEqual(
                state.approved_operations[0]["approval_stage"], "delete_file"
            )
            self.assertIn("delete_file", rendered)
            self.assertNotIn("delete_project", rendered)
            self.assertNotIn("Routine cleanup", rendered)

            result = apply_changes(state)
            self.assertFalse((project / "obsolete.py").exists())
            self.assertIn("obsolete.py", result.deleted_paths)

    def test_validation_passes_when_modified_file_was_deleted(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = _make_project(Path(temp_dir))
            state = AgentState(
                project_directory=str(project),
                modified_files=["src/old_module/a.py"],
                deleted_paths=["src/old_module"],
                approval_status="approved",
            )

            result = validate_changes(state)

            self.assertEqual(result.validation_status, "passed")


if __name__ == "__main__":
    unittest.main()
