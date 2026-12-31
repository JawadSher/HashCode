"""Typed LangGraph state for the AI coding agent."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field

from . import config


class AgentLoopOutcome(StrEnum):
    """Control-flow outcome of the graph's dynamic agent-loop node."""

    PENDING = "pending"
    SKIPPED = "skipped"
    # Legacy completed value retained for backward compatibility with manually
    # constructed states and older checkpoints.
    COMPLETED = "completed"
    COMPLETED_ANSWER = "completed_answer"
    COMPLETED_CHANGES = "completed_changes"
    BLOCKED = "blocked"
    NEEDS_INPUT = "needs_input"
    INCOMPLETE = "incomplete"
    LIMIT = "limit"
    DOOM_LOOP = "doom_loop"
    CANCELLED = "cancelled"
    FAILED = "failed"


class ProposalOutcome(StrEnum):
    """Control-flow outcome of classic solution proposal generation."""

    PENDING = "pending"
    PROPOSED = "proposed"
    FAILED = "failed"


class ApplyOutcome(StrEnum):
    """Control-flow outcome of applying approved file operations."""

    PENDING = "pending"
    APPLIED = "applied"
    ALREADY_APPLIED = "already_applied"
    FAILED = "failed"
    NOT_APPROVED = "not_approved"
    READ_ONLY = "read_only"


AgentLoopOutcomeValue = Literal[
    "pending",
    "skipped",
    "completed",
    "completed_answer",
    "completed_changes",
    "blocked",
    "needs_input",
    "incomplete",
    "limit",
    "doom_loop",
    "cancelled",
    "failed",
]
ProposalOutcomeValue = Literal["pending", "proposed", "failed"]
ApplyOutcomeValue = Literal[
    "pending", "applied", "already_applied", "failed", "not_approved", "read_only"
]


class AgentState(BaseModel):
    """State maintained across LangGraph nodes throughout execution."""

    # User request and project context
    user_request: str = Field(default="", description="Raw input from the developer")
    project_directory: str | None = Field(
        default=None, description="Resolved project directory path"
    )
    current_file: str | None = Field(
        default=None, description="File currently being investigated/modified"
    )

    # Error analysis
    error_message: str | None = Field(
        default=None, description="Terminal error or traceback provided by user"
    )
    root_cause: str | None = Field(
        default=None, description="Identified root cause of the problem"
    )
    relevant_code_snippets: list[str] = Field(
        default_factory=list, description="Code snippets relevant to the problem"
    )

    # Dependency and project information
    dependency_info: dict[str, Any] = Field(
        default_factory=dict, description="Project dependencies and config"
    )

    # Web research (bounded, untrusted external summaries)
    research_results: list[str] = Field(
        default_factory=list, description="Bounded Tavily search summaries"
    )
    task_summary: str = Field(
        default="",
        description="Short rolling summary of work completed in the current task",
    )
    pending_tasks: list[str] = Field(
        default_factory=list,
        description="Remaining sub-tasks in a multi-step developer request",
    )

    # Proposed solution
    proposed_changes: str | None = Field(
        default=None, description="Description of proposed code changes"
    )
    approval_status: str = Field(
        default="pending", description="pending | approved | rejected"
    )
    planned_operations: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Structured edit operations proposed by the LLM",
    )
    operation_status: str = Field(
        default="pending",
        description="pending | generated | already_applied | no_operations",
    )
    approved_operations: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Operations approved for the current proposed solution",
    )
    approval_receipts: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Runtime-issued permission/approval receipts for operations",
    )
    modified_files: list[str] = Field(
        default_factory=list, description="Files modified during the current task"
    )
    deleted_paths: list[str] = Field(
        default_factory=list,
        description="Files/folders deleted during the current task (with backups)",
    )
    change_journal: Any = Field(
        default=None,
        exclude=True,
        description="Session-scoped change journal for safe rollback",
    )
    change_summary: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Session-scoped summary of exact changes tracked for rollback",
    )
    rollback_result: dict[str, Any] = Field(
        default_factory=dict,
        description="Result of the most recent rollback_changes call",
    )

    # Testing and validation
    test_results: str | None = Field(
        default=None, description="Output from running tests"
    )
    validation_errors: list[str] = Field(
        default_factory=list,
        description="Syntax/validation failures reported for changed files",
    )
    validation_status: str = Field(
        default="pending", description="pending | passed | failed"
    )
    verification_steps: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Structured verification evidence (inspect/diff/syntax/tests/lint)",
    )
    verification_diff: str = Field(
        default="", description="Unified diff generated for the applied changes"
    )
    verification_diagnostics: list[dict[str, Any]] = Field(
        default_factory=list,
        description=(
            "Bounded structured failure diagnostics (check, command/profile, "
            "runner, exit code, stream excerpts, failing-test hints, untrusted)"
        ),
    )
    tests_executed: bool = Field(
        default=False, description="Whether a test command actually ran"
    )
    tests_status: str = Field(
        default="not_run",
        description="not_run | unavailable | passed | failed",
    )
    tests_scope: str = Field(
        default="not_run",
        description="targeted | full | none | unavailable | not_run",
    )
    lint_status: str = Field(
        default="not_configured",
        description="not_configured | skipped | passed | failed",
    )
    lint_results: str = Field(default="", description="Linter/formatter output")
    created_files: list[str] = Field(
        default_factory=list, description="Files created during the current task"
    )
    rejected_operations: list[str] = Field(
        default_factory=list,
        description="Operations rejected by the developer for the current task",
    )
    skipped_operations: list[str] = Field(
        default_factory=list,
        description=(
            "Current-task operations skipped because they were denied, invalid, "
            "or failed"
        ),
    )

    # Retry management
    retry_count: int = Field(
        default=0, description="Number of fix-and-validate attempts"
    )
    max_retries: int = Field(
        default_factory=lambda: config.MAX_RETRIES,
        description="Maximum allowed retry attempts",
    )

    # Execution status
    execution_status: str = Field(
        default="running", description="running | completed | failed | blocked"
    )
    # Explicit workflow outcomes used for routing. execution_status remains the
    # human-readable display/event status and is never parsed as control flow.
    agent_loop_outcome: AgentLoopOutcomeValue = Field(
        default=AgentLoopOutcome.PENDING.value,
        description=(
            "pending | skipped | completed | completed_answer | "
            "completed_changes | blocked | needs_input | incomplete | limit | "
            "doom_loop | cancelled | failed"
        ),
    )
    proposal_outcome: ProposalOutcomeValue = Field(
        default=ProposalOutcome.PENDING.value,
        description="pending | proposed | failed",
    )
    apply_outcome: ApplyOutcomeValue = Field(
        default=ApplyOutcome.PENDING.value,
        description=(
            "pending | applied | already_applied | failed | not_approved | read_only"
        ),
    )

    # Intent routing: casual conversation is answered directly, while project
    # requests run project discovery, tool use, and verification.
    request_intent: str = Field(
        default="project",
        description="conversation | project — whether project analysis is needed",
    )
    direct_response: str = Field(
        default="",
        description="Direct reply for conversational messages that need no project work",
    )

    # Agent tool-loop (LLM-driven read-only exploration)
    agent_findings: str = Field(
        default="",
        description="Findings gathered by the bounded agent tool-loop",
    )
    agent_steps: int = Field(
        default=0, description="Tool-loop iterations used in this task"
    )

    # Permissions / context
    permission_mode: str = Field(default="ask", description="ask | auto | readonly")
    agent_mode: str = Field(
        default="build",
        description="build | plan | explore | review (capability restrictions)",
    )
    session_allowlist: list[str] = Field(
        default_factory=list,
        description="Tool names the user allowed for the rest of the session",
    )
    project_instructions: str = Field(
        default="", description="Loaded AGENTS.md/CLAUDE.md/README instructions"
    )
    mentioned_files: list[str] = Field(
        default_factory=list, description="Files resolved from @mentions"
    )

    # Project discovery and context engineering (Phase 5)
    project_profile: dict[str, Any] = Field(
        default_factory=dict,
        description="Compact project discovery profile (languages, frameworks, commands, Git)",
    )
    project_languages: list[str] = Field(default_factory=list)
    project_frameworks: list[str] = Field(default_factory=list)
    package_managers: list[str] = Field(default_factory=list)
    important_directories: list[str] = Field(default_factory=list)
    test_commands: list[str] = Field(default_factory=list)
    build_commands: list[str] = Field(default_factory=list)
    git_status: str = Field(default="", description="Read-only Git status summary")
    git_inspected: bool = Field(
        default=False,
        description="Whether existing Git changes were inspected before editing",
    )
    retrieved_code: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Relevant code sections retrieved for the current request",
    )
    inspected_files: list[str] = Field(
        default_factory=list,
        description="Files inspected by the runtime in this task",
    )
    context_compactions: int = Field(
        default=0, description="Number of conversation compaction passes"
    )
    context_tokens: int = Field(
        default=0, description="Estimated context tokens after the last LLM turn"
    )


