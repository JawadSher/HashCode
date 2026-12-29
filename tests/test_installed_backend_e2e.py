"""Installed-distribution probe for the real backend graph with a fake LLM.

Run this file with the Python interpreter from a clean environment where the
HashCode wheel is installed, from a working directory outside the checkout.
The test driver may live in the checkout; every ``coding_agent`` import must
resolve from the installed environment.
"""

from __future__ import annotations

import importlib
import io
import json
import os
import queue
import tempfile
import threading
import time
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]


class _InputLines:
    """A blocking readline stream that lets the test drive backend frames."""

    def __init__(self) -> None:
        self._lines: queue.Queue[str] = queue.Queue()

    def readline(self, _size: int = -1) -> str:
        return self._lines.get()

    def send(self, value: str) -> None:
        self._lines.put(value)


class _ProtocolLines:
    """Collect complete backend protocol writes and support bounded waits."""

    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._lines: list[str] = []

    def write(self, value: str) -> int:
        with self._condition:
            self._lines.extend(line for line in value.splitlines() if line)
            self._condition.notify_all()
        return len(value)

    def flush(self) -> None:
        return None

    def wait_for(self, predicate, timeout: float = 10.0) -> dict:
        end = time.monotonic() + timeout
        with self._condition:
            while True:
                events = [json.loads(line) for line in self._lines]
                match = next((event for event in events if predicate(event)), None)
                if match is not None:
                    return match
                remaining = end - time.monotonic()
                if remaining <= 0:
                    raise AssertionError(
                        f"Timed out waiting for protocol event; got {events}"
                    )
                self._condition.wait(remaining)

    def events(self) -> list[dict]:
        with self._condition:
            return [json.loads(line) for line in self._lines]


class _FakeLLM:
    def __init__(self) -> None:
        self.tool_calls = 0

    def chat(self, _messages, **_kwargs) -> str:
        return "Installed fake response completed."

    def chat_with_tools(self, _messages, _tools, **_kwargs) -> dict:
        self.tool_calls += 1
        if self.tool_calls == 1:
            return {
                "content": "",
                "tool_calls": [
                    {
                        "id": "installed-e2e-create",
                        "name": "create_file",
                        "arguments": json.dumps(
                            {
                                "path": "installed-e2e-created.py",
                                "content": "VALUE = 42\n",
                            }
                        ),
                    }
                ],
            }
        return {
            "content": "Created installed-e2e-created.py.",
            "tool_calls": [],
        }


