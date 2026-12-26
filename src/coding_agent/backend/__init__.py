"""Private JSONL backend bridge package for HashCode (TASK-010+).

The package is import-side-effect free and never imports Rich or
prompt_toolkit. Backend stdout is reserved for protocol frames emitted by
:class:`~coding_agent.backend.transport.JsonlWriter`; diagnostics belong on
stderr and ``events.jsonl`` remains an independent audit log.
"""

from .presentation import JsonlPresentation
from .protocol import (
    PROTOCOL_VERSION,
    ProtocolValidationError,
    decode_backend_event_line,
    decode_frontend_command_line,
    decode_line,
    encode_backend_event,
    encode_frontend_command,
    encode_line,
    parse_protocol_line,
    validate_backend_event,
    validate_envelope,
    validate_frontend_command,
    validate_payload,
    validate_sequence,
)
from .registry import BridgeRequestRegistry, PendingRequestInfo
from .transport import (
    JsonlReader,
    JsonlWriter,
    TransportError,
    TransportWriteError,
    default_diagnostic_stream,
    default_protocol_stream,
    isolated_process_stdout,
    log_diagnostic_stderr,
    stderr_diagnostics,
)

__all__ = [
    "BridgeRequestRegistry",
    "JsonlPresentation",
    "JsonlReader",
    "JsonlWriter",
    "PendingRequestInfo",
    "PROTOCOL_VERSION",
    "ProtocolValidationError",
    "TransportError",
    "TransportWriteError",
    "decode_backend_event_line",
    "decode_frontend_command_line",
    "decode_line",
    "default_diagnostic_stream",
    "default_protocol_stream",
    "encode_backend_event",
    "encode_frontend_command",
    "encode_line",
    "isolated_process_stdout",
    "log_diagnostic_stderr",
    "parse_protocol_line",
    "stderr_diagnostics",
    "validate_backend_event",
    "validate_envelope",
    "validate_frontend_command",
    "validate_payload",
    "validate_sequence",
]