# Authoritative AgentState field inventory. Fields listed here intentionally
# span sub-tasks: the selected project root, session configuration/permissions,
# the session rollback journal, and the remaining sub-task queue. Every other
# AgentState field is per-task and resets from model defaults between tasks.
SESSION_SCOPED_FIELDS: frozenset[str] = frozenset(
    {
        # Session configuration and permissions
        "project_directory",
        "agent_mode",
        "permission_mode",
        "max_retries",
        "session_allowlist",
        # Session rollback journal (change_summary mirrors the journal)
        "change_journal",
        "change_summary",
        # Remaining sub-tasks in the current developer request
        "pending_tasks",
    }
)
TASK_SCOPED_FIELDS: tuple[str, ...] = tuple(
    name for name in AgentState.model_fields if name not in SESSION_SCOPED_FIELDS
)


def initial_task_state(
    *,
    agent_mode: str = "build",
    permission_mode: str = "ask",
    max_retries: int | None = None,
) -> dict[str, Any]:
    """Build the initial state dictionary from the authoritative model defaults.

    ``change_journal`` is an excluded runtime/session object and is omitted so
    it is created lazily by the graph/runtime on first use.
    """
    state = AgentState(
        agent_mode=agent_mode,
        permission_mode=permission_mode,
        max_retries=config.MAX_RETRIES if max_retries is None else max_retries,
    )
    return {
        name: getattr(state, name)
        for name in AgentState.model_fields
        if name != "change_journal"
    }


def reset_task_state(state: AgentState) -> AgentState:
    """Reset every per-task field to its model default in place.

    Only ``SESSION_SCOPED_FIELDS`` survive so CLI initial-state construction,
    multi-sub-task transitions, and future AgentState fields cannot drift.
    """
    fresh = AgentState()
    for name in TASK_SCOPED_FIELDS:
        setattr(state, name, getattr(fresh, name))
    return state