class InstalledBackendE2ETests(unittest.TestCase):
    def test_real_graph_requires_approval_executes_tool_and_shuts_down(self) -> None:
        coding_agent = importlib.import_module("coding_agent")
        package_path = Path(coding_agent.__file__).resolve()
        if REPO_ROOT in package_path.parents:
            self.skipTest(
                "installed-wheel probe requires the external wheel venv; "
                "run this test directly outside the source checkout"
            )
        self.assertTrue(package_path.is_file(), package_path)

        previous_permission = os.environ.get("CODING_AGENT_PERMISSION_MODE")
        os.environ["CODING_AGENT_PERMISSION_MODE"] = "ask"
        protocol = _ProtocolLines()
        incoming = _InputLines()
        diagnostics = io.StringIO()
        runtime = importlib.import_module("coding_agent.backend.runtime")
        protocol_module = importlib.import_module("coding_agent.backend.protocol")
        fake_llm = _FakeLLM()

        with tempfile.TemporaryDirectory(prefix="hashcode-installed-e2e-") as project:
            previous_cwd = Path.cwd()
            os.chdir(project)
            options = runtime.BackendOptions(
                llm=fake_llm,
                persist_sessions=True,
                store_path=Path(project) / "sessions.sqlite3",
            )
            result: list[int] = []
            thread = threading.Thread(
                target=lambda: result.append(
                    runtime.run_backend(
                        protocol_stream=protocol,
                        input_stream=incoming,
                        diagnostic_stream=diagnostics,
                        options=options,
                    )
                ),
                name="installed-backend-e2e",
            )
            try:
                thread.start()
                try:
                    hello = protocol.wait_for(
                        lambda event: event["payload"]["type"] == "hello"
                    )
                except AssertionError as exc:
                    raise AssertionError(
                        f"{exc}; backend diagnostics: {diagnostics.getvalue()}"
                    ) from exc
                active_session_id = hello["payload"]["sessionId"]
                accepted = False
                for attempt in range(40):
                    incoming.send(
                        protocol_module.encode_frontend_command(
                            attempt,
                            {
                                "type": "send_message",
                                "text": "Create a new Python file named installed-e2e-created.py with VALUE set to 42.",
                            },
                            message_id=f"e2e-user-message-{attempt}",
                        )
                    )
                    try:
                        run_approval = protocol.wait_for(
                            lambda event: event["payload"]["type"]
                            == "approval_required",
                            timeout=0.1,
                        )
                        accepted = True
                        break
                    except AssertionError:
                        continue
                if not accepted:
                    self.fail("backend did not request run approval")

                def approve(request: dict, sequence: int) -> None:
                    approval_id = request["payload"]["id"]
                    incoming.send(
                        protocol_module.encode_frontend_command(
                            sequence,
                            {
                                "type": "approval_response",
                                "id": approval_id,
                                "choice": "once",
                            },
                            message_id=f"e2e-approval-{sequence}",
                            correlation_id=approval_id,
                        )
                    )

                approve(run_approval, 40)
                operation_approval = protocol.wait_for(
                    lambda event: event["payload"]["type"] == "approval_required"
                    and event["payload"].get("id") != run_approval["payload"]["id"]
                )
                approve(operation_approval, 41)
                tool_end = protocol.wait_for(
                    lambda event: event["payload"]["type"] == "tool_end"
                    and event["payload"].get("success") is True
                )
                self.assertEqual(
                    tool_end["payload"]["id"], "installed-e2e-create"
                )
                self.assertEqual(
                    (Path(project) / "installed-e2e-created.py").read_text(
                        encoding="utf-8"
                    ),
                    "VALUE = 42\n",
                )
                report = protocol.wait_for(
                    lambda event: event["payload"]["type"] == "final_report"
                    and "Created installed-e2e-created.py."
                    in event["payload"]["summary"]
                )
                self.assertIn(
                    "Created installed-e2e-created.py.", report["payload"]["summary"]
                )
                undo_approval = None
                for attempt in range(43, 83):
                    incoming.send(
                        protocol_module.encode_frontend_command(
                            attempt,
                            {"type": "send_message", "text": "/undo"},
                            message_id=f"e2e-undo-message-{attempt}",
                        )
                    )
                    try:
                        undo_approval = protocol.wait_for(
                            lambda event: event["payload"]["type"]
                            == "approval_required"
                            and "undo" in event["payload"].get("prompt", "").lower(),
                            timeout=0.1,
                        )
                        break
                    except AssertionError:
                        continue
                self.assertIsNotNone(undo_approval, "backend did not request undo approval")
                approve(undo_approval, 83)
                undo_result = protocol.wait_for(
                    lambda event: event["payload"]["type"] == "command_result"
                    and event["payload"].get("name") == "undo"
                )
                self.assertTrue(undo_result["payload"]["success"])
                self.assertFalse((Path(project) / "installed-e2e-created.py").exists())
                incoming.send(
                    protocol_module.encode_frontend_command(
                        84,
                        {"type": "list_sessions"},
                        message_id="e2e-list-sessions",
                    )
                )
                session_list = protocol.wait_for(
                    lambda event: event["payload"]["type"] == "session_list"
                )
                self.assertEqual(session_list["correlationId"], "e2e-list-sessions")
                self.assertIn(
                    {
                        "id": active_session_id,
                        "active": True,
                    },
                    session_list["payload"]["sessions"],
                )
                incoming.send(
                    protocol_module.encode_frontend_command(
                        85,
                        {"type": "shutdown", "reason": "probe complete"},
                        message_id="e2e-shutdown",
                    )
                )
                ack = protocol.wait_for(
                    lambda event: event["payload"]["type"] == "shutdown_ack"
                )
                self.assertEqual(ack.get("correlationId"), "e2e-shutdown")
                thread.join(timeout=10)
                self.assertFalse(thread.is_alive(), "installed backend did not stop")
                self.assertEqual(result, [0])
            finally:
                if thread.is_alive():
                    incoming.send("")
                    thread.join(timeout=2)
                os.chdir(previous_cwd)
                if previous_permission is None:
                    os.environ.pop("CODING_AGENT_PERMISSION_MODE", None)
                else:
                    os.environ["CODING_AGENT_PERMISSION_MODE"] = previous_permission

        event_types = [event["payload"]["type"] for event in protocol.events()]
        self.assertGreaterEqual(event_types.count("approval_required"), 3)
        self.assertIn("command_result", event_types)
        self.assertIn("tool_start", event_types)
        self.assertIn("shutdown_ack", event_types)
        self.assertEqual(fake_llm.tool_calls, 2)
        self.assertTrue(
            all(event.get("version") == 1 for event in protocol.events())
        )
        self.assertNotIn('"payload"', diagnostics.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)
