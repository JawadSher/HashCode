"""Thread-safe JSONL transport for the backend bridge (TASK-010).

Three concerns live here:

- :class:`JsonlWriter` serializes validated backend events to one dedicated
  text stream with strictly monotonic sequence numbers, stable message IDs,
  and optional correlation IDs. Writes are guarded by a lock and flush each
  complete line, so worker threads can emit safely.
- :class:`JsonlReader` incrementally parses frontend frames from arbitrary
  chunks, tolerating blank lines, malformed JSON, invalid envelopes, unknown
  types, non-monotonic sequences, oversized lines, and EOF. Invalid input is
  skipped and reported only through an injectable diagnostics callback, never
  by raising into the host loop.
- :func:`isolated_process_stdout` keeps stray ``print``/Rich output off the
  protocol stream in backend mode by redirecting ``sys.stdout`` to diagnostics
  (stderr) while returning the dedicated protocol stream.

Nothing in this module writes to ``events.jsonl``; the audit log remains an
independent side effect owned by the runtime.
"""

from __future__ import annotations

import codecs
import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, Mapping, TextIO

from .protocol import (
    encode_line,
    parse_protocol_line,
)

__all__ = [
    "DEFAULT_MAX_LINE_CHARS",
    "JsonlReader",
    "JsonlWriter",
    "TransportError",
    "TransportWriteError",
    "default_diagnostic_stream",
    "default_protocol_stream",
    "isolated_process_stdout",
    "log_diagnostic_stderr",
    "stderr_diagnostics",
]

DEFAULT_MAX_LINE_CHARS = 1_048_576


class TransportError(RuntimeError):
    """Base error for backend JSONL transport failures."""


class TransportWriteError(TransportError):
    """Raised when a complete protocol frame cannot be written."""


def default_protocol_stream() -> TextIO:
    """Return the process stdout handle reserved for protocol frames.

    Captured lazily (never at import time) so importing this module has no
    side effects. Backend startup should call this before redirecting
    ``sys.stdout`` and pass the result to :class:`JsonlWriter`.
    """
    return sys.stdout


def default_diagnostic_stream() -> TextIO:
    """Return the diagnostics stream (stderr); never the protocol stream."""
    return sys.stderr


def log_diagnostic_stderr(message: str, *, stream: TextIO | None = None) -> None:
    """Write one diagnostic line to stderr (or an injected diagnostic stream)."""
    target = stream if stream is not None else default_diagnostic_stream()
    try:
        target.write(f"[hashcode-backend] {message}\n")
        target.flush()
    except Exception:  # noqa: BLE001 - diagnostics must never crash the host
        pass


def stderr_diagnostics(stream: TextIO | None = None) -> Callable[[str], None]:
    """Return a diagnostics callback that logs lines to stderr."""

    def _log(message: str) -> None:
        log_diagnostic_stderr(message, stream=stream)

    return _log


@contextmanager
def isolated_process_stdout(
    *,
    protocol_stream: TextIO | None = None,
    diagnostic_stream: TextIO | None = None,
) -> Iterator[TextIO]:
    """Reserve ``protocol_stream`` for frames while stray stdout goes to diagnostics.

    Yields the dedicated protocol stream (defaults to the current
    ``sys.stdout`` captured immediately) and redirects ``sys.stdout`` to the
    diagnostic stream (defaults to ``sys.stderr``) for the duration of the
    context. Any stray ``print``, Rich console, or library output therefore
    lands on stderr and cannot corrupt emitted JSONL.
    """
    protocol = protocol_stream if protocol_stream is not None else sys.stdout
    diagnostics = (
        diagnostic_stream
        if diagnostic_stream is not None
        else default_diagnostic_stream()
    )
    previous = sys.stdout
    sys.stdout = diagnostics
    try:
        yield protocol
    finally:
        sys.stdout = previous


