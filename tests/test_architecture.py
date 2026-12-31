"""Architecture guards for the LangGraph/runtime ownership boundary.

Phase 10 keeps LangGraph as the high-level workflow orchestrator while the
dynamic LLM tool-calling loop lives in one runtime component. These tests fail
if that boundary erodes: the runtime must not depend on the graph (or on
LangGraph), the graph must have exactly one entry into the runtime loop, and
LLM tool calling/tool-call execution must not be reimplemented elsewhere.
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "coding_agent"


def _files() -> list[Path]:
    return sorted(SRC.rglob("*.py"))


def _relative(path: Path) -> str:
    return path.relative_to(SRC).as_posix()


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _imported_modules(path: Path) -> set[str]:
    modules: set[str] = set()
    for node in ast.walk(_tree(path)):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if not node.level:
                if node.module:
                    modules.add(node.module)
                continue
            package = list(path.relative_to(SRC).with_suffix("").parts[:-1])
            keep = len(package) - (node.level - 1)
            parts = package[: max(keep, 0)]
            if node.module:
                parts.append(node.module)
            modules.add(".".join(["coding_agent", *parts]))
    return modules


def _call_sites(name: str, *, attribute: bool = False) -> set[str]:
    sites: set[str] = set()
    for path in _files():
        for node in ast.walk(_tree(path)):
            if not isinstance(node, ast.Call):
                continue
            function = node.func
            if attribute:
                matched = isinstance(function, ast.Attribute) and function.attr == name
            else:
                matched = isinstance(function, ast.Name) and function.id == name
            if matched:
                sites.add(_relative(path))
    return sites


class OwnershipBoundaryTests(unittest.TestCase):
    def test_runtime_does_not_depend_on_graph_or_langgraph(self) -> None:
        for path in sorted((SRC / "runtime").rglob("*.py")):
            for module in _imported_modules(path):
                self.assertFalse(
                    module.startswith("coding_agent.graph"),
                    f"{_relative(path)} must not import the graph ({module}).",
                )
                self.assertFalse(
                    module.startswith("langgraph"),
                    f"{_relative(path)} must not import LangGraph ({module}).",
                )

    def test_langgraph_is_confined_to_the_graph_orchestrator(self) -> None:
        importers = {
            _relative(path)
            for path in _files()
            if any(module.startswith("langgraph") for module in _imported_modules(path))
        }
        self.assertEqual(
            importers,
            {
                "graph/builder.py",
                "graph/checkpoint_sqlite.py",
                "context/middleware.py",
            },
        )

    def test_langgraph_remains_the_workflow_orchestrator(self) -> None:
        source = (SRC / "graph" / "builder.py").read_text(encoding="utf-8")
        self.assertIn("StateGraph(AgentState)", source)
        self.assertIn("workflow.compile", source)

    def test_agent_loop_node_delegates_instead_of_reimplementing(self) -> None:
        tree = _tree(SRC / "graph" / "nodes.py")
        loop_node = next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "agent_loop"
        )
        runtime_calls = [
            node
            for node in ast.walk(loop_node)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "run_agent_loop"
        ]
        self.assertEqual(len(runtime_calls), 1)
        # Iteration belongs to the runtime; the graph node must not grow its
        # own LLM/tool loop.
        self.assertFalse(
            any(isinstance(node, ast.While) for node in ast.walk(loop_node))
        )

    def test_runtime_loop_has_a_single_graph_entry_point(self) -> None:
        self.assertEqual(_call_sites("run_agent_loop"), {"graph/nodes.py"})

    def test_llm_tool_calling_is_owned_by_the_runtime(self) -> None:
        self.assertEqual(
            _call_sites("chat_with_tools", attribute=True),
            {"runtime/agent_loop.py"},
        )

    def test_tool_call_execution_is_owned_by_the_runtime(self) -> None:
        self.assertEqual(
            _call_sites("execute_tool_calls"),
            {"runtime/agent_loop.py"},
        )

    def test_graph_wires_the_runtime_as_one_node(self) -> None:
        source = (SRC / "graph" / "builder.py").read_text(encoding="utf-8")
        self.assertEqual(source.count('add_node("agent_loop"'), 1)
        self.assertIn('add_node("agent_loop", nodes.agent_loop)', source)


if __name__ == "__main__":
    unittest.main()
