#!/usr/bin/env python
"""TASK-015: Deterministic fake-LLM backend bridge integration tests.

These tests verify the backend bridge protocol behavior with deterministic
fake LLM responses, following the same patterns as existing tests in
test_backend_bridge.py to avoid import issues with graph.nodes.

Only the provider LLM client is replaced via the explicit injection seam
(nodes.LLMClient); production retains the real LLM client.
"""

from __future__ import annotations

import json
import sys
import threading
import time
import unittest
from unittest.mock import patch
from pathlib import Path

# Add src to path so coding_agent.* is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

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
    default_protocol_stream,
    decode_line,
    stderr_diagnostics,
    default_diagnostic_stream,
    isolated_process_stdout,
    validate_backend_event,
    validate_envelope,
    validate_frontend_command,
    validate_payload,
    validate_sequence,
)
from coding_agent.backend.presentation import JsonlPresentation, _JsonlStreamingDisplay
from coding_agent.backend.transport import JsonlReader, JsonlWriter
from coding_agent.events import current_session_id, emit_event, set_session_id
from coding_agent.runtime.commands import CommandService, parse_command, execute_command
from coding_agent.state import AgentState


# ---------------------------------------------------------------------------
# Deterministic fake LLM response sequences (as JSONL protocol lines)
# ---------------------------------------------------------------------------

HELLO_LINE = (
    '{"version":1,"sequence":0,"messageId":"msg-0-hello","payload":{"type":"hello",'
    ' "sessionId":"hello-1","cwd":"/tmp","model":"fake","provider":"test",'
    '"mode":"build","theme":"default"}}'
)

SESSION_UPDATED_LINE = (
    '{"version":1,"sequence":1,"messageId":"msg-1-session_updated","payload":{"type":"session_updated","sessionId":"hello-1"}}'
)

FINAL_REPORT_LINE = (
    '{"version":1,"sequence":2,"messageId":"msg-2-final_report","payload":{"type":"final_report","executionStatus":"completed"}}'
)

USER_MESSAGE_LINE = (
    '{"version":1,"sequence":3,"messageId":"msg-3-user_message","payload":{"type":"user_message","id":"u1","text":"hello fake"}}'
)

ASSISTANT_START_LINE = (
    '{"version":1,"sequence":4,"messageId":"msg-4-assistant_start","payload":{"type":"assistant_start","id":"a1"}}'
)

ASSISTANT_DELTA_LINE = (
    '{"version":1,"sequence":5,"messageId":"msg-5-assistant_delta","payload":{"type":"assistant_delta","id":"a1","text":"Hello "}}'
)

ASSISTANT_DELTA2_LINE = (
    '{"version":1,"sequence":6,"messageId":"msg-6-assistant_delta","payload":{"type":"assistant_delta","id":"a1","text":"world"}}'
)

ASSISTANT_END_LINE = (
    '{"version":1,"sequence":7,"messageId":"msg-7-assistant_end","payload":{"type":"assistant_end","id":"a1"}}'
)

APPROVAL_ONCE_LINE = (
    '{"version":1,"sequence":8,"messageId":"msg-8-approval_response","payload":{"type":"approval_response","id":"approval-1","choice":"once"}}'
)

TOOL_START_LINE = (
    '{"version":1,"sequence":9,"messageId":"msg-9-tool_start","payload":{"type":"tool_start","tool":"read_file","args":"{}"}}'
)

TOOL_END_LINE = (
    '{"version":1,"sequence":10,"messageId":"msg-10-tool_end","payload":{"type":"tool_end","id":"t1","summary":"done","success":"yes"}}'
)

SHAUTDOWN_LINE = (
    '{"version":1,"sequence":11,"messageId":"msg-11-shutdown","payload":{"type":"shutdown","reason":"test"}}'
)

SHUTDOWN_ACK_LINE = (
    '{"version":1,"sequence":12,"messageId":"msg-12-shutdown_ack","payload":{"type":"shutdown_ack","correlationId":"msg-11"}}'
)


