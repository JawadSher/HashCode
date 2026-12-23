"""Conditional edges for the AI coding agent LangGraph workflow."""

from __future__ import annotations

from .. import config as _config
from ..modes import mode_allows_writes
from ..state import (
    AgentLoopOutcome,
    AgentState,
    ApplyOutcome,
    ProposalOutcome,
)

ERROR_RESEARCH_ENABLED = _config.ERROR_RESEARCH_ENABLED
_INITIAL_ERROR_RESEARCH_ENABLED = ERROR_RESEARCH_ENABLED


def _error_research_enabled() -> bool:
    """Resolve the error-research switch, honoring config/test overrides."""
    if ERROR_RESEARCH_ENABLED != _INITIAL_ERROR_RESEARCH_ENABLED:
        return bool(ERROR_RESEARCH_ENABLED)
    return bool(_config.ERROR_RESEARCH_ENABLED)


def route_after_inspect(state: AgentState) -> str:
    """Route project inspection toward error analysis or the dynamic tool loop."""
    category = state.dependency_info.get("input_category", "request")
    if category == "error":
        return "investigate_error"
    return "agent_loop"


def route_after_user_input(state: AgentState) -> str:
    """Route after user input — exit, reply conversationally, or work on project."""
    if state.execution_status == "exited":
        return "final_report"
    if state.request_intent == "conversation":
        return "direct_response"
    return "analyze_request"


def route_after_investigate(state: AgentState) -> str:
    """Route after error investigation.

    By default the root-cause analysis goes straight to the dynamic agent
    loop. Web research is opt-in via ``CODING_AGENT_ERROR_RESEARCH`` and keeps
    the existing ``research_problem`` node as the only external-search path.
    """
    if not state.root_cause:
        return "propose_solution"
    if _error_research_enabled():
        return "research_problem"
    return "agent_loop"


def route_after_research(state: AgentState) -> str:
    """Route after optional research; failures never block the agent loop."""
    return "agent_loop"


def route_after_agent_loop(state: AgentState) -> str:
    """Route each explicit dynamic-loop outcome to its deterministic next node.

    Completed Build-mode answers without changes are reported directly, while
    provider/response failures terminate directly. A loop stopped by a
    safeguard (limit, doom loop, cancellation) never falls into the
    proposal/edit-generation flow: changed files go to validation, and
    no-change stops report partial findings/status directly. Skipped/pending
    loops and completed non-Build loops use the classic proposal path so
    existing mode behavior is preserved.
    """
    outcome = state.agent_loop_outcome
    changed = bool(state.modified_files or state.deleted_paths)
    if outcome in {
        AgentLoopOutcome.SKIPPED.value,
        AgentLoopOutcome.PENDING.value,
    }:
        return "propose_solution"
    if outcome == AgentLoopOutcome.FAILED.value:
        # Provider/response failures terminate directly; do not fall through
        # into proposal or edit-generation calls.
        return "final_report"
    if outcome == AgentLoopOutcome.COMPLETED_ANSWER.value:
        # A substantive final answer with no tool-loop changes is already the
        # user-facing response in every mode; no extra proposal call is needed.
        return "final_report"
    if outcome == AgentLoopOutcome.COMPLETED_CHANGES.value:
        # Applied changes must still be validated in write-capable modes.
        return (
            "validate_changes"
            if mode_allows_writes(state.agent_mode)
            else "final_report"
        )
    if outcome in {
        AgentLoopOutcome.BLOCKED.value,
        AgentLoopOutcome.NEEDS_INPUT.value,
    }:
        # Blocked/needs-input replies are already explicit final outcomes; show
        # them directly without automatic proposal/edit fallback.
        return "final_report"
    if outcome == AgentLoopOutcome.INCOMPLETE.value:
        # An empty or truncated final reply is not a success. Preserve the
        # safeguard rule: validate applied changes, otherwise report partial
        # status directly.
        return (
            "validate_changes"
            if changed and mode_allows_writes(state.agent_mode)
            else "final_report"
        )
    if outcome == AgentLoopOutcome.COMPLETED.value:
        if not mode_allows_writes(state.agent_mode):
            if state.agent_findings.strip():
                return "final_report"
            return "propose_solution"
        if changed:
            return "validate_changes"
        if state.agent_findings.strip():
            # The model already produced its final answer without changing
            # files. Skip the extra proposal/approval LLM calls.
            return "final_report"
        return "propose_solution"
    if outcome in {
        AgentLoopOutcome.LIMIT.value,
        AgentLoopOutcome.DOOM_LOOP.value,
        AgentLoopOutcome.CANCELLED.value,
    }:
        # Safeguard stops never enter the proposal/edit flow. Validate only
        # when the loop already applied changes; otherwise report partial
        # findings directly.
        return "validate_changes" if changed else "final_report"
    return "final_report"


def route_after_propose(state: AgentState) -> str:
    """Route after proposing a solution — only typed successful Build proposals request edits."""
    if (
        state.proposal_outcome == ProposalOutcome.PROPOSED.value
        and mode_allows_writes(state.agent_mode)
    ):
        return "request_approval"
    return "final_report"


def route_after_approval(state: AgentState) -> str:
    """Route after approval — apply changes only in build mode when approved."""
    if not mode_allows_writes(state.agent_mode):
        return "final_report"
    if state.approval_status == "approved":
        return "apply_changes"
    return "final_report"


def route_after_apply(state: AgentState) -> str:
    """Validate applied/already-applied changes; stop on every other outcome."""
    if not mode_allows_writes(state.agent_mode):
        return "final_report"
    if state.apply_outcome in {
        ApplyOutcome.APPLIED.value,
        ApplyOutcome.ALREADY_APPLIED.value,
    }:
        return "validate_changes"
    return "final_report"


def route_after_validate(state: AgentState) -> str:
    """Route after validation — retry or finish.

    Build-mode failures with retry budget route back into the bounded dynamic
    loop so it can act on the actual diagnostics and re-validate; non-write
    modes retain the classic proposal path. Retry exhaustion always stops.
    """
    if state.validation_status == "passed":
        if state.pending_tasks:
            return "prepare_next_task"
        return "final_report"
    if state.retry_count >= state.max_retries:
        return "final_report"
    if mode_allows_writes(state.agent_mode):
        return "agent_loop"
    return "propose_solution"
