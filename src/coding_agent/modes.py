"""Agent operating modes with distinct capabilities and restrictions.

Permission modes (``ask`` / ``auto`` / ``readonly``) control approval prompts
for side effects. Agent modes are a separate, higher-level concept that
controls *what the agent is allowed to do at all*:

- ``build``   — implement features and modify code (writes follow permission policy)
- ``plan``    — analyze a task and produce an implementation plan (read-only)
- ``explore`` — understand a project and investigate code (strictly read-only)
- ``review``  — review code changes and report problems (no modifications)

Mode restrictions are enforced in the permission engine and in the dynamic
runtime, not merely described in the system prompt.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from .tools.registry import (
    CATEGORY_DELETION,
    CATEGORY_EDITING,
    CATEGORY_FILES,
    CATEGORY_GIT,
    CATEGORY_PROJECT,
    CATEGORY_SEARCH,
    CATEGORY_VALIDATION,
    CATEGORY_WEB,
    PERMISSION_DESTRUCTIVE,
    PERMISSION_EXECUTE,
    PERMISSION_READ,
    PERMISSION_WRITE,
    REGISTRY,
    TOOL_CATEGORIES,
)

BUILD = "build"
PLAN = "plan"
EXPLORE = "explore"
REVIEW = "review"

AGENT_MODES: tuple[str, ...] = (BUILD, PLAN, EXPLORE, REVIEW)

# Per-mode tool capabilities are derived from registry ToolSpec metadata
# (category, permission, read_only) plus a small explicit policy for opt-in
# tools and Review's safe execution surface. Both the model-facing
# ``offered_tools`` and the permission-engine ``allowed_tools`` come from these
# definitions so they cannot drift apart.
_SAFE_READ_CATEGORIES: frozenset[str] = frozenset(
    {
        CATEGORY_PROJECT,
        CATEGORY_FILES,
        CATEGORY_SEARCH,
        CATEGORY_VALIDATION,
        CATEGORY_GIT,
    }
)
_PREVIEW_READ_CATEGORIES: frozenset[str] = _SAFE_READ_CATEGORIES | {
    CATEGORY_EDITING
}
_UNOFFERED_CATEGORIES: frozenset[str] = frozenset(
    {CATEGORY_DELETION, CATEGORY_WEB}
)
_BUILD_OFFERED_PERMISSIONS: frozenset[str] = frozenset(
    {PERMISSION_READ, PERMISSION_WRITE, PERMISSION_EXECUTE}
)
_ALL_PERMISSIONS: frozenset[str] = _BUILD_OFFERED_PERMISSIONS | {
    PERMISSION_DESTRUCTIVE
}
_READ_ONLY_PERMISSIONS: frozenset[str] = frozenset({PERMISSION_READ})
# Destructive and external tools stay registered and policy-gated/opt-in, but
# are never part of a default model-facing surface.
_OPT_IN_TOOL_NAMES: frozenset[str] = frozenset({"git_restore", "tavily_search"})
# Review may execute only tests and safe validation commands. The command-level
# safe restriction is enforced by ``mode_allows_tool``; metadata alone cannot
# express that exception.
_REVIEW_SAFE_EXECUTION_TOOLS: tuple[str, ...] = ("run_tests", "run_command")


def _derive_tool_names(
    *,
    permissions: frozenset[str],
    categories: frozenset[str] | None = None,
    read_only_only: bool = False,
    explicit_tools: tuple[str, ...] = (),
    excluded_tools: Iterable[str] = (),
) -> tuple[str, ...]:
    """Return registered tool names matching a metadata capability policy."""
    explicit = set(explicit_tools)
    excluded = set(excluded_tools)
    names: list[str] = []
    for spec in REGISTRY.all():
        if spec.name in excluded:
            continue
        if spec.name in explicit:
            names.append(spec.name)
            continue
        if spec.permission not in permissions:
            continue
        if categories is not None and spec.category not in categories:
            continue
        if read_only_only and not spec.read_only:
            continue
        names.append(spec.name)
    return tuple(names)


BUILD_TOOL_NAMES: tuple[str, ...] = _derive_tool_names(
    permissions=_BUILD_OFFERED_PERMISSIONS,
    categories=frozenset(TOOL_CATEGORIES) - _UNOFFERED_CATEGORIES,
    excluded_tools=_OPT_IN_TOOL_NAMES,
)
BUILD_ALLOWED_TOOL_NAMES: tuple[str, ...] = _derive_tool_names(
    permissions=_ALL_PERMISSIONS,
)
PLAN_TOOL_NAMES: tuple[str, ...] = _derive_tool_names(
    permissions=_READ_ONLY_PERMISSIONS,
    categories=_PREVIEW_READ_CATEGORIES,
    read_only_only=True,
)
EXPLORE_TOOL_NAMES: tuple[str, ...] = _derive_tool_names(
    permissions=_READ_ONLY_PERMISSIONS,
    categories=_SAFE_READ_CATEGORIES,
    read_only_only=True,
)
REVIEW_TOOL_NAMES: tuple[str, ...] = _derive_tool_names(
    permissions=_READ_ONLY_PERMISSIONS,
    categories=_PREVIEW_READ_CATEGORIES,
    read_only_only=True,
    explicit_tools=_REVIEW_SAFE_EXECUTION_TOOLS,
)
# Backwards-compatible name for the Build model-facing surface.
STARTER_TOOL_NAMES: tuple[str, ...] = BUILD_TOOL_NAMES


@dataclass(frozen=True)
class AgentMode:
    """Capabilities and restrictions for one agent operating mode."""

    name: str
    title: str
    purpose: str
    offered_tools: tuple[str, ...]
    # Capabilities the mode may execute subject to the permission policy.
    # Every offered tool must also be allowed.
    allowed_tools: tuple[str, ...] | None
    allows_writes: bool
    allows_destructive: bool
    # "all"  -> execution tools subject to permission policy
    # "safe" -> only run_tests and safe validation commands (tests/lint/git diff)
    # "none" -> no execution tools at all
    execute_scope: str
    system_prompt: str


_BUILD_PROMPT = (
    "Agent mode: build.\n"
    "You may read and search code, inspect Git status/diffs/history, create or "
    "edit files, run tests, and inspect diffs. Before modifying files in a Git "
    "repository, inspect existing user changes (git_status/git_diff) and "
    "preserve unrelated work. Every write, destructive operation, and command "
    "remains subject to the runtime permission policy and user approval; "
    "denied calls must not be retried with different arguments. Never commit, "
    "push, or discard unrelated changes without explicit user authorization."
)

_PLAN_PROMPT = (
    "Agent mode: plan (read-only).\n"
    "Analyze the request and produce a concrete implementation plan: goals, "
    "relevant files and symbols, step-by-step changes, risks, and tests to run. "
    "Do not modify files, do not run shell commands, and do not attempt any "
    "destructive action. File writes are denied by the permission engine."
)

_EXPLORE_PROMPT = (
    "Agent mode: explore (strictly read-only).\n"
    "Understand the project structure, dependencies, and the code relevant to "
    "the request. Read files, search code, and analyze dependencies, then report "
    "what you found. Do not modify files or execute commands."
)

_REVIEW_PROMPT = (
    "Agent mode: review (no automatic modifications).\n"
    "Review the relevant changed files and diffs, identify bugs, security "
    "problems, and missing tests, and report concrete findings with file and "
    "line references. You may run tests and safe validation commands (for "
    "example git diff/status, linters, type checks). Do not modify files, do "
    "not run destructive or unrestricted shell commands, and do not attempt "
    "automatic fixes."
)

MODE_DEFINITIONS: dict[str, AgentMode] = {
    BUILD: AgentMode(
        name=BUILD,
        title="Build",
        purpose="Implement features and modify code.",
        offered_tools=BUILD_TOOL_NAMES,
        allowed_tools=BUILD_ALLOWED_TOOL_NAMES,
        allows_writes=True,
        allows_destructive=True,
        execute_scope="all",
        system_prompt=_BUILD_PROMPT,
    ),
    PLAN: AgentMode(
        name=PLAN,
        title="Plan",
        purpose="Analyze a task and create an implementation plan.",
        offered_tools=PLAN_TOOL_NAMES,
        allowed_tools=PLAN_TOOL_NAMES,
        allows_writes=False,
        allows_destructive=False,
        execute_scope="none",
        system_prompt=_PLAN_PROMPT,
    ),
    EXPLORE: AgentMode(
        name=EXPLORE,
        title="Explore",
        purpose="Understand an unfamiliar project or investigate code.",
        offered_tools=EXPLORE_TOOL_NAMES,
        allowed_tools=EXPLORE_TOOL_NAMES,
        allows_writes=False,
        allows_destructive=False,
        execute_scope="none",
        system_prompt=_EXPLORE_PROMPT,
    ),
    REVIEW: AgentMode(
        name=REVIEW,
        title="Review",
        purpose="Review code changes and identify problems.",
        offered_tools=REVIEW_TOOL_NAMES,
        allowed_tools=REVIEW_TOOL_NAMES,
        allows_writes=False,
        allows_destructive=False,
        execute_scope="safe",
        system_prompt=_REVIEW_PROMPT,
    ),
}


def normalize_mode(name: str | None) -> str:
    """Normalize a mode name, falling back to ``build`` for unknown values."""
    text = str(name or "").strip().lower()
    if text in MODE_DEFINITIONS:
        return text
    return BUILD


def get_mode(name: str | None) -> AgentMode:
    """Return the definition for an agent mode name."""
    return MODE_DEFINITIONS[normalize_mode(name)]


def mode_tool_names(name: str | None) -> tuple[str, ...]:
    """Return the policy-derived tool names offered to the model in this mode."""
    return get_mode(name).offered_tools


def mode_offers_tool(name: str | None, tool_name: str) -> tuple[bool, str]:
    """Return whether the active mode offers ``tool_name`` to the model/runtime.

    Runtime execution enforces this offered set before schema or permission
    dispatch so direct callers cannot invoke a registered tool that the active
    mode does not expose.
    """
    mode = get_mode(name)
    if tool_name in mode.offered_tools:
        return True, ""
    return (
        False,
        f"Tool '{tool_name}' is not offered in agent mode '{mode.name}'.",
    )


def mode_allows_writes(name: str | None) -> bool:
    """Return True when the mode may perform permission-gated writes."""
    return get_mode(name).allows_writes


def mode_system_prompt(name: str | None) -> str:
    """Return the mode-specific system prompt section."""
    return get_mode(name).system_prompt


def mode_denial_reason(name: str | None) -> str:
    """Return a short user-facing denial for a blocked mode."""
    mode = get_mode(name)
    return (
        f"Agent mode '{mode.name}' does not allow file modifications; "
        "no changes were applied."
    )


def mode_allows_tool(
    mode_name: str | None,
    tool_name: str,
    *,
    permission: str = "read",
    arguments: dict[str, Any] | None = None,
    command_is_safe: bool | None = None,
) -> tuple[bool, str]:
    """Decide whether a tool call is permitted by the agent mode.

    Returns ``(allowed, reason)``. This is independent of the permission
    policy for *how* an allowed side effect is approved; it only decides
    whether the active agent mode may perform this kind of operation at all.
    """
    mode = get_mode(mode_name)
    if mode.allowed_tools is not None and tool_name not in mode.allowed_tools:
        return (
            False,
            f"Tool '{tool_name}' is not available in agent mode '{mode.name}'.",
        )

    risk = str(permission or "read").strip().lower()
    if risk == "write" and not mode.allows_writes:
        return (
            False,
            f"File modifications are not allowed in agent mode '{mode.name}'.",
        )
    if risk == "destructive" and not mode.allows_destructive:
        return (
            False,
            f"Destructive operations are not allowed in agent mode '{mode.name}'.",
        )
    if risk == "execute" and mode.execute_scope != "all":
        if mode.execute_scope == "none":
            return (
                False,
                f"Command execution is not allowed in agent mode '{mode.name}'.",
            )
        if mode.execute_scope == "safe":
            if tool_name == "run_tests":
                return True, ""
            command = ""
            if isinstance(arguments, dict):
                command = str(arguments.get("command") or "")
            if command and command_is_safe:
                return True, ""
            return (
                False,
                "Only approved validation commands (tests, linters, type "
                "checks, and read-only git commands) are allowed in agent "
                f"mode '{mode.name}'.",
            )
    return True, ""


def filter_tools_for_mode(
    tools: Iterable[dict[str, Any]], mode_name: str | None
) -> list[dict[str, Any]]:
    """Restrict offered OpenAI tool definitions to the mode's policy surface."""
    mode = get_mode(mode_name)
    offered = set(mode.offered_tools)
    filtered: list[dict[str, Any]] = []
    for tool in tools:
        if not isinstance(tool, dict):
            continue
        function = tool.get("function")
        name = function.get("name") if isinstance(function, dict) else None
        if name in offered:
            filtered.append(tool)
    return filtered


__all__ = [
    "AGENT_MODES",
    "BUILD",
    "BUILD_ALLOWED_TOOL_NAMES",
    "BUILD_TOOL_NAMES",
    "EXPLORE",
    "EXPLORE_TOOL_NAMES",
    "MODE_DEFINITIONS",
    "PLAN",
    "PLAN_TOOL_NAMES",
    "REVIEW",
    "REVIEW_TOOL_NAMES",
    "STARTER_TOOL_NAMES",
    "AgentMode",
    "filter_tools_for_mode",
    "get_mode",
    "mode_allows_tool",
    "mode_allows_writes",
    "mode_denial_reason",
    "mode_offers_tool",
    "mode_system_prompt",
    "mode_tool_names",
    "normalize_mode",
]
