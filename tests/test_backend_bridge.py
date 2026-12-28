"""Backend JSONL protocol, transport, registry, and presentation tests (TASK-010).

All tests use in-memory streams/queues and worker threads; no LangGraph graph,
real LLM, subprocess backend process, or terminal library is required.
"""

from __future__ import annotations

import ast
import io
import json
import os
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from coding_agent.backend import (
    BridgeRequestRegistry,
    JsonlPresentation,
    JsonlReader,
    JsonlWriter,
    PendingRequestInfo,
    ProtocolValidationError,
    TransportWriteError,
    decode_backend_event_line,
    decode_frontend_command_line,
    decode_line,
    encode_backend_event,
    encode_frontend_command,
    encode_line,
    isolated_process_stdout,
    parse_protocol_line,
    validate_backend_event,
    validate_envelope,
    validate_frontend_command,
    validate_payload,
    validate_sequence,
)
from coding_agent.backend.protocol import (
    MAX_SAFE_INTEGER,
    PROTOCOL_VERSION,
    REQUIRED_RESPONSE_CORRELATION,
)
from coding_agent.backend.registry import (
    RequestBrokerClosedError,
    RequestCancelledError,
    RequestTimeoutError,
)
from coding_agent.backend.transport import (
    log_diagnostic_stderr,
    stderr_diagnostics,
)
from coding_agent.permissions.approval import ApprovalRequest
from coding_agent.presentation import (
    ComposerInputRequest,
    ComposerInputResult,
    DeletionConfirmationRequest,
    OperationApprovalRequest,
    OperationApprovalResult,
    Presentation,
    RunApprovalRequest,
    RunApprovalResult,
    UndoConfirmationRequest,
    UndoConfirmationResult,
    reset_presenter,
    set_presenter,
)

ROOT = Path(__file__).resolve().parents[1]
BACKEND_SRC = ROOT / "src" / "coding_agent" / "backend"
PACKAGE_SRC = ROOT / "src" / "coding_agent"

BACKEND_EVENTS = [
    {
        "type": "hello",
        "sessionId": "session-1",
        "cwd": "D:\\project",
        "model": "llama-3.3",
        "provider": "groq",
        "mode": "build",
        "theme": "opencode",
        "themes": ["opencode", "nord"],
    },
    {"type": "user_message", "id": "u1", "text": "fix the bug"},
    {"type": "assistant_start", "id": "a1"},
    {"type": "assistant_delta", "id": "a1", "text": "Hello\nworld"},
    {"type": "assistant_end", "id": "a1"},
    {
        "type": "tool_start",
        "id": "t1",
        "name": "read_file",
        "summary": "Reading a.ts",
        "target": "a.ts",
    },
    {"type": "tool_update", "id": "t1", "summary": "Reading a.ts (50%)"},
    {
        "type": "tool_end",
        "id": "t1",
        "summary": "Read a.ts",
        "success": True,
        "outcome": "completed",
    },
    {
        "type": "approval_required",
        "id": "approval-1",
        "prompt": "Allow this change?",
        "choices": ["once", "session", "reject"],
        "stage": "edit",
        "tool": "write_file",
        "target": "a.ts",
        "reason": "outside allowed path",
        "preview": "preview",
        "diff": "--- a.ts\n+++ a.ts",
        "deletionChallenge": {
            "kind": "project",
            "expectedText": "DELETE demo",
            "prompt": "Type DELETE demo",
        },
    },
    {
        "type": "approval_resolved",
        "id": "approval-1",
        "choice": "once",
        "status": "approved",
        "message": "allowed",
    },
    {"type": "status", "status": "thinking", "detail": "Thinking"},
    {"type": "session_updated", "sessionId": "session-1"},
    {
        "type": "session_list",
        "sessions": [
            {
                "id": "session-1",
                "active": True,
                "cwd": "D:\\project",
                "title": "Demo",
                "updatedAt": "2026-12-24T00:00:00Z",
                "messageCount": 2,
            }
        ],
    },
    {"type": "session_deleted", "sessionId": "session-2", "message": "Deleted"},
    {"type": "theme_updated", "theme": "dracula", "themes": ["dracula", "nord"]},
    {
        "type": "command_result",
        "name": "help",
        "success": True,
        "output": "commands",
        "exit": False,
        "clear": False,
    },
    {"type": "error", "message": "boom", "code": "E_TEST", "detail": "details"},
    {"type": "cancelled", "reason": "user cancelled"},
    {
        "type": "final_report",
        "id": "report-1",
        "summary": "Done",
        "details": "Details",
        "success": True,
    },
    {"type": "shutdown_ack", "reason": "bye"},
]

FRONTEND_COMMANDS = [
    {"type": "send_message", "text": "hello"},
    {
        "type": "approval_response",
        "id": "approval-1",
        "choice": "once",
        "confirmation": "DELETE demo",
    },
    {"type": "cancel", "reason": "user"},
    {"type": "command", "name": "theme", "argument": "dracula"},
    {"type": "list_sessions"},
    {"type": "new_session"},
    {"type": "resume_session", "sessionId": "session-1"},
    {"type": "delete_session", "sessionId": "session-2"},
    {"type": "shutdown", "reason": "done"},
]


def parse_backend_stream(text: str, diagnostics: list[str] | None = None):
    reader = JsonlReader(
        direction="backend",
        diagnostics=(diagnostics.append if diagnostics is not None else None),
    )
    return reader.feed(text) + reader.finish()


def frontend_envelope(
    sequence: int,
    payload: dict,
    *,
    message_id: str | None = None,
    correlation_id: str | None = None,
) -> dict:
    line = encode_line(
        sequence,
        payload,
        message_id=message_id,
        correlation_id=correlation_id,
    )
    return json.loads(line)


class SignalingStream(io.StringIO):
    """StringIO that lets tests wait for a substring written by another thread."""

    def __init__(self) -> None:
        super().__init__()
        self._condition = threading.Condition()

    def write(self, value: str) -> int:
        count = super().write(value)
        with self._condition:
            self._condition.notify_all()
        return count

    def wait_for(self, needle: str, timeout: float = 3.0) -> bool:
        deadline = time.monotonic() + timeout
        with self._condition:
            while needle not in self.getvalue():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._condition.wait(remaining)
        return True


