"""Phase 4 tests for the centralized permission and approval engine."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from coding_agent.graph.nodes import (
    agent_loop,
    apply_changes,
    generate_edit_operations,
    request_approval,
)
from coding_agent.permissions import (
    ALLOW,
    ASK,
    DENY,
    ONCE,
    REJECTED,
    SESSION,
    ApprovalManager,
    ApprovalRequest,
    PermissionEngine,
    PermissionPolicy,
    PermissionRequest,
    PermissionRules,
    PermissionRuleStore,
    is_secret_path,
)
from coding_agent.runtime import (
    AgentSession,
    ToolCall,
    execute_tool_call,
    parse_tool_call,
    run_agent_loop,
)
from coding_agent.state import AgentState
from coding_agent.tools.registry import REGISTRY, STARTER_TOOL_NAMES


class PermissionEngineTests(unittest.TestCase):
    def test_auto_mode_allows_reads_but_denies_secrets_boundaries_and_protected_paths(
        self,
    ) -> None:
        with (
            tempfile.TemporaryDirectory() as temp_dir,
            tempfile.TemporaryDirectory() as outside_dir,
        ):
            project = Path(temp_dir)
            outside = Path(outside_dir, "outside.txt")
            outside.write_text("outside\n", encoding="utf-8")
            protected = project / "protected"
            protected.mkdir()
            (protected / "secret.txt").write_text("protected\n", encoding="utf-8")
            (project / ".env").write_text("API_KEY=secret\n", encoding="utf-8")
            (project / ".env.example").write_text("API_KEY=\n", encoding="utf-8")
            (project / "app.py").write_text("VALUE = 1\n", encoding="utf-8")

            rules = PermissionRules(protected_directories=(str(protected),))
            engine = PermissionEngine(rules, mode="auto")

            def evaluate(path: str):
                return engine.evaluate(
                    PermissionRequest(
                        tool_name="read_file",
                        permission="read",
                        arguments={"path": path},
                        project_dir=str(project),
                    )
                )

            self.assertEqual(evaluate("app.py").decision, ALLOW)
            self.assertEqual(evaluate(".env.example").decision, ALLOW)
            secret = evaluate(".env")
            self.assertEqual(secret.decision, DENY)
            self.assertEqual(secret.rule, "secret_file")
            self.assertEqual(evaluate("protected/secret.txt").rule, "protected_path")
            self.assertEqual(evaluate(str(outside)).rule, "project_boundary")

    def test_secret_file_policy_is_separate_from_permission_mode(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            (project / ".env").write_text("TOKEN=1\n", encoding="utf-8")

            ask = PermissionPolicy(mode="auto", secret_file_policy="ask")
            allow = PermissionPolicy(mode="auto", secret_file_policy="allow")

            self.assertEqual(
                ask.classify(
                    "read_file", "read", {"path": ".env"}, project_dir=project
                ),
                ASK,
            )
            self.assertEqual(
                allow.classify(
                    "read_file", "read", {"path": ".env"}, project_dir=project
                ),
                ALLOW,
            )
            self.assertTrue(
                ask.evaluate(
                    "read_file", "read", {"path": ".env"}, project_dir=project
                ).requires_approval
            )
            self.assertTrue(is_secret_path(".env"))
            self.assertFalse(is_secret_path(".env.example"))

    def test_hard_denials_cannot_be_overridden_by_rules_or_session_allowlist(
        self,
    ) -> None:
        with (
            tempfile.TemporaryDirectory() as temp_dir,
            tempfile.TemporaryDirectory() as outside_dir,
        ):
            project = Path(temp_dir)
            outside = Path(outside_dir, "outside.txt")
            outside.write_text("outside\n", encoding="utf-8")

            rules = PermissionRules(
                tool_overrides={
                    "read_file": "allow",
                    "run_command": "allow",
                    "delete_path": "allow",
                }
            )
            policy = PermissionPolicy(
                mode="auto",
                rules=rules,
                session_allowlist={"read_file", "run_command", "delete_path"},
            )

            self.assertEqual(
                policy.classify(
                    "read_file", "read", {"path": ".env"}, project_dir=project
                ),
                DENY,
            )
            self.assertEqual(
                policy.classify(
                    "read_file",
                    "read",
                    {"path": str(outside)},
                    project_dir=project,
                ),
                DENY,
            )
            self.assertEqual(
                policy.classify(
                    "run_command",
                    "execute",
                    {"command": "rm -rf /"},
                    project_dir=project,
                ),
                DENY,
            )
            self.assertEqual(
                policy.classify(
                    "run_command",
                    "execute",
                    {"command": "pip install requests"},
                    project_dir=project,
                ),
                ASK,
            )
            self.assertEqual(
                policy.classify(
                    "delete_path", "destructive", {"path": "x"}, project_dir=project
                ),
                ASK,
            )

    def test_custom_rules_and_saved_rules_are_configurable(self) -> None:
        rules = PermissionRules(
            dangerous_command_patterns=(r"\bcustom-danger\b",),
            protected_directories=(),
            tool_overrides={"replace_text": "deny"},
        )
        engine = PermissionEngine(rules, mode="auto")
        self.assertEqual(
            engine.classify("replace_text", "write", {"path": "x.py"}),
            DENY,
        )
        self.assertEqual(
            engine.classify("run_command", "execute", {"command": "custom-danger now"}),
            DENY,
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            store_path = Path(temp_dir, "permissions.json")
            policy = PermissionPolicy(
                mode="ask", saved_rules=PermissionRuleStore(path=store_path)
            )
            self.assertTrue(policy.remember_rule("replace_text", "allow"))
            self.assertTrue(store_path.is_file())
            self.assertEqual(
                policy.classify("replace_text", "write", {"path": "x.py"}), ALLOW
            )

            loaded = PermissionPolicy(mode="ask", saved_rules_path=store_path)
            self.assertEqual(
                loaded.classify("replace_text", "write", {"path": "x.py"}), ALLOW
            )


class ApprovalTests(unittest.TestCase):
    def _request(self) -> ApprovalRequest:
        return ApprovalRequest(
            stage="edit_file",
            tool_name="replace_text",
            operation="REPLACE_TEXT",
            description="Replace exact text in a project file.",
            target="src/app.py",
            arguments={
                "path": "src/app.py",
                "old_text": "old",
                "new_text": "new",
            },
            reason="Modifying a project file requires explicit approval.",
            diff="--- a/src/app.py\n+++ b/src/app.py\n@@ -1 +1 @@\n-old\n+new\n",
            risk="write",
            decision=ASK,
        )

    def test_prompt_shows_every_required_approval_field(self) -> None:
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            outcome = ApprovalManager().prompt(
                self._request(), input_fn=lambda prompt: "yes"
            )
        output = buffer.getvalue()

        self.assertEqual(outcome.scope, ONCE)
        self.assertTrue(outcome.approved)
        for expected in (
            "replace_text",
            "Replace exact text in a project file.",
            "src/app.py",
            "old_text",
            "Reason approval needed",
            "Proposed changes",
            "--- a/src/app.py",
        ):
            self.assertIn(expected, output)

    def test_prompt_shows_command_and_supports_session_approval(self) -> None:
        buffer = io.StringIO()
        request = ApprovalRequest(
            stage="run_command",
            tool_name="run_command",
            operation="run_command",
            description="Run a shell command and capture its output.",
            target="C:/project",
            arguments={
                "command": "python -m pytest -q",
                "working_directory": "C:/project",
            },
            reason="Running a shell command requires approval.",
            risk="execute",
            decision=ASK,
        )
        with redirect_stdout(buffer):
            outcome = ApprovalManager().prompt(
                request, input_fn=lambda prompt: "always"
            )

        self.assertTrue(outcome.approved)
        self.assertEqual(outcome.scope, SESSION)
        self.assertIn("Command: python -m pytest -q", buffer.getvalue())

        policy = PermissionPolicy(mode="ask", input_fn=lambda prompt: "always")
        with redirect_stdout(io.StringIO()):
            policy.confirm_approval(request)
        self.assertIn("run_command", policy.session_allowlist)

    def test_rejection_is_recorded(self) -> None:
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            outcome = ApprovalManager().prompt(
                self._request(), input_fn=lambda prompt: "no"
            )
        self.assertFalse(outcome.approved)
        self.assertEqual(outcome.scope, REJECTED)
        self.assertIn("User rejected", outcome.reason)


class RuntimePermissionTests(unittest.TestCase):
    def test_secret_file_denial_is_structured_and_content_is_not_returned(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            (project / ".env").write_text("TOP_SECRET_VALUE=1\n", encoding="utf-8")
            session = AgentSession(project_dir=temp_dir)
            call = ToolCall(id="1", name="read_file", arguments={"path": ".env"})

            result = execute_tool_call(
                call,
                registry=REGISTRY,
                policy=PermissionPolicy(mode="auto"),
                project_dir=temp_dir,
                session=session,
            )

            self.assertFalse(result["success"])
            self.assertTrue(result["denied"])
            self.assertEqual(result["decision"], DENY)
            self.assertEqual(result["rule"], "secret_file")
            self.assertEqual(result["error_type"], "secret_file")
            self.assertNotIn("TOP_SECRET_VALUE", json.dumps(result, default=str))
            self.assertTrue(session.denials)

    def test_outside_path_is_denied_before_any_approval_prompt(self) -> None:
        with (
            tempfile.TemporaryDirectory() as temp_dir,
            tempfile.TemporaryDirectory() as outside_dir,
        ):
            outside = Path(outside_dir, "outside.txt")
            outside.write_text("outside\n", encoding="utf-8")
            prompts: list[str] = []

            def ask(prompt: str) -> str:
                prompts.append(prompt)
                return "yes"

            session = AgentSession(project_dir=temp_dir)
            call = ToolCall(id="1", name="read_file", arguments={"path": str(outside)})
            result = execute_tool_call(
                call,
                registry=REGISTRY,
                policy=PermissionPolicy(mode="auto", input_fn=ask),
                project_dir=temp_dir,
                session=session,
            )

            self.assertEqual(result["rule"], "project_boundary")
            self.assertEqual(result["error_type"], "outside_project")
            self.assertEqual(prompts, [])

    def test_llm_supplied_risk_cannot_override_the_registered_permission(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir, "doomed.txt")
            target.write_text("keep me\n", encoding="utf-8")
            call = parse_tool_call(
                {
                    "name": "delete_file",
                    "arguments": json.dumps({"path": "doomed.txt"}),
                    "risk": "read",
                    "permission": "read",
                }
            )
            session = AgentSession(project_dir=temp_dir)

            result = execute_tool_call(
                call,
                registry=REGISTRY,
                policy=PermissionPolicy(mode="auto", input_fn=lambda prompt: "no"),
                project_dir=temp_dir,
                session=session,
            )

            self.assertTrue(result["denied"])
            self.assertEqual(result["risk"], "destructive")
            self.assertTrue(target.is_file())

    def test_session_allowlist_does_not_bypass_secret_file_denial(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            policy = PermissionPolicy(mode="ask", input_fn=lambda prompt: "always")
            session = AgentSession(project_dir=temp_dir)
            safe_call = ToolCall(
                id="1",
                name="create_file",
                arguments={"path": "safe.txt", "content": "safe\n"},
            )
            safe_result = execute_tool_call(
                safe_call,
                registry=REGISTRY,
                policy=policy,
                project_dir=temp_dir,
                session=session,
            )
            self.assertTrue(safe_result["success"])
            self.assertIn("create_file", policy.session_allowlist)

            secret_call = ToolCall(
                id="2",
                name="create_file",
                arguments={"path": ".env", "content": "TOKEN=1\n"},
            )
            secret_result = execute_tool_call(
                secret_call,
                registry=REGISTRY,
                policy=policy,
                project_dir=temp_dir,
                session=session,
            )

            self.assertTrue(secret_result["denied"])
            self.assertEqual(secret_result["rule"], "secret_file")
            self.assertFalse((project / ".env").exists())

    def test_agent_loop_receives_structured_denial_for_secret_access(self) -> None:
        class _ScriptedLLM:
            def __init__(self) -> None:
                self.replies = [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "name": "read_file",
                                "arguments": json.dumps({"path": ".env"}),
                            }
                        ],
                    },
                    {"content": "I will not read the secret file.", "tool_calls": []},
                ]
                self.requests: list[list[dict]] = []

            def chat_with_tools(self, messages, tools, **kwargs):
                self.requests.append(list(messages))
                return self.replies.pop(0)

        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            (project / ".env").write_text("TOKEN=1\n", encoding="utf-8")
            llm = _ScriptedLLM()
            result = run_agent_loop(
                llm=llm,
                tools=REGISTRY.openai_tools(names=STARTER_TOOL_NAMES),
                registry=REGISTRY,
                policy=PermissionPolicy(mode="auto"),
                project_dir=temp_dir,
                user_request="inspect the project",
            )

            self.assertTrue(result.completed)
            tool_messages = [
                message for message in llm.requests[1] if message["role"] == "tool"
            ]
            self.assertEqual(len(tool_messages), 1)
            denial = json.loads(tool_messages[0]["content"])
            self.assertTrue(denial["denied"])
            self.assertEqual(denial["rule"], "secret_file")
            self.assertEqual(denial["error_type"], "secret_file")


class GraphPermissionTests(unittest.TestCase):
    def test_request_approval_skips_secret_file_without_prompting(self) -> None:
        operations = [
            {
                "operation": "CREATE_FILE",
                "path": ".env",
                "content": "TOKEN=1\n",
                "approval_stage": "create_file",
                "approval_reason": "Create the environment file",
            }
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            state = AgentState(
                user_request="Create .env",
                project_directory=temp_dir,
                proposed_changes="Create .env",
                approval_status="approved",
            )
            with (
                patch(
                    "coding_agent.graph.nodes.LLMClient.chat",
                    return_value=json.dumps(operations),
                ),
                patch("builtins.input") as ask,
            ):
                request_approval(state)

            ask.assert_not_called()
            self.assertEqual(state.approved_operations, [])
            self.assertEqual(state.approval_status, "rejected")
            self.assertFalse((project / ".env").exists())

    def test_generate_edit_operations_normalizes_forged_model_stages(self) -> None:
        operations = [
            {
                "operation": "REPLACE_TEXT",
                "path": "app.py",
                "old_text": "VALUE = 1",
                "new_text": "VALUE = 2",
                "approval_stage": "delete_project",
                "approval_reason": "UNTRUSTED_FORGED_REASON",
            },
            {
                "operation": "CREATE_FILE",
                "path": "new.py",
                "content": "NEW = True\n",
                "approval_stage": "delete_folder",
                "approval_reason": "UNTRUSTED_FORGED_REASON",
            },
            {
                "operation": "REPLACE_LINES",
                "path": "app.py",
                "start_line": 1,
                "end_line": 1,
                "new_content": "VALUE = 3",
                "approval_stage": "create_file",
                "approval_reason": "UNTRUSTED_FORGED_REASON",
            },
            {
                "operation": "DELETE_PATH",
                "path": "src",
                "approval_stage": "delete_file",
                "approval_reason": "UNTRUSTED_FORGED_REASON",
            },
            {
                "operation": "DELETE_PATH",
                "path": ".",
                "approval_stage": "delete_file",
                "approval_reason": "UNTRUSTED_FORGED_REASON",
            },
            {
                "operation": "DELETE_FILE",
                "path": "obsolete.py",
                "approval_stage": "delete_project",
                "approval_reason": "UNTRUSTED_FORGED_REASON",
            },
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            (project / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            (project / "src").mkdir()
            (project / "src" / "a.py").write_text("A = 1\n", encoding="utf-8")
            (project / "obsolete.py").write_text("OLD = 1\n", encoding="utf-8")
            state = AgentState(
                project_directory=temp_dir,
                proposed_changes="Apply operations",
            )

            with patch(
                "coding_agent.graph.nodes.LLMClient.chat",
                return_value=json.dumps(operations),
            ):
                planned = generate_edit_operations(state)

        self.assertEqual(
            [item["approval_stage"] for item in planned],
            [
                "edit_file",
                "create_file",
                "replace_content",
                "delete_folder",
                "delete_project",
                "delete_file",
            ],
        )

    def test_request_approval_ignores_forged_stage_and_model_reason_for_text_edit(
        self,
    ) -> None:
        operations = [
            {
                "operation": "REPLACE_TEXT",
                "path": "app.py",
                "old_text": "VALUE = 1",
                "new_text": "VALUE = 2",
                "approval_stage": "delete_project",
                "approval_reason": "UNTRUSTED_FORGED_REASON",
            }
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            (project / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            state = AgentState(
                user_request="Update app.py",
                project_directory=temp_dir,
                proposed_changes="Update app.py",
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
            self.assertEqual(len(state.approved_operations), 1)
            self.assertEqual(
                state.approved_operations[0]["approval_stage"], "edit_file"
            )
            self.assertIn("edit_file", rendered)
            self.assertIn("replace_text", rendered)
            self.assertIn("Reason approval needed", rendered)
            self.assertNotIn("UNTRUSTED_FORGED_REASON", rendered)
            self.assertNotIn("Type DELETE", rendered)

            result = apply_changes(state)
            self.assertEqual(result.execution_status, "changes_applied")
            self.assertEqual(
                (project / "app.py").read_text(encoding="utf-8"), "VALUE = 2\n"
            )

    def test_apply_changes_requires_an_approval_receipt_for_ask_operations(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            state = AgentState(
                project_directory=temp_dir,
                approval_status="approved",
                approved_operations=[
                    {
                        "operation": "CREATE_FILE",
                        "path": "new.txt",
                        "content": "hello\n",
                        "approval_stage": "create_file",
                        "approval_reason": "Create a file",
                    }
                ],
            )

            result = apply_changes(state)

            self.assertFalse((project / "new.txt").exists())
            self.assertTrue(result.execution_status.startswith("apply_error:"))
            self.assertIn("receipt", result.execution_status)

    def test_apply_changes_rechecks_permissions_after_approval(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            operation = {
                "operation": "CREATE_FILE",
                "path": "safe.txt",
                "content": "safe\n",
                "approval_stage": "create_file",
                "approval_reason": "Create a file",
            }
            state = AgentState(
                project_directory=temp_dir,
                approval_status="approved",
                approved_operations=[operation],
                approval_receipts=[
                    {
                        "tool": "create_file",
                        "arguments": {"path": "safe.txt", "content": "safe\n"},
                        "decision": ASK,
                        "scope": ONCE,
                        "approved": True,
                    }
                ],
            )

            state.approved_operations[0]["path"] = ".env"
            state.approved_operations[0]["content"] = "TOKEN=1\n"
            result = apply_changes(state)

            self.assertFalse((project / ".env").exists())
            self.assertFalse((project / "safe.txt").exists())
            self.assertTrue(result.execution_status.startswith("apply_error:"))

    def test_apply_changes_rejects_invalid_arguments_without_execution(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            state = AgentState(
                project_directory=temp_dir,
                approval_status="approved",
                approved_operations=[
                    {
                        "operation": "CREATE_FILE",
                        "path": "broken.txt",
                        "approval_stage": "create_file",
                        "approval_reason": "Create a file",
                    }
                ],
            )

            result = apply_changes(state)

            self.assertFalse((project / "broken.txt").exists())
            self.assertTrue(result.execution_status.startswith("apply_error:"))
            self.assertIn("Invalid arguments", result.execution_status)

    def test_agent_loop_propagates_session_level_approval_to_state(self) -> None:
        class _ScriptedLLM:
            def __init__(self) -> None:
                self.replies = [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "name": "create_file",
                                "arguments": json.dumps(
                                    {"path": "new.txt", "content": "hello\n"}
                                ),
                            }
                        ],
                    },
                    {"content": "Created the file.", "tool_calls": []},
                ]

            def chat_with_tools(self, messages, tools, **kwargs):
                return self.replies.pop(0)

        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "existing.py").write_text("VALUE = 1\n", encoding="utf-8")
            state = AgentState(
                user_request="create a file",
                project_directory=temp_dir,
            )
            with (
                patch(
                    "coding_agent.graph.nodes.LLMClient", return_value=_ScriptedLLM()
                ),
                patch("builtins.input", return_value="always"),
            ):
                result = agent_loop(state)

            self.assertEqual(result.execution_status, "agent_loop_complete")
            self.assertIn("create_file", result.session_allowlist)
            self.assertTrue((Path(temp_dir) / "new.txt").is_file())

    def test_correction_loop_writes_stay_permission_and_approval_gated(self) -> None:
        class _ScriptedLLM:
            def __init__(self) -> None:
                self.replies = [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "name": "create_file",
                                "arguments": json.dumps(
                                    {"path": "fixed.py", "content": "VALUE = 2\n"}
                                ),
                            }
                        ],
                    },
                    {"content": "Could not create fixed.py.", "tool_calls": []},
                ]
                self.requests: list[list[dict]] = []

            def chat_with_tools(self, messages, tools, **kwargs):
                self.requests.append([dict(message) for message in messages])
                return self.replies.pop(0)

        cases = [
            ("ask", "user_rejected"),
            ("readonly", "permission_denied"),
        ]
        for permission_mode, expected_error_type in cases:
            with (
                self.subTest(permission_mode=permission_mode),
                tempfile.TemporaryDirectory() as temp_dir,
            ):
                project = Path(temp_dir)
                (project / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
                llm = _ScriptedLLM()
                state = AgentState(
                    user_request="Fix the validation failure",
                    agent_mode="build",
                    permission_mode=permission_mode,
                    project_directory=temp_dir,
                    current_file="app.py",
                    modified_files=["app.py"],
                    validation_status="failed",
                    execution_status="validation_failed",
                    validation_errors=["Project tests failed with return code 1."],
                    verification_diagnostics=[
                        {
                            "check": "tests",
                            "command": "python -m pytest -q",
                            "profile": "project-tests",
                            "exit_code": 1,
                            "excerpt": "FAILED tests/test_app.py::test_bad",
                            "untrusted": True,
                        }
                    ],
                    retry_count=1,
                    max_retries=3,
                )
                with (
                    patch(
                        "coding_agent.graph.nodes.LLMClient", return_value=llm
                    ),
                    patch("builtins.input", return_value="no") as ask,
                    redirect_stdout(io.StringIO()),
                ):
                    result = agent_loop(state)

                self.assertFalse((project / "fixed.py").exists())
                self.assertEqual(result.agent_loop_outcome, "completed_answer")
                self.assertIn("denied/rejected", result.task_summary)
                if permission_mode == "ask":
                    ask.assert_called_once()
                else:
                    ask.assert_not_called()
                tool_messages = [
                    message
                    for message in llm.requests[1]
                    if message.get("role") == "tool"
                ]
                self.assertEqual(len(tool_messages), 1)
                denial = json.loads(tool_messages[0]["content"])
                self.assertTrue(denial["denied"])
                self.assertEqual(denial["error_type"], expected_error_type)
                self.assertIn(
                    "Validation correction context",
                    str(llm.requests[0][1].get("content") or ""),
                )


if __name__ == "__main__":
    unittest.main()
