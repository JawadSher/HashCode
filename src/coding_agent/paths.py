"""User-level configuration and runtime path helpers.

Configuration is stored under the platform user configuration directory
(``%APPDATA%/hashcode`` on Windows, ``$XDG_CONFIG_HOME/hashcode`` or
``~/.config/hashcode`` elsewhere). The existing project ``.env`` support
remains in place as the first local source; the user configuration is only a
fallback for values that are not already in the environment or project `.env`.
"""

from __future__ import annotations

import os
from pathlib import Path

APP_DIR_NAME = "hashcode"
ENV_CONFIG_FILENAME = "config.env"
JSON_CONFIG_FILENAME = "config.json"
SESSION_STORE_FILENAME = "sessions.sqlite3"
USER_CONFIG_KEYS = frozenset(
    {
        "GROQ_API_KEY",
        "TAVILY_API_KEY",
        "GROQ_MODEL",
        "CODING_AGENT_MODE",
        "CODING_AGENT_PERMISSION_MODE",
        "CODING_AGENT_SECRET_FILE_POLICY",
        "CODING_AGENT_PERMISSION_RULES_PATH",
        "CODING_AGENT_AGENT_LOOP",
        "CODING_AGENT_ERROR_RESEARCH",
        "CODING_AGENT_DEBUG",
        "CODING_AGENT_MAX_STEPS",
        "CODING_AGENT_MAX_TOOL_CALLS",
        "CODING_AGENT_MAX_REPEATED_CALLS",
        "CODING_AGENT_MAX_REPEATED_FAILURES",
        "CODING_AGENT_MAX_STAGNANT_CYCLES",
        "CODING_AGENT_MAX_STAGNANT_CYCLE_LENGTH",
        "CODING_AGENT_TOOL_OUTPUT_MAX_CHARS",
        "CODING_AGENT_TOOL_TIMEOUT",
        "CODING_AGENT_PERSIST_SESSIONS",
        "CODING_AGENT_SESSION_DB",
    }
)


def user_config_dir() -> Path:
    """Return the per-user HashCode configuration directory."""
    override = os.getenv("HASHCODE_CONFIG_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    if os.getenv("APPDATA"):
        base = Path(os.environ["APPDATA"])
    else:
        xdg_base = os.getenv("XDG_CONFIG_HOME")
        base = Path(xdg_base) if xdg_base else Path.home() / ".config"
    return base / APP_DIR_NAME


def user_env_file() -> Path:
    """Return the per-user API/configuration dotenv file path."""
    return user_config_dir() / ENV_CONFIG_FILENAME


def user_json_config_file() -> Path:
    """Return the per-user JSON preferences file path."""
    return user_config_dir() / JSON_CONFIG_FILENAME


def session_checkpoint_path() -> Path:
    """Return the persistent session store path, honoring env overrides."""
    override = os.getenv("CODING_AGENT_SESSION_DB", "").strip()
    if override:
        return Path(override).expanduser()
    return user_config_dir() / SESSION_STORE_FILENAME


def source_checkout_root() -> Path | None:
    """Return the repository root when running from a source checkout."""
    package_dir = Path(__file__).resolve().parent
    candidate = package_dir.parent.parent
    if (
        package_dir.parent.name == "src"
        and (candidate / "pyproject.toml").is_file()
        and (candidate / "src" / "coding_agent").is_dir()
    ):
        return candidate
    return None


def runtime_data_root() -> Path:
    """Return where events.jsonl should be written.

    Source checkouts keep the historical repository-root behavior. Installed
    packages write the event log in the current working directory instead of
    the read-only/isolated tool environment.
    """
    return source_checkout_root() or Path.cwd()