class ProtocolSchemaTests(unittest.TestCase):
    def test_round_trips_every_backend_event(self) -> None:
        response_types = REQUIRED_RESPONSE_CORRELATION["backend"]
        for sequence, event in enumerate(BACKEND_EVENTS):
            message_id = f"backend-{sequence}-{event['type']}"
            correlation = "frontend-request-1" if event["type"] in response_types else None
            with self.subTest(event=event["type"]):
                line = encode_backend_event(
                    sequence,
                    event,
                    message_id=message_id,
                    correlation_id=correlation,
                )
                self.assertTrue(line.endswith("\n"))
                self.assertNotIn("\n", line[:-1])
                self.assertNotIn("\r", line[:-1])
                decoded = decode_backend_event_line(line)
                self.assertEqual(decoded["version"], PROTOCOL_VERSION)
                self.assertEqual(decoded["sequence"], sequence)
                self.assertEqual(decoded["messageId"], message_id)
                self.assertEqual(decoded["payload"], event)
                if correlation is not None:
                    self.assertEqual(decoded["correlationId"], correlation)
                else:
                    self.assertNotIn("correlationId", decoded)

    def test_round_trips_every_frontend_command(self) -> None:
        for sequence, command in enumerate(FRONTEND_COMMANDS):
            message_id = f"frontend-{sequence}-{command['type']}"
            correlation = (
                "backend-approval-1"
                if command["type"] == "approval_response"
                else None
            )
            with self.subTest(command=command["type"]):
                line = encode_frontend_command(
                    sequence,
                    command,
                    message_id=message_id,
                    correlation_id=correlation,
                )
                self.assertTrue(line.endswith("\n"))
                self.assertNotIn("\n", line[:-1])
                decoded = decode_frontend_command_line(line)
                self.assertEqual(decoded["payload"], command)
                self.assertEqual(decoded["messageId"], message_id)
                if correlation is not None:
                    self.assertEqual(decoded["correlationId"], correlation)

    def test_escapes_cr_lf_and_generates_deterministic_fallback_message_id(self) -> None:
        text = "first line\nsecond line\r\nthird line"
        line = encode_line(0, {"type": "send_message", "text": text}, message_id="m1")
        self.assertEqual(line[:-1].count("\n"), 0)
        self.assertNotIn("\r", line)
        self.assertEqual(decode_frontend_command_line(line)["payload"]["text"], text)

        first = encode_line(0, {"type": "status", "status": "idle"})
        second = encode_line(0, {"type": "status", "status": "idle"})
        self.assertEqual(first, second)
        self.assertEqual(decode_backend_event_line(first)["messageId"], "msg-0-status")

    def test_malformed_lines_never_raise(self) -> None:
        malformed = [
            "",
            "   ",
            "\t\n",
            "not json",
            "{",
            "[]",
            "null",
            '"hello"',
            "123",
            '{"version":1,"sequence":NaN,"messageId":"m","payload":{"type":"cancel"}}',
            '{"version":1,"sequence":0,"messageId":"m","payload":{"type":"cancel","x":Infinity}}',
            "[" * 2500 + "]" * 2500,
        ]
        for line in malformed:
            with self.subTest(line=line[:40]):
                result = parse_protocol_line(line)
                self.assertFalse(result.ok)
                self.assertIsNone(decode_line(line))
        self.assertFalse(parse_protocol_line(None).ok)  # type: ignore[arg-type]
        self.assertEqual(parse_protocol_line("").error, "empty protocol line")
        self.assertEqual(parse_protocol_line("not json").error, "malformed JSON")

    def test_rejects_invalid_envelopes_and_validates_sequence(self) -> None:
        valid = {
            "version": 1,
            "sequence": 0,
            "messageId": "m1",
            "payload": {"type": "status", "status": "idle"},
        }
        invalid_envelopes = [
            {**valid, "version": 2},
            {**valid, "version": "1"},
            {**valid, "version": True},
            {**valid, "sequence": -1},
            {**valid, "sequence": 1.5},
            {**valid, "sequence": "0"},
            {**valid, "sequence": True},
            {**valid, "sequence": MAX_SAFE_INTEGER + 1},
            {**valid, "messageId": ""},
            {**valid, "messageId": "   "},
            {**valid, "correlationId": ""},
            {**valid, "correlationId": 42},
            {"version": 1, "sequence": 0, "messageId": "m1"},
            {**valid, "payload": None},
            {**valid, "payload": {"type": "unknown_type"}},
        ]
        for envelope in invalid_envelopes:
            with self.subTest(envelope=envelope):
                self.assertFalse(validate_envelope(envelope).ok)
                self.assertIsNone(decode_line(json.dumps(envelope)))

        self.assertTrue(validate_sequence(0).ok)
        self.assertTrue(validate_sequence(1, 0).ok)
        self.assertTrue(validate_sequence(MAX_SAFE_INTEGER).ok)
        for sequence in (-1, 1.5, True, "0", None, float("nan"), MAX_SAFE_INTEGER + 1):
            with self.subTest(sequence=sequence):
                self.assertFalse(validate_sequence(sequence).ok)  # type: ignore[arg-type]
        self.assertFalse(validate_sequence(4, 4).ok)
        self.assertFalse(validate_sequence(3, 4).ok)

    def test_direction_specific_validation(self) -> None:
        backend_line = encode_backend_event(
            0, {"type": "status", "status": "idle"}, message_id="b0"
        )
        frontend_line = encode_frontend_command(
            0, {"type": "cancel"}, message_id="f0"
        )
        self.assertIsNone(decode_backend_event_line(frontend_line))
        self.assertIsNone(decode_frontend_command_line(backend_line))
        self.assertEqual(
            decode_backend_event_line(backend_line)["payload"]["type"], "status"
        )
        self.assertEqual(
            decode_frontend_command_line(frontend_line)["payload"]["type"], "cancel"
        )
        self.assertTrue(
            validate_payload({"type": "status", "status": "idle"}, "backend").ok
        )
        self.assertFalse(
            validate_payload({"type": "status", "status": "idle"}, "frontend").ok
        )
        self.assertTrue(validate_payload({"type": "cancel"}, "frontend").ok)
        self.assertFalse(validate_payload({"type": "cancel"}, "backend").ok)
        self.assertFalse(validate_payload({"type": "nope"}).ok)
        self.assertFalse(validate_payload(None).ok)

    def test_rejects_representative_invalid_backend_events(self) -> None:
        invalid_events = [
            {
                "type": "hello",
                "sessionId": "s1",
                "cwd": "D:\\project",
                "model": "m",
                "provider": "p",
            },
            {
                "type": "hello",
                "sessionId": "",
                "cwd": "D:\\project",
                "model": "m",
                "provider": "p",
                "mode": "build",
            },
            {
                "type": "hello",
                "sessionId": "s1",
                "cwd": "D:\\project",
                "model": "m",
                "provider": "p",
                "mode": "build",
                "themes": [],
            },
            {"type": "user_message", "id": "u1", "text": ""},
            {"type": "assistant_delta", "id": "a1", "text": 42},
            {"type": "tool_end", "id": "t1", "summary": "done", "success": "yes"},
            {
                "type": "tool_end",
                "id": "t1",
                "summary": "done",
                "success": False,
                "outcome": "exploded",
            },
            {"type": "approval_required", "id": "ap1", "prompt": "Allow?", "choices": []},
            {
                "type": "approval_required",
                "id": "ap1",
                "prompt": "Allow?",
                "choices": ["yes"],
            },
            {
                "type": "approval_required",
                "id": "ap1",
                "prompt": "Allow?",
                "choices": ["once"],
                "deletionChallenge": {"kind": "folder", "expectedText": ""},
            },
            {"type": "status", "status": "busy"},
            {"type": "session_list", "sessions": "not-an-array"},
            {"type": "session_list", "sessions": [{"active": True}]},
            {"type": "theme_updated", "theme": ""},
            {"type": "command_result", "name": "help", "success": "true"},
            {"type": "command_result", "name": "Bad Name", "success": True},
            {"type": "error", "message": ""},
            {"type": "final_report", "id": "r1", "summary": "Done"},
            {"type": "shutdown_ack", "reason": 123},
            {"type": "unknown_type"},
            None,
            [],
        ]
        for event in invalid_events:
            with self.subTest(event=event):
                self.assertFalse(validate_backend_event(event).ok)

    def test_rejects_representative_invalid_frontend_commands(self) -> None:
        invalid_commands = [
            {"type": "send_message", "text": ""},
            {"type": "send_message", "text": "   "},
            {"type": "approval_response", "id": "ap1", "choice": "always"},
            {"type": "approval_response", "id": "", "choice": "once"},
            {"type": "command", "name": ""},
            {"type": "command", "name": "/help"},
            {"type": "command", "name": "help", "argument": 5},
            {"type": "resume_session", "sessionId": ""},
            {"type": "delete_session"},
            {"type": "shutdown", "reason": False},
            {"type": "unknown_command"},
            None,
        ]
        for command in invalid_commands:
            with self.subTest(command=command):
                self.assertFalse(validate_frontend_command(command).ok)

    def test_requires_correlation_ids_on_response_messages(self) -> None:
        command_result = {"type": "command_result", "name": "help", "success": True}
        line = encode_backend_event(
            0,
            command_result,
            message_id="b1",
            correlation_id="f1",
        )
        self.assertEqual(decode_backend_event_line(line)["correlationId"], "f1")
        with self.assertRaises(ProtocolValidationError):
            encode_backend_event(0, command_result, message_id="b1")
        with self.assertRaises(ProtocolValidationError):
            encode_backend_event(
                0, command_result, message_id="b1", correlation_id="   "
            )

        for event_type in ("session_list", "session_deleted", "shutdown_ack"):
            payload = (
                {"type": "session_list", "sessions": []}
                if event_type == "session_list"
                else {"type": "session_deleted", "sessionId": "s1"}
                if event_type == "session_deleted"
                else {"type": "shutdown_ack"}
            )
            with self.subTest(event_type=event_type):
                with self.assertRaises(ProtocolValidationError):
                    encode_backend_event(0, payload, message_id="b1")
                missing = {
                    "version": 1,
                    "sequence": 0,
                    "messageId": "b1",
                    "payload": payload,
                }
                self.assertIsNone(decode_backend_event_line(json.dumps(missing)))
                with_correlation = {
                    **missing,
                    "correlationId": "f1",
                }
                self.assertEqual(
                    decode_backend_event_line(json.dumps(with_correlation))[
                        "payload"
                    ]["type"],
                    event_type,
                )

        approval_response = {
            "type": "approval_response",
            "id": "ap1",
            "choice": "once",
        }
        with self.assertRaises(ProtocolValidationError):
            encode_frontend_command(0, approval_response, message_id="f1")
        encoded = encode_frontend_command(
            0,
            approval_response,
            message_id="f1",
            correlation_id="b1",
        )
        self.assertEqual(
            decode_frontend_command_line(encoded)["payload"], approval_response
        )
        missing = {
            "version": 1,
            "sequence": 0,
            "messageId": "f1",
            "payload": approval_response,
        }
        self.assertIsNone(decode_frontend_command_line(json.dumps(missing)))

    def test_encoding_rejects_invalid_inputs_with_protocol_error(self) -> None:
        for sequence in (-1, 1.5, True, MAX_SAFE_INTEGER + 1):
            with self.subTest(sequence=sequence):
                with self.assertRaises(ProtocolValidationError):
                    encode_line(sequence, {"type": "status", "status": "idle"})
        with self.assertRaises(ProtocolValidationError):
            encode_line(
                0,
                {"type": "status", "status": "idle"},
                message_id="",
            )
        with self.assertRaises(ProtocolValidationError):
            encode_line(0, {"type": "unknown"})
        with self.assertRaises(ProtocolValidationError):
            encode_line(0, {"type": "status", "status": "busy"})
        # Extra fields are tolerated by schema validation but non-JSON values
        # still fail cleanly as a protocol validation error.
        with self.assertRaises(ProtocolValidationError):
            encode_line(
                0,
                {"type": "status", "status": "idle", "extra": float("nan")},
            )
        with self.assertRaises(ProtocolValidationError):
            encode_line(
                0,
                {"type": "status", "status": "idle", "extra": object()},
            )

    def test_enforces_last_sequence_in_decode_helpers(self) -> None:
        def line_for(sequence: int) -> str:
            return json.dumps(
                {
                    "version": PROTOCOL_VERSION,
                    "sequence": sequence,
                    "messageId": f"m-{sequence}",
                    "payload": {"type": "status", "status": "idle"},
                }
            )

        self.assertTrue(validate_envelope(json.loads(line_for(0)), last_sequence=-1).ok)
        self.assertFalse(validate_envelope(json.loads(line_for(5)), last_sequence=5).ok)
        self.assertFalse(validate_envelope(json.loads(line_for(4)), last_sequence=5).ok)
        self.assertIsNone(decode_line(line_for(5), last_sequence=5))
        self.assertEqual(decode_line(line_for(6), last_sequence=5)["sequence"], 6)


