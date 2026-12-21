"""TASK-04 regression tests for the versioned evidence cache and fresh targets."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from coding_agent.graph import nodes
from coding_agent.graph.nodes import generate_edit_operations, propose_solution
from coding_agent.permissions import ASK, PermissionDecision, PermissionPolicy
from coding_agent.runtime import AgentSession, ToolCall, execute_tool_call
from coding_agent.runtime.evidence import CACHEABLE_TOOLS, EvidenceStore
from coding_agent.runtime import tool_executor as tool_executor_module
from coding_agent.state import AgentState
from coding_agent.tools.registry import REGISTRY


def _policy(mode: str = "auto", answer: str = "yes") -> PermissionPolicy:
    return PermissionPolicy(mode=mode, input_fn=lambda prompt: answer)


def _call(name: str, arguments: dict, call_id: str = "1") -> ToolCall:
    return ToolCall(id=call_id, name=name, arguments=arguments)


def _execute(
    call: ToolCall,
    *,
    project_dir: str,
    session: AgentSession,
    policy: PermissionPolicy | None = None,
) -> dict:
    return execute_tool_call(
        call,
        registry=REGISTRY,
        policy=policy or _policy(),
        project_dir=project_dir,
        session=session,
    )


class EvidenceCacheRuntimeTests(unittest.TestCase):
    def test_identical_read_hits_cache_without_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            session = AgentSession(project_dir=temp_dir)
            call = _call("read_file", {"path": "app.py"})

            with patch.object(REGISTRY, "execute", wraps=REGISTRY.execute) as dispatch:
                first = _execute(call, project_dir=temp_dir, session=session)
                second = _execute(call, project_dir=temp_dir, session=session)

            self.assertTrue(first["success"])
            self.assertNotIn("cache_hit", first)
            self.assertTrue(second["success"])
            self.assertEqual(second.get("cache_hit"), True)
            self.assertEqual(second.get("cache_source"), "evidence_store")
            self.assertEqual(second.get("duration_ms"), 0)
            self.assertEqual(first["result"]["content"], second["result"]["content"])
            self.assertEqual(dispatch.call_count, 1)
            self.assertEqual(session.evidence_store.stats()["entries"], 1)

    def test_edit_tools_invalidate_affected_cache(self) -> None:
        cases = {
            "replace_text": (
                "VALUE = 1\n",
                {
                    "path": "app.py",
                    "old_text": "VALUE = 1",
                    "new_text": "VALUE = 2",
                },
                "VALUE = 2",
            ),
            "replace_lines": (
                "VALUE = 1\nOTHER = 0\n",
                {
                    "path": "app.py",
                    "start_line": 1,
                    "end_line": 1,
                    "new_content": "VALUE = 2\n",
                },
                "VALUE = 2",
            ),
            "insert_lines": (
                "VALUE = 1\n",
                {
                    "path": "app.py",
                    "line_number": 2,
                    "content": "INSERTED = 9\n",
                },
                "INSERTED = 9",
            ),
        }
        for tool_name, (initial, arguments, expected) in cases.items():
            with (
                self.subTest(tool=tool_name),
                tempfile.TemporaryDirectory() as temp_dir,
            ):
                Path(temp_dir, "app.py").write_text(initial, encoding="utf-8")
                session = AgentSession(project_dir=temp_dir)
                session.git_inspected = True
                read_call = _call("read_file", {"path": "app.py"})

                first = _execute(read_call, project_dir=temp_dir, session=session)
                self.assertTrue(first["success"])
                self.assertEqual(session.evidence_store.stats()["entries"], 1)

                mutated = _execute(
                    _call(tool_name, arguments),
                    project_dir=temp_dir,
                    session=session,
                )
                self.assertTrue(mutated["success"], mutated)
                self.assertEqual(session.evidence_store.stats()["entries"], 0)

                with patch.object(
                    REGISTRY, "execute", wraps=REGISTRY.execute
                ) as dispatch:
                    refreshed = _execute(
                        read_call, project_dir=temp_dir, session=session
                    )
                self.assertTrue(refreshed["success"])
                self.assertNotIn("cache_hit", refreshed)
                self.assertIn(expected, refreshed["result"]["content"])
                self.assertEqual(dispatch.call_count, 1)

    def test_create_and_delete_invalidate_directory_listing_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            (project / "old.txt").write_text("old\n", encoding="utf-8")
            session = AgentSession(project_dir=temp_dir)
            session.git_inspected = True
            list_call = _call("list_directory", {"path": "."})

            first = _execute(list_call, project_dir=temp_dir, session=session)
            self.assertTrue(first["success"])
            self.assertEqual(session.evidence_store.stats()["entries"], 1)

            created = _execute(
                _call(
                    "create_file",
                    {"path": "new.txt", "content": "new\n"},
                ),
                project_dir=temp_dir,
                session=session,
            )
            self.assertTrue(created["success"], created)
            self.assertEqual(session.evidence_store.stats()["entries"], 0)

            after_create = _execute(list_call, project_dir=temp_dir, session=session)
            self.assertTrue(after_create["success"])
            self.assertNotIn("cache_hit", after_create)
            self.assertIn("new.txt", json.dumps(after_create["result"]))

            from coding_agent.modes import mode_offers_tool as real_mode_offers_tool

            def _delete_offered(mode_name: str, tool_name: str):
                if tool_name == "delete_file":
                    return True, ""
                return real_mode_offers_tool(mode_name, tool_name)

            with patch.object(
                tool_executor_module,
                "mode_offers_tool",
                side_effect=_delete_offered,
            ):
                deleted = _execute(
                    _call("delete_file", {"path": "old.txt"}),
                    project_dir=temp_dir,
                    session=session,
                )
            self.assertTrue(deleted["success"], deleted)
            self.assertEqual(session.evidence_store.stats()["entries"], 0)

            after_delete = _execute(list_call, project_dir=temp_dir, session=session)
            self.assertTrue(after_delete["success"])
            self.assertNotIn("cache_hit", after_delete)
            entries = after_delete["result"]["entries"]
            names = [entry.get("name") for entry in entries]
            self.assertNotIn("old.txt", names)
            self.assertIn("new.txt", names)

    def test_run_command_and_run_tests_invalidate_all_evidence(self) -> None:
        class _CompletedProcess:
            stdout = "ok\n"
            stderr = ""
            returncode = 0

        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            target = project / "app.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")
            session = AgentSession(project_dir=temp_dir)
            read_call = _call("read_file", {"path": "app.py"})

            self.assertTrue(
                _execute(read_call, project_dir=temp_dir, session=session)["success"]
            )
            self.assertEqual(session.evidence_store.stats()["entries"], 1)

            def _command_writes_file(*args, **kwargs):
                target.write_text("VALUE = 2\n", encoding="utf-8")
                return _CompletedProcess()

            with patch(
                "coding_agent.tools.terminal.subprocess.run",
                side_effect=_command_writes_file,
            ):
                command = _execute(
                    _call("run_command", {"command": "echo hi"}),
                    project_dir=temp_dir,
                    session=session,
                )
            self.assertTrue(command["success"], command)
            self.assertEqual(session.evidence_store.stats()["entries"], 0)
            self.assertEqual(session.evidence_store.stats()["generation"], 1)

            with patch.object(REGISTRY, "execute", wraps=REGISTRY.execute) as dispatch:
                refreshed = _execute(read_call, project_dir=temp_dir, session=session)
            self.assertTrue(refreshed["success"])
            self.assertNotIn("cache_hit", refreshed)
            self.assertIn("VALUE = 2", refreshed["result"]["content"])
            self.assertEqual(dispatch.call_count, 1)

            # A successful test run also invalidates all cached evidence.
            envelope = {
                "tool": "run_tests",
                "success": True,
                "result": {"success": True, "tests": []},
                "error": None,
            }
            with patch.object(
                tool_executor_module,
                "_dispatch_with_timeout",
                return_value=envelope,
            ):
                tests = _execute(
                    _call("run_tests", {}),
                    project_dir=temp_dir,
                    session=session,
                )
            self.assertTrue(tests["success"], tests)
            self.assertEqual(session.evidence_store.stats()["entries"], 0)
            self.assertEqual(session.evidence_store.stats()["generation"], 2)

            # A failed command can still modify files, so it also resets cache.
            self.assertTrue(
                _execute(read_call, project_dir=temp_dir, session=session)["success"]
            )
            failed_envelope = {
                "tool": "run_command",
                "success": False,
                "result": None,
                "error": "command failed",
            }
            with patch.object(
                tool_executor_module,
                "_dispatch_with_timeout",
                return_value=failed_envelope,
            ):
                failed = _execute(
                    _call("run_command", {"command": "echo fail"}),
                    project_dir=temp_dir,
                    session=session,
                )
            self.assertFalse(failed["success"])
            self.assertEqual(session.evidence_store.stats()["entries"], 0)
            self.assertEqual(session.evidence_store.stats()["generation"], 3)

    def test_external_change_and_deletion_refresh_or_evict_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir, "app.py")
            target.write_text("VALUE = 1\n", encoding="utf-8")
            session = AgentSession(project_dir=temp_dir)
            read_call = _call("read_file", {"path": "app.py"})

            self.assertTrue(
                _execute(read_call, project_dir=temp_dir, session=session)["success"]
            )
            self.assertEqual(session.evidence_store.stats()["entries"], 1)

            target.write_text("VALUE = 2\n", encoding="utf-8")
            stat = target.stat()
            os.utime(
                target,
                ns=(stat.st_atime_ns, stat.st_mtime_ns + 2_000_000_000),
            )
            with patch.object(REGISTRY, "execute", wraps=REGISTRY.execute) as dispatch:
                refreshed = _execute(read_call, project_dir=temp_dir, session=session)
            self.assertTrue(refreshed["success"])
            self.assertNotIn("cache_hit", refreshed)
            self.assertIn("VALUE = 2", refreshed["result"]["content"])
            self.assertEqual(dispatch.call_count, 1)

            target.unlink()
            with patch.object(REGISTRY, "execute", wraps=REGISTRY.execute) as dispatch:
                missing = _execute(read_call, project_dir=temp_dir, session=session)
                missing_again = _execute(
                    read_call, project_dir=temp_dir, session=session
                )
            self.assertFalse(missing["success"])
            self.assertFalse(missing_again["success"])
            self.assertNotIn("cache_hit", missing_again)
            self.assertEqual(dispatch.call_count, 2)

    def test_secret_and_denied_results_are_not_cached_or_served(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            (project / ".env").write_text("TOP_SECRET_VALUE=1\n", encoding="utf-8")
            session = AgentSession(project_dir=temp_dir)
            secret_call = _call("read_file", {"path": ".env"})

            with patch.object(REGISTRY, "execute", wraps=REGISTRY.execute) as dispatch:
                denied = _execute(secret_call, project_dir=temp_dir, session=session)
                denied_again = _execute(
                    secret_call, project_dir=temp_dir, session=session
                )
            self.assertTrue(denied.get("denied"))
            self.assertTrue(denied_again.get("denied"))
            self.assertEqual(denied.get("rule"), "secret_file")
            self.assertNotIn("TOP_SECRET_VALUE", json.dumps(denied, default=str))
            self.assertNotIn("TOP_SECRET_VALUE", json.dumps(denied_again, default=str))
            dispatch.assert_not_called()
            self.assertEqual(session.evidence_store.stats()["entries"], 0)

            # Even when a separate secret policy allows the read, secret content
            # is never stored or reused after the policy denies it again.
            allowed = _execute(
                secret_call,
                project_dir=temp_dir,
                session=session,
                policy=PermissionPolicy(mode="auto", secret_file_policy="allow"),
            )
            self.assertTrue(allowed["success"])
            self.assertEqual(session.evidence_store.stats()["entries"], 0)
            denied_after_allow = _execute(
                secret_call, project_dir=temp_dir, session=session
            )
            self.assertTrue(denied_after_allow.get("denied"))
            self.assertNotIn(
                "TOP_SECRET_VALUE",
                json.dumps(denied_after_allow, default=str),
            )

    def test_ask_approval_is_evaluated_before_cache_lookup(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            session = AgentSession(project_dir=temp_dir)
            read_call = _call("read_file", {"path": "app.py"})

            first = _execute(read_call, project_dir=temp_dir, session=session)
            self.assertTrue(first["success"])
            self.assertEqual(session.evidence_store.stats()["entries"], 1)

            policy = _policy("auto", "no")
            ask_decision = PermissionDecision(
                decision=ASK,
                reason="Explicit approval required for cached read.",
                rule="approval_required",
                tool="read_file",
                risk="read",
                target="app.py",
            )
            with (
                patch.object(policy, "evaluate", return_value=ask_decision) as evaluate,
                patch.object(REGISTRY, "execute", wraps=REGISTRY.execute) as dispatch,
            ):
                result = _execute(
                    read_call,
                    project_dir=temp_dir,
                    session=session,
                    policy=policy,
                )
            evaluate.assert_called_once()
            dispatch.assert_not_called()
            self.assertTrue(result.get("denied"))
            self.assertFalse(result.get("cache_hit"))
            self.assertNotIn("VALUE = 1", json.dumps(result, default=str))

    def test_cache_is_bounded_with_lru_eviction(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            for name in ("a.py", "b.py", "c.py"):
                Path(temp_dir, name).write_text(f"{name} = 1\n", encoding="utf-8")
            store = EvidenceStore(max_entries=2, max_entry_chars=2000)

            def _result(name: str) -> dict:
                return {
                    "tool": "read_file",
                    "success": True,
                    "result": {"path": name, "content": f"{name} = 1\n"},
                    "error": None,
                }

            for name in ("a.py", "b.py"):
                store.store("read_file", {"path": name}, temp_dir, _result(name))
            self.assertEqual(store.stats()["entries"], 2)

            hit = store.lookup("read_file", {"path": "a.py"}, temp_dir)
            self.assertIsNotNone(hit)
            self.assertTrue(hit["cache_hit"])
            hit["result"]["content"] = "MUTATED"
            still_cached = store.lookup("read_file", {"path": "a.py"}, temp_dir)
            self.assertEqual(still_cached["result"]["content"], "a.py = 1\n")

            store.store("read_file", {"path": "c.py"}, temp_dir, _result("c.py"))
            self.assertEqual(store.stats()["entries"], 2)
            self.assertIsNone(store.lookup("read_file", {"path": "b.py"}, temp_dir))
            self.assertIsNotNone(store.lookup("read_file", {"path": "a.py"}, temp_dir))
            self.assertIsNotNone(store.lookup("read_file", {"path": "c.py"}, temp_dir))

            small = EvidenceStore(max_entries=2, max_entry_chars=100)
            small.store(
                "read_file",
                {"path": "a.py"},
                temp_dir,
                {
                    "tool": "read_file",
                    "success": True,
                    "result": {"content": "x" * 500},
                    "error": None,
                },
            )
            small.store(
                "read_file",
                {"path": "b.py"},
                temp_dir,
                {"tool": "read_file", "success": False, "result": None},
            )
            self.assertEqual(small.stats()["entries"], 0)

    def test_path_invalidation_is_scoped_to_affected_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            for name in ("a.py", "b.py"):
                Path(temp_dir, name).write_text(f"{name} = 1\n", encoding="utf-8")
            session = AgentSession(project_dir=temp_dir)
            a_call = _call("read_file", {"path": "a.py"})
            b_call = _call("read_file", {"path": "b.py"})
            list_call = _call("list_directory", {"path": "."})
            for call in (a_call, b_call, list_call):
                self.assertTrue(
                    _execute(call, project_dir=temp_dir, session=session)["success"]
                )
            self.assertEqual(session.evidence_store.stats()["entries"], 3)

            # Deleting a path invalidates that file's cached evidence and any
            # cached directory listing that contained it, leaving siblings.
            session.evidence_store.invalidate_path("a.py", temp_dir)
            store = session.evidence_store
            self.assertIsNone(store.lookup("read_file", {"path": "a.py"}, temp_dir))
            self.assertIsNotNone(store.lookup("read_file", {"path": "b.py"}, temp_dir))
            self.assertIsNone(store.lookup("list_directory", {"path": "."}, temp_dir))

    def test_allowlist_excludes_session_content_and_side_effect_tools(self) -> None:
        for excluded in (
            "validate_syntax",
            "run_command",
            "run_tests",
            "create_file",
            "replace_text",
            "delete_file",
            "tavily_search",
        ):
            self.assertNotIn(excluded, CACHEABLE_TOOLS)
        self.assertIn("read_file", CACHEABLE_TOOLS)

    def test_cache_hit_events_do_not_leak_file_content(self) -> None:
        sentinel = "SENSITIVE_BODY_SENTINEL_7c1f"
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "app.py").write_text(
                f"VALUE = '{sentinel}'\n", encoding="utf-8"
            )
            session = AgentSession(project_dir=temp_dir)
            call = _call("read_file", {"path": "app.py"})

            with (
                patch.object(tool_executor_module, "emit_event") as emit_event,
                patch.object(tool_executor_module, "emit_debug") as emit_debug,
            ):
                _execute(call, project_dir=temp_dir, session=session)
                hit = _execute(call, project_dir=temp_dir, session=session)

            self.assertTrue(hit.get("cache_hit"))
            event_dump = json.dumps(
                {
                    "events": [
                        [list(args), kwargs]
                        for args, kwargs in emit_event.call_args_list
                    ],
                    "debug": [
                        [list(args), kwargs]
                        for args, kwargs in emit_debug.call_args_list
                    ],
                    "stats": session.evidence_store.stats(),
                },
                default=str,
            )
            self.assertNotIn(sentinel, event_dump)
            hit_events = [
                call_args.kwargs
                for call_args in emit_event.call_args_list
                if call_args.args
                and call_args.args[0] == "tool_result"
                and call_args.kwargs.get("cache_hit")
            ]
            self.assertEqual(len(hit_events), 1)
            self.assertEqual(hit_events[0].get("rule"), "cache_hit")
            cache_events = [
                call_args.kwargs
                for call_args in emit_event.call_args_list
                if call_args.args and call_args.args[0] == "evidence_cache"
            ]
            self.assertEqual(
                [event.get("outcome") for event in cache_events],
                ["miss", "hit"],
            )
            self.assertTrue(
                all(set(event) <= {"tool", "outcome", "step"} for event in cache_events)
            )

    def test_concurrent_reads_share_store_without_corruption(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            names = [f"file_{index}.py" for index in range(8)]
            for index, name in enumerate(names):
                Path(temp_dir, name).write_text(f"VALUE = {index}\n", encoding="utf-8")
            session = AgentSession(project_dir=temp_dir)

            def _read(path: str) -> dict:
                return _execute(
                    _call("read_file", {"path": path}),
                    project_dir=temp_dir,
                    session=session,
                )

            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(_read, names))
            self.assertTrue(all(result["success"] for result in results))
            self.assertEqual(session.evidence_store.stats()["entries"], len(names))
            for path in names:
                cached = _execute(
                    _call("read_file", {"path": path}),
                    project_dir=temp_dir,
                    session=session,
                )
                self.assertTrue(cached.get("cache_hit"))


class _CaptureLLM:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.messages: list[dict[str, str]] | None = None

    def chat(self, messages, **kwargs):
        self.messages = messages
        return self.reply


def _prompt_from(fake: _CaptureLLM) -> str:
    assert fake.messages is not None
    return "\n".join(str(message.get("content") or "") for message in fake.messages)


class EvidenceFreshnessGraphTests(unittest.TestCase):
    def test_proposal_and_operations_use_fresh_target_after_edit_retry(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir, "app.py")
            target.write_text("VALUE = 1\n", encoding="utf-8")
            state = AgentState(
                user_request="Fix the failing parser",
                agent_mode="build",
                project_directory=temp_dir,
                current_file="app.py",
                dependency_info={
                    "target_file": "app.py",
                    "input_category": "request",
                },
                relevant_code_snippets=["VALUE = 1\n"],
                validation_errors=["Verification failed after edit"],
                verification_steps=[
                    {"name": "syntax", "status": "failed", "detail": "boom"}
                ],
                retry_count=1,
                execution_status="validation_failed",
            )

            session = AgentSession(project_dir=temp_dir)
            session.git_inspected = True
            mutation = _execute(
                _call(
                    "replace_text",
                    {
                        "path": "app.py",
                        "old_text": "VALUE = 1",
                        "new_text": "VALUE = 2",
                    },
                ),
                project_dir=temp_dir,
                session=session,
            )
            self.assertTrue(mutation["success"], mutation)
            self.assertEqual(target.read_text(encoding="utf-8"), "VALUE = 2\n")

            fake_proposal = _CaptureLLM("Proposed correction.")
            with (
                patch.object(nodes, "LLMClient", return_value=fake_proposal),
                patch.object(nodes, "emit_event"),
                redirect_stdout(io.StringIO()),
            ):
                result = propose_solution(state)
            proposal_prompt = _prompt_from(fake_proposal)
            self.assertIn("VALUE = 2", proposal_prompt)
            self.assertNotIn("VALUE = 1", proposal_prompt)
            self.assertIn("refreshed from disk", proposal_prompt)
            self.assertEqual(result.proposal_outcome, "proposed")

            operations = [
                {
                    "operation": "REPLACE_TEXT",
                    "path": "app.py",
                    "old_text": "VALUE = 2",
                    "new_text": "VALUE = 3",
                    "approval_stage": "edit_file",
                    "approval_reason": "Correct the named defect",
                }
            ]
            fake_operations = _CaptureLLM(json.dumps(operations))
            with (
                patch.object(nodes, "LLMClient", return_value=fake_operations),
                patch.object(nodes, "emit_event"),
            ):
                planned = generate_edit_operations(state)
            operations_prompt = _prompt_from(fake_operations)
            self.assertIn("VALUE = 2", operations_prompt)
            self.assertNotIn("VALUE = 1", operations_prompt)
            self.assertIn("refreshed from disk", operations_prompt)
            self.assertEqual(len(planned), 1)

    def test_unreadable_target_is_explicitly_marked_stale(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            state = AgentState(
                user_request="Fix the target",
                agent_mode="build",
                project_directory=temp_dir,
                current_file="missing.py",
                dependency_info={
                    "target_file": "missing.py",
                    "input_category": "request",
                },
                relevant_code_snippets=["OLD_SNIPPET = 1\n"],
            )

            fake_proposal = _CaptureLLM("Proposed correction.")
            with (
                patch.object(nodes, "LLMClient", return_value=fake_proposal),
                patch.object(nodes, "emit_event"),
                redirect_stdout(io.StringIO()),
            ):
                propose_solution(state)
            proposal_prompt = _prompt_from(fake_proposal)
            self.assertIn("OLD_SNIPPET = 1", proposal_prompt)
            self.assertIn("may be stale", proposal_prompt)

            fake_operations = _CaptureLLM("[]")
            with (
                patch.object(nodes, "LLMClient", return_value=fake_operations),
                patch.object(nodes, "emit_event"),
            ):
                generate_edit_operations(state)
            operations_prompt = _prompt_from(fake_operations)
            self.assertIn("OLD_SNIPPET = 1", operations_prompt)
            self.assertIn("may be stale", operations_prompt)


if __name__ == "__main__":
    unittest.main()
