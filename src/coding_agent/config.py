"""Configuration and environment variable loading for the coding agent."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import dotenv_values, load_dotenv

from .paths import (
    USER_CONFIG_KEYS,
    runtime_data_root,
    source_checkout_root,
    user_env_file,
)


def _load_local_env_files() -> None:
    """Load project .env files with existing environment variables winning.

    Installed CLI users run from any project directory, so the current working
    directory's `.env` is the primary local source. Source checkouts retain
    their historical repository-root `.env` as a fallback for keys that were
    not present in the environment or the current project's `.env`.
    """
    cwd_env = Path.cwd() / ".env"
    load_dotenv(cwd_env)
    root = source_checkout_root()
    if root is not None:
        checkout_env = root / ".env"
        try:
            same_file = checkout_env.resolve() == cwd_env.resolve()
        except OSError:
            same_file = False
        if not same_file:
            load_dotenv(checkout_env)


# Existing behavior preserved: load environment variables from .env with
# explicit environment variables taking precedence. The per-user config file
# is only a fallback for values that are still missing.
_load_local_env_files()


def load_user_env_defaults(path: Path | None = None) -> list[str]:
    """Load known HashCode keys from the per-user config if not already set."""
    config_file = path or user_env_file()
    try:
        values = dotenv_values(config_file)
    except OSError, ValueError:
        return []
    loaded: list[str] = []
    for key in sorted(USER_CONFIG_KEYS):
        value = values.get(key)
        if value is None or key in os.environ:
            continue
        os.environ[key] = value
        loaded.append(key)
    return loaded


load_user_env_defaults()

GROQ_API_KEY: str | None = os.getenv("GROQ_API_KEY")
TAVILY_API_KEY: str | None = os.getenv("TAVILY_API_KEY")

# LLM model to use with Groq.
GROQ_MODEL: str = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

# Provider name for the central LangChain model/agent factory. Existing Groq
# settings remain the default; other providers register through the factory's
# provider-neutral model configuration.
LLM_PROVIDER: str = (
    os.getenv("CODING_AGENT_LLM_PROVIDER", "groq").strip().lower() or "groq"
)

# Maximum number of fix-and-validate retry attempts. This drives the default
# AgentState.max_retries for each task, so changing it changes the effective
# per-task retry limit.
MAX_RETRIES: int = 5

# Project/runtime root for local logs. Source checkouts retain the repository
# root; installed distributions use the current working directory so logs are
# never written inside the isolated tool environment.
PROJECT_ROOT: Path = runtime_data_root()

# Structured JSONL event log (one JSON object per line). The file is shared
# append-only across tasks/sessions; reset_events() appends run markers instead
# of truncating prior or concurrent runs.
EVENTS_LOG_PATH: Path = PROJECT_ROOT / "events.jsonl"

# Debug mode: emit extra observable decision metadata (offered tools, selected
# tool arguments summary, permission inputs). It never records claimed model
# "reasoning" and never logs secrets or file contents.
DEBUG_MODE: bool = os.getenv("CODING_AGENT_DEBUG", "0").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}

# Permission mode: ask (prompt per side-effecting stage) | auto (allow all
# except destructive/denied) | readonly (deny all side effects).
PERMISSION_MODE: str = os.getenv("CODING_AGENT_PERMISSION_MODE", "ask").strip().lower()

# Agent operating mode: build | plan | explore | review. Modes control which
# tools are available and which operations are permitted at all; write access
# in build mode still follows PERMISSION_MODE and the permission rules.
AGENT_MODE: str = os.getenv("CODING_AGENT_MODE", "build").strip().lower()

# Secret-file policy: deny (default) | ask | allow. This is a separate policy
# from the permission mode so secret access must be authorized explicitly.
PERMISSION_SECRET_POLICY: str = (
    os.getenv("CODING_AGENT_SECRET_FILE_POLICY", "deny").strip().lower()
)

# Optional JSON file containing saved per-tool permission decisions, for
# example {"tool_decisions": {"replace_text": "allow"}}. No file is written
# unless the caller explicitly saves a rule.
_permission_rules_env = os.getenv("CODING_AGENT_PERMISSION_RULES_PATH", "").strip()
PERMISSION_RULES_PATH: Path | None = (
    Path(_permission_rules_env).expanduser() if _permission_rules_env else None
)

# Enable the bounded agent tool-loop node (LLM-driven tool use; Build writes
# and commands remain permission- and approval-gated).
AGENT_LOOP_ENABLED: bool = os.getenv(
    "CODING_AGENT_AGENT_LOOP", "1"
).strip().lower() not in {
    "0",
    "false",
    "no",
    "off",
}

# Opt-in web research for error analysis. Disabled by default so error requests
# route straight to the dynamic loop without an external Tavily call.
ERROR_RESEARCH_ENABLED: bool = os.getenv(
    "CODING_AGENT_ERROR_RESEARCH", "0"
).strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}

# Opt-in persistent session/checkpoint storage. Passing --session or
# --new-session to the CLI also enables persistence for that run.
PERSIST_SESSIONS: bool = os.getenv(
    "CODING_AGENT_PERSIST_SESSIONS", "0"
).strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}

# Maximum tool-loop iterations per task.
AGENT_LOOP_MAX_STEPS: int = int(os.getenv("CODING_AGENT_MAX_STEPS", "8"))

# Maximum number of tool calls the runtime will execute from a single LLM
# response. Extra calls are answered with a structured error so the model can
# re-plan instead of flooding the runtime.
AGENT_LOOP_MAX_TOOL_CALLS: int = int(os.getenv("CODING_AGENT_MAX_TOOL_CALLS", "6"))

# Stop the loop when the exact same tool call repeats this many times.
AGENT_LOOP_MAX_REPEATED_CALLS: int = int(
    os.getenv("CODING_AGENT_MAX_REPEATED_CALLS", "3")
)

# Maximum number of identical failing/denied calls that may execute while the
# target evidence and workspace version stay unchanged. Additional identical
# attempts are blocked with a short guidance envelope instead of re-executing
# or re-prompting.
AGENT_LOOP_MAX_REPEATED_FAILURES: int = int(
    os.getenv("CODING_AGENT_MAX_REPEATED_FAILURES", "1")
)

# Stop after this many repetitions of a short alternating no-progress call
# cycle (for example A, B, A, B at the same versions).
AGENT_LOOP_MAX_STAGNANT_CYCLES: int = int(
    os.getenv("CODING_AGENT_MAX_STAGNANT_CYCLES", "2")
)

# Longest alternating signature cycle considered by stagnation detection.
AGENT_LOOP_MAX_STAGNANT_CYCLE_LENGTH: int = int(
    os.getenv("CODING_AGENT_MAX_STAGNANT_CYCLE_LENGTH", "3")
)

# Maximum size of one tool result returned to the LLM (characters).
TOOL_OUTPUT_MAX_CHARS: int = int(
    os.getenv("CODING_AGENT_TOOL_OUTPUT_MAX_CHARS", "8000")
)

# Timeout for read-only tool execution (seconds). Command tools enforce their
# own subprocess timeout.
TOOL_TIMEOUT_SECONDS: int = int(os.getenv("CODING_AGENT_TOOL_TIMEOUT", "120"))

# Approximate token budget for assembled LLM context (chars / 4).
CONTEXT_TOKEN_BUDGET: int = 24000

# LLM request retry policy (transient failures only).
LLM_MAX_RETRIES: int = 3
LLM_RETRY_BASE_DELAY: float = 1.0


def validate_config() -> list[str]:
    """Return a list of missing required configuration values."""
    missing: list[str] = []
    if not GROQ_API_KEY:
        missing.append("GROQ_API_KEY")
    if not TAVILY_API_KEY:
        missing.append("TAVILY_API_KEY")
    return missing