class ImportPurityTests(unittest.TestCase):
    def test_backend_modules_do_not_import_terminal_or_graph_libraries(self) -> None:
        banned_prefixes = (
            "rich",
            "prompt_toolkit",
            "langgraph",
            "langchain",
        )
        for path in sorted(BACKEND_SRC.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                modules: list[str] = []
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    modules = [node.module]
                for module in modules:
                    for prefix in banned_prefixes:
                        self.assertFalse(
                            module == prefix or module.startswith(prefix + "."),
                            f"{path.name} imports banned module {module!r}",
                        )

    def test_importing_backend_is_side_effect_free_without_parent_init(self) -> None:
        # Bypass ``coding_agent/__init__.py`` (which eagerly builds the
        # LangGraph app) by providing a namespace-only parent package, then
        # prove importing the backend package emits nothing and loads no
        # terminal/graph libraries.
        code = (
            "import sys, types; "
            "pkg = types.ModuleType('coding_agent'); "
            f"pkg.__path__ = [{str(PACKAGE_SRC)!r}]; "
            "sys.modules['coding_agent'] = pkg; "
            "import coding_agent.backend as backend; "
            "banned = [name for name in sys.modules if "
            "name == 'rich' or name.startswith('rich.') or "
            "name == 'prompt_toolkit' or name.startswith('prompt_toolkit.') or "
            "name == 'langgraph' or name.startswith('langgraph.') or "
            "name == 'langchain' or name.startswith('langchain.')]; "
            "assert not banned, banned"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")


class WriterTests(unittest.TestCase):
    def test_assigns_monotonic_sequence_message_and_correlation_ids(self) -> None:
        stream = io.StringIO()
        writer = JsonlWriter(stream)
        first = writer.write({"type": "status", "status": "thinking"})
        second = writer.write(
            {"type": "command_result", "name": "help", "success": True},
            message_id="cmd-result-1",
            correlation_id="frontend-1",
        )
        self.assertEqual(first["sequence"], 0)
        self.assertEqual(first["messageId"], "msg-0-status")
        self.assertEqual(second["sequence"], 1)
        self.assertEqual(second["messageId"], "cmd-result-1")
        self.assertEqual(second["correlationId"], "frontend-1")
        self.assertEqual(writer.sequence, 2)

        envelopes = parse_backend_stream(stream.getvalue())
        self.assertEqual([env["sequence"] for env in envelopes], [0, 1])
        self.assertEqual(envelopes[1]["correlationId"], "frontend-1")

    def test_invalid_frame_does_not_consume_sequence(self) -> None:
        stream = io.StringIO()
        writer = JsonlWriter(stream)
        with self.assertRaises(ProtocolValidationError):
            writer.write({"type": "command_result", "name": "help", "success": True})
        with self.assertRaises(ProtocolValidationError):
            writer.write({"type": "status", "status": "busy"})
        self.assertEqual(writer.sequence, 0)
        self.assertEqual(stream.getvalue(), "")
        envelope = writer.write({"type": "status", "status": "idle"})
        self.assertEqual(envelope["sequence"], 0)

    def test_stream_failure_wraps_error_and_preserves_sequence(self) -> None:
        class FailingStream(io.StringIO):
            def write(self, value: str) -> int:
                raise OSError("broken pipe")

        diagnostics: list[str] = []
        writer = JsonlWriter(FailingStream(), diagnostics=diagnostics.append)
        with self.assertRaises(TransportWriteError):
            writer.write({"type": "status", "status": "idle"})
        self.assertEqual(writer.sequence, 0)
        self.assertTrue(diagnostics)
        self.assertIn("broken pipe", diagnostics[0])

    def test_flush_failure_keeps_the_written_sequence_advanced(self) -> None:
        class FlushFailingStream(io.StringIO):
            fail = False

            def flush(self) -> None:
                if self.fail:
                    raise OSError("broken pipe")
                super().flush()

        stream = FlushFailingStream()
        writer = JsonlWriter(stream)
        envelope = writer.write({"type": "status", "status": "idle"})
        self.assertEqual(envelope["sequence"], 0)
        stream.fail = True
        with self.assertRaises(TransportWriteError):
            writer.write({"type": "status", "status": "thinking"})
        # Both frames reached the stream, so the next sequence must not reuse 1.
        self.assertEqual(writer.sequence, 2)
        stream.fail = False
        third = writer.write({"type": "status", "status": "idle"})
        self.assertEqual(third["sequence"], 2)
        self.assertEqual(
            [env["sequence"] for env in parse_backend_stream(stream.getvalue())],
            [0, 1, 2],
        )

    def test_closed_writer_rejects_writes(self) -> None:
        writer = JsonlWriter(io.StringIO())
        writer.close()
        with self.assertRaises(TransportWriteError):
            writer.write({"type": "status", "status": "idle"})

    def test_writes_contain_multiline_fields_as_single_jsonl_lines(self) -> None:
        stream = io.StringIO()
        writer = JsonlWriter(stream)
        text = "alpha\nbeta\r\ngamma"
        writer.write({"type": "user_message", "id": "u1", "text": text})
        raw = stream.getvalue()
        self.assertEqual(raw.count("\n"), 1)
        self.assertNotIn("\r", raw)
        envelope = parse_backend_stream(raw)[0]
        self.assertEqual(envelope["payload"]["text"], text)

    def test_thread_safe_worker_writes_emit_atomic_monotonic_lines(self) -> None:
        stream = io.StringIO()
        writer = JsonlWriter(stream)
        thread_count = 8
        per_thread = 25
        barrier = threading.Barrier(thread_count)
        errors: list[BaseException] = []

        def worker(index: int) -> None:
            try:
                barrier.wait(3)
                for offset in range(per_thread):
                    writer.write(
                        {
                            "type": "status",
                            "status": "thinking",
                            "detail": f"thread-{index}-line-{offset}\nnext",
                        }
                    )
            except BaseException as exc:  # noqa: BLE001 - test thread capture
                errors.append(exc)

        threads = [
            threading.Thread(target=worker, args=(index,))
            for index in range(thread_count)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        self.assertEqual(errors, [])

        diagnostics: list[str] = []
        envelopes = parse_backend_stream(stream.getvalue(), diagnostics)
        self.assertEqual(diagnostics, [])
        total = thread_count * per_thread
        self.assertEqual(len(envelopes), total)
        self.assertEqual([env["sequence"] for env in envelopes], list(range(total)))
        self.assertEqual(len({env["messageId"] for env in envelopes}), total)
        self.assertEqual(stream.getvalue().count("\n"), total)
        self.assertEqual(writer.sequence, total)
        details = {env["payload"]["detail"] for env in envelopes}
        self.assertEqual(len(details), total)


class ReaderTests(unittest.TestCase):
    def _line(self, sequence: int, text: str = "hello") -> str:
        return encode_frontend_command(
            sequence,
            {"type": "send_message", "text": text},
            message_id=f"f-{sequence}",
        )

    def test_handles_arbitrary_chunking_combined_frames_and_blank_lines(self) -> None:
        text = (
            self._line(0, "one")
            + "\n"
            + self._line(1, "two")
            + "\r\n"
            + "   \n"
            + self._line(2, "three")
        )
        reader = JsonlReader(direction="frontend")
        collected: list[dict] = []
        for character in text:
            collected.extend(reader.feed(character))
        collected.extend(reader.finish())
        self.assertEqual(
            [env["payload"]["text"] for env in collected], ["one", "two", "three"]
        )
        self.assertEqual([env["sequence"] for env in collected], [0, 1, 2])
        self.assertEqual(reader.last_sequence, 2)
        self.assertTrue(reader.finished)

    def test_handles_split_multibyte_utf8_bytes(self) -> None:
        encoded = self._line(0, "héllo 😀").encode("utf-8")
        stream = io.BytesIO(encoded)
        events = list(
            JsonlReader.read_stream(stream, direction="frontend", chunk_size=1)
        )
        self.assertEqual(events[0]["payload"]["text"], "héllo 😀")

    def test_read_stream_accepts_text_and_rejects_bad_chunk_size(self) -> None:
        stream = io.StringIO(self._line(0, "hello") + self._line(1, "world"))
        events = list(
            JsonlReader.read_stream(stream, direction="frontend", chunk_size=7)
        )
        self.assertEqual(
            [event["payload"]["text"] for event in events], ["hello", "world"]
        )
        with self.assertRaises(ValueError):
            list(JsonlReader.read_stream(io.StringIO(""), chunk_size=0))
        with self.assertRaises(ValueError):
            JsonlReader(max_line_chars=0)

    def test_read_stream_delivers_complete_line_before_eof_or_full_chunk(self) -> None:
        read_fd, write_fd = os.pipe()
        stream = os.fdopen(read_fd, "r", encoding="utf-8")
        collected: list[dict] = []
        errors: list[BaseException] = []

        def consume() -> None:
            try:
                for envelope in JsonlReader.read_stream(
                    stream, direction="frontend", chunk_size=4096
                ):
                    collected.append(envelope)
            except BaseException as exc:  # noqa: BLE001 - test capture
                errors.append(exc)

        thread = threading.Thread(target=consume, daemon=True)
        thread.start()
        try:
            os.write(write_fd, (self._line(0, "interactive") + "\n").encode())
            deadline = time.monotonic() + 2
            while not collected and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertEqual(
                [event["payload"]["text"] for event in collected],
                ["interactive"],
            )
            self.assertEqual(errors, [])
        finally:
            os.close(write_fd)
            thread.join(2)
            stream.close()
        self.assertEqual(errors, [])
        self.assertFalse(thread.is_alive())

    def test_ignores_malformed_invalid_unknown_and_wrong_direction_lines(self) -> None:
        backend_line = encode_backend_event(0, {"type": "status", "status": "idle"})
        bad_lines = [
            "not json",
            "{}",
            "[]",
            json.dumps(
                {
                    "version": 2,
                    "sequence": 1,
                    "messageId": "bad",
                    "payload": {"type": "cancel"},
                }
            ),
            json.dumps(
                {
                    "version": 1,
                    "sequence": 1,
                    "messageId": "bad",
                    "payload": {"type": "send_message", "text": ""},
                }
            ),
            json.dumps(
                {
                    "version": 1,
                    "sequence": 1,
                    "messageId": "bad",
                    "payload": {"type": "unknown_type"},
                }
            ),
            backend_line,
            json.dumps(
                {
                    "version": 1,
                    "sequence": 1,
                    "messageId": "bad",
                    "payload": {
                        "type": "approval_response",
                        "id": "ap1",
                        "choice": "once",
                    },
                }
            ),
        ]
        diagnostics: list[str] = []
        reader = JsonlReader(direction="frontend", diagnostics=diagnostics.append)
        valid = self._line(0, "survives")
        envelopes = reader.feed("\n".join(bad_lines) + "\n" + valid)
        self.assertEqual(len(envelopes), 1)
        self.assertEqual(envelopes[0]["payload"]["text"], "survives")
        self.assertEqual(len(diagnostics), len(bad_lines))
        self.assertTrue(all("ignored invalid protocol line" in d for d in diagnostics))

    def test_sequence_ordering_is_enforced_for_accepted_frames(self) -> None:
        diagnostics: list[str] = []
        reader = JsonlReader(direction="frontend", diagnostics=diagnostics.append)
        text = self._line(5, "five") + self._line(4, "four") + self._line(6, "six")
        events = reader.feed(text)
        self.assertEqual(
            [event["payload"]["text"] for event in events], ["five", "six"]
        )
        self.assertEqual(reader.last_sequence, 6)
        self.assertEqual(len(diagnostics), 1)
        self.assertIn("sequence", diagnostics[0])

        lenient = JsonlReader(
            direction="frontend", diagnostics=diagnostics.append, enforce_sequence=False
        )
        all_events = lenient.feed(self._line(5, "a") + self._line(5, "b"))
        self.assertEqual([event["sequence"] for event in all_events], [5, 5])

    def test_oversized_lines_are_skipped_and_reading_recovers(self) -> None:
        diagnostics: list[str] = []
        reader = JsonlReader(
            direction="frontend",
            max_line_chars=120,
            diagnostics=diagnostics.append,
        )
        first = self._line(0, "ok")
        second = self._line(1, "also ok")
        self.assertLess(len(first), 120)
        oversized = "x" * 150
        events = reader.feed(oversized)
        self.assertEqual(events, [])
        self.assertTrue(any("oversized" in d for d in diagnostics))
        events = reader.feed("\n")
        self.assertEqual(events, [])
        events = reader.feed(first + oversized + "\n" + second)
        self.assertEqual(
            [event["payload"]["text"] for event in events], ["ok", "also ok"]
        )
        self.assertEqual(reader.last_sequence, 1)
        self.assertGreaterEqual(
            sum("oversized" in diagnostic for diagnostic in diagnostics), 2
        )

        # Trailing data after an overflow is discarded at EOF as well.
        eof_reader = JsonlReader(direction="frontend", max_line_chars=50)
        self.assertEqual(eof_reader.feed("{" + "x" * 100), [])
        self.assertEqual(eof_reader.finish(), [])

    def test_eof_flushes_final_complete_line_and_ignores_late_data(self) -> None:
        diagnostics: list[str] = []
        reader = JsonlReader(direction="frontend", diagnostics=diagnostics.append)
        final = self._line(0, "no newline").rstrip("\n")
        events = reader.feed(final)
        self.assertEqual(events, [])
        events = reader.finish()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["payload"]["text"], "no newline")
        self.assertTrue(reader.finished)
        self.assertEqual(reader.finish(), [])
        self.assertEqual(reader.feed(self._line(1, "late")), [])
        self.assertTrue(any("after EOF" in d for d in diagnostics))

    def test_eof_with_partial_malformed_line_diagnoses_without_raising(self) -> None:
        diagnostics: list[str] = []
        reader = JsonlReader(direction="frontend", diagnostics=diagnostics.append)
        self.assertEqual(reader.feed('{"version":1'), [])
        self.assertEqual(reader.finish(), [])
        self.assertEqual(len(diagnostics), 1)
        self.assertIn("malformed JSON", diagnostics[0])

    def test_invalid_chunk_types_and_broken_diagnostics_never_raise(self) -> None:
        def broken(message: str) -> None:
            raise RuntimeError("diagnostics unavailable")

        reader = JsonlReader(direction="frontend", diagnostics=broken)
        self.assertEqual(reader.feed(123), [])  # type: ignore[arg-type]
        self.assertEqual(reader.feed("not json\n"), [])
        self.assertEqual(reader.finish(), [])

    def test_stderr_diagnostics_helper_writes_prefixed_lines(self) -> None:
        stream = io.StringIO()
        log_diagnostic_stderr("something happened", stream=stream)
        self.assertEqual(stream.getvalue(), "[hashcode-backend] something happened\n")
        callback = stderr_diagnostics(stream)
        callback("second")
        self.assertIn("second", stream.getvalue())

        class Broken(io.StringIO):
            def write(self, value: str) -> int:
                raise OSError("closed")

        log_diagnostic_stderr("ignored", stream=Broken())


class RegistryTests(unittest.TestCase):
    def test_worker_waits_for_response_from_another_thread(self) -> None:
        registry = BridgeRequestRegistry()
        started = threading.Event()
        results: list[object] = []
        errors: list[BaseException] = []

        def worker() -> None:
            try:
                registry.register("worker-request", kind="approval")
                started.set()
                results.append(registry.wait("worker-request", timeout=5))
            except BaseException as exc:  # noqa: BLE001 - test thread capture
                errors.append(exc)

        thread = threading.Thread(target=worker)
        thread.start()
        self.assertTrue(started.wait(2))
        self.assertEqual(registry.pending_ids(), ("worker-request",))
        sentinel = object()
        self.assertTrue(registry.resolve("worker-request", sentinel))
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(results, [sentinel])
        self.assertEqual(registry.pending_ids(), ())

    def test_aliases_resolve_before_and_during_wait(self) -> None:
        registry = BridgeRequestRegistry()
        registry.register(
            "req-1", kind="approval", aliases=("alias-1",), metadata={"stage": "edit"}
        )
        self.assertTrue(registry.has_pending("alias-1"))
        self.assertEqual(registry.kind_of("alias-1"), "approval")
        self.assertEqual(registry.metadata_of("alias-1"), {"stage": "edit"})
        self.assertTrue(registry.resolve("alias-1", "resolved"))
        self.assertEqual(registry.wait("req-1", timeout=1), "resolved")
        self.assertEqual(registry.pending_ids(), ())

        registry.register("req-2", kind="input")
        registry.bind_alias("alias-2", "req-2")
        results: list[object] = []

        def worker() -> None:
            results.append(registry.wait("alias-2", timeout=5))

        thread = threading.Thread(target=worker)
        thread.start()
        # Resolving through the alias before the waiter consumes it must not
        # lose the result.
        self.assertTrue(registry.resolve("alias-2", "second"))
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(results, ["second"])

    def test_resolve_first_and_predicate_match_oldest_kind(self) -> None:
        registry = BridgeRequestRegistry()
        registry.register("a", kind="composer_input", metadata={"n": 1})
        registry.register("b", kind="composer_input", metadata={"n": 2})
        registry.register("c", kind="approval")
        self.assertEqual(registry.resolve_first("composer_input", "first"), "a")
        self.assertEqual(registry.wait("a", timeout=1), "first")
        self.assertEqual(
            registry.resolve_first(
                "composer_input",
                "second",
                predicate=lambda info: info.metadata.get("n") == 2,
            ),
            "b",
        )
        self.assertEqual(registry.wait("b", timeout=1), "second")
        self.assertIsNone(registry.resolve_first("missing-kind", "none"))
        self.assertEqual(registry.resolve_first("approval", "done"), "c")
        self.assertEqual(registry.wait("c", timeout=1), "done")
        self.assertEqual(registry.pending_ids(), ())

    def test_timeout_leaves_pending_and_discard_cleans_up(self) -> None:
        registry = BridgeRequestRegistry()
        registry.register("slow", kind="approval")
        with self.assertRaises(RequestTimeoutError):
            registry.wait("slow", timeout=0.02)
        self.assertTrue(registry.has_pending("slow"))
        self.assertTrue(registry.resolve("slow", "late"))
        self.assertEqual(registry.wait("slow", timeout=1), "late")

        registry.register("discard-me", kind="approval", aliases=("alias-discard",))
        self.assertTrue(registry.discard("alias-discard", "timeout"))
        self.assertFalse(registry.has_pending("discard-me"))
        self.assertNotIn("discard-me", registry.pending_ids())
        self.assertFalse(registry.discard("discard-me"))
        self.assertIsNone(registry.kind_of("alias-discard"))

    def test_close_and_eof_unblock_waiters_and_reject_new_registrations(self) -> None:
        registry = BridgeRequestRegistry()
        errors: list[BaseException] = []

        def worker() -> None:
            try:
                registry.register("pending-close", kind="approval")
                registry.wait("pending-close", timeout=5)
            except BaseException as exc:  # noqa: BLE001 - test thread capture
                errors.append(exc)

        thread = threading.Thread(target=worker)
        thread.start()
        deadline = time.monotonic() + 2
        while not registry.has_pending("pending-close") and time.monotonic() < deadline:
            time.sleep(0.001)
        registry.close("transport EOF")
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(errors), 1)
        self.assertIsInstance(errors[0], RequestCancelledError)
        self.assertIn("transport EOF", str(errors[0]))
        self.assertTrue(registry.closed)
        self.assertEqual(registry.pending_ids(), ())
        with self.assertRaises(RequestBrokerClosedError):
            registry.register("new")
        registry.close("again")
        registry.shutdown("shutdown alias")
        self.assertTrue(registry.closed)

    def test_close_clears_registry_bookkeeping_and_aliases(self) -> None:
        registry = BridgeRequestRegistry()
        registry.register("pending", kind="approval", aliases=("alias",))
        self.assertEqual(registry.pending_ids(), ("pending",))
        self.assertEqual(registry.kind_of("alias"), "approval")
        registry.close("EOF")
        self.assertIsNone(registry.kind_of("pending"))
        self.assertIsNone(registry.kind_of("alias"))
        self.assertIsNone(registry.info("pending"))
        self.assertIsNone(registry.metadata_of("alias"))
        self.assertFalse(registry.has_pending("pending"))
        # A raw pending ID still consumes its cancellation; a cleared alias is
        # treated as unknown on the now-closed broker.
        with self.assertRaises(RequestCancelledError):
            registry.wait("pending", timeout=1)
        with self.assertRaises(RequestBrokerClosedError):
            registry.wait("alias", timeout=1)
        self.assertEqual(registry.pending_ids(), ())
        with self.assertRaises(RequestBrokerClosedError):
            registry.register("after-close", kind="approval")
        registry.close("again")

    def test_cancel_all_unblocks_without_closing_registry(self) -> None:
        registry = BridgeRequestRegistry()
        registry.register("one", kind="approval")
        registry.register("two", kind="approval")
        registry.cancel_all("user cancelled")
        self.assertFalse(registry.closed)
        for request_id in ("one", "two"):
            with self.assertRaises(RequestCancelledError):
                registry.wait(request_id, timeout=1)
        registry.register("three", kind="approval")
        self.assertTrue(registry.resolve("three", "ok"))
        self.assertEqual(registry.wait("three", timeout=1), "ok")

    def test_validation_of_ids_aliases_and_snapshots(self) -> None:
        registry = BridgeRequestRegistry()
        with self.assertRaises(ValueError):
            registry.register("")
        with self.assertRaises(ValueError):
            registry.register("a", aliases=("",))
        registry.register("first", aliases=("same-alias",))
        with self.assertRaises(ValueError):
            registry.register("second", aliases=("same-alias",))
        registry.register("a", kind="x", metadata={"nested": [1]})
        with self.assertRaises(ValueError):
            registry.register("a")
        with self.assertRaises(ValueError):
            registry.bind_alias("", "a")
        with self.assertRaises(KeyError):
            registry.bind_alias("alias", "missing")
        with self.assertRaises(ValueError):
            registry.register("b", aliases=("a",))
        info = registry.info("a")
        self.assertEqual(
            info, PendingRequestInfo("a", "x", (), {"nested": [1]})
        )
        registry.resolve("a", "done")
        self.assertEqual(registry.wait("a", timeout=1), "done")


class PresentationAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_presenter()

    def tearDown(self) -> None:
        reset_presenter()

    def _adapter(
        self,
        *,
        stream: io.StringIO | None = None,
        diagnostics: list[str] | None = None,
        **kwargs,
    ) -> JsonlPresentation:
        stream = stream if stream is not None else io.StringIO()
        writer_diagnostics = (
            diagnostics.append if diagnostics is not None else None
        )
        adapter_diagnostics = (
            diagnostics.append if diagnostics is not None else None
        )
        writer = JsonlWriter(stream, diagnostics=writer_diagnostics)
        return JsonlPresentation(
            writer,
            diagnostics=adapter_diagnostics,
            id_factory=kwargs.pop("id_factory", None) or self._ids(),
            **kwargs,
        )

    @staticmethod
    def _ids():
        counter = {"n": 0}

        def factory(prefix: str) -> str:
            counter["n"] += 1
            return f"{prefix}-{counter['n']}"

        return factory

    def test_adapter_satisfies_presentation_protocol(self) -> None:
        adapter = self._adapter()
        self.assertIsInstance(adapter, Presentation)
        self.assertFalse(adapter.closed)

    def test_core_rendering_lifecycle_and_completion_events(self) -> None:
        stream = io.StringIO()
        adapter_diagnostics: list[str] = []
        adapter = self._adapter(
            stream=stream,
            diagnostics=adapter_diagnostics,
            themes=("default", "nord"),
        )
        adapter.render_header("D:\\HashCode", "build")
        adapter.begin_conversation()
        adapter.position_composer()
        adapter.clear()
        adapter.render_user_message("fix app.py")
        adapter.render_response("Done", heading="Summary")
        adapter.render_markdown("# Details")
        adapter.render_error("kaboom")
        adapter.status("Compiling", "running")
        adapter.status("Broken", "error")
        adapter.render_section("Files")
        adapter.render_marked_line("ok", "all good")
        with adapter.activity("Working", "detail") as activity:
            activity.update(label="Still working")
        adapter.reset_activity()
        self.assertFalse(adapter.toggle_tool_activity("/activity"))
        adapter.apply_theme("nord")
        adapter.render_verification(None)  # type: ignore[arg-type]
        adapter.render_task_summary(None)  # type: ignore[arg-type]
        adapter.render_tool_activity([])
        adapter.render_command_palette([])
        adapter.render_approval(None)  # type: ignore[arg-type]
        adapter.command_output("saved", style="success")
        adapter.command_output("failed", style="error")
        adapter.tool_start("call-1", "read_file", "Reading app.py", "app.py")
        adapter.tool_update("call-1", "Reading app.py (50%)")
        adapter.tool_end(
            "call-1",
            "read_file",
            summary="Read app.py",
            outcome="completed",
            success=True,
        )
        adapter.tool_end("call-2", "write_file", outcome="bad", success=False)
        adapter.set_agent_status("thinking", "Working")
        adapter.set_agent_status("not-a-status")
        adapter.render_final_report(
            "All done.",
            {"task_summary": "Fixed app.py", "execution_status": "completed"},
            heading="Build response",
        )

        diagnostics: list[str] = []
        envelopes = parse_backend_stream(stream.getvalue(), diagnostics)
        self.assertEqual(diagnostics, [])
        self.assertTrue(
            any("unknown agent status" in d for d in adapter_diagnostics)
        )
        types = [env["payload"]["type"] for env in envelopes]
        self.assertEqual(
            types,
            [
                "user_message",
                "assistant_start",
                "assistant_delta",
                "assistant_end",
                "assistant_start",
                "assistant_delta",
                "assistant_end",
                "error",
                "status",
                "status",
                "theme_updated",
                "error",
                "tool_start",
                "tool_update",
                "tool_end",
                "tool_end",
                "status",
                "assistant_start",
                "assistant_delta",
                "assistant_end",
                "final_report",
            ],
        )
        self.assertEqual([env["sequence"] for env in envelopes], list(range(len(envelopes))))
        self.assertEqual(envelopes[8]["payload"]["status"], "thinking")
        self.assertEqual(envelopes[9]["payload"]["status"], "error")
        theme_event = next(e for e in envelopes if e["payload"]["type"] == "theme_updated")
        self.assertEqual(theme_event["payload"]["themes"], ["default", "nord"])
        final_event = envelopes[-1]["payload"]
        self.assertTrue(final_event["success"])
        self.assertEqual(final_event["summary"], "Fixed app.py")
        self.assertIn("All done.", envelopes[-3]["payload"]["text"])

    def test_streaming_is_lazy_and_close_emits_end_once(self) -> None:
        stream = io.StringIO()
        adapter = self._adapter(stream=stream)
        with adapter.streaming("Title") as empty:
            empty.update(label="x")
        self.assertEqual(stream.getvalue(), "")

        with adapter.streaming("Title", visible=True) as display:
            display.append("Hello ")
            display.append("world")
        events = parse_backend_stream(stream.getvalue())
        self.assertEqual(
            [(e["payload"]["type"], e["payload"].get("text")) for e in events],
            [
                ("assistant_start", None),
                ("assistant_delta", "Hello "),
                ("assistant_delta", "world"),
                ("assistant_end", None),
            ],
        )
        self.assertEqual(
            {e["payload"]["id"] for e in events}, {"assistant-1"}
        )

    def test_approval_blocks_worker_until_correlated_frontend_response(self) -> None:
        stream = SignalingStream()
        adapter = self._adapter(stream=stream)
        request = OperationApprovalRequest(
            approval=ApprovalRequest(
                stage="edit_file",
                tool_name="replace_text",
                operation="Modify file",
                target="src/app.py",
                reason="write outside allowlist",
                arguments={"path": "src/app.py"},
            ),
            request_id="approval-request-1",
            prompt="Allow this edit?",
        )
        results: list[OperationApprovalResult] = []
        errors: list[BaseException] = []

        def worker() -> None:
            try:
                results.append(adapter.request_operation_approval(request))
            except BaseException as exc:  # noqa: BLE001 - test thread capture
                errors.append(exc)

        thread = threading.Thread(target=worker)
        thread.start()
        self.assertTrue(stream.wait_for('"approval_required"'))
        self.assertTrue(adapter.registry.has_pending("approval-request-1"))

        envelope = frontend_envelope(
            0,
            {
                "type": "approval_response",
                "id": "approval-request-1",
                "choice": "once",
                "reason": "looks good",
            },
            message_id="frontend-approval-1",
            correlation_id="approval-request-1",
        )
        self.assertTrue(adapter.handle_frontend_envelope(envelope))
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].request_id, "approval-request-1")
        self.assertEqual(results[0].choice, "once")
        self.assertFalse(results[0].eof)
        self.assertFalse(results[0].cancelled)
        self.assertEqual(adapter.registry.pending_ids(), ())

        events = parse_backend_stream(stream.getvalue())
        self.assertEqual(
            [e["payload"]["type"] for e in events],
            ["approval_required", "approval_resolved"],
        )
        required = events[0]
        resolved = events[1]
        self.assertEqual(required["messageId"], "approval-request-1")
        self.assertEqual(required["payload"]["id"], "approval-request-1")
        self.assertEqual(required["payload"]["choices"], ["once", "session", "reject"])
        self.assertEqual(required["payload"]["stage"], "edit_file")
        self.assertEqual(required["payload"]["tool"], "replace_text")
        self.assertEqual(required["payload"]["target"], "src/app.py")
        self.assertEqual(required["payload"]["reason"], "write outside allowlist")
        self.assertEqual(resolved["payload"]["choice"], "once")
        self.assertEqual(resolved["payload"]["status"], "approved")
        self.assertEqual(resolved["payload"]["message"], "looks good")

    def test_deletion_confirmation_challenge_and_rejects_unoffered_choice(self) -> None:
        stream = SignalingStream()
        adapter = self._adapter(stream=stream)
        request = DeletionConfirmationRequest(
            approval=ApprovalRequest(
                stage="delete_path",
                tool_name="delete_path",
                operation="Delete folder",
                target="tmp/data",
            ),
            request_id="delete-1",
            deletion_kind="folder",
            prompt="Type DELETE",
            expected_text="DELETE",
        )
        results: list = []

        def worker() -> None:
            results.append(adapter.request_deletion_confirmation(request))

        thread = threading.Thread(target=worker)
        thread.start()
        self.assertTrue(stream.wait_for('"approval_required"'))
        self.assertTrue(
            adapter.handle_frontend_envelope(
                frontend_envelope(
                    0,
                    {
                        "type": "approval_response",
                        "id": "delete-1",
                        "choice": "once",
                        "confirmation": "DELETE",
                    },
                    correlation_id="delete-1",
                )
            )
        )
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(results[0].answer, "DELETE")
        events = parse_backend_stream(stream.getvalue())
        challenge = events[0]["payload"]["deletionChallenge"]
        self.assertEqual(challenge["kind"], "folder")
        self.assertEqual(challenge["expectedText"], "DELETE")
        self.assertEqual(events[1]["payload"]["status"], "approved")

        # A frontend cannot approve deletion with an unoffered "session" choice.
        stream2 = SignalingStream()
        adapter2 = self._adapter(stream=stream2)
        file_request = DeletionConfirmationRequest(
            approval=ApprovalRequest(stage="delete_file", tool_name="delete_path"),
            request_id="delete-2",
            deletion_kind="file",
            prompt="Delete?",
            expected_text="",
        )
        file_results: list = []

        def worker2() -> None:
            file_results.append(adapter2.request_deletion_confirmation(file_request))

        thread2 = threading.Thread(target=worker2)
        thread2.start()
        self.assertTrue(stream2.wait_for('"approval_required"'))
        self.assertTrue(
            adapter2.handle_frontend_envelope(
                frontend_envelope(
                    0,
                    {
                        "type": "approval_response",
                        "id": "delete-2",
                        "choice": "session",
                        "confirmation": "yes",
                    },
                    correlation_id="delete-2",
                )
            )
        )
        thread2.join(5)
        self.assertFalse(thread2.is_alive())
        self.assertEqual(file_results[0].answer, "")
        events2 = parse_backend_stream(stream2.getvalue())
        self.assertEqual(events2[1]["payload"]["choice"], "reject")
        self.assertEqual(events2[1]["payload"]["status"], "rejected")

    def test_run_and_undo_approval_and_oldest_composer_input_resolution(self) -> None:
        stream = SignalingStream()
        adapter = self._adapter(stream=stream)

        run_results: list = []
        run_request = RunApprovalRequest(request_id="run-1")
        run_thread = threading.Thread(
            target=lambda: run_results.append(adapter.request_run_approval(run_request))
        )
        run_thread.start()
        self.assertTrue(stream.wait_for('"approval_required"'))
        self.assertTrue(
            adapter.handle_frontend_envelope(
                frontend_envelope(
                    0,
                    {"type": "approval_response", "id": "run-1", "choice": "once"},
                    correlation_id="run-1",
                )
            )
        )
        run_thread.join(5)
        self.assertEqual(run_results[0].answer, "yes")

        undo_results: list = []
        undo_request = UndoConfirmationRequest(request_id="undo-1", change_count=2)
        undo_thread = threading.Thread(
            target=lambda: undo_results.append(
                adapter.request_undo_confirmation(undo_request)
            )
        )
        undo_thread.start()
        self.assertTrue(stream.wait_for('"undo-1"'))
        self.assertTrue(
            adapter.handle_frontend_envelope(
                frontend_envelope(
                    1,
                    {"type": "approval_response", "id": "undo-1", "choice": "reject"},
                    correlation_id="undo-1",
                )
            )
        )
        undo_thread.join(5)
        self.assertEqual(undo_results[0].answer, "no")

        input_results: list = []
        input_request = ComposerInputRequest(request_id="input-1")
        input_thread = threading.Thread(
            target=lambda: input_results.append(
                adapter.request_composer_input(input_request)
            )
        )
        input_thread.start()
        deadline = time.monotonic() + 2
        while not adapter.registry.has_pending("input-1") and time.monotonic() < deadline:
            time.sleep(0.001)
        self.assertTrue(adapter.registry.has_pending("input-1"))
        # send_message without correlation resolves the oldest composer input.
        self.assertTrue(
            adapter.handle_frontend_envelope(
                frontend_envelope(2, {"type": "send_message", "text": "fix app.py"})
            )
        )
        input_thread.join(5)
        self.assertFalse(input_thread.is_alive())
        self.assertEqual(input_results[0].request_id, "input-1")
        self.assertEqual(input_results[0].text, "fix app.py")

    def test_command_response_resolves_pending_command_request(self) -> None:
        stream = io.StringIO()
        adapter = self._adapter(stream=stream)
        adapter.registry.register("command-wait-1", kind="command")
        envelope = frontend_envelope(
            0,
            {"type": "command", "name": "theme", "argument": "dracula"},
            message_id="frontend-command-1",
            correlation_id="command-wait-1",
        )
        self.assertTrue(adapter.handle_frontend_envelope(envelope))
        result = adapter.registry.wait("command-wait-1", timeout=1)
        self.assertEqual(
            result,
            {"type": "command", "name": "theme", "argument": "dracula"},
        )
        self.assertEqual(adapter.registry.pending_ids(), ())

        diagnostics: list[str] = []
        adapter2 = self._adapter(stream=stream, diagnostics=diagnostics)
        self.assertFalse(
            adapter2.handle_frontend_envelope(
                frontend_envelope(1, {"type": "command", "name": "status"})
            )
        )
        self.assertTrue(any("no matching pending request" in d for d in diagnostics))

    def test_timeout_unblocks_request_and_emits_cancelled_resolution(self) -> None:
        stream = io.StringIO()
        adapter = self._adapter(
            stream=stream,
            diagnostics=[],
            request_timeout=0.03,
        )
        request = OperationApprovalRequest(
            approval=ApprovalRequest(stage="edit_file", tool_name="write_file"),
            request_id="timeout-1",
            prompt="Allow?",
        )
        started = time.monotonic()
        result = adapter.request_operation_approval(request)
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 2.0)
        self.assertFalse(result.eof)
        self.assertTrue(result.cancelled)
        self.assertEqual(adapter.registry.pending_ids(), ())
        events = parse_backend_stream(stream.getvalue())
        self.assertEqual(
            [e["payload"]["type"] for e in events],
            ["approval_required", "approval_resolved"],
        )
        self.assertEqual(events[1]["payload"]["status"], "cancelled")
        self.assertEqual(events[1]["payload"]["choice"], "reject")

    def test_eof_close_unblocks_pending_waits_and_deterministically_ends_requests(self) -> None:
        stream = SignalingStream()
        adapter = self._adapter(stream=stream)
        request = OperationApprovalRequest(
            approval=ApprovalRequest(stage="edit_file", tool_name="write_file"),
            request_id="eof-1",
            prompt="Allow?",
        )
        results: list[OperationApprovalResult] = []
        errors: list[BaseException] = []

        def worker() -> None:
            try:
                results.append(adapter.request_operation_approval(request))
            except BaseException as exc:  # noqa: BLE001 - test thread capture
                errors.append(exc)

        thread = threading.Thread(target=worker)
        thread.start()
        self.assertTrue(stream.wait_for('"approval_required"'))
        adapter.handle_eof("stdin closed")
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertTrue(results[0].eof)
        self.assertFalse(results[0].cancelled)
        self.assertTrue(adapter.closed)
        self.assertEqual(adapter.registry.pending_ids(), ())
        events = parse_backend_stream(stream.getvalue())
        self.assertEqual(events[1]["payload"]["status"], "cancelled")
        self.assertEqual(
            events[1]["payload"]["message"],
            "Transport closed before a response arrived.",
        )

        # Requests made after EOF return deterministic EOF results, and legacy
        # input raises EOFError without blocking.
        composer = adapter.request_composer_input(
            ComposerInputRequest(request_id="after-eof")
        )
        self.assertTrue(composer.eof)
        approval = adapter.request_operation_approval(
            OperationApprovalRequest(
                approval=ApprovalRequest(stage="edit_file", tool_name="write_file"),
                request_id="after-eof-approval",
            )
        )
        self.assertTrue(approval.eof)
        with self.assertRaises(EOFError):
            adapter.request_input("\n")

    def test_frontend_shutdown_cancels_pending_requests_but_keeps_registry_open(self) -> None:
        stream = SignalingStream()
        diagnostics: list[str] = []
        adapter = self._adapter(stream=stream, diagnostics=diagnostics)
        request = OperationApprovalRequest(
            approval=ApprovalRequest(stage="edit_file", tool_name="write_file"),
            request_id="shutdown-1",
        )
        results: list[OperationApprovalResult] = []
        thread = threading.Thread(
            target=lambda: results.append(
                adapter.request_operation_approval(request)
            )
        )
        thread.start()
        self.assertTrue(stream.wait_for('"approval_required"'))
        self.assertFalse(
            adapter.handle_frontend_envelope(
                frontend_envelope(
                    0, {"type": "shutdown", "reason": "user exit"}
                )
            )
        )
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertFalse(results[0].eof)
        self.assertTrue(results[0].cancelled)
        self.assertFalse(adapter.closed)
        self.assertEqual(adapter.registry.pending_ids(), ())
        events = parse_backend_stream(stream.getvalue())
        self.assertEqual(events[1]["payload"]["status"], "cancelled")
        self.assertTrue(any("shutdown" in d for d in diagnostics))

    def test_handle_frontend_envelope_ignores_invalid_or_unmatched_input(self) -> None:
        stream = io.StringIO()
        diagnostics: list[str] = []
        adapter = self._adapter(stream=stream, diagnostics=diagnostics)
        self.assertFalse(adapter.handle_frontend_envelope(None))  # type: ignore[arg-type]
        self.assertFalse(
            adapter.handle_frontend_envelope(
                {
                    "version": 1,
                    "sequence": 0,
                    "messageId": "bad-approval",
                    "payload": {
                        "type": "approval_response",
                        "id": "a1",
                        "choice": "once",
                    },
                }
            )
        )
        self.assertFalse(
            adapter.handle_frontend_envelope(
                frontend_envelope(
                    1,
                    {
                        "type": "approval_response",
                        "id": "missing",
                        "choice": "once",
                    },
                    correlation_id="missing",
                )
            )
        )
        self.assertFalse(
            adapter.handle_frontend_envelope(
                frontend_envelope(2, {"type": "cancel", "reason": "stop"})
            )
        )
        self.assertTrue(any("invalid frontend envelope" in d for d in diagnostics))
        self.assertTrue(any("no matching pending request" in d for d in diagnostics))
        self.assertEqual(stream.getvalue(), "")

    def test_external_resolution_and_legacy_request_approval(self) -> None:
        stream = SignalingStream()
        adapter = self._adapter(stream=stream)
        set_presenter(adapter)
        request = OperationApprovalRequest(
            approval=ApprovalRequest(stage="edit_file", tool_name="write_file"),
            request_id="external-1",
        )
        results: list[OperationApprovalResult] = []
        thread = threading.Thread(
            target=lambda: results.append(
                adapter.request_operation_approval(request)
            )
        )
        thread.start()
        self.assertTrue(stream.wait_for('"approval_required"'))
        self.assertTrue(
            adapter.registry.resolve(
                "external-1",
                OperationApprovalResult(
                    request_id="external-1", choice="session", answer="always"
                ),
            )
        )
        thread.join(5)
        self.assertEqual(results[0].choice, "session")
        events = parse_backend_stream(stream.getvalue())
        self.assertEqual(events[1]["payload"]["choice"], "session")
        self.assertEqual(events[1]["payload"]["status"], "approved")

        legacy_results: list = []
        legacy_thread = threading.Thread(
            target=lambda: legacy_results.append(
                adapter.request_approval(
                    ApprovalRequest(stage="edit_file", tool_name="write_file")
                )
            )
        )
        legacy_thread.start()
        deadline = time.monotonic() + 2
        legacy_id = None
        while time.monotonic() < deadline:
            pending = list(
                adapter.registry.pending_of_kind("operation_approval")
            )
            if pending:
                legacy_id = pending[0]
                break
            time.sleep(0.001)
        self.assertIsNotNone(legacy_id)
        assert legacy_id is not None
        self.assertTrue(
            adapter.handle_frontend_envelope(
                frontend_envelope(
                    100,
                    {"type": "approval_response", "id": legacy_id, "choice": "once"},
                    correlation_id=legacy_id,
                )
            )
        )
        legacy_thread.join(5)
        self.assertFalse(legacy_thread.is_alive())
        self.assertTrue(legacy_results[0].approved)


