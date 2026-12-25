"""Slash command service tests and user_input integration coverage."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from coding_agent.presentation import (
    ComposerInputResult,
    RunApprovalResult,
    UndoConfirmationResult,
    reset_presenter,
    set_presenter,
)
from coding_agent.runtime.commands import (
    COMMANDS,
    Command,
    CommandEvent,
    CommandOutput,
    CommandResult,
    CommandService,
    command_help,
    parse_command,
    undo_confirmation_prompt,
)
from coding_agent.state import AgentState
from coding_agent.tools.change_tracker import ChangeJournal
from coding_agent.ui.theme import THEMES
from coding_agent.ui.theme_manager import ThemeManager


class RecordingPresentation:
    """Small presentation double recording command-facing calls."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.composer: list[str] = []
        self.run_approvals: list[str] = []
        self.undo_answers: list[object] = []
        self.undo_requests: list[object] = []
        self.toggle_results: list[bool] = []

    def command_output(self, text, *, style=""):
        self.calls.append(("command_output", text, style))

    def apply_theme(self, name):
        self.calls.append(("apply_theme", name))

    def toggle_tool_activity(self, argument=""):
        self.calls.append(("toggle_tool_activity", argument))
        if self.toggle_results:
            return self.toggle_results.pop(0)
        return True

    def clear(self):
        self.calls.append(("clear",))

    def position_composer(self):
        self.calls.append(("position_composer",))

    def begin_conversation(self):
        self.calls.append(("begin_conversation",))

    def reset_activity(self):
        self.calls.append(("reset_activity",))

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

    def render_user_message(self, message):
        self.calls.append(("render_user_message", message))

    def request_composer_input(self, request):
        self.calls.append(("request_composer_input", request))
        text = self.composer.pop(0) if self.composer else ""
        return ComposerInputResult(request_id=request.request_id, text=text)

    def request_run_approval(self, request):
        self.calls.append(("request_run_approval", request))
        answer = self.run_approvals.pop(0) if self.run_approvals else "no"
        return RunApprovalResult(request_id=request.request_id, answer=answer)

    def request_undo_confirmation(self, request):
        self.calls.append(("request_undo_confirmation", request))
        self.undo_requests.append(request)
        answer = self.undo_answers.pop(0) if self.undo_answers else "no"
        if isinstance(answer, dict):
            return UndoConfirmationResult(
                request_id=request.request_id, **answer
            )
        return UndoConfirmationResult(
            request_id=request.request_id, answer=str(answer)
        )


class CommandServiceUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.manager = ThemeManager(Path(self._tmp.name) / "settings.json")
        self.presenter = RecordingPresentation()
        self.mode_calls: list[str] = []
        self.events: list[tuple[str, dict]] = []

    def make_service(self, **overrides) -> CommandService:
        options = {
            "presenter": self.presenter,
            "theme_manager": self.manager,
            "themes": THEMES,
            "set_mode": self.mode_calls.append,
            "emit_event": lambda event, **payload: self.events.append(
                (event, payload)
            ),
        }
        options.update(overrides)
        return CommandService(**options)

    def test_parse_command_and_help_preserve_existing_behavior(self) -> None:
        self.assertIsNone(parse_command("fix the parser"))
        self.assertEqual(parse_command("/theme tokyo-night").name, "theme")
        self.assertEqual(
            parse_command("/theme tokyo-night").argument, "tokyo-night"
        )
        self.assertEqual(parse_command("/MODE review"), Command("mode", "review"))
        self.assertEqual(parse_command("/"), Command("", ""))
        self.assertEqual(
            COMMANDS,
            (
                "/help",
                "/theme",
                "/mode",
                "/thinking",
                "/activity",
                "/status",
                "/tools",
                "/undo",
                "/clear",
                "/exit",
            ),
        )
        help_text = command_help()
        self.assertIn("Ctrl+P  search commands", help_text)
        for command in COMMANDS:
            self.assertIn(command, help_text)

        state = AgentState()
        service = self.make_service()
        result = service.execute(state, "/help")
        self.assertIsInstance(result, CommandResult)
        self.assertTrue(result.handled)
        self.assertEqual(result.command, "help")
        self.assertEqual(result.outputs, (CommandOutput(help_text),))
        self.assertFalse(result.should_exit)
        self.assertTrue(result.should_continue)
        self.assertEqual(
            self.presenter.calls, [("command_output", help_text, "")]
        )

    def test_theme_lists_selects_persists_and_rejects_unknown(self) -> None:
        state = AgentState()
        service = self.make_service()

        listed = service.execute(state, "/theme")
        self.assertTrue(listed.handled)
        self.assertEqual(listed.command, "theme")
        self.assertEqual(listed.theme, "opencode")
        self.assertEqual(
            tuple(output.text for output in listed.outputs),
            tuple(
                f"{name}: {definition.description}"
                for name, definition in THEMES.items()
            ),
        )
        self.assertNotIn(("apply_theme", "nord"), self.presenter.calls)

        selected = service.execute(state, "/theme Nord")
        self.assertEqual(selected.theme, "nord")
        self.assertEqual(self.manager.name, "nord")
        self.assertIn('"theme": "nord"', self.manager.path.read_text("utf-8"))
        self.assertEqual(
            selected.events, (CommandEvent("theme", name="nord"),)
        )
        self.assertIn(("apply_theme", "nord"), self.presenter.calls)
        self.assertEqual(
            selected.outputs[-1], CommandOutput("Theme set to nord.")
        )

        invalid = service.execute(state, "/theme made-up")
        self.assertEqual(invalid.theme, "nord")
        self.assertEqual(
            invalid.outputs,
            (
                CommandOutput(
                    "Unknown theme 'made-up'. Available: "
                    f"{', '.join(THEMES)}"
                ),
            ),
        )
        self.assertEqual(self.manager.name, "nord")
        self.assertEqual(
            self.presenter.calls.count(("apply_theme", "nord")), 1
        )

    def test_mode_shows_switches_and_rejects_unknown(self) -> None:
        state = AgentState(agent_mode="plan")
        service = self.make_service()

        shown = service.execute(state, "/mode")
        self.assertEqual(shown.mode, "plan")
        self.assertEqual(
            shown.outputs, (CommandOutput("Agent mode: plan"),)
        )
        self.assertEqual(self.mode_calls, [])

        switched = service.execute(state, "/mode Review")
        self.assertEqual(state.agent_mode, "review")
        self.assertEqual(switched.mode, "review")
        self.assertEqual(self.mode_calls, ["review"])
        self.assertEqual(
            switched.events, (CommandEvent("mode", name="review"),)
        )
        self.assertEqual(
            switched.outputs, (CommandOutput("Agent mode set to review."),)
        )

        invalid = service.execute(state, "/mode made-up")
        self.assertEqual(state.agent_mode, "review")
        self.assertEqual(invalid.mode, "review")
        self.assertEqual(self.mode_calls, ["review"])
        self.assertEqual(
            invalid.outputs,
            (
                CommandOutput(
                    "Unknown mode. Choose build, plan, explore, or review."
                ),
            ),
        )

        upper = service.execute(state, "/mode BUILD")
        self.assertEqual(state.agent_mode, "build")
        self.assertEqual(self.mode_calls, ["review", "build"])
        self.assertEqual(
            upper.outputs, (CommandOutput("Agent mode set to build."),)
        )

    def test_thinking_activity_and_tools_toggle_presenter(self) -> None:
        state = AgentState()
        self.presenter.toggle_results.extend([True, False, True])
        service = self.make_service()

        thinking = service.execute(state, "/thinking on")
        self.assertEqual(
            thinking.outputs,
            (
                CommandOutput(
                    "Private model reasoning is hidden. Showing observable "
                    "tool activity instead.",
                    "muted",
                ),
            ),
        )
        self.assertEqual(thinking.activity_enabled, True)
        self.assertEqual(
            thinking.events,
            (
                CommandEvent(
                    "activity", name="thinking", value="on", enabled=True
                ),
            ),
        )

        activity = service.execute(state, "/activity off")
        self.assertEqual(activity.outputs, ())
        self.assertEqual(activity.activity_enabled, False)
        self.assertEqual(
            activity.events,
            (
                CommandEvent(
                    "activity", name="activity", value="off", enabled=False
                ),
            ),
        )

        tools = service.execute(state, "/tools")
        self.assertEqual(tools.command, "tools")
        self.assertEqual(tools.activity_enabled, True)
        self.assertEqual(
            tools.events,
            (CommandEvent("activity", name="tools", value="", enabled=True),),
        )
        self.assertEqual(
            [call for call in self.presenter.calls if call[0] == "toggle_tool_activity"],
            [
                ("toggle_tool_activity", "on"),
                ("toggle_tool_activity", "off"),
                ("toggle_tool_activity", ""),
            ],
        )

    def test_status_reports_mode_and_theme(self) -> None:
        self.assertTrue(self.manager.select("nord", persist=False))
        state = AgentState(agent_mode="explore")
        service = self.make_service()

        result = service.execute(state, "/status")
        self.assertEqual(result.mode, "explore")
        self.assertEqual(result.theme, "nord")
        self.assertEqual(
            result.outputs,
            (
                CommandOutput(
                    "Ready \u00b7 mode: explore \u00b7 theme: nord"
                ),
            ),
        )
        self.assertEqual(result.events, ())

    def test_undo_without_changes_reports_and_skips_prompt(self) -> None:
        state = AgentState()
        service = self.make_service()

        result = service.execute(state, "/undo")
        self.assertEqual(result.undo_status, "nothing")
        self.assertEqual(
            result.outputs,
            (
                CommandOutput(
                    "Nothing to undo; no tracked changes remain in this "
                    "session.",
                    "muted",
                ),
            ),
        )
        self.assertEqual(
            result.events, (CommandEvent("undo", value="nothing"),)
        )
        self.assertEqual(self.presenter.undo_requests, [])
        self.assertEqual(self.events, [])

    def test_undo_confirms_via_presenter_and_rolls_back_journal(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            app = project / "app.py"
            app.write_bytes(b"after\n")
            journal = ChangeJournal()
            journal.record_modify(app, b"before\n", b"after\n")
            journal.record_create(project / "new.txt", b"new\n")
            (project / "new.txt").write_bytes(b"new\n")
            state = AgentState(
                change_journal=journal,
                change_summary=journal.summary(),
            )
            self.presenter.undo_answers.append("yes")
            service = self.make_service()

            result = service.execute(state, "/undo")

            self.assertEqual(result.undo_status, "complete")
            self.assertEqual(app.read_bytes(), b"before\n")
            self.assertFalse((project / "new.txt").exists())
            self.assertEqual(journal.changes, [])
            self.assertEqual(state.change_summary, [])
        self.assertEqual(len(self.presenter.undo_requests), 1)
        request = self.presenter.undo_requests[0]
        self.assertEqual(
            request.prompt, undo_confirmation_prompt(2)
        )
        self.assertEqual(request.change_count, 2)
        self.assertEqual(request.kind, "approval")
        self.assertEqual(request.choices, ("yes", "no"))
        self.assertTrue(request.request_id)
        self.assertEqual(
            result.outputs[0],
            CommandOutput("Tracked changes in this session (2):", "muted"),
        )
        self.assertIn(
            CommandOutput("Undo complete: restored 1, removed 1.", "success"),
            result.outputs,
        )
        self.assertEqual(
            result.events, (CommandEvent("undo", value="complete"),)
        )
        self.assertEqual(len(self.events), 1)
        event, payload = self.events[0]
        self.assertEqual(event, "rollback")
        self.assertTrue(payload["success"])
        self.assertEqual(payload["source"], "slash_command")

    def test_undo_cancel_and_eof_preserve_files(self) -> None:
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
            self.presenter.undo_answers.extend(["no", {"eof": True}])
            service = self.make_service()

            first = service.execute(state, "/undo")
            second = service.execute(state, "/undo")

            self.assertEqual(app.read_bytes(), b"after\n")

        for result in (first, second):
            self.assertEqual(result.undo_status, "cancelled")
            self.assertIn(
                CommandOutput(
                    "Undo cancelled; no files were changed.", "muted"
                ),
                result.outputs,
            )
        self.assertEqual(len(journal.changes), 1)
        self.assertEqual(len(state.change_summary), 1)
        self.assertEqual(len(self.presenter.undo_requests), 2)
        self.assertEqual(
            [event for event, _payload in self.events],
            ["rollback_cancelled", "rollback_cancelled"],
        )
        self.assertEqual(
            [payload["tracked"] for _event, payload in self.events], [1, 1]
        )

    def test_clear_uses_presentation_action(self) -> None:
        state = AgentState()
        service = self.make_service()

        result = service.execute(state, "/clear")
        self.assertTrue(result.cleared)
        self.assertTrue(result.clear_requested)
        self.assertEqual(result.outputs, ())
        self.assertEqual(result.events, (CommandEvent("clear", name="clear"),))
        self.assertIn(("clear",), self.presenter.calls)

    def test_exit_aliases_set_exited_state_and_continue_flag(self) -> None:
        cases = (
            "/exit",
            "/quit",
            "/q",
            "/exit ignored",
            "exit",
            "EXIT",
            " quit ",
            "q",
        )
        for text in cases:
            with self.subTest(text=text):
                state = AgentState(user_request="old task")
                presenter = RecordingPresentation()
                service = self.make_service(presenter=presenter)

                result = service.execute(state, text)

                self.assertTrue(result.handled)
                self.assertEqual(result.command, "exit")
                self.assertTrue(result.should_exit)
                self.assertTrue(result.exit_requested)
                self.assertFalse(result.should_continue)
                self.assertEqual(state.user_request, "")
                self.assertEqual(state.execution_status, "exited")
                self.assertEqual(
                    result.outputs, (CommandOutput("Goodbye.", "muted"),)
                )
                self.assertEqual(
                    result.events, (CommandEvent("exit", name="exit"),)
                )
                self.assertEqual(
                    presenter.calls, [("command_output", "Goodbye.", "muted")]
                )

    def test_unknown_commands_and_plain_input(self) -> None:
        state = AgentState(user_request="keep")
        service = self.make_service()

        unknown = service.execute(state, "/bogus arg")
        self.assertTrue(unknown.handled)
        self.assertEqual(unknown.command, "bogus")
        self.assertEqual(unknown.argument, "arg")
        self.assertFalse(unknown.should_exit)
        self.assertEqual(
            unknown.outputs,
            (
                CommandOutput(
                    "Unknown command '/bogus'. Type /help for available "
                    "commands."
                ),
            ),
        )
        self.assertEqual(
            unknown.events, (CommandEvent("unknown", name="bogus"),)
        )
        self.assertEqual(state.user_request, "keep")

        bare_slash = service.execute(state, "/")
        self.assertTrue(bare_slash.handled)
        self.assertEqual(
            bare_slash.outputs,
            (
                CommandOutput(
                    "Unknown command '/'. Type /help for available commands."
                ),
            ),
        )
        self.assertEqual(
            bare_slash.events, (CommandEvent("unknown", name=""),)
        )

        for text in ("fix the parser", "", "   "):
            with self.subTest(text=text):
                calls_before = list(self.presenter.calls)
                plain = service.execute(state, text)
                self.assertFalse(plain.handled)
                self.assertEqual(plain.outputs, ())
                self.assertEqual(plain.events, ())
                self.assertFalse(plain.should_exit)
                self.assertEqual(self.presenter.calls, calls_before)


class UserInputCommandIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.manager = ThemeManager(Path(self._tmp.name) / "settings.json")
        self.presenter = RecordingPresentation()
        reset_presenter()
        set_presenter(self.presenter)

    def tearDown(self) -> None:
        reset_presenter()

    def test_user_input_routes_commands_through_presenter_without_terminal(self) -> None:
        from coding_agent.graph import nodes

        self.presenter.composer.extend(
            [
                "/help",
                "/status",
                "/clear",
                "/tools on",
                "/mode build",
                "/exit",
            ]
        )
        state = AgentState(agent_mode="plan")
        with (
            patch.object(nodes, "theme_manager", self.manager),
            patch.object(nodes, "set_mode") as set_mode,
            patch.object(nodes, "emit_event") as emit_event,
            patch.object(nodes, "reset_events") as reset_events,
            patch(
                "builtins.input",
                side_effect=AssertionError("terminal input must not be used"),
            ),
        ):
            result = nodes.user_input(state)

        self.assertEqual(result.execution_status, "exited")
        self.assertEqual(result.user_request, "")
        self.assertEqual(result.agent_mode, "build")
        set_mode.assert_called_once_with("build")
        reset_events.assert_not_called()
        outputs = [
            call for call in self.presenter.calls if call[0] == "command_output"
        ]
        self.assertIn(("command_output", command_help(), ""), outputs)
        self.assertIn(
            (
                "command_output",
                "Ready \u00b7 mode: plan \u00b7 theme: opencode",
                "",
            ),
            outputs,
        )
        self.assertIn(
            ("command_output", "Agent mode set to build.", ""), outputs
        )
        self.assertIn(("command_output", "Goodbye.", "muted"), outputs)
        self.assertIn(("clear",), self.presenter.calls)
        self.assertIn(("toggle_tool_activity", "on"), self.presenter.calls)
        requests = [
            call[1]
            for call in self.presenter.calls
            if call[0] == "request_composer_input"
        ]
        self.assertEqual(len(requests), 6)

    def test_user_input_continues_from_command_to_normal_request(self) -> None:
        from coding_agent.graph import nodes

        self.presenter.composer.extend(["/mode build", "fix app.py"])
        self.presenter.run_approvals.append("yes")
        state = AgentState(agent_mode="plan")
        with (
            patch.object(nodes, "theme_manager", self.manager),
            patch.object(nodes, "set_mode") as set_mode,
            patch.object(nodes, "has_prompt_mode_override", return_value=False),
            patch.object(nodes, "reset_events") as reset_events,
            patch.object(nodes, "emit_event") as emit_event,
            patch(
                "builtins.input",
                side_effect=AssertionError("terminal input must not be used"),
            ),
        ):
            result = nodes.user_input(state)

        self.assertEqual(result.user_request, "fix app.py")
        self.assertEqual(result.execution_status, "running")
        self.assertEqual(result.agent_mode, "build")
        self.assertEqual(result.approval_status, "approved")
        set_mode.assert_called_once_with("build")
        reset_events.assert_called_once_with()
        emit_event.assert_any_call(
            "user_request",
            request_chars=10,
            sub_tasks=1,
            agent_mode="build",
            intent=result.request_intent,
        )
        self.assertIn(
            ("render_user_message", "fix app.py"), self.presenter.calls
        )
        self.assertIn(
            ("command_output", "Agent mode set to build.", ""),
            self.presenter.calls,
        )
        approval_requests = [
            call[1]
            for call in self.presenter.calls
            if call[0] == "request_run_approval"
        ]
        self.assertEqual(len(approval_requests), 1)

    def test_user_input_undo_uses_presenter_request_and_rolls_back(self) -> None:
        from coding_agent.graph import nodes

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
            self.presenter.composer.extend(["/undo", "/exit"])
            self.presenter.undo_answers.append("yes")
            with (
                patch.object(nodes, "theme_manager", self.manager),
                patch.object(nodes, "emit_event") as emit_event,
                patch.object(nodes, "reset_events") as reset_events,
                patch(
                    "builtins.input",
                    side_effect=AssertionError(
                        "terminal input must not be used"
                    ),
                ),
            ):
                result = nodes.user_input(state)

            self.assertEqual(app.read_bytes(), b"before\n")
            self.assertEqual(journal.changes, [])
            self.assertEqual(state.change_summary, [])

        self.assertEqual(result.execution_status, "exited")
        reset_events.assert_not_called()
        self.assertEqual(len(self.presenter.undo_requests), 1)
        request = self.presenter.undo_requests[0]
        self.assertEqual(request.change_count, 1)
        self.assertEqual(request.prompt, undo_confirmation_prompt(1))
        emit_event.assert_any_call(
            "rollback",
            source="slash_command",
            success=True,
            restored=[str(app)],
            deleted=[],
            skipped=[],
            conflicts=[],
            errors=[],
        )
        outputs = [
            call for call in self.presenter.calls if call[0] == "command_output"
        ]
        self.assertTrue(
            any("Undo complete" in call[1] for call in outputs)
        )
        self.assertIn(("command_output", "Goodbye.", "muted"), outputs)

    def test_user_input_undo_confirmation_resolves_through_request_broker(
        self,
    ) -> None:
        import threading

        from coding_agent.graph import nodes
        from coding_agent.presentation import (
            RequestBroker,
            UndoConfirmationResult,
        )

        broker = RequestBroker()
        seen = threading.Event()
        requests: list[object] = []

        class BrokerPresentation(RecordingPresentation):
            def request_undo_confirmation(self, request):
                self.calls.append(("request_undo_confirmation", request))
                self.undo_requests.append(request)
                requests.append(request)
                broker.register(request.request_id)
                seen.set()
                return broker.wait(request.request_id, timeout=5)

        presenter = BrokerPresentation()
        presenter.composer.extend(["/undo", "/exit"])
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
            results: list[AgentState] = []
            errors: list[BaseException] = []

            def worker() -> None:
                set_presenter(presenter)
                try:
                    results.append(nodes.user_input(state))
                except BaseException as exc:  # noqa: BLE001 - test thread capture
                    errors.append(exc)
                finally:
                    reset_presenter()

            thread = threading.Thread(target=worker)
            thread.start()
            try:
                self.assertTrue(seen.wait(2))
                request = requests[0]
                self.assertIn(request.request_id, broker.pending_ids())
                broker.resolve(
                    request.request_id,
                    UndoConfirmationResult(
                        request_id=request.request_id, answer="yes"
                    ),
                )
                thread.join(5)
            finally:
                broker.close()
                thread.join(5)

            self.assertFalse(thread.is_alive())
            self.assertEqual(errors, [])
            result = results[0]
            self.assertEqual(result.execution_status, "exited")
            self.assertEqual(app.read_bytes(), b"before\n")
            self.assertEqual(journal.changes, [])
            self.assertEqual(state.change_summary, [])

        self.assertEqual(len(requests), 1)
        self.assertEqual(broker.pending_ids(), ())
        outputs = [
            call for call in presenter.calls if call[0] == "command_output"
        ]
        self.assertTrue(any("Undo complete" in call[1] for call in outputs))
        self.assertIn(("command_output", "Goodbye.", "muted"), outputs)


if __name__ == "__main__":
    unittest.main()