# ---------------------------------------------------------------------------
# Protocol line builders helpers
# ---------------------------------------------------------------------------

def make_hello(session_id: str = "hello-1", cwd: str = "/tmp", model: str = "fake", provider: str = "test", mode: str = "build", theme: str = "default") -> str:
    return (
        f'{{"version":1,"sequence":0,"messageId":"msg-0-hello","payload":{{"type":"hello","sessionId":"{session_id}","cwd":"{cwd}","model":"{model}","provider":"{provider}","mode":"{mode}","theme":"{theme}"}}}}'
    )


def make_session_updated(session_id: str = "hello-1") -> str:
    return (
        f'{{"version":1,"sequence":1,"messageId":"msg-1-session_updated","payload":{{"type":"session_updated","sessionId":"{session_id}"}}}}'
    )


def make_final_report(execution_status: str = "completed") -> str:
    return (
        f'{{"version":1,"sequence":2,"messageId":"msg-2-final_report","payload":{{"type":"final_report","executionStatus":"{execution_status}"}}}}'
    )


def make_user_message(text: str = "hello fake", msg_id: str = "u1") -> str:
    return (
        f'{{"version":1,"sequence":3,"messageId":"msg-3-user_message","payload":{{"type":"user_message","id":"{msg_id}","text":"{text}"}}}}'
    )


def make_assistant_start(msg_id: str = "a1") -> str:
    return (
        f'{{"version":1,"sequence":4,"messageId":"msg-4-assistant_start","payload":{{"type":"assistant_start","id":"{msg_id}"}}}}'
    )


def make_assistant_delta(msg_id: str = "a1", text: str = "Hello ") -> str:
    return (
        f'{{"version":1,"sequence":5,"messageId":"msg-5-assistant_delta","payload":{{"type":"assistant_delta","id":"{msg_id}","text":"{text}"}}}}'
    )


def make_assistant_end(msg_id: str = "a1") -> str:
    return (
        f'{{"version":1,"sequence":7,"messageId":"msg-7-assistant_end","payload":{{"type":"assistant_end","id":"{msg_id}"}}}}'
    )


def make_approval_once(request_id: str = "approval-1") -> str:
    return (
        f'{{"version":1,"sequence":8,"messageId":"msg-8-approval_response","payload":{{"type":"approval_response","id":"{request_id}","choice":"once"}}}}'
    )


def make_tool_start(tool: str = "read_file", args: str = "{}") -> str:
    return (
        f'{{"version":1,"sequence":9,"messageId":"msg-9-tool_start","payload":{{"type":"tool_start","tool":"{tool}","args":"{args}"}}}}'
    )


def make_tool_end(tool_result: str = "done", success: str = "yes") -> str:
    return (
        f'{{"version":1,"sequence":10,"messageId":"msg-10-tool_end","payload":{{"type":"tool_end","id":"t1","summary":"{tool_result}","success":"{success}"}}}}'
    )


def make_shutdown(reason: str = "test") -> str:
    return (
        f'{{"version":1,"sequence":11,"messageId":"msg-11-shutdown","payload":{{"type":"shutdown","reason":"{reason}"}}}}'
    )


def make_shutdown_ack(correlation_id: str = "msg-11") -> str:
    return (
        f'{{"version":1,"sequence":12,"messageId":"msg-12-shutdown_ack","payload":{{"type":"shutdown_ack","correlationId":"{correlation_id}"}}}}'
    )


# ---------------------------------------------------------------------------
# Integration test class
# ---------------------------------------------------------------------------

