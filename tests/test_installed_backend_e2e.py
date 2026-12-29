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
    def chat(self, _messages, **_kwargs) -> str:
        return "Installed fake response completed."


class InstalledBackendE2ETests(unittest.TestCase):
    def test_real_graph_streams_fake_response_and_exits_cleanly(self) -> None:
        coding_agent = importlib.import_module("coding_agent")
        package_path = Path(coding_agent.__file__).resolve()
        self.assertNotIn(REPO_ROOT, package_path.parents)
        self.assertTrue(package_path.is_file(), package_path)

        protocol = _ProtocolLines()
        incoming = _InputLines()
        diagnostics = io.StringIO()
        runtime = importlib.import_module("coding_agent.backend.runtime")
        protocol_module = importlib.import_module("coding_agent.backend.protocol")
        options = runtime.BackendOptions(llm=_FakeLLM(), store_path=":memory:")

        with tempfile.TemporaryDirectory(prefix="hashcode-installed-e2e-") as project:
            previous_cwd = Path.cwd()
            os.chdir(project)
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
                protocol.wait_for(lambda event: event["payload"]["type"] == "hello")
                # The backend has no protocol event for "composer is ready".
                # As in an interactive launch, retry the first frame until the
                # worker has registered its composer request.
                for attempt in range(40):
                    incoming.send(
                        protocol_module.encode_frontend_command(
                            attempt,
                            {"type": "send_message", "text": "hello"},
                            message_id=f"e2e-user-message-{attempt}",
                        )
                    )
                    try:
                        protocol.wait_for(
                            lambda event: event["payload"]["type"] == "user_message",
                            timeout=0.1,
                        )
                        break
                    except AssertionError:
                        continue
                else:
                    self.fail("backend did not accept a composer message")
                try:
                    delta = protocol.wait_for(
                        lambda event: event["payload"]["type"] == "assistant_delta"
                    )
                except AssertionError as exc:
                    raise AssertionError(
                        f"{exc}; backend diagnostics: {diagnostics.getvalue()}"
                    ) from exc
                self.assertIn(
                    "Installed fake response completed.", delta["payload"]["text"]
                )
                protocol.wait_for(
                    lambda event: event["payload"]["type"] == "assistant_end"
                )
                incoming.send(
                    protocol_module.encode_frontend_command(
                        1,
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

        event_types = [event["payload"]["type"] for event in protocol.events()]
        self.assertIn("assistant_delta", event_types)
        self.assertIn("shutdown_ack", event_types)
        self.assertTrue(
            all(event.get("version") == 1 for event in protocol.events())
        )
        self.assertNotIn('"payload"', diagnostics.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)
