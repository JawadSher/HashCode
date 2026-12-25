"""Presentation boundary tests: interface purity and legacy delegation.

These tests never touch a real terminal: the legacy adapter is exercised
with the module's Rich console redirected to an ``io.StringIO`` buffer
(the same technique as ``tests/test_ui.py``), input hooks are covered via
``ApprovalManager``'s injected ``input_fn`` and patched ``prompt_input``,
and a fake presentation verifies the interface is usable without any
terminal library.
"""

from __future__ import annotations

import ast
import io
import tempfile
import unittest
from contextlib import nullcontext, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from coding_agent.permissions.approval import (
    ONCE,
    REJECTED,
    SESSION,
    ApprovalManager,
    ApprovalRequest,
)
from coding_agent.presentation import (
    ComposerInputRequest,
    ComposerInputResult,
    DeletionConfirmationRequest,
    DeletionConfirmationResult,
    OperationApprovalRequest,
    OperationApprovalResult,
    Presentation,
    RequestBroker,
    RequestBrokerClosedError,
    RequestCancelledError,
    RequestTimeoutError,
    RunApprovalRequest,
    RunApprovalResult,
    UndoConfirmationRequest,
    UndoConfirmationResult,
    get_presenter,
    reset_presenter,
    set_presenter,
)
from coding_agent.presentation.base import default_presenter_factory
from coding_agent.state import AgentState

SRC = Path(__file__).resolve().parents[1] / "src" / "coding_agent" / "presentation"


def capture(func, *args, **kwargs) -> str:
    """Run ``func`` with stdout captured (Rich console writes to stdout)."""
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        func(*args, **kwargs)
    return buffer.getvalue()