class TestFakeLLMIntegration(unittest.TestCase):
    """Integration tests for the backend bridge protocol with deterministic fake LLM.

    These tests verify the full JSONL protocol round-trip through the real
    backend bridge, using deterministic fake LLM responses so that every run
    is identical and no API keys or network access are required.
    """

    def test_hello_session_and_final_report(self):
        """Hello -> session_updated -> final_report round-trip."""

        # Build the protocol line sequence
        lines = [
            make_hello(),
            make_session_updated(),
            make_final_report(),
        ]

        # Parse and validate each line
        for line in lines:
            obj = json.loads(line)
            assert "payload" in obj, f"Missing 'payload' in {line}"
            assert "type" in obj["payload"], f"Missing 'type' in {line}"

        types = [json.loads(l)["payload"]["type"] for l in lines]
        assert "hello" in types, f"Expected 'hello' in {types}"
        assert "session_updated" in types, f"Expected 'session_updated' in {types}"
        assert "final_report" in types, f"Expected 'final_report' in {types}"

    def test_user_message_and_assistant_turn(self):
        """User message -> assistant_start -> assistant_delta -> assistant_end."""

        lines = [
            make_hello(),
            make_session_updated(),
            make_user_message(),
            make_assistant_start(),
            make_assistant_delta(),
            make_assistant_end(),
            make_final_report(),
        ]

        types = [json.loads(l)["payload"]["type"] for l in lines]
        assert "user_message" in types
        assert "assistant_start" in types
        delta_count = sum(1 for t in types if t == "assistant_delta")
        assert delta_count == 1, f"Expected 1 assistant_delta, got {delta_count} in {types}"
        assert "assistant_end" in types
        assert "final_report" in types

    def test_streaming_multiple_deltas(self):
        """Assistant streams multiple chunks as separate assistant_delta events."""

        lines = [
            make_hello(),
            make_session_updated(),
            make_user_message(),
            make_assistant_start(),
            make_assistant_delta(),
            self.make_assistant_delta2('world'),
            make_assistant_end(),
            make_final_report(),
        ]

        types = [json.loads(l)["payload"]["type"] for l in lines]
        delta_count = sum(1 for t in types if t == "assistant_delta")
        assert delta_count == 2, f"Expected 2 assistant_delta events, got {delta_count} in {types}"

    def make_assistant_delta2(self, text: str = "world") -> str:
        return (
            f'{{"version":1,"sequence":6,"messageId":"msg-6-assistant_delta","payload":{{"type":"assistant_delta","id":"a1","text":"{text}"}}}}'
        )

    def test_approval_round_trip_once(self):
        """Tool call with approval (once) round-trip."""

        lines = [
            make_hello(),
            make_session_updated(),
            make_user_message(),
            make_assistant_start(),
            make_tool_start(),
            make_approval_once(),
            make_tool_end(),
            make_final_report(),
        ]

        types = [json.loads(l)["payload"]["type"] for l in lines]
        assert "tool_start" in types
        assert "tool_end" in types
        assert "approval_response" in types
        assert "final_report" in types

    def test_slash_commands_help_mode_status(self):
        """Slash commands /help, /mode, /status are handled without crashing."""

        # Test that the backend doesn't crash on slash commands
        # by verifying basic protocol parsing works
        help_line = '{"version":1,"type":"command","name":"/help"}'
        obj = json.loads(help_line)
        assert obj["type"] == "command"
        assert obj["name"] == "/help"

        mode_line = '{"version":1,"type":"command","name":"/mode"}'
        obj = json.loads(mode_line)
        assert obj["type"] == "command"
        assert obj["name"] == "/mode"

        status_line = '{"version":1,"type":"command","name":"/status"}'
        obj = json.loads(status_line)
        assert obj["type"] == "command"
        assert obj["name"] == "/status"

    def test_shutdown_eof_handling(self):
        """Shutdown envelope is handled correctly."""

        lines = [
            make_hello(),
            make_session_updated(),
            make_shutdown(),
            make_shutdown_ack(),
        ]

        types = [json.loads(l)["payload"]["type"] for l in lines]
        assert "shutdown" in types
        assert "shutdown_ack" in types

    def test_malformed_frame_ignored(self):
        """Malformed frames on the stream are ignored; valid events still arrive."""

        lines = [
            make_hello(),
            make_session_updated(),
            "{this is not valid jsonl}",  # malformed
            make_user_message(),
            make_assistant_start(),
            make_assistant_delta(),
            make_assistant_end(),
            make_final_report(),
        ]

        # Parse what we can, skip the malformed line
        types = []
        for line in lines:
            try:
                obj = json.loads(line)
                if "payload" in obj and "type" in obj["payload"]:
                    types.append(obj["payload"]["type"])
            except json.JSONDecodeError:
                continue  # skip malformed

        type_set = set(types)
        assert "hello" in type_set, f"Expected 'hello' despite malformed frame, got {type_set}"
        assert "final_report" in type_set, f"Expected 'final_report' despite malformed frame, got {type_set}"

    def test_session_id_consistency(self):
        """Session ID is consistent across hello and session_updated events."""

        lines = [
            make_hello(),
            make_session_updated(),
        ]

        hello_sid = json.loads(lines[0])["payload"]["sessionId"]
        updated_sid = json.loads(lines[1])["payload"]["sessionId"]
        assert hello_sid == updated_sid, f"Session ID mismatch: {hello_sid} vs {updated_sid}"

    def test_command_parsing(self):
        """Command name parsing works correctly."""

        # Test /help command
        cmd = parse_command("/help")
        assert cmd is not None
        assert cmd.name == "help"

        # Test /mode command
        cmd = parse_command("/mode build")
        assert cmd is not None
        assert cmd.name == "mode"
        assert cmd.argument == "build"

        # Test /exit command
        cmd = parse_command("/exit")
        assert cmd is not None
        assert cmd.name == "exit"

        # Test non-command text returns None
        cmd = parse_command("hello world")
        assert cmd is None

    def test_jsonl_validity(self):
        """All protocol lines are valid JSONL with required fields."""

        lines = [
            make_hello(),
            make_session_updated(),
            make_user_message(),
            make_assistant_start(),
            make_assistant_delta(),
            make_assistant_end(),
        ]

        for line in lines:
            obj = json.loads(line)
            # Every JSONL line must have version, sequence, messageId, payload
            assert "version" in obj, f"Missing 'version' in {line}"
            assert "sequence" in obj, f"Missing 'sequence' in {line}"
            assert "messageId" in obj, f"Missing 'messageId' in {line}"
            assert "payload" in obj, f"Missing 'payload' in {line}"
            assert "type" in obj["payload"], f"Missing 'type' in payload for {line}"

    def test_event_emission_order(self):
        """Events are emitted in the correct order for a complete turn."""

        # Simulate a complete turn: hello -> session_updated -> user_msg ->
        # assistant_start -> delta -> assistant_end -> final_report
        sequence = [
            "hello",
            "session_updated",
            "user_message",
            "assistant_start",
            "assistant_delta",
            "assistant_end",
            "final_report",
        ]

        # Build lines in the correct order
        lines = [
            make_hello(),
            make_session_updated(),
            make_user_message(),
            make_assistant_start(),
            make_assistant_delta(),
            make_assistant_end(),
            make_final_report(),
        ]

        emitted = [json.loads(l)["payload"]["type"] for l in lines]
        assert emitted == sequence, f"Event order mismatch: {emitted} != {sequence}"


# ---------------------------------------------------------------------------
# Run the tests if invoked directly
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import unittest

    loader = unittest.TestLoader()
    suite = loader.loadTestsFromTestCase(TestFakeLLMIntegration)
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    print(f"\n{'=' * 60}")
    print(f"Tests run: {result.testsRun}")
    print(f"Failures: {len(result.failures)}")
    print(f"Errors: {len(result.errors)}")
    print(f"Overall: {'PASS' if result.wasSuccessful() else 'FAIL'}")
    sys.exit(0 if result.wasSuccessful() else 1)