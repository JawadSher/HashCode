"""Thread-safe correlation primitive for blocking presentation requests.

A request adapter (presentation implementation) can use :class:`RequestBroker`
to connect a blocking backend call with a response produced by another thread
(for example, a JSONL reader thread that receives a frontend approval):
the backend worker registers the request ID and waits, while the transport
thread resolves the pending ID with the typed result. This module is
transport-agnostic and imports no terminal or protocol libraries.

Synchronization expectations
----------------------------
- ``register(request_id)`` must happen before the ID can be resolved or
  waited on; stable IDs come from
  :func:`coding_agent.presentation.requests.new_request_id`.
- A result may be resolved before ``wait`` starts: the resolved entry stays
  pending until a waiter consumes it, so there is no lost-wakeup race.
- Exactly one waiter should consume each request ID.
- ``cancel`` / ``cancel_all`` / ``close`` unblock waiting threads
  deterministically with :class:`RequestCancelledError` (or
  :class:`RequestBrokerClosedError` for post-close registration/unknown wait).
- ``wait`` supports a timeout for defensive callers; on timeout the pending
  entry remains available for a later resolve/cancel.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any

__all__ = [
    "RequestBroker",
    "RequestBrokerClosedError",
    "RequestBrokerError",
    "RequestCancelledError",
    "RequestTimeoutError",
]


class RequestBrokerError(RuntimeError):
    """Base error for request broker failures."""


class RequestBrokerClosedError(RequestBrokerError):
    """Raised when a request is registered on or waits on a closed broker."""


class RequestCancelledError(RequestBrokerError):
    """Raised when a pending request is cancelled before a result arrives."""


class RequestTimeoutError(TimeoutError):
    """Raised when a bounded wait for a response times out."""


@dataclass
class _PendingRequest:
    result: Any = None
    error: BaseException | None = None
    done: bool = False


class RequestBroker:
    """Thread-safe registry mapping request IDs to waitable results."""

    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._pending: dict[str, _PendingRequest] = {}
        self._closed = False
        self._close_reason = ""

    @property
    def closed(self) -> bool:
        with self._condition:
            return self._closed

    def pending_ids(self) -> tuple[str, ...]:
        """Return registered request IDs that have not been consumed yet."""
        with self._condition:
            return tuple(self._pending)

    def register(self, request_id: str) -> None:
        """Register a pending request ID before emitting the request."""
        if not request_id:
            raise ValueError("request_id must be non-empty")
        with self._condition:
            if self._closed:
                raise RequestBrokerClosedError(self._close_reason)
            if request_id in self._pending:
                raise ValueError(f"duplicate pending request_id {request_id!r}")
            self._pending[request_id] = _PendingRequest()

    def resolve(self, request_id: str, result: Any) -> bool:
        """Deliver ``result`` to the waiter for ``request_id``.

        Returns ``True`` when a pending unresolved request was completed and
        ``False`` for an unknown, already-resolved, or already-cancelled ID.
        """
        with self._condition:
            pending = self._pending.get(request_id)
            if pending is None or pending.done:
                return False
            pending.result = result
            pending.done = True
            self._condition.notify_all()
            return True

    def cancel(self, request_id: str, reason: str = "Request cancelled.") -> bool:
        """Cancel one pending request, unblocking any waiter with an error."""
        with self._condition:
            pending = self._pending.get(request_id)
            if pending is None or pending.done:
                return False
            pending.error = RequestCancelledError(reason)
            pending.done = True
            self._condition.notify_all()
            return True

    def cancel_all(self, reason: str = "Request cancelled.") -> None:
        """Cancel every unresolved request without closing the broker."""
        with self._condition:
            for pending in self._pending.values():
                if not pending.done:
                    pending.error = RequestCancelledError(reason)
                    pending.done = True
            self._condition.notify_all()

    def close(self, reason: str = "Request broker closed.") -> None:
        """Reject future registrations and cancel every unresolved wait."""
        with self._condition:
            if self._closed:
                return
            self._closed = True
            self._close_reason = reason
            for pending in self._pending.values():
                if not pending.done:
                    pending.error = RequestCancelledError(reason)
                    pending.done = True
            self._condition.notify_all()

    def wait(self, request_id: str, *, timeout: float | None = None) -> Any:
        """Block until ``request_id`` is resolved, cancelled, or times out."""
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._condition:
            pending = self._pending.get(request_id)
            if pending is None:
                if self._closed:
                    raise RequestBrokerClosedError(self._close_reason)
                raise KeyError(request_id)
            while not pending.done:
                if deadline is not None:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise RequestTimeoutError(
                            f"Timed out waiting for response to request {request_id!r}."
                        )
                    self._condition.wait(remaining)
                else:
                    self._condition.wait()
            del self._pending[request_id]
            error = pending.error
            result = pending.result
        if error is not None:
            raise error
        return result
