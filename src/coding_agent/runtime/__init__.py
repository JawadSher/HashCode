"""Dynamic tool-calling runtime for the coding agent.

The runtime owns execution, validation, permissions, and loop safeguards. The
LLM only proposes tool calls; nothing in this package lets the model execute
arbitrary code or bypass the permission policy.
"""

from .agent_loop import AgentLoopResult, AgentLoopStatus, run_agent_loop
from .session import AgentSession
from .tool_executor import (
    ToolCall,
    execute_tool_call,
    execute_tool_calls,
    normalize_tool_result,
    parse_tool_call,
    parse_tool_arguments,
)
from .tool_lifecycle import (
    ToolCallRecord,
    ToolLedgerError,
    ToolLifecycleLedger,
    ToolLifecycleStates,
    lifecycle_recovery_plan,
)

__all__ = [
    "AgentLoopResult",
    "AgentLoopStatus",
    "AgentSession",
    "ToolCall",
    "ToolCallRecord",
    "ToolLedgerError",
    "ToolLifecycleLedger",
    "ToolLifecycleStates",
    "execute_tool_call",
    "execute_tool_calls",
    "lifecycle_recovery_plan",
    "normalize_tool_result",
    "parse_tool_call",
    "parse_tool_arguments",
    "run_agent_loop",
]
