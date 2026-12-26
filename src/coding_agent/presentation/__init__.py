"""UI-agnostic presentation boundary for HashCode.

The interface lives in :mod:`coding_agent.presentation.base` and never
imports Rich or prompt_toolkit. The legacy Rich adapter lives in
:mod:`coding_agent.presentation.legacy` and is imported lazily (only when
the default presenter is requested) so that importing this package stays
free of terminal-library side effects.

Typed request/result contracts live in
:mod:`coding_agent.presentation.requests`, and
:class:`coding_agent.presentation.broker.RequestBroker` is the
thread-safe correlation primitive future transports can use to match
blocking requests with responses from another thread.

Typical usage::

    from coding_agent.presentation import get_presenter

    get_presenter().status("Compiling", "running")
"""

from .base import (
    CommandPaletteEntry,
    Presentation,
    StreamingDisplay,
    ToolActivityEntry,
    default_presenter_factory,
    get_presenter,
    presenter_scope,
    reset_presenter,
    set_presenter,
)
from .broker import (
    RequestBroker,
    RequestBrokerClosedError,
    RequestBrokerError,
    RequestCancelledError,
    RequestTimeoutError,
)
from .requests import (
    ComposerInputRequest,
    ComposerInputResult,
    DeletionConfirmationRequest,
    DeletionConfirmationResult,
    OperationApprovalRequest,
    OperationApprovalResult,
    RunApprovalRequest,
    RunApprovalResult,
    UndoConfirmationRequest,
    UndoConfirmationResult,
    new_request_id,
)

__all__ = [
    "CommandPaletteEntry",
    "ComposerInputRequest",
    "ComposerInputResult",
    "DeletionConfirmationRequest",
    "DeletionConfirmationResult",
    "LegacyRichPresentation",
    "OperationApprovalRequest",
    "OperationApprovalResult",
    "Presentation",
    "RequestBroker",
    "RequestBrokerClosedError",
    "RequestBrokerError",
    "RequestCancelledError",
    "RequestTimeoutError",
    "RunApprovalRequest",
    "RunApprovalResult",
    "StreamingDisplay",
    "ToolActivityEntry",
    "UndoConfirmationRequest",
    "UndoConfirmationResult",
    "default_presenter_factory",
    "get_presenter",
    "new_request_id",
    "presenter_scope",
    "reset_presenter",
    "set_presenter",
]


def __getattr__(name: str):
    # Lazy re-export: the legacy adapter is only resolved when explicitly
    # referenced, keeping package import free of Rich/prompt_toolkit.
    if name == "LegacyRichPresentation":
        from .legacy import LegacyRichPresentation

        return LegacyRichPresentation
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
