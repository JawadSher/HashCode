"""Session state and safeguards for the dynamic agent loop."""

from __future__ import annotations

import json
import uuid
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..config import (
    AGENT_LOOP_MAX_REPEATED_CALLS,
    AGENT_LOOP_MAX_STEPS,
    AGENT_LOOP_MAX_TOOL_CALLS,
    TOOL_OUTPUT_MAX_CHARS,
)
from ..modes import normalize_mode
from ..tools.change_tracker import ChangeJournal
from .evidence import EvidenceStore


def call_signature(name: str, arguments: dict[str, Any]) -> str:
    """Return a stable signature for repeated-tool-call detection."""
    try:
        normalized = json.dumps(arguments, sort_keys=True, default=str)
    except TypeError, ValueError:
        normalized = str(arguments)
    return f"{name}:{normalized}"


@dataclass
class AgentSession:
    """Mutable state for one dynamic agent loop run."""

    project_dir: str | Path
    session_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    agent_mode: str = "build"
    max_steps: int = AGENT_LOOP_MAX_STEPS
    max_tool_calls_per_turn: int = AGENT_LOOP_MAX_TOOL_CALLS
    max_repeated_calls: int = AGENT_LOOP_MAX_REPEATED_CALLS
    max_output_chars: int = TOOL_OUTPUT_MAX_CHARS
    messages: list[dict[str, Any]] = field(default_factory=list)
    step: int = 0
    total_tool_calls: int = 0
    repeated_calls: Counter[str] = field(default_factory=Counter)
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

    def __post_init__(self) -> None:
        self.agent_mode = normalize_mode(self.agent_mode)

    def add_message(self, message: dict[str, Any]) -> None:
        self.messages.append(message)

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

    def rollback_changes(self) -> dict[str, Any]:
        """Undo this session's tracked changes without overwriting user work."""
        return self.change_journal.rollback()
