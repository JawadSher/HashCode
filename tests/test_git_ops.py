"""Phase 7 tests for safe Git tools, session restore, and runtime inspection."""

from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from coding_agent.permissions import PermissionPolicy
from coding_agent.runtime import AgentSession, ToolCall, execute_tool_call
from coding_agent.tools import edit_ops, git_ops
from coding_agent.tools.change_tracker import ChangeJournal
from coding_agent.tools.registry import REGISTRY

_GIT = shutil.which("git")


def _git(repo: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *arguments],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(
            f"git {' '.join(arguments)} failed ({result.returncode}): "
            f"{result.stderr or result.stdout}"
        )
    return result.stdout


def _create_repo(root: Path, files: dict[str, str | bytes] | None = None) -> Path:
    files = files or {"app.py": "VALUE = 1\n"}
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "tests@example.com")
    _git(root, "config", "user.name", "Tests")
    _git(root, "config", "core.autocrlf", "false")
    for relative, content in files.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_bytes(content.encode("utf-8"))
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "initial commit")
    return root


def _policy(answer: str = "yes", seen: list[str] | None = None) -> PermissionPolicy:
    def input_fn(prompt: str) -> str:
        if seen is not None:
            seen.append(prompt)
        return answer

    return PermissionPolicy(mode="auto", input_fn=input_fn)


def _opt_in_git_restore():
    """Patch helper: treat ``git_restore`` as explicitly opted-in/offered.

    ``git_restore`` is registered and policy-gated but unoffered in every
    default mode, so the runtime rejects it before permissions. The two
    runtime tests below exercise the approval/preview/journal behavior of
    the opt-in execution path; the default-mode denial is covered by
    ``test_runtime_git_restore_is_unoffered_by_default``.
    """
    from coding_agent.modes import mode_offers_tool as real_mode_offers_tool

    def offers(mode_name, tool_name):
        if tool_name == "git_restore":
            return True, ""
        return real_mode_offers_tool(mode_name, tool_name)

    return patch(
        "coding_agent.runtime.tool_executor.mode_offers_tool",
        offers,
    )