class InterfacePurityTests(unittest.TestCase):
    """The interface module must not import Rich or prompt_toolkit."""

    def test_base_module_imports_no_terminal_libraries(self) -> None:
        tree = ast.parse((SRC / "base.py").read_text(encoding="utf-8"))
        modules: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    modules.add(node.module)
        banned = {
            name
            for name in modules
            if name == "rich"
            or name.startswith("rich.")
            or name == "prompt_toolkit"
            or name.startswith("prompt_toolkit.")
        }
        self.assertEqual(banned, set())

    def test_package_init_imports_no_terminal_libraries(self) -> None:
        tree = ast.parse((SRC / "__init__.py").read_text(encoding="utf-8"))
        modules: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    modules.add(node.module)
        banned = {
            name
            for name in modules
            if name == "rich"
            or name.startswith("rich.")
            or name == "prompt_toolkit"
            or name.startswith("prompt_toolkit.")
        }
        self.assertEqual(banned, set())

    def test_importing_interface_module_does_not_load_rich(self) -> None:
        # The parent ``coding_agent`` package __init__ eagerly builds the
        # LangGraph app (which imports Rich through the graph nodes), so
        # purity of the interface is proven by loading ``base.py`` directly
        # in a fresh interpreter, bypassing the parent package init.
        import subprocess
        import sys

        code = (
            "import sys, importlib.util; "
            f"spec = importlib.util.spec_from_file_location('base', r'{SRC / 'base.py'}'); "
            "module = importlib.util.module_from_spec(spec); "
            "spec.loader.exec_module(module); "
            "assert 'rich' not in sys.modules, 'rich loaded'; "
            "assert 'prompt_toolkit' not in sys.modules, 'prompt_toolkit loaded'"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_package_init_defers_legacy_import(self) -> None:
        # The package re-export of the adapter must be lazy so importing
        # coding_agent.presentation does not itself import the adapter.
        import ast

        tree = ast.parse((SRC / "__init__.py").read_text(encoding="utf-8"))
        top_level_imports = [
            node
            for node in tree.body
            if isinstance(node, (ast.Import, ast.ImportFrom))
        ]
        for node in top_level_imports:
            if isinstance(node, ast.ImportFrom):
                self.assertFalse(
                    node.module == "legacy" and node.level == 1,
                    "legacy adapter must be imported lazily via __getattr__",
                )

    def test_legacy_adapter_satisfies_protocol(self) -> None:
        from coding_agent.presentation.legacy import LegacyRichPresentation

        self.assertIsInstance(LegacyRichPresentation(), Presentation)

    def test_graph_nodes_use_presentation_not_direct_rich_rendering(self) -> None:
        nodes_path = Path(__file__).resolve().parents[1] / "src" / "coding_agent" / "graph" / "nodes.py"
        source = nodes_path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        banned_imports = {
            "rich",
            "prompt_toolkit",
            "ui.components",
            "ui.console",
            "ui.activity",
            "ui.markdown",
        }
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            for module in modules:
                self.assertFalse(
                    module == "rich"
                    or module.startswith("rich.")
                    or module == "prompt_toolkit"
                    or module.startswith("prompt_toolkit.")
                    or module in banned_imports,
                    f"graph node imports direct rendering module {module!r}",
                )
        for banned_call in (
            "console.print(",
            "console.clear(",
            "style_markdown(",
            "from rich",
            "import rich",
        ):
            self.assertNotIn(banned_call, source)


class ContextAccessorTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_presenter()

    def tearDown(self) -> None:
        reset_presenter()

    def test_default_presenter_is_legacy_adapter(self) -> None:
        from coding_agent.presentation.legacy import LegacyRichPresentation

        self.assertIsInstance(get_presenter(), LegacyRichPresentation)
        self.assertIsInstance(default_presenter_factory(), LegacyRichPresentation)

    def test_set_and_reset_presenter(self) -> None:
        from coding_agent.presentation.legacy import LegacyRichPresentation

        fake = FakePresentation()
        set_presenter(fake)
        self.assertIs(get_presenter(), fake)
        reset_presenter()
        self.assertIsInstance(get_presenter(), LegacyRichPresentation)

    def test_presenter_is_per_context(self) -> None:
        import threading

        fake = FakePresentation()
        set_presenter(fake)
        seen: list[object] = []

        def worker() -> None:
            seen.append(get_presenter())

        thread = threading.Thread(target=worker)
        thread.start()
        thread.join()
        # A new thread context does not inherit the explicit presenter.
        self.assertIsNot(seen[0], fake)


class LegacyDelegationTests(unittest.TestCase):
    """Adapter output must equal direct coding_agent.ui function output."""

    def setUp(self) -> None:
        from coding_agent.presentation.legacy import LegacyRichPresentation

        self.presenter = LegacyRichPresentation()

    def test_rendering_delegation_matches_direct_calls(self) -> None:
        from coding_agent.ui.components import (
            render_command_palette,
            render_error,
            render_response,
            render_task_summary,
            render_tool_activity,
            render_user_message,
            render_verification,
            status,
        )

        state = AgentState()
        entries = [
            {"group": "reads", "label": "read file", "target": "a.py", "status": "completed"},
            {"group": "commands", "label": "run command", "target": "ls", "status": "failed"},
        ]
        palette = [
            {"name": "/help", "shortcut": "", "description": "help", "group": "General"},
            {"name": "/exit", "shortcut": "", "description": "leave", "group": "Session"},
        ]
        cases = [
            (lambda: self.presenter.render_user_message("hello world"),
             lambda: render_user_message("hello world")),
            (lambda: self.presenter.render_response("Some **markdown** response", heading="Agent response"),
             lambda: render_response("Some **markdown** response", heading="Agent response")),
            (lambda: self.presenter.render_error("kaboom"),
             lambda: render_error("kaboom")),
            (lambda: self.presenter.status("Compiling", "running"),
             lambda: status("Compiling", "running")),
            (lambda: self.presenter.render_verification(state),
             lambda: render_verification(state)),
            (lambda: self.presenter.render_task_summary(state),
             lambda: render_task_summary(state)),
            (lambda: self.presenter.render_tool_activity(entries),
             lambda: render_tool_activity(list(entries))),
            (lambda: self.presenter.render_command_palette(palette, query="he"),
             lambda: render_command_palette([dict(e) for e in palette], query="he")),
        ]
        for adapter_call, direct_call in cases:
            with self.subTest(adapter_call=adapter_call):
                self.assertEqual(capture(adapter_call), capture(direct_call))

    def test_header_and_markdown_and_command_output_delegation(self) -> None:
        from coding_agent.ui.components import render_header

        self.assertEqual(
            capture(self.presenter.render_header, "D:/HashCode", "build"),
            capture(render_header, "D:/HashCode", "build"),
        )
        self.assertEqual(
            capture(self.presenter.render_header, "D:/HashCode", "plan", centered=True),
            capture(render_header, "D:/HashCode", "plan", centered=True),
        )

        markdown_out = capture(self.presenter.render_markdown, "# Title\n\nBody")
        self.assertIn("Title", markdown_out)
        self.assertIn("Body", markdown_out)

        command_out = capture(self.presenter.command_output, "Agent mode set to build.")
        self.assertIn("Agent mode set to build.", command_out)
        command_styled = capture(
            self.presenter.command_output, "Goodbye.", style="muted"
        )
        self.assertIn("Goodbye.", command_styled)

    def test_clear_and_conversation_frame_delegate(self) -> None:
        from coding_agent.ui.components import begin_conversation
        from coding_agent.ui.console import console

        # begin_conversation only clears after a centered header started the
        # welcome screen; both paths must stay identical through the adapter.
        self.assertEqual(
            capture(self.presenter.begin_conversation),
            capture(begin_conversation),
        )
        with patch.object(console, "clear") as clear_mock:
            self.presenter.begin_conversation()
            clear_mock.assert_not_called()

        with patch.object(console, "clear") as clear_mock:
            self.presenter.clear()
            clear_mock.assert_called_once()

    def test_final_report_delegates_to_response_and_summary(self) -> None:
        from coding_agent.ui.components import render_response, render_task_summary

        state = AgentState(execution_status="completed")
        adapter_out = capture(
            self.presenter.render_final_report,
            "All done.",
            state,
            heading="Build response",
        )
        direct_out = capture(
            lambda: (
                render_response("All done.", heading="Build response"),
                render_task_summary(state),
            )
        )
        self.assertEqual(adapter_out, direct_out)

    def test_section_and_marked_line_delegation(self) -> None:
        from coding_agent.ui.components import symbol
        from coding_agent.ui.console import console

        self.assertEqual(
            capture(self.presenter.render_section, "File operations"),
            capture(
                lambda: console.print(
                    f"\n{symbol('mark')} File operations", style="primary"
                )
            ),
        )
        self.assertEqual(
            capture(self.presenter.render_section, "Next task  ·  more", style="muted"),
            capture(
                lambda: console.print(
                    f"\n{symbol('mark')} Next task  ·  more", style="muted"
                )
            ),
        )
        self.assertEqual(
            capture(
                self.presenter.render_marked_line,
                "error",
                "stage  ·  unsupported operation 'X'  (skipped)",
                indent="  ",
                leading_newline=True,
            ),
            capture(
                lambda: console.print(
                    f"\n  {symbol('error')} stage  ·  unsupported operation 'X'  (skipped)"
                )
            ),
        )
        self.assertEqual(
            capture(
                self.presenter.render_marked_line,
                "success",
                "stage  ·  allowed by permission policy (allow)",
                style="success",
                indent="  ",
                leading_newline=True,
            ),
            capture(
                lambda: console.print(
                    f"\n  {symbol('success')} stage  ·  allowed by permission policy (allow)",
                    style="success",
                )
            ),
        )

    def test_activity_and_theme_helpers_delegate(self) -> None:
        from coding_agent.ui.console import console
        from coding_agent.ui.theme import THEMES

        sentinel = object()
        with (
            patch("coding_agent.ui.activity.activity", return_value=sentinel) as activity_mock,
            patch("coding_agent.ui.activity.reset_thinking") as reset_mock,
            patch("coding_agent.ui.activity.toggle_tool_activity", return_value=True) as toggle_mock,
        ):
            self.assertIs(self.presenter.activity("Investigating", "loop"), sentinel)
            activity_mock.assert_called_once_with("Investigating", "loop")
            self.presenter.reset_activity()
            reset_mock.assert_called_once_with()
            self.assertTrue(self.presenter.toggle_tool_activity("/activity"))
            toggle_mock.assert_called_once_with("/activity")
        name = next(iter(THEMES))
        with patch.object(console, "push_theme") as push_mock:
            self.presenter.apply_theme(name)
        push_mock.assert_called_once()
        args, kwargs = push_mock.call_args
        self.assertEqual(len(args), 1)
        self.assertIs(kwargs["inherit"], False)

    def test_streaming_non_visible_path_ignores_chunks_like_current_fallback(self) -> None:
        # Non-visible streaming wraps ui.activity and must not raise or
        # print when a terminal is not available.
        with self.presenter.streaming("Working title") as display:
            display.append("chunk")
            display.update(label="Receiving response", detail="Working title")
        # Visible streaming on a non-terminal console matches the original
        # branch: no spinner/live display is started and chunks are dropped.
        with patch("coding_agent.ui.activity.activity") as activity_mock:
            with self.presenter.streaming("Visible title", visible=True) as display:
                display.append("chunk")
            activity_mock.assert_not_called()

    def test_request_input_delegates_to_prompt_input(self) -> None:
        from coding_agent.ui import prompts

        with (
            patch.object(prompts, "prompt_input", return_value="hello") as prompt_mock,
            redirect_stdout(io.StringIO()),
        ):
            result = self.presenter.request_input("\n", kind="approval")
        prompt_mock.assert_called_once_with("\n", kind="approval")
        self.assertEqual(result, "hello")

    def test_request_approval_delegates_to_approval_manager(self) -> None:
        request = ApprovalRequest(
            stage="edit_file",
            tool_name="replace_text",
            operation="Modify file",
            target="src/app.py",
            reason="A write needs approval.",
            arguments={"path": "src/app.py"},
        )
        with redirect_stdout(io.StringIO()) as output:
            outcome = self.presenter.request_approval(
                request, input_fn=lambda _prompt: "yes"
            )
        self.assertTrue(outcome.approved)
        self.assertIn("Permission required", output.getvalue())

    def test_request_approval_rejection_path(self) -> None:
        request = ApprovalRequest(stage="delete_file", tool_name="delete_path")
        with redirect_stdout(io.StringIO()) as output:
            outcome = self.presenter.request_approval(
                request, input_fn=lambda _prompt: "no"
            )
        self.assertFalse(outcome.approved)
        self.assertIn("Permission required", output.getvalue())


class GraphRecordingPresenterTests(unittest.TestCase):
    """Graph nodes route visible output and streaming through the presenter."""

    def setUp(self) -> None:
        reset_presenter()
        self.fake = FakePresentation()
        set_presenter(self.fake)

    def tearDown(self) -> None:
        reset_presenter()

    def test_chat_with_events_routes_visible_stream_chunks(self) -> None:
        from coding_agent.graph import nodes

        class FakeLLM:
            def __init__(self) -> None:
                self.calls: list[tuple] = []

            def stream_chat(self, messages, *, log_section, on_content):
                self.calls.append(("stream_chat", messages, log_section))
                on_content("Hello ")
                on_content("world")
                return "Hello world"

        llm = FakeLLM()
        with patch.object(nodes, "emit_event"):
            response = nodes._chat_with_events(
                llm,
                [{"role": "user", "content": "hi"}],
                node="direct_response",
                log_section="LLM Response",
                stream_visible=True,
            )
        self.assertEqual(response, "Hello world")
        self.assertEqual(llm.calls[0][0], "stream_chat")
        self.assertIn(("streaming", "Response", True), self.fake.calls)
        self.assertIn(("__enter__",), self.fake.calls)
        self.assertIn(("append", "Hello "), self.fake.calls)
        self.assertIn(("append", "world"), self.fake.calls)
        self.assertIn(("__exit__", (None, None, None)), self.fake.calls)

    def test_chat_with_events_non_visible_updates_activity_and_streams(self) -> None:
        from coding_agent.graph import nodes

        class FakeLLM:
            def stream_chat(self, messages, *, log_section, on_content):
                on_content("hidden chunk")
                return "final"

        with patch.object(nodes, "emit_event"):
            response = nodes._chat_with_events(
                FakeLLM(),
                [],
                node="agent_loop",
                log_section="LLM Agent Loop",
                stream_visible=False,
            )
        self.assertEqual(response, "final")
        self.assertIn(("streaming", "Agent Loop", False), self.fake.calls)
        self.assertIn(("append", "hidden chunk"), self.fake.calls)
        self.assertIn(
            ("update", "Receiving response", "Agent Loop"), self.fake.calls
        )

    def test_chat_with_events_falls_back_to_chat_without_stream_chat(self) -> None:
        from coding_agent.graph import nodes

        class FakeLLM:
            def chat(self, messages, *, log_section):
                return "non-streamed"

        with patch.object(nodes, "emit_event"):
            response = nodes._chat_with_events(
                FakeLLM(),
                [],
                node="direct_response",
                log_section="LLM Response",
                stream_visible=True,
            )
        self.assertEqual(response, "non-streamed")
        self.assertIn(("streaming", "Response", False), self.fake.calls)

    def test_final_report_conversation_reply_and_error_use_presenter(self) -> None:
        from coding_agent.graph import nodes

        with patch.object(nodes, "emit_event"):
            nodes.final_report(
                AgentState(
                    request_intent="conversation",
                    direct_response="Hello there!",
                    execution_status="completed",
                )
            )
            nodes.final_report(
                AgentState(
                    request_intent="conversation",
                    direct_response="",
                    execution_status="conversation_failed: provider unavailable",
                )
            )
        self.assertIn(("render_response", "Hello there!", ""), self.fake.calls)
        self.assertIn(
            ("render_error", "provider unavailable"), self.fake.calls
        )
        self.assertNotIn("render_task_summary", [c[0] for c in self.fake.calls])

    def test_final_report_project_findings_and_summary_use_presenter(self) -> None:
        from coding_agent.graph import nodes

        state = AgentState(
            agent_mode="plan",
            agent_findings="Investigated the parser and found the issue.",
            execution_status="agent_loop_complete",
            validation_status="passed",
        )
        with patch.object(nodes, "emit_event"):
            nodes.final_report(state)
        self.assertIn(
            (
                "render_response",
                "Investigated the parser and found the issue.",
                "Plan response",
            ),
            self.fake.calls,
        )
        self.assertIn(("render_task_summary", state), self.fake.calls)

    def test_validate_changes_verification_output_uses_presenter(self) -> None:
        import tempfile

        from coding_agent.graph import nodes
        from coding_agent.verification import VerificationReport

        report = VerificationReport(
            steps=[
                {"name": "syntax", "status": "passed", "detail": ""},
                {"name": "tests", "status": "failed", "detail": ""},
                {"name": "lint", "status": "skipped", "detail": ""},
            ],
            diff="diff",
            diff_files=2,
            errors=[],
            tests_executed=True,
            tests_status="failed",
            lint_status="skipped",
            lint_results="",
            test_results="tests failed",
            tests_scope="project",
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            state = AgentState(project_directory=temp_dir)
            with (
                patch.object(nodes, "verify_changes", return_value=report),
                patch.object(nodes, "emit_event"),
            ):
                nodes.validate_changes(state)
        outputs = [c for c in self.fake.calls if c[0] == "command_output"]
        texts = [c[1] for c in outputs]
        self.assertIn(("status", "Verifying changed files", "running"), self.fake.calls)
        self.assertTrue(any("Verification: 1 passed, 1 failed, 1 skipped" in t for t in texts))
        self.assertTrue(any("Tests: failed (executed)" in t for t in texts))
        self.assertTrue(any("Lint/format: skipped" in t for t in texts))
        self.assertTrue(any("Diff: generated for 2 file(s)" in t for t in texts))

    def test_agent_loop_activity_and_tool_activity_use_presenter(self) -> None:
        from types import SimpleNamespace

        from coding_agent.graph import nodes
        from coding_agent.runtime.agent_loop import AgentLoopStatus

        entries = [
            {
                "group": "reads",
                "label": "read file",
                "target": "app.py",
                "status": "completed",
            }
        ]
        result = SimpleNamespace(
            steps=1,
            tool_activity=entries,
            context_compactions=0,
            context_tokens=0,
            change_journal=None,
            change_summary=[],
            inspected_files=[],
            modified_files=[],
            deleted_paths=[],
            findings="",
            session_allowlist=[],
            denials=[],
            status=AgentLoopStatus.COMPLETE,
            outcome="",
            error="",
            tool_calls=1,
        )
        state = AgentState(agent_mode="explore")
        with (
            patch.object(nodes, "LLMClient", return_value=object()),
            patch.object(nodes, "run_agent_loop", return_value=result),
            patch.object(nodes, "emit_event"),
        ):
            nodes.agent_loop(state)
        self.assertIn(("activity", "Investigating", "agent loop"), self.fake.calls)
        self.assertIn(("render_tool_activity", entries), self.fake.calls)

    def test_user_input_commands_use_presenter_clear_and_command_output(self) -> None:
        from coding_agent.graph import nodes

        state = AgentState()
        with patch.object(
            nodes, "prompt_input", side_effect=["/clear", "/exit"]
        ):
            result = nodes.user_input(state)
        self.assertEqual(result.execution_status, "exited")
        self.assertIn(("position_composer",), self.fake.calls)
        self.assertIn(("clear",), self.fake.calls)
        self.assertIn(("command_output", "Goodbye.", "muted"), self.fake.calls)

    def test_user_input_task_routes_reset_activity_and_messages(self) -> None:
        from coding_agent.graph import nodes

        state = AgentState()
        with (
            patch.object(nodes, "prompt_input", return_value="fix app.py"),
            patch.object(nodes, "reset_events"),
            patch.object(nodes, "emit_event"),
        ):
            result = nodes.user_input(state)
        self.assertEqual(result.user_request, "fix app.py")
        self.assertIn(("reset_activity",), self.fake.calls)
        self.assertIn(("begin_conversation",), self.fake.calls)
        self.assertIn(("render_user_message", "fix app.py"), self.fake.calls)


class CliRecordingPresenterTests(unittest.TestCase):
    """Interactive CLI chrome and session notices use the presenter."""

    def setUp(self) -> None:
        reset_presenter()
        self.fake = FakePresentation()
        set_presenter(self.fake)

    def tearDown(self) -> None:
        reset_presenter()

    def test_cli_header_and_loop_use_presenter_without_stdout(self) -> None:
        from types import SimpleNamespace

        from coding_agent import cli

        class FakeGraph:
            def get_state(self, config):
                return SimpleNamespace(next=(), values={})

            def invoke(self, state, config=None):
                return SimpleNamespace(execution_status="exited")

        with (
            patch.object(cli, "PERSIST_SESSIONS", False),
            patch.object(cli, "graph", FakeGraph()),
            patch.object(cli, "set_session_id"),
            redirect_stdout(io.StringIO()) as output,
        ):
            code = cli._run_interactive_agent()
        self.assertEqual(code, 0)
        self.assertEqual(output.getvalue(), "")
        headers = [c for c in self.fake.calls if c[0] == "render_header"]
        self.assertEqual(len(headers), 1)
        self.assertEqual(headers[0][1], str(Path.cwd()))
        self.assertTrue(headers[0][3])

    def test_cli_persistent_session_notices_use_presenter(self) -> None:
        from types import SimpleNamespace

        from coding_agent import cli

        for existing, expected in (
            (True, "Resuming session demo-session."),
            (False, "Session demo-session"),
        ):
            with self.subTest(existing=existing):
                reset_presenter()
                fake = FakePresentation()
                set_presenter(fake)

                class FakeGraph:
                    def get_state(self, config):
                        return SimpleNamespace(next=(), values={})

                    def invoke(self, state, config=None):
                        return SimpleNamespace(execution_status="exited")

                class FakeSaver:
                    def has_thread(self, session_id):
                        return existing

                with (
                    patch.object(cli, "PERSIST_SESSIONS", True),
                    patch.object(cli, "session_checkpoint_path", return_value=Path("unused")),
                    patch.object(cli, "build_checkpoint_saver", return_value=FakeSaver()),
                    patch.object(cli, "build_graph", return_value=FakeGraph()),
                    patch.object(cli, "set_session_id"),
                    patch.object(cli, "emit_event"),
                    redirect_stdout(io.StringIO()) as output,
                ):
                    code = cli._run_interactive_agent(session_id="demo-session")
                self.assertEqual(code, 0)
                self.assertEqual(output.getvalue(), "")
                notices = [
                    c for c in fake.calls
                    if c[0] == "command_output" and expected in c[1]
                ]
                self.assertTrue(notices)
                self.assertEqual(notices[0][2], "muted")


class FakePresentationTests(unittest.TestCase):
    """A fake presenter implements the interface without terminal libs."""

    def test_fake_presenter_satisfies_protocol(self) -> None:
        self.assertIsInstance(FakePresentation(), Presentation)

    def test_runtime_can_use_fake_presenter_for_offline_assertions(self) -> None:
        fake = FakePresentation()
        set_presenter(fake)
        try:
            get_presenter().status("Analyzing request", "running")
            get_presenter().render_user_message("fix the parser")
        finally:
            reset_presenter()
        self.assertEqual(fake.calls, [
            ("status", "Analyzing request", "running"),
            ("render_user_message", "fix the parser"),
        ])


class FakePresentation:
    """Minimal in-memory Presentation implementation for tests."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def render_header(self, project, mode, *, centered=False):
        self.calls.append(("render_header", project, mode, centered))

    def begin_conversation(self):
        self.calls.append(("begin_conversation",))

    def position_composer(self):
        self.calls.append(("position_composer",))

    def clear(self):
        self.calls.append(("clear",))

    def render_user_message(self, message):
        self.calls.append(("render_user_message", message))

    def render_response(self, message, *, heading=""):
        self.calls.append(("render_response", message, heading))

    def render_markdown(self, text):
        self.calls.append(("render_markdown", text))

    def render_error(self, message):
        self.calls.append(("render_error", message))

    def status(self, message, kind="info"):
        self.calls.append(("status", message, kind))

    def render_section(self, title, *, style="primary"):
        self.calls.append(("render_section", title, style))

    def render_marked_line(
        self,
        marker,
        text,
        *,
        style="",
        indent="",
        leading_newline=False,
    ):
        self.calls.append(
            ("render_marked_line", marker, text, style, indent, leading_newline)
        )

    def activity(self, label="Working", detail=""):
        self.calls.append(("activity", label, detail))
        calls = self.calls

        class _Activity:
            def __enter__(self):
                calls.append(("activity_enter",))
                return self

            def __exit__(self, *exc_info):
                calls.append(("activity_exit",))
                return False

        return _Activity()

    def reset_activity(self):
        self.calls.append(("reset_activity",))

    def toggle_tool_activity(self, argument=""):
        self.calls.append(("toggle_tool_activity", argument))
        return True

    def apply_theme(self, name):
        self.calls.append(("apply_theme", name))

    def render_verification(self, state):
        self.calls.append(("render_verification", state))

    def render_task_summary(self, state):
        self.calls.append(("render_task_summary", state))

    def render_final_report(self, message, state, *, heading=""):
        self.calls.append(("render_final_report", message, state, heading))

    def render_tool_activity(self, entries):
        self.calls.append(("render_tool_activity", list(entries)))

    def render_command_palette(self, commands, *, query=""):
        self.calls.append(("render_command_palette", list(commands), query))

    def render_approval(self, request):
        self.calls.append(("render_approval", request))

    def command_output(self, text, *, style=""):
        self.calls.append(("command_output", text, style))

    def tool_start(self, call_id, name, summary="", target=""):
        self.calls.append(("tool_start", call_id, name, summary, target))

    def tool_update(self, call_id, summary):
        self.calls.append(("tool_update", call_id, summary))

    def tool_end(
        self,
        call_id,
        name,
        *,
        summary="",
        target="",
        outcome="completed",
        success=True,
        duration_ms=0,
    ):
        self.calls.append(
            ("tool_end", call_id, name, summary, target, outcome, success, duration_ms)
        )

    def set_agent_status(self, status, detail=""):
        self.calls.append(("set_agent_status", status, detail))

    def streaming(self, title, *, visible=False):
        self.calls.append(("streaming", title, visible))
        return self

    def append(self, text):
        self.calls.append(("append", text))

    def update(self, *, label=None, detail=None):
        self.calls.append(("update", label, detail))

    def __enter__(self):
        self.calls.append(("__enter__",))
        return self

    def __exit__(self, *exc_info):
        self.calls.append(("__exit__", exc_info))

    def request_composer_input(
        self, request: ComposerInputRequest
    ) -> ComposerInputResult:
        self.calls.append(("request_composer_input", request))
        return ComposerInputResult(request_id=request.request_id, text="")

    def request_run_approval(
        self, request: RunApprovalRequest
    ) -> RunApprovalResult:
        self.calls.append(("request_run_approval", request))
        return RunApprovalResult(request_id=request.request_id, answer="no")

    def request_operation_approval(
        self, request: OperationApprovalRequest
    ) -> OperationApprovalResult:
        self.calls.append(("request_operation_approval", request))
        return OperationApprovalResult(request_id=request.request_id, answer="no")

    def request_deletion_confirmation(
        self, request: DeletionConfirmationRequest
    ) -> DeletionConfirmationResult:
        self.calls.append(("request_deletion_confirmation", request))
        return DeletionConfirmationResult(
            request_id=request.request_id, answer=""
        )

    def request_undo_confirmation(
        self, request: UndoConfirmationRequest
    ) -> UndoConfirmationResult:
        self.calls.append(("request_undo_confirmation", request))
        return UndoConfirmationResult(request_id=request.request_id, answer="no")

    def request_input(self, prompt, *, kind="input"):
        self.calls.append(("request_input", prompt, kind))
        return ""

    def request_approval(self, request, *, input_fn=None):
        self.calls.append(("request_approval", request))
        from coding_agent.permissions.approval import ApprovalOutcome

        return ApprovalOutcome(approved=False)


class ScriptedBrokerPresentation(FakePresentation):
    """Fake broker double returning scripted typed request results."""

    def __init__(self) -> None:
        super().__init__()
        self.queues: dict[str, list] = {
            "composer": [],
            "run": [],
            "operation": [],
            "deletion": [],
            "undo": [],
        }
        self.requests: dict[str, list] = {key: [] for key in self.queues}

    def _consume(self, key: str, request):
        self.requests[key].append(request)
        self.calls.append((f"request_{key}", request))
        queue = self.queues[key]
        if not queue:
            return None
        item = queue.pop(0)
        if callable(item) and not isinstance(item, BaseException):
            item = item(request)
        if isinstance(item, BaseException):
            raise item
        return item

    def _coerce(self, result_cls, request, item, *, field: str, default: str):
        if item is None:
            return result_cls(request_id=request.request_id, **{field: default})
        if isinstance(item, result_cls):
            return item
        if isinstance(item, str):
            return result_cls(request_id=request.request_id, **{field: item})
        if isinstance(item, dict):
            values = dict(item)
            values.setdefault("request_id", request.request_id)
            return result_cls(**values)
        return item

    def request_composer_input(self, request):
        return self._coerce(
            ComposerInputResult,
            request,
            self._consume("composer", request),
            field="text",
            default="",
        )

    def request_run_approval(self, request):
        return self._coerce(
            RunApprovalResult,
            request,
            self._consume("run", request),
            field="answer",
            default="",
        )

    def request_operation_approval(self, request):
        return self._coerce(
            OperationApprovalResult,
            request,
            self._consume("operation", request),
            field="answer",
            default="",
        )

    def request_deletion_confirmation(self, request):
        return self._coerce(
            DeletionConfirmationResult,
            request,
            self._consume("deletion", request),
            field="answer",
            default="",
        )

    def request_undo_confirmation(self, request):
        return self._coerce(
            UndoConfirmationResult,
            request,
            self._consume("undo", request),
            field="answer",
            default="",
        )


def _approval_request(
    *,
    stage: str = "edit_file",
    preview: dict | None = None,
    project_dir: str | None = None,
) -> ApprovalRequest:
    return ApprovalRequest(
        stage=stage,
        tool_name="replace_text",
        operation="REPLACE_TEXT",
        description="Replace exact text in a project file.",
        target="src/app.py",
        arguments={"path": "src/app.py", "old_text": "old", "new_text": "new"},
        reason="Modifying a project file requires explicit approval.",
        preview=preview,
        project_dir=project_dir,
        diff="--- a/src/app.py\n+++ b/src/app.py\n@@ -1 +1 @@\n-old\n+new\n",
        risk="write",
    )


class RequestBrokerTests(unittest.TestCase):
    def test_resolve_before_wait_is_not_lost(self) -> None:
        broker = RequestBroker()
        broker.register("r1")
        sentinel = object()
        self.assertTrue(broker.resolve("r1", sentinel))
        self.assertEqual(broker.pending_ids(), ("r1",))
        self.assertIs(broker.wait("r1"), sentinel)
        self.assertEqual(broker.pending_ids(), ())

    def test_worker_thread_waits_for_another_threads_response(self) -> None:
        import threading

        broker = RequestBroker()
        started = threading.Event()
        results: list[object] = []
        errors: list[BaseException] = []

        def worker() -> None:
            try:
                broker.register("worker-request")
                started.set()
                results.append(broker.wait("worker-request", timeout=5))
            except BaseException as exc:  # noqa: BLE001 - test thread capture
                errors.append(exc)

        thread = threading.Thread(target=worker)
        thread.start()
        self.assertTrue(started.wait(2))
        self.assertEqual(broker.pending_ids(), ("worker-request",))
        response = OperationApprovalResult(
            request_id="worker-request", answer="always"
        )
        self.assertTrue(broker.resolve("worker-request", response))
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(results, [response])

    def test_cancel_unblocks_waiting_thread(self) -> None:
        import threading

        broker = RequestBroker()
        started = threading.Event()
        errors: list[BaseException] = []

        def worker() -> None:
            broker.register("cancel-me")
            started.set()
            try:
                broker.wait("cancel-me", timeout=5)
            except BaseException as exc:  # noqa: BLE001 - test thread capture
                errors.append(exc)

        thread = threading.Thread(target=worker)
        thread.start()
        self.assertTrue(started.wait(2))
        self.assertTrue(broker.cancel("cancel-me", "cancelled by test"))
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(errors), 1)
        self.assertIsInstance(errors[0], RequestCancelledError)
        self.assertIn("cancelled by test", str(errors[0]))
        self.assertFalse(broker.resolve("cancel-me", "late"))
        self.assertFalse(broker.cancel("cancel-me"))

    def test_close_rejects_registration_and_cancels_pending(self) -> None:
        broker = RequestBroker()
        broker.register("pending")
        broker.close("closed by test")
        self.assertTrue(broker.closed)
        with self.assertRaises(RequestBrokerClosedError):
            broker.register("new")
        with self.assertRaises(RequestCancelledError):
            broker.wait("pending", timeout=1)
        broker.close()
        with self.assertRaises(RequestBrokerClosedError):
            broker.wait("unknown", timeout=1)

    def test_timeout_duplicates_and_unknown_ids(self) -> None:
        broker = RequestBroker()
        with self.assertRaises(ValueError):
            broker.register("")
        broker.register("r1")
        with self.assertRaises(ValueError):
            broker.register("r1")
        with self.assertRaises(RequestTimeoutError):
            broker.wait("r1", timeout=0.01)
        self.assertFalse(broker.resolve("missing", "x"))
        self.assertFalse(broker.cancel("missing"))
        self.assertTrue(broker.resolve("r1", "answer"))
        self.assertFalse(broker.resolve("r1", "again"))
        self.assertEqual(broker.wait("r1"), "answer")

    def test_request_ids_are_unique_and_echoed_in_results(self) -> None:
        first = OperationApprovalRequest(approval=_approval_request())
        second = OperationApprovalRequest(approval=_approval_request())
        self.assertTrue(first.request_id.startswith("approval-"))
        self.assertNotEqual(first.request_id, second.request_id)
        result = OperationApprovalResult(
            request_id=first.request_id, choice="once"
        )
        self.assertEqual(result.request_id, first.request_id)
        self.assertEqual(
            first.choices, ("once", "session", "reject")
        )


class TypedRequestRoutingTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_presenter()
        self.fake = ScriptedBrokerPresentation()
        set_presenter(self.fake)

    def tearDown(self) -> None:
        reset_presenter()

    def test_composer_and_run_approval_use_typed_presenter_requests(self) -> None:
        from coding_agent.graph import nodes

        self.fake.queues["composer"].append("fix app.py")
        self.fake.queues["run"].append("yes")
        state = AgentState()
        with (
            patch.object(nodes, "reset_events"),
            patch.object(nodes, "emit_event"),
            patch(
                "builtins.input",
                side_effect=AssertionError("terminal input must not be used"),
            ),
        ):
            result = nodes.user_input(state)

        self.assertEqual(result.user_request, "fix app.py")
        self.assertEqual(result.approval_status, "approved")
        composer_request = self.fake.requests["composer"][0]
        self.assertIsInstance(composer_request, ComposerInputRequest)
        self.assertEqual(composer_request.prompt, "\n")
        self.assertEqual(composer_request.kind, "input")
        self.assertTrue(composer_request.request_id)
        run_request = self.fake.requests["run"][0]
        self.assertIsInstance(run_request, RunApprovalRequest)
        self.assertEqual(run_request.choices, ("yes", "no"))
        self.assertEqual(run_request.kind, "approval")
        self.assertIn("Allow targeted code modifications", run_request.prompt)
        self.assertTrue(run_request.request_id)
        self.assertNotEqual(
            composer_request.request_id, run_request.request_id
        )

    def test_composer_eof_and_cancellation_use_typed_results(self) -> None:
        from coding_agent.graph import nodes

        self.fake.queues["composer"].append({"eof": True})
        with (
            patch.object(nodes, "reset_events"),
            patch.object(nodes, "emit_event"),
            patch(
                "builtins.input",
                side_effect=AssertionError("terminal input must not be used"),
            ),
        ):
            eof_state = nodes.user_input(AgentState())
        self.assertEqual(eof_state.execution_status, "exited")
        self.assertEqual(eof_state.user_request, "")
        self.assertIn(
            ("command_output", "\nInput closed. Exiting.", "muted"),
            self.fake.calls,
        )

        self.fake.queues["composer"].extend(
            [{"cancelled": True}, "/exit"]
        )
        with (
            patch.object(nodes, "reset_events"),
            patch.object(nodes, "emit_event"),
            patch(
                "builtins.input",
                side_effect=AssertionError("terminal input must not be used"),
            ),
        ):
            cancelled_state = nodes.user_input(AgentState())
        self.assertEqual(cancelled_state.execution_status, "exited")
        self.assertEqual(len(self.fake.requests["composer"]), 3)

    def test_run_approval_reject_eof_and_cancel_never_approve(self) -> None:
        from coding_agent.graph import nodes

        cases = [
            ("no", "rejected"),
            ("", "rejected"),
            ({"eof": True}, "rejected"),
            ({"cancelled": True}, "rejected"),
            ("yes", "approved"),
        ]
        for response, expected in cases:
            with self.subTest(response=response):
                reset_presenter()
                fake = ScriptedBrokerPresentation()
                set_presenter(fake)
                fake.queues["composer"].append("fix app.py")
                fake.queues["run"].append(response)
                with (
                    patch.object(nodes, "reset_events"),
                    patch.object(nodes, "emit_event"),
                    patch(
                        "builtins.input",
                        side_effect=AssertionError(
                            "terminal input must not be used"
                        ),
                    ),
                ):
                    result = nodes.user_input(AgentState())
                self.assertEqual(result.approval_status, expected)
                self.assertEqual(len(fake.requests["run"]), 1)

    def test_operation_approval_once_session_and_reject_via_broker(self) -> None:
        request = _approval_request()
        cases = [
            ("yes", True, ONCE, "approve"),
            ("always", True, SESSION, "session"),
            ("no", False, REJECTED, "reject"),
            (
                {"choice": "once"},
                True,
                ONCE,
                "structured-once",
            ),
            (
                {"choice": "session"},
                True,
                SESSION,
                "structured-session",
            ),
            (
                {"choice": "reject"},
                False,
                REJECTED,
                "structured-reject",
            ),
        ]
        for response, approved, scope, label in cases:
            with self.subTest(label=label):
                reset_presenter()
                fake = ScriptedBrokerPresentation()
                set_presenter(fake)
                fake.queues["operation"].append(response)
                outcome = ApprovalManager().prompt(request)
                self.assertEqual(outcome.approved, approved)
                self.assertEqual(outcome.scope, scope)
                typed = fake.requests["operation"][0]
                self.assertIsInstance(typed, OperationApprovalRequest)
                self.assertEqual(typed.stage, "edit_file")
                self.assertEqual(typed.tool_name, "replace_text")
                self.assertEqual(typed.tool, "replace_text")
                self.assertEqual(typed.preview, request.preview)
                self.assertEqual(typed.diff, request.diff)
                self.assertEqual(typed.reason, request.reason)
                self.assertEqual(typed.choices, ("once", "session", "reject"))
                self.assertIn("edit file stage?", typed.prompt)
                self.assertTrue(typed.request_id)

    def test_operation_approval_session_allowance_and_eof_cancel(self) -> None:
        request = _approval_request()
        cases = [
            ("always", False, False, REJECTED, "session-not-allowed"),
            (
                {"choice": "session"},
                False,
                False,
                REJECTED,
                "structured-session-not-allowed",
            ),
            ({"eof": True}, True, False, REJECTED, "eof"),
            ({"cancelled": True}, True, False, REJECTED, "cancelled"),
        ]
        for response, allow_session, approved, scope, label in cases:
            with self.subTest(label=label):
                reset_presenter()
                fake = ScriptedBrokerPresentation()
                set_presenter(fake)
                fake.queues["operation"].append(response)
                outcome = ApprovalManager(
                    allow_session_approval=allow_session
                ).prompt(request)
                self.assertEqual(outcome.approved, approved)
                self.assertEqual(outcome.scope, scope)
                self.assertTrue(outcome.reason)

        reset_presenter()
        fake = ScriptedBrokerPresentation()
        set_presenter(fake)
        fake.queues["operation"].append({"eof": True})
        eof_outcome = ApprovalManager().prompt(request)
        self.assertEqual(eof_outcome.reason, "Input closed before approval.")
        fake.queues["operation"].append({"cancelled": True})
        cancelled_outcome = ApprovalManager().prompt(request)
        self.assertEqual(
            cancelled_outcome.reason, "User rejected the operation."
        )

    def test_policy_grants_session_allowlist_after_broker_session_choice(self) -> None:
        from coding_agent.permissions import PermissionPolicy

        self.fake.queues["operation"].append("always")
        policy = PermissionPolicy(mode="ask")
        outcome = policy.confirm_approval(_approval_request())
        self.assertTrue(outcome.approved)
        self.assertEqual(outcome.scope, SESSION)
        self.assertIn("replace_text", policy.session_allowlist)

    def test_request_approval_graph_uses_typed_operation_request(self) -> None:
        import json

        from coding_agent.graph import nodes

        operations = [
            {
                "operation": "CREATE_FILE",
                "path": "new.py",
                "content": "NEW = True\n",
                "approval_stage": "create_file",
                "approval_reason": "Create a new module",
            }
        ]
        self.fake.queues["operation"].append("always")
        with tempfile.TemporaryDirectory() as temp_dir:
            state = AgentState(
                user_request="Create new.py",
                project_directory=temp_dir,
                proposed_changes="Create new.py",
                approval_status="approved",
            )
            with (
                patch(
                    "coding_agent.graph.nodes.LLMClient.chat",
                    return_value=json.dumps(operations),
                ),
                patch.object(nodes, "emit_event"),
            ):
                result = nodes.request_approval(state)

        self.assertEqual(result.approval_status, "approved")
        self.assertEqual(len(result.approved_operations), 1)
        self.assertIn("create_file", result.session_allowlist)
        typed = self.fake.requests["operation"][0]
        self.assertEqual(typed.stage, "create_file")
        self.assertEqual(typed.tool_name, "create_file")
        self.assertEqual(typed.choices, ("once", "session", "reject"))
        self.assertTrue(typed.diff)
        self.assertTrue(typed.reason)
        self.assertIn("create file stage?", typed.prompt)

    def test_deletion_confirmation_stages_use_typed_broker_requests(self) -> None:
        folder_preview = {
            "is_directory": True,
            "file_count": 2,
            "directory_count": 0,
            "total_bytes": 10,
            "entries": [],
            "truncated": False,
        }
        project_preview = {
            "is_directory": True,
            "is_project_root": True,
            "file_count": 3,
            "directory_count": 1,
            "total_bytes": 100,
            "entries": [],
            "truncated": False,
        }
        file_preview = {"exists": True}
        with tempfile.TemporaryDirectory() as temp_dir:
            project_dir = str(Path(temp_dir) / "my-project")

            self.fake.queues["deletion"].append("yes")
            file_outcome = ApprovalManager().prompt(
                _approval_request(
                    stage="delete_file", preview=file_preview
                )
            )
            self.assertTrue(file_outcome.approved)
            self.assertEqual(file_outcome.scope, ONCE)
            file_request = self.fake.requests["deletion"][-1]
            self.assertEqual(file_request.deletion_kind, "file")
            self.assertEqual(
                file_request.prompt, "\nDelete this file?  yes / no: "
            )
            self.assertEqual(file_request.expected_text, "")

            self.fake.queues["deletion"].extend(
                ["yes", "DELETE", "delete", {"eof": True}, {"cancelled": True}]
            )
            folder_outcomes = [
                ApprovalManager().prompt(
                    _approval_request(
                        stage="delete_folder", preview=folder_preview
                    )
                )
                for _ in range(5)
            ]
            self.assertEqual(
                [outcome.approved for outcome in folder_outcomes],
                [False, True, False, False, False],
            )
            folder_request = self.fake.requests["deletion"][-1]
            self.assertEqual(folder_request.deletion_kind, "folder")
            self.assertEqual(folder_request.expected_text, "DELETE")
            self.assertIn("Type DELETE", folder_request.prompt)
            self.assertTrue(
                all(
                    outcome.reason == "Deletion was not confirmed."
                    for outcome in folder_outcomes
                    if not outcome.approved
                )
            )

            self.fake.queues["deletion"].extend(
                ["DELETE my-project", "DELETE", "DELETE other"]
            )
            project_outcomes = [
                ApprovalManager().prompt(
                    _approval_request(
                        stage="delete_project",
                        preview=project_preview,
                        project_dir=project_dir,
                    )
                )
                for _ in range(3)
            ]
            self.assertEqual(
                [outcome.approved for outcome in project_outcomes],
                [True, False, False],
            )
            project_request = self.fake.requests["deletion"][-1]
            self.assertEqual(project_request.deletion_kind, "project")
            self.assertEqual(
                project_request.expected_text, "DELETE my-project"
            )
            self.assertIn("DELETE and the project name 'my-project'", project_request.prompt)

            self.fake.queues["deletion"].append("DELETE")
            forged = ApprovalManager().prompt(
                _approval_request(
                    stage="delete_file", preview=folder_preview
                )
            )
            self.assertTrue(forged.approved)
            self.assertEqual(
                self.fake.requests["deletion"][-1].deletion_kind, "folder"
            )

    def test_permission_policy_confirm_stage_deletion_uses_broker(self) -> None:
        from coding_agent.permissions import PermissionPolicy

        preview = {
            "is_directory": True,
            "file_count": 1,
            "directory_count": 0,
            "total_bytes": 5,
            "entries": [],
            "truncated": False,
        }
        self.fake.queues["deletion"].extend(["yes", "DELETE"])
        policy = PermissionPolicy(mode="ask")
        self.assertFalse(
            policy.confirm_stage(
                stage="delete_folder",
                operation="DELETE_PATH",
                path="src/old",
                reason="remove",
                preview=preview,
            )
        )
        self.assertTrue(
            policy.confirm_stage(
                stage="delete_folder",
                operation="DELETE_PATH",
                path="src/old",
                reason="remove",
                preview=preview,
            )
        )
        typed = self.fake.requests["deletion"][0]
        self.assertEqual(typed.deletion_kind, "folder")
        self.assertEqual(typed.expected_text, "DELETE")

    def test_undo_confirmation_yes_and_cancel_use_typed_request(self) -> None:
        from coding_agent.graph import nodes
        from coding_agent.tools.change_tracker import ChangeJournal

        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            app = project / "app.py"
            app.write_bytes(b"after\n")
            journal = ChangeJournal()
            journal.record_modify(app, b"before\n", b"after\n")
            state = AgentState(
                change_journal=journal,
                change_summary=journal.summary(),
            )
            self.fake.queues["undo"].append("yes")
            with (
                patch.object(nodes, "emit_event") as emit,
                patch(
                    "builtins.input",
                    side_effect=AssertionError(
                        "terminal input must not be used"
                    ),
                ),
            ):
                nodes._undo_session_changes(state)
            self.assertEqual(app.read_bytes(), b"before\n")
            self.assertEqual(journal.changes, [])
            typed = self.fake.requests["undo"][0]
            self.assertIsInstance(typed, UndoConfirmationRequest)
            self.assertEqual(typed.change_count, 1)
            self.assertEqual(typed.choices, ("yes", "no"))
            self.assertIn("Undo 1 tracked change(s)", typed.prompt)
            self.assertTrue(typed.request_id)
            self.assertTrue(
                any(call.args[0] == "rollback" for call in emit.call_args_list)
            )

        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            app = project / "app.py"
            app.write_bytes(b"after\n")
            journal = ChangeJournal()
            journal.record_modify(app, b"before\n", b"after\n")
            state = AgentState(
                change_journal=journal,
                change_summary=journal.summary(),
            )
            reset_presenter()
            fake = ScriptedBrokerPresentation()
            set_presenter(fake)
            fake.queues["undo"].append({"eof": True})
            with patch.object(nodes, "emit_event") as emit:
                nodes._undo_session_changes(state)
            self.assertEqual(app.read_bytes(), b"after\n")
            self.assertEqual(len(journal.changes), 1)
            self.assertTrue(
                any(
                    call.args[0] == "rollback_cancelled"
                    for call in emit.call_args_list
                )
            )

    def test_user_input_undo_flow_uses_composer_and_undo_requests(self) -> None:
        from coding_agent.graph import nodes
        from coding_agent.tools.change_tracker import ChangeJournal

        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            app = project / "app.py"
            app.write_bytes(b"after\n")
            journal = ChangeJournal()
            journal.record_modify(app, b"before\n", b"after\n")
            state = AgentState(
                change_journal=journal,
                change_summary=journal.summary(),
            )
            self.fake.queues["composer"].extend(["/undo", "/exit"])
            self.fake.queues["undo"].append("no")
            with (
                patch.object(nodes, "reset_events"),
                patch.object(nodes, "emit_event") as emit,
                patch(
                    "builtins.input",
                    side_effect=AssertionError(
                        "terminal input must not be used"
                    ),
                ),
            ):
                result = nodes.user_input(state)
            self.assertEqual(result.execution_status, "exited")
            self.assertEqual(app.read_bytes(), b"after\n")
            self.assertEqual(len(journal.changes), 1)
            self.assertEqual(len(self.fake.requests["composer"]), 2)
            self.assertEqual(len(self.fake.requests["undo"]), 1)
            self.assertTrue(
                any(
                    call.args[0] == "rollback_cancelled"
                    for call in emit.call_args_list
                )
            )

    def test_worker_thread_approval_waits_for_broker_resolution(self) -> None:
        import threading

        broker = RequestBroker()

        class BrokerBlockingPresentation(FakePresentation):
            def __init__(self) -> None:
                super().__init__()
                self.request: OperationApprovalRequest | None = None
                self.seen = threading.Event()

            def request_operation_approval(self, request):
                self.request = request
                broker.register(request.request_id)
                self.seen.set()
                return broker.wait(request.request_id, timeout=5)

        presenter = BrokerBlockingPresentation()
        outcomes: list[object] = []
        errors: list[BaseException] = []

        def worker() -> None:
            set_presenter(presenter)
            try:
                outcomes.append(
                    ApprovalManager().prompt(_approval_request())
                )
            except BaseException as exc:  # noqa: BLE001 - test thread capture
                errors.append(exc)

        thread = threading.Thread(target=worker)
        thread.start()
        self.assertTrue(presenter.seen.wait(2))
        assert presenter.request is not None
        request_id = presenter.request.request_id
        self.assertIn(request_id, broker.pending_ids())
        broker.resolve(
            request_id,
            OperationApprovalResult(
                request_id=request_id, choice="session"
            ),
        )
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        outcome = outcomes[0]
        self.assertTrue(outcome.approved)
        self.assertEqual(outcome.scope, SESSION)


class LegacyTypedRequestTests(unittest.TestCase):
    def test_typed_methods_delegate_to_legacy_prompt_render_and_pause(self) -> None:
        from coding_agent.presentation.legacy import LegacyRichPresentation

        presenter = LegacyRichPresentation()
        request = _approval_request()
        operation = OperationApprovalRequest(
            approval=request, prompt="operation? ", kind="approval"
        )
        deletion = DeletionConfirmationRequest(
            approval=request,
            deletion_kind="folder",
            prompt="deletion? ",
            expected_text="DELETE",
            kind="danger",
        )
        composer = ComposerInputRequest(prompt="\n", kind="input")
        run = RunApprovalRequest(prompt="run? ", kind="approval")
        undo = UndoConfirmationRequest(
            prompt="undo? ", change_count=2, kind="approval"
        )
        with (
            patch(
                "coding_agent.ui.prompts.prompt_input",
                side_effect=["hello", "yes", "always", "DELETE", "no"],
            ) as ask,
            patch(
                "coding_agent.ui.activity.pause_activities",
                return_value=nullcontext(),
            ) as pause,
            patch.object(presenter, "render_approval") as render,
        ):
            composer_result = presenter.request_composer_input(composer)
            run_result = presenter.request_run_approval(run)
            operation_result = presenter.request_operation_approval(operation)
            deletion_result = presenter.request_deletion_confirmation(deletion)
            undo_result = presenter.request_undo_confirmation(undo)

        self.assertEqual(composer_result.request_id, composer.request_id)
        self.assertEqual(composer_result.text, "hello")
        self.assertEqual(run_result.request_id, run.request_id)
        self.assertEqual(run_result.answer, "yes")
        self.assertEqual(operation_result.request_id, operation.request_id)
        self.assertEqual(operation_result.answer, "always")
        self.assertEqual(deletion_result.request_id, deletion.request_id)
        self.assertEqual(deletion_result.answer, "DELETE")
        self.assertEqual(undo_result.request_id, undo.request_id)
        self.assertEqual(undo_result.answer, "no")
        self.assertEqual(pause.call_count, 2)
        self.assertEqual(render.call_count, 2)
        render.assert_any_call(request)
        self.assertEqual(
            [(call.args, call.kwargs) for call in ask.call_args_list],
            [
                (("\n",), {"kind": "input"}),
                (("run? ",), {"kind": "approval"}),
                (("operation? ",), {"kind": "approval"}),
                (("deletion? ",), {"kind": "danger"}),
                (("undo? ",), {"kind": "approval"}),
            ],
        )

    def test_typed_methods_convert_legacy_eof_to_result_flag(self) -> None:
        from coding_agent.presentation.legacy import LegacyRichPresentation

        presenter = LegacyRichPresentation()
        request = _approval_request()
        operation = OperationApprovalRequest(
            approval=request, prompt="operation? ", kind="approval"
        )
        deletion = DeletionConfirmationRequest(
            approval=request,
            deletion_kind="folder",
            prompt="deletion? ",
            expected_text="DELETE",
            kind="danger",
        )
        composer = ComposerInputRequest(prompt="\n", kind="input")
        run = RunApprovalRequest(prompt="run? ", kind="approval")
        undo = UndoConfirmationRequest(
            prompt="undo? ", change_count=1, kind="approval"
        )
        with (
            patch(
                "coding_agent.ui.prompts.prompt_input",
                side_effect=EOFError,
            ),
            patch(
                "coding_agent.ui.activity.pause_activities",
                return_value=nullcontext(),
            ),
            patch.object(presenter, "render_approval"),
        ):
            results = [
                presenter.request_composer_input(composer),
                presenter.request_run_approval(run),
                presenter.request_operation_approval(operation),
                presenter.request_deletion_confirmation(deletion),
                presenter.request_undo_confirmation(undo),
            ]
        self.assertEqual(
            [result.request_id for result in results],
            [
                composer.request_id,
                run.request_id,
                operation.request_id,
                deletion.request_id,
                undo.request_id,
            ],
        )
        self.assertTrue(all(result.eof for result in results))


if __name__ == "__main__":
    unittest.main()
