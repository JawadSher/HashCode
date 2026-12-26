"""Correlation registry for backend requests and frontend responses (TASK-010).

:class:`BridgeRequestRegistry` layers request kinds, arbitrary correlation
aliases (for example a protocol envelope ``messageId`` that differs from the
presentation request ID), and typed result delivery on top of the
transport-agnostic :class:`~coding_agent.presentation.broker.RequestBroker`.

Typical flow across threads:

1. The worker handling a presentation request calls ``register(request_id,
   kind=..., metadata=...)`` before emitting the outbound event.
2. ``handle_frontend...`` on the reader thread calls ``resolve(request_id,
   typed_result)`` using either the request ID, a registered alias, or
   ``resolve_first(kind, typed_result)`` for uncorrelated input such as
   ``send_message``.
3. The worker blocks in ``wait(request_id, timeout=...)`` and receives the
   result (or a deterministic cancellation/timeout error).

On EOF or frontend shutdown the owner calls ``close(reason)`` (or
``shutdown(reason)``), which cancels every pending wait and rejects future
registrations.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from ..presentation.broker import (
    RequestBroker,
    RequestBrokerClosedError,
    RequestCancelledError,
    RequestTimeoutError,
)

__all__ = [
    "BridgeRequestRegistry",
    "PendingRequestInfo",
    "RequestBrokerClosedError",
    "RequestCancelledError",
    "RequestTimeoutError",
]


@dataclass(frozen=True)
class PendingRequestInfo:
    """Metadata snapshot for one pending backend request."""

    request_id: str
    kind: str
    aliases: tuple[str, ...]
    metadata: dict[str, Any]


class BridgeRequestRegistry:
    """Thread-safe pending-request registry with aliases and kinds."""

    def __init__(
        self,
        broker: RequestBroker | None = None,
        *,
        diagnostics: Callable[[str], None] | None = None,
    ) -> None:
        self._broker = broker if broker is not None else RequestBroker()
        self._diagnostics = diagnostics
        self._lock = threading.RLock()
        self._entries: dict[str, PendingRequestInfo] = {}
        self._aliases: dict[str, str] = {}

    @property
    def broker(self) -> RequestBroker:
        return self._broker

    @property
    def closed(self) -> bool:
        return self._broker.closed

    def _diagnose(self, message: str) -> None:
        if self._diagnostics is None:
            return
        try:
            self._diagnostics(message)
        except Exception:  # noqa: BLE001
            pass

    def _lookup(self, identifier: str) -> str | None:
        with self._lock:
            if identifier in self._entries:
                return identifier
            return self._aliases.get(identifier)

    def register(
        self,
        request_id: str,
        *,
        kind: str = "request",
        aliases: Iterable[str] = (),
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        """Register a pending request ID before emitting its outbound event."""
        if not isinstance(request_id, str) or not request_id:
            raise ValueError("request_id must be non-empty")
        alias_list = tuple(aliases)
        for alias in alias_list:
            if not isinstance(alias, str) or not alias:
                raise ValueError("alias must be a non-empty string")
        with self._lock:
            for alias in alias_list:
                if alias == request_id:
                    continue
                if alias in self._entries or alias in self._aliases:
                    raise ValueError(f"duplicate pending alias {alias!r}")
            self._broker.register(request_id)
            entry = PendingRequestInfo(
                request_id=request_id,
                kind=kind or "request",
                aliases=alias_list,
                metadata=dict(metadata) if metadata is not None else {},
            )
            self._entries[request_id] = entry
            for alias in alias_list:
                if alias != request_id:
                    self._aliases[alias] = request_id

    def bind_alias(self, alias: str, request_id: str) -> None:
        """Associate an external correlation ID with a pending request."""
        if not isinstance(alias, str) or not alias:
            raise ValueError("alias must be a non-empty string")
        with self._lock:
            if request_id not in self._entries:
                raise KeyError(request_id)
            if alias == request_id:
                return
            existing = self._aliases.get(alias)
            if existing is not None and existing != request_id:
                raise ValueError(f"duplicate pending alias {alias!r}")
            if alias in self._entries and alias != request_id:
                raise ValueError(f"duplicate pending alias {alias!r}")
            self._aliases[alias] = request_id
            entry = self._entries[request_id]
            if alias not in entry.aliases:
                self._entries[request_id] = PendingRequestInfo(
                    request_id=entry.request_id,
                    kind=entry.kind,
                    aliases=entry.aliases + (alias,),
                    metadata=entry.metadata,
                )

    def resolve(self, identifier: str, result: Any) -> bool:
        """Resolve a pending request by request ID, alias, or raw broker ID."""
        with self._lock:
            target = self._lookup_locked(identifier)
        return self._broker.resolve(
            target if target is not None else identifier, result
        )

    def cancel(self, identifier: str, reason: str = "Request cancelled.") -> bool:
        """Cancel one pending request by request ID, alias, or raw broker ID."""
        with self._lock:
            target = self._lookup_locked(identifier)
        return self._broker.cancel(
            target if target is not None else identifier, reason
        )

    def resolve_first(
        self,
        kind: str,
        result: Any,
        *,
        predicate: Callable[[PendingRequestInfo], bool] | None = None,
    ) -> str | None:
        """Resolve the oldest pending request of ``kind``; return its ID."""
        with self._lock:
            for request_id in self._broker.pending_ids():
                entry = self._entries.get(request_id)
                if entry is None or entry.kind != kind:
                    continue
                if predicate is not None and not predicate(entry):
                    continue
                if self._broker.resolve(request_id, result):
                    return request_id
        return None

    def _lookup_locked(self, identifier: str) -> str | None:
        if identifier in self._entries:
            return identifier
        return self._aliases.get(identifier)

    def pending_ids(self) -> tuple[str, ...]:
        return self._broker.pending_ids()

    def pending_of_kind(self, kind: str | None = None) -> tuple[str, ...]:
        with self._lock:
            ids = self._broker.pending_ids()
            if kind is None:
                return ids
            return tuple(
                request_id
                for request_id in ids
                if self._entries.get(request_id) is not None
                and self._entries[request_id].kind == kind
            )

    def has_pending(self, identifier: str) -> bool:
        target = self._lookup(identifier)
        if target is None:
            return False
        return target in self._broker.pending_ids()

    def kind_of(self, identifier: str) -> str | None:
        target = self._lookup(identifier)
        if target is None:
            return None
        with self._lock:
            entry = self._entries.get(target)
            return entry.kind if entry is not None else None

    def metadata_of(self, identifier: str) -> dict[str, Any] | None:
        target = self._lookup(identifier)
        if target is None:
            return None
        with self._lock:
            entry = self._entries.get(target)
            return dict(entry.metadata) if entry is not None else None

    def info(self, identifier: str) -> PendingRequestInfo | None:
        target = self._lookup(identifier)
        if target is None:
            return None
        with self._lock:
            entry = self._entries.get(target)
            if entry is None:
                return None
            return PendingRequestInfo(
                request_id=entry.request_id,
                kind=entry.kind,
                aliases=entry.aliases,
                metadata=dict(entry.metadata),
            )

    def _cleanup(self, request_id: str) -> None:
        with self._lock:
            entry = self._entries.pop(request_id, None)
            if entry is None:
                return
            for alias in entry.aliases:
                if alias != request_id and self._aliases.get(alias) == request_id:
                    del self._aliases[alias]

    def wait(self, identifier: str, *, timeout: float | None = None) -> Any:
        """Block until the request is resolved, cancelled, or times out."""
        target = self._lookup(identifier)
        wait_id = target if target is not None else identifier
        try:
            result = self._broker.wait(wait_id, timeout=timeout)
        except RequestTimeoutError:
            # The pending entry and aliases stay available for a later reply.
            raise
        except (RequestCancelledError, RequestBrokerClosedError, KeyError):
            self._cleanup(wait_id)
            raise
        self._cleanup(wait_id)
        return result

    def discard(self, identifier: str, reason: str = "Request cancelled.") -> bool:
        """Cancel a pending request and remove its bookkeeping immediately."""
        with self._lock:
            target = self._lookup_locked(identifier)
        wait_id = target if target is not None else identifier
        cancelled = self._broker.cancel(wait_id, reason)
        try:
            self._broker.wait(wait_id, timeout=0)
        except (
            RequestCancelledError,
            RequestBrokerClosedError,
            RequestTimeoutError,
            KeyError,
        ):
            pass
        self._cleanup(wait_id)
        return cancelled

    def cancel_all(self, reason: str = "Request cancelled.") -> None:
        self._broker.cancel_all(reason)

    def _clear_bookkeeping(self) -> None:
        with self._lock:
            self._entries.clear()
            self._aliases.clear()

    def close(self, reason: str = "Backend transport closed.") -> None:
        """Cancel all pending requests and reject future registrations."""
        self._broker.close(reason)
        self._clear_bookkeeping()

    def shutdown(self, reason: str = "Backend transport closed.") -> None:
        """Alias for :meth:`close` used on EOF/frontend shutdown."""
        self.close(reason)