class JsonlWriter:
    """Thread-safe monotonic writer for validated protocol frames."""

    def __init__(
        self,
        stream: TextIO,
        *,
        lock: threading.RLock | threading.Lock | None = None,
        diagnostics: Callable[[str], None] | None = None,
        flush: bool = True,
    ) -> None:
        self._stream = stream
        self._lock = lock if lock is not None else threading.RLock()
        self._diagnostics = diagnostics
        self._flush = flush
        self._sequence = 0
        self._closed = False

    @property
    def sequence(self) -> int:
        """Return the next sequence number that will be assigned."""
        with self._lock:
            return self._sequence

    @property
    def closed(self) -> bool:
        with self._lock:
            return self._closed

    def write(
        self,
        payload: Mapping[str, Any],
        *,
        correlation_id: str | None = None,
        message_id: str | None = None,
    ) -> dict[str, Any]:
        """Validate, assign sequence/message ID, and write one complete frame.

        Returns the written envelope. Validation failures raise
        :class:`ProtocolValidationError` without consuming a sequence number;
        stream failures raise :class:`TransportWriteError` and are reported to
        diagnostics when configured.
        """
        with self._lock:
            if self._closed:
                raise TransportWriteError("protocol writer is closed")
            sequence = self._sequence
            raw_type = (
                payload.get("type") if isinstance(payload, Mapping) else None
            )
            payload_type = raw_type if isinstance(raw_type, str) else "unknown"
            resolved_message_id = (
                message_id
                if message_id is not None
                else f"msg-{sequence}-{payload_type}"
            )
            line = encode_line(
                sequence,
                payload,
                message_id=resolved_message_id,
                correlation_id=correlation_id,
            )
            try:
                self._stream.write(line)
            except Exception as exc:  # noqa: BLE001 - wrap stream failures
                self._report_write_failure(exc)
                raise TransportWriteError(
                    f"failed to write protocol frame: {exc}"
                ) from exc
            # The complete line is now in the stream; advance the sequence
            # even if the subsequent flush reports a broken pipe.
            self._sequence = sequence + 1
            if self._flush:
                try:
                    self._stream.flush()
                except Exception as exc:  # noqa: BLE001
                    self._report_write_failure(exc)
                    raise TransportWriteError(
                        f"failed to write protocol frame: {exc}"
                    ) from exc
            envelope: dict[str, Any] = {
                "version": 1,
                "sequence": sequence,
                "messageId": resolved_message_id,
            }
            if correlation_id is not None:
                envelope["correlationId"] = correlation_id
            envelope["payload"] = (
                dict(payload) if isinstance(payload, Mapping) else payload
            )
            return envelope

    def _report_write_failure(self, exc: BaseException) -> None:
        if self._diagnostics is None:
            return
        try:
            self._diagnostics(f"failed to write protocol frame: {exc}")
        except Exception:  # noqa: BLE001 - diagnostics never mask the error
            pass

    def flush(self) -> None:
        with self._lock:
            try:
                self._stream.flush()
            except Exception as exc:  # noqa: BLE001
                raise TransportWriteError(
                    f"failed to flush protocol stream: {exc}"
                ) from exc

    def close(self) -> None:
        """Mark the writer closed without closing the injected stream."""
        with self._lock:
            self._closed = True


