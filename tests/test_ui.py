"""Terminal UI behavior without requiring a real terminal or API access."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from rich.console import Console
from prompt_toolkit import PromptSession
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from coding_agent.permissions.approval import ApprovalManager, ApprovalRequest
from coding_agent.state import AgentState
from coding_agent.ui.activity import ThinkingDrawer, reset_thinking, toggle_thinking
from coding_agent.ui.components import (
    render_error,
    render_header,
    render_verification,
)
from coding_agent.ui.console import make_console
from coding_agent.ui.markdown import style_markdown
from coding_agent.ui.prompts import parse_command, prompt_input
from coding_agent.ui.theme import THEMES
from coding_agent.ui.theme_manager import ThemeManager, config_path
from coding_agent.ui.logo import load_logo, render_wordmark


class ThemeTests(unittest.TestCase):
    def test_default_and_all_registered_themes(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = ThemeManager(Path(directory) / "settings.json")
            self.assertEqual(manager.name, "opencode")
            self.assertEqual(
                set(THEMES),
                {
                    "opencode",
                    "monochrome",
                    "tokyo-night",
                    "catppuccin-mocha",
                    "dracula",
                    "nord",
                },
            )
            for name in THEMES:
                self.assertTrue(manager.select(name, persist=False))
                self.assertEqual(manager.name, name)

    def test_invalid_theme_falls_back_to_default(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text('{"theme":"made-up"}', encoding="utf-8")
            manager = ThemeManager(path)
            self.assertEqual(manager.name, "opencode")
            self.assertFalse(manager.select("made-up"))

    def test_theme_persistence_and_unrelated_config_preservation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text('{"other":"kept"}', encoding="utf-8")
            manager = ThemeManager(path)
            self.assertTrue(manager.select("nord"))
            self.assertEqual(ThemeManager(path).name, "nord")
            self.assertIn('"other": "kept"', path.read_text(encoding="utf-8"))

    def test_config_location_respects_platform_environment(self):
        with patch.dict(
            os.environ, {"APPDATA": "C:/AppData", "XDG_CONFIG_HOME": "C:/Xdg"}
        ):
            self.assertEqual(config_path(), Path("C:/AppData/hashcode/config.json"))
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": "C:/Xdg"}, clear=True):
            self.assertEqual(config_path(), Path("C:/Xdg/hashcode/config.json"))

    def test_no_color_and_non_tty_disable_ansi_output(self):
        output = io.StringIO()
        with patch.dict("os.environ", {"NO_COLOR": "1"}):
            console = make_console(file=output, force_terminal=True)
            console.print("plain")
        self.assertNotIn("\x1b[", output.getvalue())
        output = io.StringIO()
        make_console(file=output, force_terminal=False).print("plain")
        self.assertNotIn("\x1b[", output.getvalue())


class PromptTests(unittest.TestCase):
    def test_slash_command_parser_and_plain_request(self):
        self.assertIsNone(parse_command("fix the parser"))
        self.assertEqual(parse_command("/theme tokyo-night").name, "theme")
        self.assertEqual(parse_command("/theme tokyo-night").argument, "tokyo-night")

    def test_prompt_input_handles_cancellation_and_eof(self):
        class CancelSession:
            def prompt(self, *_args, **_kwargs):
                raise KeyboardInterrupt

        with (
            patch("coding_agent.ui.prompts.PromptSession", object),
            patch("coding_agent.ui.prompts._session", CancelSession()),
            patch("coding_agent.ui.prompts.sys.stdin.isatty", return_value=True),
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(prompt_input("› "), "")
        with (
            patch("builtins.input", side_effect=EOFError),
            patch("coding_agent.ui.prompts.sys.stdin.isatty", return_value=False),
        ):
            with self.assertRaises(EOFError):
                prompt_input("› ")

    def test_terminal_enter_submits_and_control_enter_inserts_newline(self):
        from coding_agent.ui import prompts

        class RecordingSession:
            def __init__(self):
                self.args = None
                self.kwargs = None

            def prompt(self, *args, **kwargs):
                self.args = args
                self.kwargs = kwargs
                return "Hi what you can do for me"

        session = RecordingSession()
        with (
            patch("coding_agent.ui.prompts.PromptSession", object),
            patch("coding_agent.ui.prompts._session", session),
            patch("coding_agent.ui.prompts.sys.stdin.isatty", return_value=True),
        ):
            result = prompt_input("")

        self.assertEqual(result, "Hi what you can do for me")
        fragments = session.args[0]
        prompt_text = "".join(text for _style, text in fragments)
        self.assertEqual(prompt_text.strip(), "")
        self.assertIn("class:prompt.input", [style for style, _text in fragments])
        self.assertTrue(session.kwargs["multiline"])
        toolbar = "".join(text for _style, text in session.kwargs["bottom_toolbar"]())
        self.assertIn("shift+tab agents", toolbar)
        self.assertIn("ctrl+p commands", toolbar)
        self.assertIn("Ask anything", session.kwargs["placeholder"])
        binding = session.kwargs["key_bindings"].get_bindings_for_keys(
            (prompts.Keys.ControlJ,)
        )[0]
        buffer = SimpleNamespace(text="")
        buffer.insert_text = lambda text: setattr(buffer, "text", text)
        binding.handler(SimpleNamespace(current_buffer=buffer))
        self.assertEqual(buffer.text, "\n")
        with (
            patch.object(prompts, "_mode", "build"),
            patch.object(prompts, "_mode_overridden", False),
        ):
            cycle = session.kwargs["key_bindings"].get_bindings_for_keys(
                (prompts.Keys.BackTab,)
            )[0]
            cycle.handler(
                SimpleNamespace(
                    app=SimpleNamespace(invalidate=lambda: None),
                )
            )
            self.assertIn(
                "Plan", "".join(text for _style, text in prompts._prompt_toolbar())
            )

    def test_main_composer_frame_and_slash_completion(self):
        from prompt_toolkit.document import Document

        from coding_agent.ui import prompts

        fragments = prompts._prompt_message("")
        frame = "".join(text for _style, text in fragments)
        self.assertEqual(frame.strip(), "")
        self.assertIn("class:prompt.input", [style for style, _text in fragments])
        rail = prompts._ComposerRail().create_margin(None, 1, 1)
        rail_text = "".join(text for _style, text in rail if text != "\n")
        self.assertIn("▌", rail_text)
        self.assertIn("class:composer-rail", [style for style, _text in rail])
        toolbar = "".join(text for _style, text in prompts._prompt_toolbar())
        self.assertIn("Build", toolbar)
        self.assertIn("Groq", toolbar)
        self.assertEqual(toolbar.count("\n"), 1)
        self.assertIn("Ask anything", prompts._prompt_placeholder(""))

        completions = [
            completion.text
            for completion in prompts._SlashCommandCompleter().get_completions(
                Document("/cl"), None
            )
        ]
        self.assertEqual(completions, ["/clear"])
        self.assertIn("/thinking", prompts.COMMANDS)

    def test_composer_rows_are_responsive_and_capped(self):
        from coding_agent.ui import prompts

        with patch.object(prompts, "_terminal_width", return_value=120):
            toolbar = "".join(text for _style, text in prompts._prompt_toolbar())
            self.assertEqual(toolbar.count("\n"), 1)
            metadata, footer = toolbar.split("\n")
            width = prompts._composer_width()
            self.assertEqual(width, 100)
            self.assertLessEqual(width, 100)
            # The rail and inner panel padding occupy two columns beside metadata.
            self.assertEqual(len(metadata), width - 2)
            self.assertEqual(len(footer), width)
            self.assertIn("openai/gpt-oss-120b  Groq  ·  ask", metadata)
            self.assertIn("shift+tab agents", footer)
            self.assertIn("ctrl+p commands", footer)
            self.assertIn("shift+enter newline", footer)

        with patch.object(prompts, "_terminal_width", return_value=24):
            toolbar = "".join(text for _style, text in prompts._prompt_toolbar())
            metadata, footer = toolbar.split("\n")
            width = prompts._composer_width()
            self.assertEqual(width, 22)
            self.assertEqual(len(metadata), width - 2)
            self.assertEqual(len(footer), width)
            self.assertIn("Build", metadata)
            self.assertIn("shift+tab", footer)
            self.assertIn("ctrl+p", footer)
            self.assertNotIn(" agents ", footer)

    def test_composer_window_stays_content_sized_and_centered(self):
        from coding_agent.ui import prompts

        with create_pipe_input() as pipe_input:
            session = PromptSession(input=pipe_input, output=DummyOutput())
            with patch.object(prompts, "_session", session):
                prompts._apply_session_layout(composer=True)
                self.assertEqual(session.reserve_space_for_menu, 0)
                input_window = next(
                    window
                    for window in session.layout.find_all_windows()
                    if getattr(window.content, "buffer", None) is session.default_buffer
                )
                self.assertTrue(input_window.dont_extend_height())
                from coding_agent.ui.components import COMPOSER_INPUT_ROWS

                self.assertEqual(input_window.height.min, COMPOSER_INPUT_ROWS)
                self.assertGreaterEqual(COMPOSER_INPUT_ROWS, 2)
                self.assertEqual(len(input_window.left_margins), 2)
                self.assertEqual(len(input_window.right_margins), 2)
                self.assertIsInstance(
                    input_window.left_margins[0], prompts._ComposerGutter
                )
                self.assertIsInstance(
                    input_window.left_margins[1], prompts._ComposerRail
                )
                self.assertIsInstance(
                    input_window.right_margins[0], prompts._ComposerPadding
                )
                self.assertIsInstance(
                    input_window.right_margins[1], prompts._ComposerGutter
                )

                prompts._apply_session_layout(composer=False)
                self.assertEqual(input_window.left_margins, [])
                self.assertEqual(input_window.right_margins, [])

    def test_enter_submits_shift_enter_adds_a_line_and_completion_wins(self):
        from prompt_toolkit.key_binding.key_processor import KeyPress

        from coding_agent.ui import prompts

        bindings = prompts._multiline_key_bindings(palette_enabled=True)
        enter = bindings.get_bindings_for_keys((prompts.Keys.ControlM,))[0]

        class Buffer:
            def __init__(self):
                self.text = ""
                self.complete_state = None
                self.submitted = 0
                self.applied = []
                self.cancelled = 0

            def insert_text(self, text):
                self.text += text

            def validate_and_handle(self):
                self.submitted += 1

            def apply_completion(self, completion):
                self.applied.append(completion)

            def cancel_completion(self):
                self.cancelled += 1

        buffer = Buffer()
        plain = SimpleNamespace(
            current_buffer=buffer,
            key_sequence=[KeyPress(prompts.Keys.ControlM, "\r")],
        )
        enter.handler(plain)
        self.assertEqual(buffer.submitted, 1)

        shifted = SimpleNamespace(
            current_buffer=buffer,
            key_sequence=[KeyPress(prompts.Keys.ControlM, "\x1b[27;2;13~")],
        )
        enter.handler(shifted)
        self.assertEqual(buffer.text, "\n")
        self.assertEqual(buffer.submitted, 1)

        buffer.complete_state = SimpleNamespace(current_completion="theme")
        enter.handler(shifted)
        self.assertEqual(buffer.applied, ["theme"])

    def test_prompt_toolkit_enter_submits_and_shift_enter_inserts_newline(self):
        from coding_agent.ui import prompts

        with create_pipe_input() as pipe_input:
            session = PromptSession(input=pipe_input, output=DummyOutput())
            pipe_input.send_text("first\x1b[27;2;13~second\r")
            with (
                patch("coding_agent.ui.prompts._session", session),
                patch("coding_agent.ui.prompts.sys.stdin.isatty", return_value=True),
            ):
                result = prompt_input("")

        self.assertEqual(result, "first\nsecond")

    def test_prompt_toolkit_submits_multiline_text_after_control_enter(self):
        from coding_agent.ui import prompts

        with create_pipe_input() as pipe_input:
            session = PromptSession(input=pipe_input, output=DummyOutput())
            pipe_input.send_text("first line\nsecond line\r")
            with (
                patch("coding_agent.ui.prompts._session", session),
                patch("coding_agent.ui.prompts.sys.stdin.isatty", return_value=True),
            ):
                result = prompt_input("prompt> ")

        self.assertEqual(result, "first line\nsecond line")

    def test_commands_are_handled_before_a_request_is_returned(self):
        from coding_agent.graph import nodes

        with tempfile.TemporaryDirectory() as directory:
            state = AgentState()
            with (
                patch.object(
                    nodes,
                    "theme_manager",
                    ThemeManager(Path(directory) / "settings.json"),
                ),
                patch("coding_agent.ui.prompts._mode", "build"),
                patch("coding_agent.ui.prompts._mode_overridden", False),
                patch.object(
                    nodes,
                    "prompt_input",
                    side_effect=["/theme nord", "/mode review", "/exit"],
                ),
                redirect_stdout(io.StringIO()),
            ):
                result = nodes.user_input(state)
        self.assertEqual(result.execution_status, "exited")
        self.assertEqual(result.user_request, "")
        self.assertEqual(result.agent_mode, "review")


class ActivityTests(unittest.TestCase):
    def tearDown(self) -> None:
        from coding_agent.ui import activity

        activity._expanded = False
        reset_thinking()

    def test_thinking_drawer_never_exposes_private_model_reasoning(self) -> None:
        drawer = ThinkingDrawer("Fallback title")
        drawer.add("Inspect the parser first\n")
        drawer.add("Then patch the failing branch.")
        self.assertEqual(drawer.title(), "Fallback title")

        collapsed = io.StringIO()
        with redirect_stdout(collapsed):
            drawer.render()
        rendered = collapsed.getvalue()
        self.assertIn("Working", rendered)
        self.assertIn("Fallback title", rendered)
        self.assertNotIn("Inspect the parser first", rendered)
        self.assertNotIn("Then patch the failing branch.", rendered)

        expanded = io.StringIO()
        with redirect_stdout(expanded):
            toggle_thinking("on")
        self.assertIn("Private model reasoning is hidden", expanded.getvalue())
        self.assertNotIn("Then patch the failing branch.", expanded.getvalue())

    def test_markdown_styling_preserves_the_original_text(self) -> None:
        source = "# Title\n\n- item with `code` and **bold**\n\n```\nraw code\n```"
        styled = style_markdown(source)
        self.assertEqual(styled.plain, source)
        styles = {span.style for span in styled.spans}
        self.assertIn("warning", styles)
        self.assertIn("success", styles)
        self.assertIn("primary", styles)

    def test_approval_composer_highlights_the_input_row(self) -> None:
        from coding_agent.ui import prompts

        fragments = prompts._prompt_message(
            "Allow this edit file stage?  yes / always / no", "approval"
        )
        text = "".join(chunk for _style, chunk in fragments)
        self.assertIn("Allow this edit file stage?", text)
        self.assertIn("›", text)
        self.assertIn("class:prompt.permission", [style for style, _ in fragments])


class RenderTests(unittest.TestCase):
    def test_header_shows_exit_options_and_commands(self) -> None:
        output = io.StringIO()
        with redirect_stdout(output):
            render_header("D:/HashCode", "build")
        rendered = output.getvalue()
        for expected in (
            "hashcode",
            "build",
            "HashCode",
            "/exit",
            "/help",
        ):
            self.assertIn(expected, rendered)

    def test_terminal_wordmark_uses_brand_glyphs(self) -> None:
        from coding_agent.ui.logo import (
            wordmark_height,
            wordmark_layout,
            wordmark_width,
        )

        self.assertEqual(wordmark_layout(), (5, 1, 39))
        self.assertEqual(wordmark_width(), 45)
        self.assertEqual(wordmark_height(), 3)
        mark = render_wordmark()
        rows = mark.plain.splitlines()
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(set(row) <= set("▀ ") for row in rows))
        self.assertLessEqual(max(len(row) for row in rows), 50)
        self.assertTrue(all(len(row) == 45 for row in rows))
        self.assertTrue(all(row[5] == " " for row in rows))
        foregrounds = {span.style.split(" on ")[0] for span in mark.spans}
        self.assertIn("#747474", foregrounds)
        self.assertIn("#ffffff", foregrounds)

    def test_terminal_logo_scales_to_requested_width(self) -> None:
        logo = load_logo(32)
        self.assertIsNotNone(logo)
        rows = logo.plain.splitlines()
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(len(line) == 32 for line in rows))
        self.assertTrue(all(set(line) == {"▀"} for line in rows))

        output = io.StringIO()
        Console(
            file=output,
            force_terminal=True,
            color_system="truecolor",
            legacy_windows=False,
            no_color=False,
        ).print(logo)
        rendered = output.getvalue()
        self.assertIn("\x1b[38;2;255;255;255;", rendered)
        self.assertIn("48;2;119;119;119m", rendered)

    def test_task_summary_surfaces_provider_failure_without_verbose_report(self):
        from coding_agent.ui.components import render_task_summary

        output = io.StringIO()
        with redirect_stdout(output):
            render_task_summary(
                AgentState(
                    execution_status=(
                        "proposal_failed: Groq rate limit reached (HTTP 429); "
                        "check quota or retry later."
                    ),
                    agent_mode="build",
                    validation_status="pending",
                    tests_status="not_run",
                )
            )
        rendered = output.getvalue()
        self.assertIn("Request stopped", rendered)
        self.assertIn("Groq rate limit reached (HTTP 429)", rendered)
        self.assertIn("No files changed.", rendered)
        self.assertNotIn("Important implementation decisions", rendered)

    def test_approval_error_and_verification_render(self):
        request = ApprovalRequest(
            stage="edit_file",
            tool_name="replace_text",
            operation="Modify file",
            target="src/app.py",
            reason="A write needs approval.",
            arguments={"path": "src/app.py"},
            diff="--- a/src/app.py\n+++ b/src/app.py\n-old\n+new\n",
        )
        output = io.StringIO()
        with redirect_stdout(output):
            result = ApprovalManager().prompt(request, input_fn=lambda _prompt: "yes")
            render_error("sample failure")
            render_verification(
                AgentState(
                    validation_status="failed",
                    tests_status="not_run",
                    verification_steps=[{"name": "tests", "status": "skipped"}],
                )
            )
        rendered = output.getvalue()
        self.assertTrue(result.approved)
        for expected in (
            "Permission required",
            "replace_text",
            "src/app.py",
            "Proposed changes",
            "sample failure",
            "failed",
            "skipped",
        ):
            self.assertIn(expected, rendered)


if __name__ == "__main__":
    unittest.main()
