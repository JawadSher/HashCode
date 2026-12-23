"""Session state and safeguards for the dynamic agent loop."""

from __future__ import annotations

import json
import threading
import uuid
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..config import (
    AGENT_LOOP_MAX_REPEATED_CALLS,
    AGENT_LOOP_MAX_REPEATED_FAILURES,
    AGENT_LOOP_MAX_STAGNANT_CYCLE_LENGTH,
    AGENT_LOOP_MAX_STAGNANT_CYCLES,
    AGENT_LOOP_MAX_STEPS,
    AGENT_LOOP_MAX_TOOL_CALLS,
    TOOL_OUTPUT_MAX_CHARS,
)
from ..modes import normalize_mode
from ..tools.change_tracker import ChangeJournal
from .evidence import CACHEABLE_TOOLS, EvidenceStore

_MUTATING_TOOL_NAMES = frozenset(
    {
        "create_file",
        "replace_text",
        "replace_lines",
        "insert_lines",
        "git_restore",
        "delete_file",
        "delete_path",
        "delete_directory",
    }
)
_SIDE_EFFECT_TOOL_NAMES = _MUTATING_TOOL_NAMES | {"run_command", "run_tests"}
_FAILURE_OUTCOMES = frozenset({"failure", "denied"})
_ATTEMPT_HISTORY_MIN = 64


def call_signature(name: str, arguments: dict[str, Any]) -> str:
    """Return a stable signature for repeated-tool-call detection."""
    try:
        normalized = json.dumps(arguments, sort_keys=True, default=str)
    except TypeError, ValueError:
        normalized = str(arguments)
    return f"{name}:{normalized}"


def _outcome_bucket(outcome: str, detail: str = "") -> str:
    """Collapse outcomes for short-cycle comparison.

    A fresh read and a cached read of the same unchanged target represent the
    same no-progress observation, so they share one bucket. Failures and
    denials retain their error type/rule so a *different* outcome is not
    mistaken for a stagnant repeat.
    """
    if outcome in {"success", "cached", "no_change"}:
        return "observed"
    if detail:
        return f"{outcome}:{detail}"
    return outcome


def _classify_result(name: str, result: Any) -> tuple[str, str, bool]:
    """Classify a tool envelope into an outcome class, detail, and progress flag."""
    if not isinstance(result, dict):
        return "failure", "invalid_result", False
    if result.get("denied"):
        detail = str(result.get("rule") or result.get("error_type") or "denied")
        return "denied", detail, False
    if not result.get("success"):
        detail = str(result.get("error_type") or "error")
        return "failure", detail, False
    if result.get("cache_hit"):
        return "cached", "", False
    payload = result.get("result")
    if isinstance(payload, dict) and (
        payload.get("already_present") or payload.get("already_clean")
    ):
        return "no_change", "", False
    if name in _SIDE_EFFECT_TOOL_NAMES:
        return "side_effect", "", True
    return "success", "", False


@dataclass(frozen=True)
class CallAttempt:
    """Recorded outcome and evidence/workspace version for one call attempt."""

    signature: str
    name: str
    outcome: str
    detail: str = ""
    version: str = ""
    progressed: bool = False
    step: int = 0
    cycle_bucket: str = ""

    @property
    def cycle_token(self) -> tuple[str, str, str]:
        return (
            self.signature,
            self.version,
            self.cycle_bucket or _outcome_bucket(self.outcome, self.detail),
        )


