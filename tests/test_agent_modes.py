"""Phase 6 tests for agent modes and runtime-enforced capability limits."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from coding_agent.cli import create_initial_state
from coding_agent.graph import nodes
from coding_agent.graph.edges import (
    route_after_agent_loop,
    route_after_apply,
    route_after_approval,
    route_after_propose,
)
from coding_agent.modes import (
    AGENT_MODES,
    BUILD,
    EXPLORE,
    PLAN,
    REVIEW,
    filter_tools_for_mode,
    get_mode,
    mode_allows_tool,
    mode_allows_writes,
    mode_offers_tool,
    mode_system_prompt,
    mode_tool_names,
    normalize_mode,
)
from coding_agent.permissions import (
    ALLOW,
    ASK,
    DENY,
    PermissionEngine,
    PermissionPolicy,
)
from coding_agent.runtime import (
    AgentSession,
    ToolCall,
    execute_tool_call,
    run_agent_loop,
)
from coding_agent.state import AgentState
from coding_agent.tools.registry import REGISTRY, STARTER_TOOL_NAMES


class _ScriptedLLM:
    """Minimal LLM stand-in for runtime and graph tests."""

    def __init__(
        self,
        replies: list[dict] | None = None,
        *,
        chat_reply: str = "Plan: edit app.py.",
    ) -> None:
        self.replies = list(replies or [])
        self.chat_reply = chat_reply
        self.requests: list[list[dict]] = []
        self.tools: list[dict] | None = None
        self.chat_calls = 0

    def chat_with_tools(self, messages, tools, **kwargs):
        self.requests.append(list(messages))
        self.tools = tools
        return self.replies.pop(0)

    def chat(self, messages, **kwargs):
        self.chat_calls += 1
        return self.chat_reply


def _names(definitions: list[dict]) -> list[str]:
    return [definition["function"]["name"] for definition in definitions]


class AgentModeDefinitionTests(unittest.TestCase):
    def test_modes_and_normalization(self) -> None:
        self.assertEqual(AGENT_MODES, ("build", "plan", "explore", "review"))
        for mode in AGENT_MODES:
            self.assertEqual(normalize_mode(mode.upper()), mode)
            self.assertEqual(get_mode(mode).name, mode)
            self.assertTrue(mode_system_prompt(mode))
        self.assertEqual(normalize_mode("unknown-mode"), BUILD)
        self.assertEqual(normalize_mode(None), BUILD)
        self.assertTrue(mode_allows_writes(BUILD))
        for mode in (PLAN, EXPLORE, REVIEW):
            self.assertFalse(mode_allows_writes(mode))

    def test_build_offers_metadata_derived_tool_surface(self) -> None:
        self.assertEqual(mode_tool_names(BUILD), STARTER_TOOL_NAMES)
        all_tools = REGISTRY.openai_tools()
        filtered = filter_tools_for_mode(all_tools, BUILD)
        self.assertEqual(_names(filtered), list(mode_tool_names(BUILD)))
        offered = set(mode_tool_names(BUILD))
        for name in (
            "find_files",
            "get_file_metadata",
            "read_file_lines",
            "search_in_file",
            "detect_language",
            "validate_syntax",
            "check_python_syntax",
            "check_source_syntax",
            "replace_lines",
            "insert_lines",
            "replace_text",
            "create_file",
        ):
            self.assertIn(name, offered)
        for name in (
            "preview_delete",
            "delete_file",
            "delete_directory",
            "delete_path",
            "git_restore",
            "tavily_search",
        ):
            self.assertNotIn(name, offered)

    def test_mode_surfaces_share_one_metadata_policy_source(self) -> None:
        for mode_name in AGENT_MODES:
            mode = get_mode(mode_name)
            offered = mode_tool_names(mode_name)
            self.assertEqual(offered, mode.offered_tools)
            self.assertEqual(len(offered), len(set(offered)))
            self.assertIsNotNone(mode.allowed_tools)
            self.assertTrue(set(offered) <= set(mode.allowed_tools or ()))
            offered_set = set(offered)
            for spec in REGISTRY.all():
                if spec.name in offered_set:
                    allowed, reason = mode_allows_tool(
                        mode_name,
                        spec.name,
                        permission=spec.permission,
                        arguments={
                            "path": "app.py",
                            "command": "git status",
                        },
                        command_is_safe=True,
                    )
                    self.assertTrue(allowed, f"{mode_name}:{spec.name}: {reason}")
                    self.assertTrue(mode_offers_tool(mode_name, spec.name)[0])
                else:
                    allowed, reason = mode_offers_tool(mode_name, spec.name)
                    self.assertFalse(allowed, f"{mode_name}:{spec.name}")
                    self.assertIn("not offered", reason)

        self.assertEqual(
            set(get_mode(BUILD).allowed_tools or ()),
            set(REGISTRY.names()),
        )
        for mode_name in (PLAN, EXPLORE, REVIEW):
            self.assertEqual(
                set(get_mode(mode_name).allowed_tools or ()),
                set(mode_tool_names(mode_name)),
            )

    def test_non_build_modes_exclude_write_and_delete_tools(self) -> None:
        forbidden_read_only = {
            "create_file",
            "replace_text",
            "replace_lines",
            "insert_lines",
            "delete_file",
            "delete_directory",
            "delete_path",
        }
        for mode in (PLAN, EXPLORE, REVIEW):
            offered = set(mode_tool_names(mode))
            self.assertFalse(offered & forbidden_read_only, mode)
            for name in offered & {"read_file", "search_project", "list_directory"}:
                self.assertEqual(REGISTRY.get(name).permission, "read")

        self.assertIn("read_file", mode_tool_names(PLAN))
        self.assertIn("get_project_structure", mode_tool_names(PLAN))
        self.assertIn("read_file_lines", mode_tool_names(PLAN))
        self.assertIn("search_in_file", mode_tool_names(PLAN))
        self.assertIn("validate_syntax", mode_tool_names(PLAN))
        self.assertNotIn("get_file_diff", mode_tool_names(EXPLORE))
        self.assertNotIn("run_tests", mode_tool_names(PLAN))
        self.assertNotIn("run_command", mode_tool_names(PLAN))
        self.assertNotIn("run_tests", mode_tool_names(EXPLORE))
        self.assertNotIn("run_command", mode_tool_names(EXPLORE))
        self.assertIn("run_tests", mode_tool_names(REVIEW))
        self.assertIn("run_command", mode_tool_names(REVIEW))
        self.assertIn("get_file_diff", mode_tool_names(REVIEW))

        for mode in AGENT_MODES:
            offered = set(mode_tool_names(mode))
            self.assertFalse(
                offered
                & {
                    "preview_delete",
                    "delete_file",
                    "delete_directory",
                    "delete_path",
                    "git_restore",
                    "tavily_search",
                },
                mode,
            )

    def test_filter_tools_for_mode_restricts_model_tool_definitions(self) -> None:
        all_tools = REGISTRY.openai_tools()
        for mode in (PLAN, EXPLORE, REVIEW):
            filtered = filter_tools_for_mode(all_tools, mode)
            offered = set(mode_tool_names(mode))
            self.assertEqual(set(_names(filtered)), offered)
            self.assertNotIn("create_file", _names(filtered))
            self.assertNotIn("delete_file", _names(filtered))
        self.assertIn("create_file", _names(all_tools))


class AgentModePermissionTests(unittest.TestCase):
    def test_plan_mode_denies_writes_and_execution_even_with_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            policy = PermissionPolicy(
                mode="auto",
                agent_mode=PLAN,
                session_allowlist={"create_file", "delete_file", "run_command"},
                tool_overrides={
                    "create_file": "allow",
                    "delete_file": "allow",
                    "run_command": "allow",
                },
                saved_rules={"create_file": "allow", "run_tests": "allow"},
            )

            for tool, permission, arguments in (
                ("create_file", "write", {"path": "a.py", "content": "x = 1\n"}),
                (
                    "replace_text",
                    "write",
                    {"path": "a.py", "old_text": "x", "new_text": "y"},
                ),
                ("delete_file", "destructive", {"path": "a.py"}),
                ("run_command", "execute", {"command": "echo hello"}),
                ("run_tests", "execute", {}),
                ("tavily_search", "read", {"query": "docs"}),
            ):
                decision = policy.evaluate(
                    tool,
                    permission,
                    arguments,
                    project_dir=temp_dir,
                )
                self.assertEqual(decision.decision, DENY, tool)
                self.assertEqual(decision.rule, "agent_mode", tool)

            read = policy.evaluate(
                "read_file", "read", {"path": "a.py"}, project_dir=temp_dir
            )
            self.assertEqual(read.decision, ALLOW)

    def test_explore_mode_is_strictly_read_only(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            policy = PermissionPolicy(mode="auto", agent_mode=EXPLORE)
            self.assertEqual(
                policy.evaluate(
                    "read_file", "read", {"path": "a.py"}, project_dir=temp_dir
                ).decision,
                ALLOW,
            )
            for tool, permission, arguments in (
                ("replace_lines", "write", {"path": "a.py"}),
                ("delete_path", "destructive", {"path": "old"}),
                ("run_command", "execute", {"command": "git status"}),
                ("run_tests", "execute", {}),
            ):
                decision = policy.evaluate(
                    tool, permission, arguments, project_dir=temp_dir
                )
                self.assertEqual(decision.decision, DENY, tool)
                self.assertEqual(decision.rule, "agent_mode", tool)

    def test_review_mode_allows_checks_and_git_inspection_but_no_writes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            policy = PermissionPolicy(mode="auto", agent_mode=REVIEW)

            for command in ("git diff", "git status", "git log -3", "pytest -q"):
                decision = policy.evaluate(
                    "run_command",
                    "execute",
                    {"command": command},
                    project_dir=temp_dir,
                )
                self.assertEqual(decision.decision, ALLOW, command)
                self.assertNotEqual(decision.rule, "agent_mode", command)

            tests = policy.evaluate("run_tests", "execute", {}, project_dir=temp_dir)
            self.assertEqual(tests.decision, ALLOW)
            diff = policy.evaluate(
                "get_file_diff",
                "read",
                {"path": "a.py", "proposed_content": "x = 2\n"},
                project_dir=temp_dir,
            )
            self.assertEqual(diff.decision, ALLOW)

            unsafe = policy.evaluate(
                "run_command",
                "execute",
                {"command": "echo hello"},
                project_dir=temp_dir,
            )
            self.assertEqual(unsafe.decision, DENY)
            self.assertEqual(unsafe.rule, "agent_mode")

            dangerous = policy.evaluate(
                "run_command",
                "execute",
                {"command": "rm -rf /"},
                project_dir=temp_dir,
            )
            self.assertEqual(dangerous.decision, DENY)

            for tool, permission, arguments in (
                ("create_file", "write", {"path": "new.py", "content": "x = 1\n"}),
                ("replace_text", "write", {"path": "a.py"}),
                ("delete_file", "destructive", {"path": "a.py"}),
            ):
                decision = policy.evaluate(
                    tool, permission, arguments, project_dir=temp_dir
                )
                self.assertEqual(decision.decision, DENY, tool)
                self.assertEqual(decision.rule, "agent_mode", tool)

    def test_review_mode_cannot_bypass_safe_command_rule_with_overrides(self) -> None:
        policy = PermissionPolicy(
            mode="auto",
            agent_mode=REVIEW,
            session_allowlist={"run_command"},
            tool_overrides={"run_command": "allow"},
        )
        unsafe = policy.evaluate(
            "run_command", "execute", {"command": "echo hello"}, project_dir="."
        )
        self.assertEqual(unsafe.decision, DENY)
        self.assertEqual(unsafe.rule, "agent_mode")
        safe = policy.evaluate(
            "run_command", "execute", {"command": "git diff"}, project_dir="."
        )
        self.assertEqual(safe.decision, ALLOW)

    def test_review_mode_still_respects_readonly_permission_mode(self) -> None:
        policy = PermissionPolicy(mode="readonly", agent_mode=REVIEW)
        decision = policy.evaluate(
            "run_command", "execute", {"command": "git diff"}, project_dir="."
        )
        self.assertEqual(decision.decision, DENY)
        self.assertEqual(decision.rule, "readonly_mode")

    def test_build_mode_preserves_permission_policy_behavior(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            policy = PermissionPolicy(mode="auto", agent_mode=BUILD)
            write = policy.evaluate(
                "create_file",
                "write",
                {"path": "new.py", "content": "x = 1\n"},
                project_dir=temp_dir,
            )
            self.assertEqual(write.decision, ALLOW)
            delete = policy.evaluate(
                "delete_file",
                "destructive",
                {"path": "new.py"},
                project_dir=temp_dir,
            )
            self.assertEqual(delete.decision, ASK)
            for name in ("delete_path", "delete_directory", "git_restore"):
                destructive = policy.evaluate(
                    name,
                    "destructive",
                    {"path": "new.py"},
                    project_dir=temp_dir,
                )
                self.assertEqual(destructive.decision, ASK, name)

            readonly = PermissionPolicy(mode="readonly", agent_mode=BUILD)
            denied = readonly.evaluate(
                "create_file",
                "write",
                {"path": "new.py", "content": "x = 1\n"},
                project_dir=temp_dir,
            )
            self.assertEqual(denied.decision, DENY)
            self.assertEqual(denied.rule, "readonly_mode")

    def test_unknown_agent_mode_normalizes_to_build_in_engine_and_policy(self) -> None:
        engine = PermissionEngine(mode="auto", agent_mode="not-a-mode")
        self.assertEqual(engine.agent_mode, BUILD)
        self.assertEqual(
            engine.classify(
                "create_file",
                "write",
                {"path": "a.py", "content": "x = 1\n"},
                project_dir=".",
            ),
            ALLOW,
        )
        policy = PermissionPolicy(mode="auto", agent_mode="not-a-mode")
        self.assertEqual(policy.agent_mode, BUILD)
        self.assertEqual(
            policy.evaluate(
                "create_file",
                "write",
                {"path": "a.py", "content": "x = 1\n"},
                project_dir=".",
            ).decision,
            ALLOW,
        )


class AgentModeRuntimeTests(unittest.TestCase):
    def _call(
        self,
        name: str,
        arguments: dict,
        *,
        policy: PermissionPolicy,
        session: AgentSession,
        project_dir: str,
    ) -> dict:
        return execute_tool_call(
            ToolCall(id="call-1", name=name, arguments=arguments),
            registry=REGISTRY,
            policy=policy,
            project_dir=project_dir,
            session=session,
        )

    def test_runtime_denies_writes_in_plan_mode_before_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            policy = PermissionPolicy(
                mode="auto",
                agent_mode=PLAN,
                tool_overrides={"create_file": "allow"},
            )
            session = AgentSession(project_dir=temp_dir, agent_mode=PLAN)
            denied = self._call(
                "create_file",
                {"path": "blocked.py", "content": "x = 1\n"},
                policy=policy,
                session=session,
                project_dir=temp_dir,
            )
            self.assertTrue(denied["denied"])
            self.assertEqual(denied["rule"], "agent_mode")
            self.assertEqual(denied["error_type"], "mode_restricted")
            self.assertFalse(Path(temp_dir, "blocked.py").exists())
            self.assertTrue(session.denials)

            Path(temp_dir, "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            read = self._call(
                "read_file",
                {"path": "app.py"},
                policy=policy,
                session=session,
                project_dir=temp_dir,
            )
            self.assertTrue(read["success"])
            self.assertIn("VALUE = 1", read["result"]["content"])

    def test_runtime_denies_command_execution_in_plan_and_explore(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            for mode in (PLAN, EXPLORE):
                policy = PermissionPolicy(mode="auto", agent_mode=mode)
                session = AgentSession(project_dir=temp_dir, agent_mode=mode)
                for name, arguments in (
                    ("run_command", {"command": "echo hello"}),
                    ("run_command", {"command": "git status"}),
                    ("run_tests", {}),
                ):
                    denied = self._call(
                        name,
                        arguments,
                        policy=policy,
                        session=session,
                        project_dir=temp_dir,
                    )
                    self.assertTrue(denied["denied"], (mode, name))
                    self.assertEqual(denied["rule"], "agent_mode")
                    self.assertEqual(denied["error_type"], "mode_restricted")

    def test_runtime_review_denies_unrestricted_shell_but_allows_safe_checks(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            policy = PermissionPolicy(mode="auto", agent_mode=REVIEW)
            session = AgentSession(project_dir=temp_dir, agent_mode=REVIEW)

            unsafe = self._call(
                "run_command",
                {"command": "echo hello"},
                policy=policy,
                session=session,
                project_dir=temp_dir,
            )
            self.assertTrue(unsafe["denied"])
            self.assertEqual(unsafe["rule"], "agent_mode")

            write = self._call(
                "create_file",
                {"path": "blocked.py", "content": "x = 1\n"},
                policy=policy,
                session=session,
                project_dir=temp_dir,
            )
            self.assertTrue(write["denied"])
            self.assertEqual(write["error_type"], "mode_restricted")
            self.assertFalse(Path(temp_dir, "blocked.py").exists())

            safe = self._call(
                "run_command",
                {"command": "git status"},
                policy=policy,
                session=session,
                project_dir=temp_dir,
            )
            self.assertFalse(safe.get("denied", False))
            self.assertNotEqual(safe.get("rule"), "agent_mode")

    def test_runtime_enforces_session_mode_as_defense_in_depth(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            session = AgentSession(project_dir=temp_dir, agent_mode=PLAN)
            denied = self._call(
                "create_file",
                {"path": "blocked.py", "content": "x = 1\n"},
                policy=PermissionPolicy(mode="auto", agent_mode=BUILD),
                session=session,
                project_dir=temp_dir,
            )
            self.assertTrue(denied["denied"])
            self.assertEqual(denied["rule"], "agent_mode")
            self.assertFalse(Path(temp_dir, "blocked.py").exists())

            policy = PermissionPolicy(mode="auto", agent_mode=EXPLORE)
            denied_by_policy = self._call(
                "create_file",
                {"path": "blocked.py", "content": "x = 1\n"},
                policy=policy,
                session=AgentSession(project_dir=temp_dir),
                project_dir=temp_dir,
            )
            self.assertTrue(denied_by_policy["denied"])
            self.assertFalse(Path(temp_dir, "blocked.py").exists())

    def test_runtime_rejects_every_unoffered_registered_tool_before_schema(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            for mode_name in AGENT_MODES:
                policy = PermissionPolicy(mode="auto", agent_mode=mode_name)
                session = AgentSession(project_dir=temp_dir, agent_mode=mode_name)
                offered = set(mode_tool_names(mode_name))
                with patch.object(REGISTRY, "execute") as execute:
                    for spec in REGISTRY.all():
                        if spec.name in offered:
                            continue
                        denied = self._call(
                            spec.name,
                            {},
                            policy=policy,
                            session=session,
                            project_dir=temp_dir,
                        )
                        self.assertFalse(denied["success"], spec.name)
                        self.assertTrue(denied["denied"], spec.name)
                        self.assertEqual(denied["rule"], "agent_mode", spec.name)
                        self.assertEqual(
                            denied["error_type"], "mode_restricted", spec.name
                        )
                        self.assertIn("not offered", denied["error"], spec.name)
                        self.assertEqual(denied["tool"], spec.name)
                    execute.assert_not_called()
                self.assertTrue(session.denials, mode_name)
                self.assertTrue(
                    all(
                        "denied by agent mode" in entry
                        for entry in session.denials
                    ),
                    session.denials,
                )

    def test_unoffered_destructive_and_opt_in_tools_cannot_bypass_mode(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir, "app.py")
            target.write_text("VALUE = 1\n", encoding="utf-8")
            prompts: list[str] = []

            for name, arguments in (
                ("delete_file", {"path": "app.py"}),
                ("git_restore", {"path": "app.py"}),
                ("tavily_search", {"query": "python docs"}),
            ):
                policy = PermissionPolicy(
                    mode="auto",
                    agent_mode=BUILD,
                    input_fn=lambda prompt: prompts.append(prompt) or "yes",
                    tool_overrides={name: "allow"},
                    session_allowlist={name},
                )
                session = AgentSession(project_dir=temp_dir, agent_mode=BUILD)
                denied = self._call(
                    name,
                    arguments,
                    policy=policy,
                    session=session,
                    project_dir=temp_dir,
                )
                self.assertTrue(denied["denied"], name)
                self.assertEqual(denied["rule"], "agent_mode", name)
                self.assertEqual(denied["error_type"], "mode_restricted", name)
                self.assertEqual(prompts, [], name)
                self.assertEqual(session.modified_files, [], name)
                self.assertEqual(session.deleted_paths, [], name)
                self.assertTrue(target.is_file(), name)
                self.assertEqual(target.read_text(encoding="utf-8"), "VALUE = 1\n")

    def test_build_runtime_uses_line_search_validation_and_edit_tools(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir, "app.py")
            target.write_text(
                "def add(a, b):\n    return a + b\n", encoding="utf-8"
            )
            policy = PermissionPolicy(mode="auto", agent_mode=BUILD)
            session = AgentSession(project_dir=temp_dir, agent_mode=BUILD)

            read_calls = (
                ("find_files", {"path": ".", "pattern": "*.py"}),
                ("get_file_metadata", {"path": "app.py"}),
                ("read_file_lines", {"path": "app.py", "start_line": 1, "end_line": 1}),
                ("search_in_file", {"path": "app.py", "query": "return"}),
                ("detect_language", {"path": "app.py"}),
                (
                    "validate_syntax",
                    {"path": "app.py", "content": "def ok():\n    return 1\n"},
                ),
                ("check_python_syntax", {"path": "app.py"}),
                ("check_source_syntax", {"path": "app.py"}),
            )
            results: dict[str, dict] = {}
            for name, arguments in read_calls:
                result = self._call(
                    name,
                    arguments,
                    policy=policy,
                    session=session,
                    project_dir=temp_dir,
                )
                self.assertTrue(result["success"], (name, result))
                results[name] = result["result"]

            self.assertTrue(
                any(str(path).endswith("app.py") for path in results["find_files"]["files"])
            )
            self.assertEqual(results["get_file_metadata"]["name"], "app.py")
            self.assertEqual(results["read_file_lines"]["lines"], ["1:def add(a, b):"])
            self.assertEqual(results["search_in_file"]["matches"][0]["line_number"], 2)
            self.assertEqual(results["detect_language"]["language"], "python")
            self.assertTrue(results["validate_syntax"]["valid"])
            self.assertTrue(results["check_python_syntax"]["valid"])
            self.assertTrue(results["check_source_syntax"]["valid"])

            replaced = self._call(
                "replace_lines",
                {
                    "path": "app.py",
                    "start_line": 2,
                    "end_line": 2,
                    "new_content": "    return a * b\n",
                },
                policy=policy,
                session=session,
                project_dir=temp_dir,
            )
            self.assertTrue(replaced["success"], replaced)
            self.assertIn(
                "return a * b", target.read_text(encoding="utf-8")
            )

            inserted = self._call(
                "insert_lines",
                {
                    "path": "app.py",
                    "line_number": 1,
                    "content": "# helper\n",
                },
                policy=policy,
                session=session,
                project_dir=temp_dir,
            )
            self.assertTrue(inserted["success"], inserted)
            self.assertEqual(
                target.read_text(encoding="utf-8"),
                "# helper\ndef add(a, b):\n    return a * b\n",
            )

    def test_agent_loop_filters_tools_and_syncs_mode(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            llm = _ScriptedLLM(
                [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "name": "create_file",
                                "arguments": json.dumps(
                                    {"path": "blocked.py", "content": "x = 1\n"}
                                ),
                            }
                        ],
                    },
                    {"content": "Done exploring.", "tool_calls": []},
                ]
            )
            policy = PermissionPolicy(mode="auto", agent_mode=BUILD)
            session = AgentSession(project_dir=temp_dir)
            result = run_agent_loop(
                llm=llm,
                tools=REGISTRY.openai_tools(names=STARTER_TOOL_NAMES),
                registry=REGISTRY,
                policy=policy,
                project_dir=temp_dir,
                user_request="explore app.py",
                agent_mode=EXPLORE,
                session=session,
            )
            self.assertEqual(result.agent_mode, EXPLORE)
            self.assertEqual(policy.agent_mode, EXPLORE)
            self.assertEqual(session.agent_mode, EXPLORE)
            self.assertEqual(llm.tools, filter_tools_for_mode(llm.tools, EXPLORE))
            offered = set(_names(llm.tools))
            self.assertIn("read_file", offered)
            self.assertNotIn("create_file", offered)
            self.assertNotIn("run_command", offered)
            system_message = llm.requests[0][0]["content"]
            self.assertIn("Agent mode: explore", system_message)
            tool_messages = [
                message for message in llm.requests[1] if message["role"] == "tool"
            ]
            denial = json.loads(tool_messages[0]["content"])
            self.assertTrue(denial["denied"])
            self.assertEqual(denial["rule"], "agent_mode")
            self.assertEqual(denial["error_type"], "mode_restricted")
            self.assertFalse(Path(temp_dir, "blocked.py").exists())

    def test_build_agent_loop_remains_default(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            llm = _ScriptedLLM([{"content": "Summary.", "tool_calls": []}])
            policy = PermissionPolicy(mode="auto")
            result = run_agent_loop(
                llm=llm,
                tools=REGISTRY.openai_tools(names=STARTER_TOOL_NAMES),
                registry=REGISTRY,
                policy=policy,
                project_dir=temp_dir,
                user_request="inspect",
            )
            self.assertEqual(result.agent_mode, BUILD)
            self.assertEqual(policy.agent_mode, BUILD)
            self.assertEqual(_names(llm.tools), list(STARTER_TOOL_NAMES))
            self.assertIn("Agent mode: build", llm.requests[0][0]["content"])


class AgentModeGraphTests(unittest.TestCase):
    def test_cli_initial_state_uses_configured_mode(self) -> None:
        with patch("coding_agent.cli.AGENT_MODE", "review"):
            self.assertEqual(create_initial_state()["agent_mode"], REVIEW)
        with patch("coding_agent.cli.AGENT_MODE", "not-valid"):
            self.assertEqual(create_initial_state()["agent_mode"], BUILD)

    def test_user_mode_override_wins_over_configured_mode(self) -> None:
        from coding_agent.ui import prompts

        old_mode = prompts.get_mode()
        old_override = prompts.has_mode_override()
        self.addCleanup(lambda: prompts.set_mode(old_mode, override=old_override))

        prompts.set_mode(EXPLORE)
        with patch("coding_agent.cli.AGENT_MODE", "review"):
            self.assertEqual(create_initial_state()["agent_mode"], EXPLORE)

    def test_user_input_skips_approval_prompt_in_non_build_modes(self) -> None:
        for mode in (PLAN, EXPLORE, REVIEW):
            state = AgentState(agent_mode=mode)
            with patch("builtins.input", side_effect=["fix app.py"]) as ask:
                result = nodes.user_input(state)
            ask.assert_called_once()
            self.assertEqual(result.approval_status, "not_required")
            self.assertEqual(result.execution_status, "running")
            self.assertEqual(result.user_request, "fix app.py")
            self.assertIn(mode, result.task_summary.lower())

    def test_edges_route_non_build_modes_around_modification_nodes(self) -> None:
        for mode in (PLAN, EXPLORE, REVIEW):
            state = AgentState(
                agent_mode=mode,
                execution_status="solution_proposed",
                agent_loop_outcome="completed",
                proposal_outcome="proposed",
                apply_outcome="applied",
                approval_status="approved",
                modified_files=["src/a.py"],
            )
            self.assertEqual(route_after_agent_loop(state), "propose_solution")
            self.assertEqual(route_after_propose(state), "final_report")
            self.assertEqual(route_after_approval(state), "final_report")
            self.assertEqual(route_after_apply(state), "final_report")

        build = AgentState(
            agent_mode=BUILD,
            execution_status="solution_proposed",
            agent_loop_outcome="completed",
            proposal_outcome="proposed",
            apply_outcome="applied",
            approval_status="approved",
            modified_files=["src/a.py"],
        )
        self.assertEqual(route_after_agent_loop(build), "validate_changes")
        self.assertEqual(route_after_propose(build), "request_approval")
        self.assertEqual(route_after_approval(build), "apply_changes")
        self.assertEqual(route_after_apply(build), "validate_changes")

    def test_generate_edit_operations_refuses_non_build_modes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            state = AgentState(
                agent_mode=PLAN,
                project_directory=temp_dir,
                proposed_changes="Create new.py",
            )
            with patch("coding_agent.graph.nodes.LLMClient") as llm:
                operations = nodes.generate_edit_operations(state)
            llm.assert_not_called()
            self.assertEqual(operations, [])
            self.assertEqual(state.operation_status, "blocked_by_mode")

    def test_request_approval_and_apply_changes_refuse_non_build_modes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            state = AgentState(
                agent_mode=PLAN,
                project_directory=temp_dir,
                proposed_changes="Create blocked.py",
                approval_status="pending",
            )
            with (
                patch("coding_agent.graph.nodes.LLMClient") as llm,
                patch("builtins.input") as ask,
            ):
                nodes.request_approval(state)
            llm.assert_not_called()
            ask.assert_not_called()
            self.assertEqual(state.approval_status, "not_required")
            self.assertEqual(state.planned_operations, [])
            self.assertEqual(state.approved_operations, [])
            self.assertEqual(state.execution_status, "plan_mode_read_only")

            state.approval_status = "approved"
            state.approved_operations = [
                {
                    "operation": "CREATE_FILE",
                    "path": "blocked.py",
                    "content": "x = 1\n",
                    "approval_stage": "create_file",
                    "approval_reason": "test",
                }
            ]
            nodes.apply_changes(state)
            self.assertFalse(Path(temp_dir, "blocked.py").exists())
            self.assertEqual(state.execution_status, "plan_mode_read_only")

    def test_prepare_next_task_preserves_agent_mode(self) -> None:
        state = AgentState(
            agent_mode=REVIEW,
            user_request="first",
            pending_tasks=["second"],
            approval_status="not_required",
        )
        result = nodes.prepare_next_task(state)
        self.assertEqual(result.agent_mode, REVIEW)
        self.assertEqual(result.user_request, "second")

    def test_final_report_shows_mode_and_mode_output(self) -> None:
        state = AgentState(
            agent_mode=PLAN,
            proposed_changes="PLAN OUTPUT: edit app.py",
            approval_status="not_required",
        )
        stream = io.StringIO()
        with (
            patch("coding_agent.graph.nodes.emit_event") as emit,
            redirect_stdout(stream),
        ):
            result = nodes.final_report(state)
        output = stream.getvalue()
        self.assertEqual(result.agent_mode, PLAN)
        self.assertIn("Agent mode: plan", output)
        self.assertIn("PLAN OUTPUT: edit app.py", output)
        emit.assert_called_once()

    def test_full_graph_plan_mode_never_writes_or_prompts_for_approval(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            llm = _ScriptedLLM(
                [
                    {
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "name": "create_file",
                                "arguments": json.dumps(
                                    {"path": "planned.py", "content": "x = 1\n"}
                                ),
                            }
                        ],
                    },
                    {"content": "Explored app.py.", "tool_calls": []},
                ],
                chat_reply="Plan: keep VALUE = 1 and add a helper.",
            )
            initial = create_initial_state()
            initial["agent_mode"] = PLAN
            with (
                patch("builtins.input", side_effect=[str(target)]) as ask,
                patch("coding_agent.graph.nodes.LLMClient", return_value=llm),
                patch("coding_agent.graph.nodes.emit_event"),
                patch("coding_agent.graph.nodes.reset_events"),
            ):
                result = nodes_graph_invoke(initial)

            ask.assert_called_once()
            self.assertEqual(result["agent_mode"], PLAN)
            self.assertEqual(result["approval_status"], "not_required")
            self.assertEqual(result["modified_files"], [])
            self.assertEqual(result["agent_loop_outcome"], "completed_answer")
            self.assertEqual(result["agent_findings"], "Explored app.py.")
            self.assertIsNone(result.get("proposed_changes"))
            self.assertFalse((Path(temp_dir) / "planned.py").exists())
            self.assertEqual(llm.chat_calls, 0)


def nodes_graph_invoke(initial_state: dict) -> dict:
    """Invoke the compiled graph with an isolated checkpointer thread."""
    from coding_agent.graph.builder import graph

    result = graph.invoke(
        initial_state,
        config={"configurable": {"thread_id": "test-agent-mode-plan"}},
    )
    if isinstance(result, dict):
        return result
    return result.model_dump()


if __name__ == "__main__":
    unittest.main()