class StdoutIsolationTests(unittest.TestCase):
    def test_diagnostics_and_malformed_input_never_corrupt_protocol_stdout(self) -> None:
        protocol = io.StringIO()
        diagnostics = io.StringIO()
        original_stdout = sys.stdout
        with isolated_process_stdout(
            protocol_stream=protocol,
            diagnostic_stream=diagnostics,
        ) as dedicated:
            self.assertIs(dedicated, protocol)
            self.assertIs(sys.stdout, diagnostics)
            print("stray diagnostic line from a library")
            writer = JsonlWriter(dedicated)
            adapter = JsonlPresentation(
                writer,
                diagnostics=stderr_diagnostics(diagnostics),
            )
            adapter.render_user_message("hello\nworld")
            adapter.render_response("answer\r\ncontinued")
            adapter.tool_start("call-1", "read_file", "Reading app.py", "app.py")
            adapter.status("Working", "running")
            reader = JsonlReader(
                direction="frontend",
                diagnostics=stderr_diagnostics(diagnostics),
            )
            envelopes = reader.feed(
                "not json\n"
                + json.dumps(
                    {
                        "version": 1,
                        "sequence": 0,
                        "messageId": "bad",
                        "payload": {"type": "send_message", "text": ""},
                    }
                )
                + "\n"
            )
            self.assertEqual(envelopes, [])
            self.assertEqual(reader.finish(), [])

        self.assertIs(sys.stdout, original_stdout)
        protocol_text = protocol.getvalue()
        diagnostics_text = diagnostics.getvalue()
        self.assertIn("stray diagnostic line", diagnostics_text)
        self.assertIn("malformed JSON", diagnostics_text)
        self.assertIn("ignored invalid protocol line", diagnostics_text)
        self.assertNotIn("stray diagnostic line", protocol_text)
        self.assertNotIn("ignored invalid", protocol_text)
        self.assertNotIn("\r", protocol_text)
        events = parse_backend_stream(protocol_text)
        self.assertEqual(
            [event["payload"]["type"] for event in events],
            [
                "user_message",
                "assistant_start",
                "assistant_delta",
                "assistant_end",
                "tool_start",
                "status",
            ],
        )
        self.assertEqual(events[0]["payload"]["text"], "hello\nworld")
        self.assertEqual(
            events[2]["payload"]["text"], "answer\r\ncontinued"
        )
        self.assertEqual([event["sequence"] for event in events], list(range(6)))

    def test_default_stream_helpers_follow_current_sys_streams(self) -> None:
        from coding_agent.backend.transport import (
            default_diagnostic_stream,
            default_protocol_stream,
        )

        fake_stdout = io.StringIO()
        fake_stderr = io.StringIO()
        with patch.object(sys, "stdout", fake_stdout), patch.object(
            sys, "stderr", fake_stderr
        ):
            self.assertIs(default_protocol_stream(), fake_stdout)
            self.assertIs(default_diagnostic_stream(), fake_stderr)

    def test_backend_package_never_references_events_log_as_transport(self) -> None:
        # Static sanity check: backend transport never opens files or touches
        # the independent ``events.jsonl`` audit log.
        for path in sorted(BACKEND_SRC.glob("*.py")):
            source = path.read_text(encoding="utf-8")
            self.assertNotIn("open(", source, path.name)
            self.assertNotIn("Path(", source, path.name)


if __name__ == "__main__":
    unittest.main()