@dataclass
class AgentSession:
    """Mutable state for one dynamic agent loop run."""

    project_dir: str | Path
    session_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    agent_mode: str = "build"
    max_steps: int = AGENT_LOOP_MAX_STEPS
    max_tool_calls_per_turn: int = AGENT_LOOP_MAX_TOOL_CALLS
    max_repeated_calls: int = AGENT_LOOP_MAX_REPEATED_CALLS
    max_repeated_failures: int = AGENT_LOOP_MAX_REPEATED_FAILURES
    max_stagnant_cycles: int = AGENT_LOOP_MAX_STAGNANT_CYCLES
    max_stagnant_cycle_length: int = AGENT_LOOP_MAX_STAGNANT_CYCLE_LENGTH
    max_output_chars: int = TOOL_OUTPUT_MAX_CHARS
    messages: list[dict[str, Any]] = field(default_factory=list)
    step: int = 0
    total_tool_calls: int = 0
    repeated_calls: Counter[str] = field(default_factory=Counter)
    call_attempts: dict[str, CallAttempt] = field(default_factory=dict)
    no_progress_counts: dict[str, int] = field(default_factory=dict)
    attempt_history: list[CallAttempt] = field(default_factory=list)
    workspace_revision: int = 0
    modified_files: list[str] = field(default_factory=list)
    deleted_paths: list[str] = field(default_factory=list)
    inspected_files: list[str] = field(default_factory=list)
    denials: list[str] = field(default_factory=list)
    git_inspected: bool = False
    git_status_summary: str = ""
    change_journal: ChangeJournal = field(default_factory=ChangeJournal)
    evidence_store: EvidenceStore = field(default_factory=EvidenceStore)
    context_compactions: int = 0
    context_tokens: int = 0
    cancelled: bool = False
    _state_lock: Any = field(
        default_factory=threading.RLock, init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        self.agent_mode = normalize_mode(self.agent_mode)

    def add_message(self, message: dict[str, Any]) -> None:
        self.messages.append(message)

    def record_denial(self, message: str) -> None:
        """Record one denial without losing concurrent read-side updates."""
        with self._state_lock:
            self.denials.append(message)

    def record_inspected_file(self, path: str) -> None:
        """Record a successful file read without duplicate concurrent entries."""
        with self._state_lock:
            if path and path not in self.inspected_files:
                self.inspected_files.append(path)

    def record_modified_file(self, path: str) -> None:
        with self._state_lock:
            if path and path not in self.modified_files:
                self.modified_files.append(path)

    def record_deleted_path(self, path: str) -> None:
        with self._state_lock:
            if path and path not in self.deleted_paths:
                self.deleted_paths.append(path)

    def mark_git_inspected(self) -> None:
        with self._state_lock:
            self.git_inspected = True

    def note_call(self, name: str, arguments: dict[str, Any]) -> int:
        """Record a proposed tool call and return how often it has been seen."""
        signature = call_signature(name, arguments)
        self.repeated_calls[signature] += 1
        self.total_tool_calls += 1
        return self.repeated_calls[signature]

    def is_repeated(self, name: str, arguments: dict[str, Any]) -> bool:
        return (
            self.repeated_calls[call_signature(name, arguments)]
            > self.max_repeated_calls
        )

    def call_version(
        self,
        name: str,
        arguments: dict[str, Any],
        project_dir: str | Path | None = None,
    ) -> str:
        """Return the evidence/workspace version governing a call attempt."""
        if name in CACHEABLE_TOOLS:
            root = str(project_dir if project_dir is not None else self.project_dir)
            version = self.evidence_store.current_version(name, arguments, root)
            if version:
                return f"ev:{version}"
        return f"ws:{self.workspace_revision}"

    def prepare_call(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        version: str,
    ) -> tuple[int, str | None, CallAttempt | None]:
        """Account for a proposed call and decide whether it must be blocked.

        Returns ``(count, block_reason, prior_attempt)``. A read signature's
        count resets when its target evidence version changes, so re-reading a
        modified file is permitted. Identical failing/denied calls at the same
        version are collapsed after the configured failure allowance.
        """
        signature = call_signature(name, arguments)
        prior = self.call_attempts.get(signature)
        if prior is not None and prior.version != version:
            self.no_progress_counts.pop(signature, None)
            self.repeated_calls[signature] = 0
        self.repeated_calls[signature] += 1
        self.total_tool_calls += 1
        count = self.repeated_calls[signature]
        if (
            prior is not None
            and prior.version == version
            and prior.outcome in _FAILURE_OUTCOMES
            and self.no_progress_counts.get(signature, 0)
            >= max(1, int(self.max_repeated_failures))
        ):
            reason = (
                "repeated_denial"
                if prior.outcome == "denied"
                else "repeated_failure"
            )
            return count, reason, prior
        if count > self.max_repeated_calls:
            return count, "repeated_call", prior
        return count, None, prior

    def record_call_attempt(
        self,
        name: str,
        arguments: dict[str, Any],
        result: Any,
        *,
        project_dir: str | Path | None = None,
        version: str | None = None,
    ) -> CallAttempt:
        """Record the outcome and post-call version of an executed call."""
        signature = call_signature(name, arguments)
        outcome, detail, progressed = _classify_result(name, result)
        version_value = version or self.call_version(name, arguments, project_dir)
        prior = self.call_attempts.get(signature)
        attempt = CallAttempt(
            signature=signature,
            name=name,
            outcome=outcome,
            detail=detail,
            version=version_value,
            progressed=progressed,
            step=self.step,
            cycle_bucket=_outcome_bucket(outcome, detail),
        )
        self.call_attempts[signature] = attempt
        if outcome in _FAILURE_OUTCOMES:
            same_no_progress = (
                prior is not None
                and prior.version == version_value
                and prior.outcome == outcome
                and prior.detail == detail
            )
            if not same_no_progress:
                self.no_progress_counts[signature] = 0
            self.no_progress_counts[signature] = (
                self.no_progress_counts.get(signature, 0) + 1
            )
        else:
            self.no_progress_counts.pop(signature, None)
        if progressed:
            self.attempt_history.clear()
        else:
            self._append_history(attempt)
        return attempt

    def record_blocked_attempt(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        reason: str,
        version: str,
        prior: CallAttempt | None = None,
    ) -> tuple[CallAttempt, bool]:
        """Record a blocked repeat and return ``(attempt, had_prior_block)``."""
        signature = call_signature(name, arguments)
        had_prior_block = any(
            item.signature == signature
            and item.version == version
            and item.outcome == "blocked"
            and item.detail == reason
            for item in self.attempt_history
        )
        if prior is not None and prior.version == version:
            bucket = prior.cycle_bucket or _outcome_bucket(
                prior.outcome, prior.detail
            )
        else:
            bucket = f"blocked:{reason}"
        attempt = CallAttempt(
            signature=signature,
            name=name,
            outcome="blocked",
            detail=reason,
            version=version,
            progressed=False,
            step=self.step,
            cycle_bucket=bucket,
        )
        self._append_history(attempt)
        return attempt, had_prior_block

    def stagnant_cycle(self) -> list[CallAttempt] | None:
        """Detect a bounded alternating no-progress cycle in recent attempts."""
        history = self.attempt_history
        max_cycle_length = max(2, int(self.max_stagnant_cycle_length))
        repetitions = max(2, int(self.max_stagnant_cycles))
        for period in range(2, max_cycle_length + 1):
            size = period * repetitions
            if len(history) < size:
                continue
            window = history[-size:]
            if any(item.progressed for item in window):
                continue
            if len({item.step for item in window}) < 2:
                continue
            tokens = [item.cycle_token for item in window]
            pattern = tokens[:period]
            if len(set(pattern)) < 2:
                continue
            if all(tokens[index] == pattern[index % period] for index in range(size)):
                return window
        return None

    def _append_history(self, attempt: CallAttempt) -> None:
        self.attempt_history.append(attempt)
        limit = max(
            _ATTEMPT_HISTORY_MIN,
            2
            * max(2, int(self.max_stagnant_cycle_length))
            * max(2, int(self.max_stagnant_cycles)),
        )
        if len(self.attempt_history) > limit:
            del self.attempt_history[:-limit]

    def rollback_changes(self) -> dict[str, Any]:
        """Undo this session's tracked changes without overwriting user work."""
        return self.change_journal.rollback()
