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
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from coding_agent.permissions.approval import ApprovalRequest
from coding_agent.presentation import (
    Presentation,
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

    def test_streaming_non_visible_path_ignores_chunks_like_current_fallback(self) -> None:
        # Non-visible streaming wraps ui.activity and must not raise or
        # print when a terminal is not available.
        with self.presenter.streaming("Working title") as display:
            display.append("chunk")
            display.update(label="Receiving response", detail="Working title")
        # Visible streaming on a non-terminal console also degrades to the
        # activity spinner path (console.is_terminal is False in tests).
        with self.presenter.streaming("Visible title", visible=True) as display:
            display.append("chunk")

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

    def request_input(self, prompt, *, kind="input"):
        self.calls.append(("request_input", prompt, kind))
        return ""

    def request_approval(self, request, *, input_fn=None):
        self.calls.append(("request_approval", request))
        from coding_agent.permissions.approval import ApprovalOutcome

        return ApprovalOutcome(approved=False)


if __name__ == "__main__":
    unittest.main()
