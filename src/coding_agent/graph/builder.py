"""Assemble the LangGraph workflow for the AI coding agent."""

from __future__ import annotations

from pathlib import Path

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, StateGraph

from ..state import AgentState
from ..tools.change_tracker import ChangeJournal, FileChange
from . import edges, nodes
from .checkpoint_sqlite import SQLiteCheckpointSaver


def _new_checkpoint_serde() -> JsonPlusSerializer:
    """Create the allowlisted serializer used for persisted graph state."""
    return JsonPlusSerializer(allowed_msgpack_modules=(ChangeJournal, FileChange))


# The session change journal lives on AgentState so rollback can undo exact
# changes. Register its types with the checkpoint serializer explicitly so
# deserialization is allowlisted (and does not warn / break under strict mode).
_CHECKPOINT_SERDE = _new_checkpoint_serde()


def build_checkpoint_saver(path: str | Path) -> SQLiteCheckpointSaver:
    """Open the optional persistent session store at ``path``."""
    return SQLiteCheckpointSaver(path, serde=_new_checkpoint_serde())


def build_graph(
    *,
    checkpointer: BaseCheckpointSaver | None = None,
) -> StateGraph:
    """Build and return the compiled LangGraph workflow."""
    workflow = StateGraph(AgentState)

    # Nodes
    workflow.add_node("user_input", nodes.user_input)
    workflow.add_node("direct_response", nodes.direct_response)
    workflow.add_node("analyze_request", nodes.analyze_request)
    workflow.add_node("inspect_project", nodes.inspect_project)
    workflow.add_node("investigate_error", nodes.investigate_error)
    workflow.add_node("research_problem", nodes.research_problem)
    workflow.add_node("agent_loop", nodes.agent_loop)
    workflow.add_node("propose_solution", nodes.propose_solution)
    workflow.add_node("request_approval", nodes.request_approval)
    workflow.add_node("apply_changes", nodes.apply_changes)
    workflow.add_node("validate_changes", nodes.validate_changes)
    workflow.add_node("prepare_next_task", nodes.prepare_next_task)
    workflow.add_node("final_report", nodes.final_report)

    # Entry point
    workflow.set_entry_point("user_input")

    # Conditional edge after user_input — handle exit and conversational fast-path
    workflow.add_conditional_edges(
        "user_input",
        edges.route_after_user_input,
        {
            "analyze_request": "analyze_request",
            "direct_response": "direct_response",
            "final_report": "final_report",
        },
    )
    workflow.add_edge("direct_response", "final_report")

    # Every project input category is inspected before routing onward.
    workflow.add_edge("analyze_request", "inspect_project")
    workflow.add_conditional_edges(
        "investigate_error",
        edges.route_after_investigate,
        {
            "research_problem": "research_problem",
            "agent_loop": "agent_loop",
            "propose_solution": "propose_solution",
        },
    )
    workflow.add_conditional_edges(
        "inspect_project",
        edges.route_after_inspect,
        {
            "investigate_error": "investigate_error",
            "agent_loop": "agent_loop",
        },
    )
    workflow.add_conditional_edges(
        "research_problem",
        edges.route_after_research,
        {
            "agent_loop": "agent_loop",
        },
    )
    workflow.add_conditional_edges(
        "agent_loop",
        edges.route_after_agent_loop,
        {
            "propose_solution": "propose_solution",
            "validate_changes": "validate_changes",
            "final_report": "final_report",
        },
    )
    workflow.add_conditional_edges(
        "propose_solution",
        edges.route_after_propose,
        {
            "request_approval": "request_approval",
            "final_report": "final_report",
        },
    )

    workflow.add_conditional_edges(
        "request_approval",
        edges.route_after_approval,
        {
            "apply_changes": "apply_changes",
            "final_report": "final_report",
        },
    )
    workflow.add_conditional_edges(
        "apply_changes",
        edges.route_after_apply,
        {
            "validate_changes": "validate_changes",
            "final_report": "final_report",
        },
    )

    workflow.add_conditional_edges(
        "validate_changes",
        edges.route_after_validate,
        {
            "agent_loop": "agent_loop",
            "propose_solution": "propose_solution",
            "prepare_next_task": "prepare_next_task",
            "final_report": "final_report",
        },
    )
    workflow.add_edge("prepare_next_task", "inspect_project")
    workflow.add_edge("final_report", END)

    active_checkpointer = (
        checkpointer
        if checkpointer is not None
        else MemorySaver(serde=_new_checkpoint_serde())
    )
    return workflow.compile(checkpointer=active_checkpointer)


graph = build_graph()
