"""JSONL session list/delete handlers used by the installed OpenTUI backend."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from coding_agent.backend.presentation import JsonlPresentation
from coding_agent.backend.runtime import BackendRuntime, _make_session_handler
from coding_agent.backend.transport import JsonlWriter
from coding_agent.session_service import SessionSummary


def _envelope(payload: dict, message_id: str) -> dict:
    return {
        "version": 1,
        "sequence": 0,
        "messageId": message_id,
        "payload": payload,
    }


class BackendSessionProtocolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.output = io.StringIO()
        self.adapter = JsonlPresentation(JsonlWriter(self.output))

    def events(self) -> list[dict]:
        return [json.loads(line) for line in self.output.getvalue().splitlines()]

    def test_list_sessions_emits_correlated_lightweight_session_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            sessions = [SessionSummary("active-1"), SessionSummary("saved-2")]
            with patch("coding_agent.session_service.list_sessions", return_value=sessions):
                handler = _make_session_handler(
                    self.adapter,
                    store_path=Path(temp_dir) / "sessions.sqlite3",
                    active_session_id="active-1",
                )
                runtime = BackendRuntime(self.adapter, session_handler=handler)
                runtime._dispatch(
                    _envelope({"type": "list_sessions"}, "list-request-1")
                )

        event = self.events()[0]
        self.assertEqual(event["payload"]["type"], "session_list")
        self.assertEqual(event["correlationId"], "list-request-1")
        self.assertEqual(
            event["payload"]["sessions"],
            [
                {"id": "active-1", "active": True},
                {"id": "saved-2", "active": False},
            ],
        )

    def test_list_includes_active_session_before_first_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("coding_agent.session_service.list_sessions", return_value=[]):
                handler = _make_session_handler(
                    self.adapter,
                    store_path=Path(temp_dir) / "sessions.sqlite3",
                    active_session_id="new-session-1",
                )
                BackendRuntime(self.adapter, session_handler=handler)._dispatch(
                    _envelope({"type": "list_sessions"}, "list-new-session")
                )

        event = self.events()[0]
        self.assertEqual(
            event["payload"]["sessions"],
            [{"id": "new-session-1", "active": True}],
        )

    def test_delete_session_rejects_active_id_and_correlates_other_deletions(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("coding_agent.session_service.delete_session", return_value=True) as delete:
                handler = _make_session_handler(
                    self.adapter,
                    store_path=Path(temp_dir) / "sessions.sqlite3",
                    active_session_id="active-1",
                )
                runtime = BackendRuntime(self.adapter, session_handler=handler)
                runtime._dispatch(
                    _envelope(
                        {"type": "delete_session", "sessionId": "active-1"},
                        "delete-active",
                    )
                )
                delete.assert_not_called()
                runtime._dispatch(
                    _envelope(
                        {"type": "delete_session", "sessionId": "saved-2"},
                        "delete-saved",
                    )
                )
                delete.assert_called_once_with(Path(temp_dir) / "sessions.sqlite3", "saved-2")

        events = self.events()
        self.assertEqual(events[0]["payload"]["type"], "error")
        self.assertIn("active session", events[0]["payload"]["message"])
        self.assertEqual(events[1]["payload"]["type"], "session_deleted")
        self.assertEqual(events[1]["correlationId"], "delete-saved")
        self.assertEqual(events[1]["payload"]["sessionId"], "saved-2")

    def test_invalid_and_missing_session_deletions_report_errors(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("coding_agent.session_service.delete_session", return_value=False):
                handler = _make_session_handler(
                    self.adapter,
                    store_path=Path(temp_dir) / "sessions.sqlite3",
                    active_session_id="active-1",
                )
                runtime = BackendRuntime(self.adapter, session_handler=handler)
                runtime._dispatch(
                    _envelope(
                        {"type": "delete_session", "sessionId": "bad id"},
                        "delete-invalid",
                    )
                )
                runtime._dispatch(
                    _envelope(
                        {"type": "delete_session", "sessionId": "missing-2"},
                        "delete-missing",
                    )
                )

        errors = [event["payload"]["message"] for event in self.events()]
        self.assertEqual(len(errors), 2)
        self.assertIn("Invalid session id", errors[0])
        self.assertIn("was not found", errors[1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
