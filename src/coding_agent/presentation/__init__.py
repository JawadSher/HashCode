"""UI-agnostic presentation boundary for HashCode.

The interface lives in :mod:`coding_agent.presentation.base` and never
imports Rich or prompt_toolkit. The legacy Rich adapter lives in
:mod:`coding_agent.presentation.legacy` and is imported lazily (only when
the default presenter is requested) so that importing this package stays
free of terminal-library side effects.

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
    reset_presenter,
    set_presenter,
)

__all__ = [
    "CommandPaletteEntry",
    "LegacyRichPresentation",
    "Presentation",
    "StreamingDisplay",
    "ToolActivityEntry",
    "default_presenter_factory",
    "get_presenter",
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