@unittest.skipUnless(_GIT, "git executable is not available")
class GitOpsTests(unittest.TestCase):
    def test_git_status_reports_clean_and_dirty_working_trees(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = _create_repo(Path(temp_dir))

            clean = git_ops.git_status(repo)
            self.assertTrue(clean["success"], clean)
            self.assertTrue(clean["available"])
            self.assertTrue(clean["clean"])
            self.assertEqual(clean["changes"], [])
            self.assertIsNone(clean["error"])
            self.assertIn("working tree clean", clean["summary"])
            self.assertTrue(clean["branch"])

            (repo / "app.py").write_bytes(b"VALUE = 2\n")
            (repo / "notes.txt").write_bytes(b"new user file\n")
            dirty = git_ops.git_status(repo)
            self.assertTrue(dirty["success"], dirty)
            self.assertFalse(dirty["clean"])
            self.assertTrue(
                any("app.py" in line for line in dirty["changes"]),
                dirty["changes"],
            )
            self.assertIn("notes.txt", dirty["untracked"])
            self.assertIn("changed file", dirty["summary"])

    def test_git_status_reports_non_git_directory_as_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            result = git_ops.git_status(temp_dir)
            self.assertFalse(result["success"])
            self.assertFalse(result["available"])
            self.assertEqual(result["changes"], [])
            self.assertTrue(result["error"])

    def test_git_diff_and_log_are_read_only_and_project_scoped(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = _create_repo(Path(temp_dir))
            (repo / "app.py").write_bytes(b"VALUE = 2\n")

            diff = git_ops.git_diff(repo)
            self.assertTrue(diff["success"], diff)
            self.assertIn("-VALUE = 1", diff["diff"])
            self.assertIn("+VALUE = 2", diff["diff"])

            single = git_ops.git_diff(repo, path="app.py")
            self.assertTrue(single["success"], single)
            self.assertEqual(single["path"], "app.py")
            self.assertIn("+VALUE = 2", single["diff"])

            _git(repo, "add", "app.py")
            self.assertEqual(git_ops.git_diff(repo)["diff"], "")
            staged = git_ops.git_diff(repo, staged=True)
            self.assertTrue(staged["success"], staged)
            self.assertIn("+VALUE = 2", staged["diff"])

            log = git_ops.git_log(repo)
            self.assertTrue(log["success"], log)
            self.assertEqual(log["count"], len(log["entries"]))
            self.assertIn("initial commit", log["entries"][0])
            filtered = git_ops.git_log(repo, max_count=1, path="app.py")
            self.assertTrue(filtered["success"], filtered)
            self.assertEqual(len(filtered["entries"]), 1)

    def test_git_diff_and_log_reject_escape_and_protected_git_paths(self) -> None:
        with (
            tempfile.TemporaryDirectory() as temp_dir,
            tempfile.TemporaryDirectory() as outside_dir,
        ):
            repo = _create_repo(Path(temp_dir))
            outside = Path(outside_dir) / "outside.txt"
            outside.write_text("outside\n", encoding="utf-8")

            for candidate in ("../outside.txt", outside, ".git/config"):
                diff = git_ops.git_diff(repo, path=candidate)
                self.assertFalse(diff["success"], candidate)
                self.assertTrue(diff["error"])
                log = git_ops.git_log(repo, path=candidate)
                self.assertFalse(log["success"], candidate)
                self.assertTrue(log["error"])
                restore = git_ops.git_restore(repo, path=str(candidate))
                self.assertFalse(restore["success"], candidate)
                self.assertTrue(restore["error"])

            protected = git_ops.git_restore(repo, path=".git/config")
            self.assertIn("protected Git path", protected["error"])

    def test_run_git_uses_argument_list_without_shell(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir).resolve()
            completed = SimpleNamespace(returncode=0, stdout="", stderr="")
            with patch(
                "coding_agent.tools.git_ops.subprocess.run",
                return_value=completed,
            ) as runner:
                result = git_ops.git_status(repo)
            self.assertTrue(result["success"], result)
            runner.assert_called_once()
            called = runner.call_args
            self.assertIsInstance(called.args[0], list)
            self.assertEqual(called.args[0][:3], ["git", "-C", str(repo)])
            self.assertNotIn("shell", called.kwargs)
            self.assertFalse(called.kwargs.get("shell", False))

    def test_git_restore_refuses_whole_project_and_unrelated_user_changes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = _create_repo(Path(temp_dir))
            (repo / "app.py").write_bytes(b"VALUE = 2\n")
            (repo / "user_new.txt").write_bytes(b"untracked user work\n")

            for target in ("", ".", "./"):
                refused = git_ops.git_restore(repo, path=target)
                self.assertFalse(refused["success"])
                self.assertFalse(refused["restored"])
                self.assertIn("whole project", refused["error"])

            refused = git_ops.git_restore(repo, path="app.py")
            self.assertFalse(refused["success"])
            self.assertFalse(refused["restored"])
            self.assertIn("unrelated user changes", refused["error"])
            self.assertEqual((repo / "app.py").read_bytes(), b"VALUE = 2\n")

            refused_untracked = git_ops.git_restore(repo, path="user_new.txt")
            self.assertFalse(refused_untracked["success"])
            self.assertEqual(
                (repo / "user_new.txt").read_bytes(), b"untracked user work\n"
            )

            head_before = _git(repo, "rev-parse", "HEAD")
            explicit = git_ops.git_restore(repo, path="app.py", allow_unrelated=True)
            self.assertTrue(explicit["success"], explicit)
            self.assertTrue(explicit["restored"])
            self.assertEqual((repo / "app.py").read_bytes(), b"VALUE = 1\n")
            self.assertEqual(_git(repo, "rev-parse", "HEAD"), head_before)

    def test_git_restore_only_undoes_changes_recorded_by_the_session(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = _create_repo(Path(temp_dir))
            journal = ChangeJournal()

            with journal.active():
                edit_result = edit_ops.replace_text(
                    "app.py", "VALUE = 1", "VALUE = 2", base=repo
                )
                self.assertTrue(edit_result["success"], edit_result)
                restore = git_ops.git_restore(repo, path="app.py")

            self.assertTrue(restore["success"], restore)
            self.assertTrue(restore["restored"])
            self.assertEqual(restore["method"], "git_restore")
            self.assertEqual((repo / "app.py").read_bytes(), b"VALUE = 1\n")
            self.assertEqual(
                [change.action for change in journal.changes],
                ["modified", "modified"],
            )

            rollback = journal.rollback()
            self.assertTrue(rollback["success"], rollback)
            self.assertEqual((repo / "app.py").read_bytes(), b"VALUE = 1\n")
            self.assertEqual(journal.changes, [])

    def test_git_restore_refuses_agent_edit_to_preexisting_user_change(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = _create_repo(Path(temp_dir))
            (repo / "app.py").write_bytes(b"VALUE = 2\n")
            journal = ChangeJournal()

            with journal.active():
                edit_result = edit_ops.replace_text(
                    "app.py", "VALUE = 2", "VALUE = 3", base=repo
                )
                self.assertTrue(edit_result["success"], edit_result)
                restore = git_ops.git_restore(repo, path="app.py")

            self.assertFalse(restore["success"], restore)
            self.assertIn("pre-existing changes", restore["error"])
            self.assertEqual((repo / "app.py").read_bytes(), b"VALUE = 3\n")

    def test_git_restore_removes_only_untouched_agent_created_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = _create_repo(Path(temp_dir))
            journal = ChangeJournal()

            with journal.active():
                created = edit_ops.create_file("agent_new.py", "VALUE = 4\n", base=repo)
                self.assertTrue(created["success"], created)
                restored = git_ops.git_restore(repo, path="agent_new.py")
                self.assertTrue(restored["success"], restored)
                self.assertEqual(
                    restored["method"], "removed_agent_created_untracked_file"
                )
                self.assertFalse((repo / "agent_new.py").exists())

                twice = edit_ops.create_file("agent_twice.py", "VALUE = 5\n", base=repo)
                self.assertTrue(twice["success"], twice)
                edited = edit_ops.replace_text(
                    "agent_twice.py", "VALUE = 5", "VALUE = 6", base=repo
                )
                self.assertTrue(edited["success"], edited)
                restored_twice = git_ops.git_restore(repo, path="agent_twice.py")
                self.assertTrue(restored_twice["success"], restored_twice)
                self.assertFalse((repo / "agent_twice.py").exists())

                created_user = edit_ops.create_file(
                    "edited_later.py", "VALUE = 7\n", base=repo
                )
                self.assertTrue(created_user["success"], created_user)
                (repo / "edited_later.py").write_bytes(b"VALUE = 8\n")
                refused = git_ops.git_restore(repo, path="edited_later.py")
                self.assertFalse(refused["success"], refused)
                self.assertEqual(
                    (repo / "edited_later.py").read_bytes(), b"VALUE = 8\n"
                )

    def test_git_restore_returns_noop_for_already_clean_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = _create_repo(Path(temp_dir))
            result = git_ops.git_restore(repo, path="app.py")
            self.assertTrue(result["success"], result)
            self.assertFalse(result["restored"])
            self.assertTrue(result["already_clean"])
            self.assertEqual((repo / "app.py").read_bytes(), b"VALUE = 1\n")


@unittest.skipUnless(_GIT, "git executable is not available")
class RuntimeGitInspectionTests(unittest.TestCase):
    def test_dirty_repo_requires_git_inspection_before_mutations(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = _create_repo(Path(temp_dir))
            (repo / "app.py").write_bytes(b"VALUE = 2\n")
            session = AgentSession(project_dir=repo)

            blocked = execute_tool_call(
                ToolCall(
                    id="1",
                    name="replace_text",
                    arguments={
                        "path": "app.py",
                        "old_text": "VALUE = 2",
                        "new_text": "VALUE = 3",
                    },
                ),
                registry=REGISTRY,
                policy=_policy(),
                project_dir=temp_dir,
                session=session,
            )
            self.assertFalse(blocked["success"])
            self.assertTrue(blocked.get("denied"))
            self.assertEqual(blocked.get("error_type"), "git_inspection_required")
            self.assertIn("app.py", blocked.get("git_status", ""))
            self.assertFalse(session.git_inspected)
            self.assertEqual((repo / "app.py").read_bytes(), b"VALUE = 2\n")

            inspected = execute_tool_call(
                ToolCall(id="2", name="git_status", arguments={}),
                registry=REGISTRY,
                policy=_policy(),
                project_dir=temp_dir,
                session=session,
            )
            self.assertTrue(inspected["success"], inspected)
            self.assertTrue(session.git_inspected)
            self.assertIn("app.py", session.git_status_summary)

            allowed = execute_tool_call(
                ToolCall(
                    id="3",
                    name="replace_text",
                    arguments={
                        "path": "app.py",
                        "old_text": "VALUE = 2",
                        "new_text": "VALUE = 3",
                    },
                ),
                registry=REGISTRY,
                policy=_policy(),
                project_dir=temp_dir,
                session=session,
            )
            self.assertTrue(allowed["success"], allowed)
            self.assertEqual((repo / "app.py").read_bytes(), b"VALUE = 3\n")

    def test_clean_repo_is_auto_marked_inspected_for_mutations(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = _create_repo(Path(temp_dir))
            session = AgentSession(project_dir=repo)

            result = execute_tool_call(
                ToolCall(
                    id="1",
                    name="create_file",
                    arguments={"path": "new.py", "content": "VALUE = 9\n"},
                ),
                registry=REGISTRY,
                policy=_policy(),
                project_dir=temp_dir,
                session=session,
            )
            self.assertTrue(result["success"], result)
            self.assertTrue(session.git_inspected)
            self.assertIn("working tree clean", session.git_status_summary)
            self.assertTrue((repo / "new.py").is_file())

    def test_runtime_git_restore_is_unoffered_by_default(self) -> None:
        """The runtime rejects ``git_restore`` before approvals or handlers."""
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = _create_repo(Path(temp_dir))
            session = AgentSession(project_dir=repo)
            prompts: list[str] = []

            denied = execute_tool_call(
                ToolCall(id="1", name="git_restore", arguments={"path": "app.py"}),
                registry=REGISTRY,
                policy=_policy(seen=prompts),
                project_dir=temp_dir,
                session=session,
            )

            self.assertTrue(denied["denied"])
            self.assertEqual(denied["rule"], "agent_mode")
            self.assertEqual(denied["error_type"], "mode_restricted")
            self.assertIn("not offered", denied["error"])
            self.assertEqual(prompts, [])
            self.assertEqual(session.modified_files, [])
            self.assertEqual((repo / "app.py").read_bytes(), b"VALUE = 1\n")

    def test_runtime_git_restore_shows_diff_preview_and_tracks_side_effect(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = _create_repo(Path(temp_dir))
            session = AgentSession(project_dir=repo)
            policy = _policy()

            edit = execute_tool_call(
                ToolCall(
                    id="1",
                    name="replace_text",
                    arguments={
                        "path": "app.py",
                        "old_text": "VALUE = 1",
                        "new_text": "VALUE = 2",
                    },
                ),
                registry=REGISTRY,
                policy=policy,
                project_dir=temp_dir,
                session=session,
            )
            self.assertTrue(edit["success"], edit)
            self.assertEqual((repo / "app.py").read_bytes(), b"VALUE = 2\n")

            prompts: list[str] = []
            approve_policy = _policy(seen=prompts)
            with (
                _opt_in_git_restore(),
                redirect_stdout(io.StringIO()),
            ):
                restored = execute_tool_call(
                    ToolCall(
                        id="2",
                        name="git_restore",
                        arguments={"path": "app.py"},
                    ),
                    registry=REGISTRY,
                    policy=approve_policy,
                    project_dir=temp_dir,
                    session=session,
                )

            self.assertTrue(restored["success"], restored)
            self.assertTrue(restored["result"]["restored"])
            self.assertEqual((repo / "app.py").read_bytes(), b"VALUE = 1\n")
            self.assertTrue(prompts)
            self.assertIn("git restore", prompts[0].lower())
            self.assertIn("app.py", session.modified_files)
            self.assertEqual(session.deleted_paths, [])
            self.assertEqual(len(session.change_journal.changes), 2)

    def test_runtime_git_restore_already_clean_records_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = _create_repo(Path(temp_dir))
            session = AgentSession(project_dir=repo)
            session.git_inspected = True

            with (
                _opt_in_git_restore(),
                redirect_stdout(io.StringIO()),
            ):
                result = execute_tool_call(
                    ToolCall(
                        id="1",
                        name="git_restore",
                        arguments={"path": "app.py"},
                    ),
                    registry=REGISTRY,
                    policy=_policy(),
                    project_dir=temp_dir,
                    session=session,
                )

            self.assertTrue(result["success"], result)
            self.assertTrue(result["result"]["already_clean"])
            self.assertEqual(session.modified_files, [])
            self.assertEqual(session.deleted_paths, [])
            self.assertEqual(session.change_journal.changes, [])


if __name__ == "__main__":
    unittest.main()
