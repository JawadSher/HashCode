"""Package version reporting from installed metadata with a source fallback."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

DISTRIBUTION_NAME = "hashcode-cli"
FALLBACK_VERSION = "1.0.0"


def get_version() -> str:
    """Return the installed distribution version, or the source fallback."""
    try:
        installed = version(DISTRIBUTION_NAME)
    except PackageNotFoundError:
        return FALLBACK_VERSION
    return installed or FALLBACK_VERSION


__version__ = get_version()