class JsonlReader:
    """Incremental, non-throwing JSONL reader for validated protocol frames."""

    def __init__(
        self,
        *,
        direction: str | None = "frontend",
        max_line_chars: int = DEFAULT_MAX_LINE_CHARS,
        diagnostics: Callable[[str], None] | None = None,
        enforce_sequence: bool = True,
    ) -> None:
        if max_line_chars <= 0:
            raise ValueError("max_line_chars must be positive")
        self._direction = direction
        self._max_line_chars = max_line_chars
        self._diagnostics = diagnostics
        self._enforce_sequence = enforce_sequence
        self._buffer = ""
        self._overflow = False
        self._last_sequence: int | None = None
        self._finished = False
        self._byte_decoder = codecs.getincrementaldecoder("utf-8")("replace")

    @property
    def last_sequence(self) -> int | None:
        return self._last_sequence

    @property
    def finished(self) -> bool:
        return self._finished

    def _diagnose(self, message: str) -> None:
        if self._diagnostics is None:
            return
        try:
            self._diagnostics(message)
        except Exception:  # noqa: BLE001 - diagnostics never break reading
            pass

    def _process_line(self, raw_line: str, envelopes: list[dict[str, Any]]) -> None:
        if not raw_line.strip():
            return
        parsed = parse_protocol_line(
            raw_line,
            direction=self._direction,
            last_sequence=self._last_sequence if self._enforce_sequence else None,
        )
        if not parsed.ok or parsed.value is None:
            self._diagnose(
                f"ignored invalid protocol line: {parsed.error or 'unknown error'}"
            )
            return
        envelope = parsed.value
        if self._enforce_sequence:
            self._last_sequence = int(envelope["sequence"])
        envelopes.append(envelope)

    def _feed_text(self, text: str, envelopes: list[dict[str, Any]]) -> None:
        if not text:
            return
        parts = text.split("\n")
        for part in parts[:-1]:
            if self._overflow:
                # Discard the tail of an oversized line; newline resets state.
                self._overflow = False
                self._buffer = ""
                continue
            line = self._buffer + part
            self._buffer = ""
            if len(line) > self._max_line_chars:
                self._diagnose(
                    f"ignored oversized protocol line (limit {self._max_line_chars} chars)"
                )
                continue
            self._process_line(line, envelopes)
        remainder = parts[-1]
        if remainder:
            if self._overflow:
                return
            if len(self._buffer) + len(remainder) > self._max_line_chars:
                self._overflow = True
                self._buffer = ""
                self._diagnose(
                    f"ignored oversized protocol line (limit {self._max_line_chars} chars)"
                )
                return
            self._buffer += remainder

    def feed(self, chunk: str | bytes) -> list[dict[str, Any]]:
        """Consume one arbitrary chunk and return all complete valid frames."""
        envelopes: list[dict[str, Any]] = []
        if self._finished:
            self._diagnose("ignored protocol data received after EOF")
            return envelopes
        if isinstance(chunk, (bytes, bytearray)):
            text = self._byte_decoder.decode(bytes(chunk))
        elif isinstance(chunk, str):
            text = chunk
        else:
            self._diagnose(
                f"ignored protocol chunk of invalid type {type(chunk).__name__}"
            )
            return envelopes
        self._feed_text(text, envelopes)
        return envelopes

    def finish(self) -> list[dict[str, Any]]:
        """Handle EOF: flush any buffered final line and return valid frames."""
        envelopes: list[dict[str, Any]] = []
        if self._finished:
            return envelopes
        trailing = self._byte_decoder.decode(b"", final=True)
        if trailing:
            self._feed_text(trailing, envelopes)
        self._finished = True
        if self._overflow:
            self._overflow = False
            self._buffer = ""
            return envelopes
        final = self._buffer
        self._buffer = ""
        if final:
            if len(final) > self._max_line_chars:
                self._diagnose(
                    f"ignored oversized protocol line (limit {self._max_line_chars} chars)"
                )
            else:
                self._process_line(final, envelopes)
        return envelopes

    @classmethod
    def read_stream(
        cls,
        stream: Any,
        *,
        chunk_size: int = 4096,
        **kwargs: Any,
    ) -> Iterator[dict[str, Any]]:
        """Incrementally yield valid frames from a text or binary stream.

        Read by line up to ``chunk_size`` rather than issuing a single
        ``read(chunk_size)``. Buffered text streams (notably ``sys.stdin`` on
        Windows pipes) otherwise wait for the full chunk or EOF before
        returning a short interactive frame such as ``send_message`` or
        ``shutdown``.
        """
        if chunk_size <= 0:
            raise ValueError("chunk_size must be positive")
        reader = cls(**kwargs)
        read_chunk = getattr(stream, "readline", None)
        while True:
            if callable(read_chunk):
                chunk = read_chunk(chunk_size)
            else:
                chunk = stream.read(chunk_size)
            if not chunk:
                break
            for envelope in reader.feed(chunk):
                yield envelope
        for envelope in reader.finish():
            yield envelope
