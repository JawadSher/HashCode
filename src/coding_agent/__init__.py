"""HashCode AI coding agent package.

The compiled LangGraph application is exposed lazily so importing backend
protocol modules does not eagerly load Rich, prompt_toolkit, or LangGraph.
"""

from .version import __version__, get_version

__all__ = ["__version__", "get_version", "graph"]


def __getattr__(name: str):
    if name == "graph":
        from .graph.builder import graph as compiled_graph

        return compiled_graph
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
