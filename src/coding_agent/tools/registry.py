"""Tool registry: schemas, categories, risk levels, and dispatch.

The registry is the single source of truth describing what tools exist, how
they are grouped (so the LLM can choose a category before a tool), what
arguments they take (JSON Schema, for native LLM tool-calling), how risky they
are (for the permission policy), how to invoke them, and how their results are
normalized. Adding a tool means registering one ``ToolSpec`` here — nodes, the
agent loop, and the approval flow all consume the registry instead of
hard-coding function names.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from . import edit_ops, file_ops, formatting, git_ops, project, terminal, web

# Permission categories control whether a call is a read, write, execute, or
# destructive operation. The existing permission policy consumes these values.
PERMISSION_READ = "read"
PERMISSION_WRITE = "write"
PERMISSION_EXECUTE = "execute"
PERMISSION_DESTRUCTIVE = "destructive"
PERMISSION_CATEGORIES = frozenset(
    {PERMISSION_READ, PERMISSION_WRITE, PERMISSION_EXECUTE, PERMISSION_DESTRUCTIVE}
)

# Backwards-compatible names. Existing callers used "risk" for the operation
# category; keep those aliases so older imports continue to work.
RISK_READ = PERMISSION_READ
RISK_WRITE = PERMISSION_WRITE
RISK_EXECUTE = PERMISSION_EXECUTE
RISK_DESTRUCTIVE = PERMISSION_DESTRUCTIVE
RISK_CLASSIFICATIONS = PERMISSION_CATEGORIES

# Functional categories. The LLM sees tools grouped by these categories (and
# each OpenAI tool description carries a "[category]" prefix), which keeps the
# tool list easier to scan and prevents one broad "read everything" surface.
CATEGORY_PROJECT = "project"
CATEGORY_FILES = "files"
CATEGORY_SEARCH = "search"
CATEGORY_EDITING = "editing"
CATEGORY_VALIDATION = "validation"
CATEGORY_EXECUTION = "execution"
CATEGORY_WEB = "web"
CATEGORY_DELETION = "deletion"
CATEGORY_GIT = "git"
CATEGORY_GENERAL = "general"

TOOL_CATEGORIES: tuple[str, ...] = (
    CATEGORY_PROJECT,
    CATEGORY_FILES,
    CATEGORY_SEARCH,
    CATEGORY_EDITING,
    CATEGORY_VALIDATION,
    CATEGORY_EXECUTION,
    CATEGORY_GIT,
    CATEGORY_WEB,
    CATEGORY_DELETION,
)

CATEGORY_DESCRIPTIONS: dict[str, str] = {
    CATEGORY_PROJECT: "inspect project structure, directories, and file metadata",
    CATEGORY_FILES: "read file contents and line ranges",
    CATEGORY_SEARCH: "find text, symbols, functions, and classes",
    CATEGORY_EDITING: "preview and apply targeted file changes",
    CATEGORY_VALIDATION: "check language and validate syntax before/after edits",
    CATEGORY_EXECUTION: "run tests and shell commands",
    CATEGORY_GIT: "inspect Git status, diffs, and history; safely restore",
    CATEGORY_WEB: "search the web for external documentation",
    CATEGORY_DELETION: "preview and delete files, folders, or the project",
    CATEGORY_GENERAL: "uncategorized tools",
}

# Mode-specific offered/allowed tool surfaces are derived from the ToolSpec
# metadata above in ``coding_agent.modes``. The old ``STARTER_TOOL_NAMES`` name
# is resolved lazily below to the derived Build surface for compatibility.


@dataclass(frozen=True)
class ToolSpec:
    """Description of one callable tool."""

    name: str
    description: str
    parameters: dict[str, Any]
    risk: str
    handler: Callable[..., dict[str, Any]]
    category: str = CATEGORY_GENERAL
    permission: str = ""
    approval_stage: str | None = None
    operation: str | None = None
    read_only: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Tool name must be a non-empty string.")
        if not isinstance(self.description, str) or not self.description.strip():
            raise ValueError(f"Tool '{self.name}' must have a description.")
        if not isinstance(self.parameters, dict):
            raise ValueError(f"Tool '{self.name}' parameters must be a JSON schema.")
        if not callable(self.handler):
            raise ValueError(f"Tool '{self.name}' handler must be callable.")
        if not isinstance(self.category, str) or not self.category.strip():
            object.__setattr__(self, "category", CATEGORY_GENERAL)
        if not self.permission:
            # Preserve existing registry definitions that only set ``risk``.
            object.__setattr__(self, "permission", self.risk)
        if self.permission not in PERMISSION_CATEGORIES:
            raise ValueError(
                f"Tool '{self.name}' has invalid permission category "
                f"'{self.permission}'."
            )
        if self.risk not in RISK_CLASSIFICATIONS:
            raise ValueError(f"Tool '{self.name}' has invalid risk '{self.risk}'.")


def _schema(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }


_JSON_TYPE_CHECKS: dict[str, Callable[[Any], bool]] = {
    "string": lambda value: isinstance(value, str),
    "integer": lambda value: isinstance(value, int) and not isinstance(value, bool),
    "number": lambda value: isinstance(value, (int, float))
    and not isinstance(value, bool),
    "boolean": lambda value: isinstance(value, bool),
    "array": lambda value: isinstance(value, list),
    "object": lambda value: isinstance(value, dict),
    "null": lambda value: value is None,
}


def validate_schema_arguments(
    schema: dict[str, Any], arguments: dict[str, Any]
) -> list[str]:
    """Validate arguments against a tool JSON schema.

    The schema subset used by this project is intentionally small (object,
    required keys, primitive types, enum, and ``additionalProperties``), which
    is enough to reject malformed LLM tool calls without pulling in a schema
    dependency. This is also used by the LLM client to validate arguments
    against offered tool definitions before returning a normalized response.
    """
    if not isinstance(arguments, dict):
        return ["Tool arguments must be a JSON object."]

    schema = schema if isinstance(schema, dict) else {}
    properties: dict[str, Any] = schema.get("properties", {})
    if not isinstance(properties, dict):
        properties = {}
    required: list[str] = schema.get("required", [])
    if not isinstance(required, list):
        required = []
    errors: list[str] = []

    for name in required:
        if name not in arguments:
            errors.append(f"Missing required argument: {name}")

    if schema.get("additionalProperties") is False:
        for name in arguments:
            if name not in properties:
                errors.append(f"Unexpected argument: {name}")

    for name, value in arguments.items():
        rule = properties.get(name)
        if not isinstance(rule, dict):
            continue
        expected = rule.get("type")
        if isinstance(expected, str):
            checker = _JSON_TYPE_CHECKS.get(expected)
            if checker is not None and not checker(value):
                errors.append(
                    f"Argument '{name}' must be of type {expected}, "
                    f"got {type(value).__name__}"
                )
                continue
        enum_values = rule.get("enum")
        if isinstance(enum_values, list) and value not in enum_values:
            errors.append(
                f"Argument '{name}' must be one of {enum_values}, got {value!r}"
            )

    return errors


def validate_tool_arguments(spec: ToolSpec, arguments: dict[str, Any]) -> list[str]:
    """Validate arguments against a registered tool's JSON schema."""
    return validate_schema_arguments(spec.parameters or {}, arguments)


def normalize_tool_result(
    name: str,
    raw: Any,
    *,
    duration_ms: int | None = None,
    truncated: bool = False,
) -> dict[str, Any]:
    """Wrap a raw tool return value in a consistent result envelope."""
    if not isinstance(raw, dict):
        return {
            "success": True,
            "tool": name,
            "result": raw,
            "error": None,
            "duration_ms": duration_ms,
            "truncated": truncated,
        }

    raw_error = raw.get("error")
    if "success" in raw:
        success = bool(raw.get("success"))
    else:
        success = raw_error is None
    error = None
    if raw_error:
        error = raw_error if isinstance(raw_error, str) else str(raw_error)
    return {
        "success": success,
        "tool": name,
        "result": raw,
        "error": error,
        "duration_ms": duration_ms,
        "truncated": truncated,
    }


def tool_error_result(
    name: str,
    error: str,
    *,
    duration_ms: int | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """Build a normalized error envelope for a failed tool call."""
    envelope: dict[str, Any] = {
        "success": False,
        "tool": name,
        "result": None,
        "error": error,
        "duration_ms": duration_ms,
        "truncated": False,
    }
    envelope.update(extra)
    return envelope


def truncate_tool_result(envelope: dict[str, Any], max_chars: int) -> dict[str, Any]:
    """Limit the serialized size of a tool result while keeping valid JSON."""
    if max_chars <= 0:
        return envelope
    serialized = json.dumps(envelope, default=str)
    if len(serialized) <= max_chars:
        return envelope
    preview_budget = max(200, max_chars - 300)
    return {
        **envelope,
        "result": {
            "preview": serialized[:preview_budget],
            "truncated": True,
        },
        "truncated": True,
    }


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


_PATH_PROP = {
    "type": "string",
    "description": "File or directory path (relative to the project or absolute)",
}
_BASE_PROP = {
    "type": "string",
    "description": "Approved project directory the path is relative to",
}


@dataclass
class ToolRegistry:
    """Registry of all tools available to the agent."""

    _tools: dict[str, ToolSpec] = field(default_factory=dict)

    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._tools:
            raise ValueError(f"Duplicate tool name: {spec.name}")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def all(self) -> list[ToolSpec]:
        return list(self._tools.values())

    def names(self) -> list[str]:
        return list(self._tools.keys())

    def categories(self) -> list[str]:
        """Return the categories that currently contain at least one tool."""
        registered = {spec.category for spec in self._tools.values()}
        ordered = [category for category in TOOL_CATEGORIES if category in registered]
        ordered.extend(
            category
            for category in sorted(registered)
            if category not in TOOL_CATEGORIES
        )
        return ordered

    def by_category(self, category: str) -> list[ToolSpec]:
        """Return every tool in ``category``, preserving registration order."""
        return [spec for spec in self._tools.values() if spec.category == category]

    def grouped(self) -> dict[str, list[ToolSpec]]:
        """Return tools grouped by category for prompts, docs, and filtering."""
        return {category: self.by_category(category) for category in self.categories()}

    def by_operation(self, operation: str) -> ToolSpec | None:
        for spec in self._tools.values():
            if spec.operation == operation:
                return spec
        return None

    def read_only_tools(self) -> list[ToolSpec]:
        return [spec for spec in self._tools.values() if spec.read_only]

    def select(self, names: Iterable[str]) -> list[ToolSpec]:
        """Return registered specs for ``names`` in the requested order."""
        return [self._tools[name] for name in names if name in self._tools]

    def _filter_specs(
        self,
        *,
        read_only_only: bool = False,
        names: Iterable[str] | None = None,
        categories: Iterable[str] | None = None,
    ) -> list[ToolSpec]:
        specs = self.select(names) if names is not None else self.all()
        if read_only_only:
            specs = [spec for spec in specs if spec.read_only]
        if categories is not None:
            allowed = set(categories)
            specs = [spec for spec in specs if spec.category in allowed]
        return specs

    def openai_tools(
        self,
        *,
        read_only_only: bool = False,
        names: Iterable[str] | None = None,
        categories: Iterable[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Return tool definitions in OpenAI/Groq function-calling format.

        ``names`` restricts the result to a curated subset (e.g. the starter
        tool set), ``categories`` filters by functional category, and
        ``read_only_only`` preserves the legacy read-only filter. Each
        description is prefixed with its category so the model can choose a
        category before a tool.
        """
        specs = self._filter_specs(
            read_only_only=read_only_only,
            names=names,
            categories=categories,
        )
        return [
            {
                "type": "function",
                "function": {
                    "name": spec.name,
                    "description": f"[{spec.category}] {spec.description}",
                    "parameters": spec.parameters,
                },
            }
            for spec in specs
        ]

    def catalog_text(
        self,
        *,
        names: Iterable[str] | None = None,
        categories: Iterable[str] | None = None,
    ) -> str:
        """Render a compact, category-grouped tool catalog for prompts."""
        specs = self._filter_specs(names=names, categories=categories)
        if not specs:
            return ""
        groups: dict[str, list[ToolSpec]] = {}
        for spec in specs:
            groups.setdefault(spec.category, []).append(spec)
        lines: list[str] = []
        for category, group in groups.items():
            label = CATEGORY_DESCRIPTIONS.get(category, category)
            lines.append(f"{category} ({label}):")
            for spec in group:
                lines.append(f"  - {spec.name}: {spec.description}")
        return "\n".join(lines)

    def _prepare_arguments(
        self,
        spec: ToolSpec,
        arguments: Any,
        base: str | Path | None,
    ) -> tuple[dict[str, Any] | None, list[str]]:
        """Normalize base injection and return (kwargs, validation errors)."""
        if not isinstance(arguments, dict):
            return None, ["Tool arguments must be a JSON object."]
        kwargs = dict(arguments)
        if "base" in spec.parameters.get("properties", {}):
            if base is not None and not kwargs.get("base"):
                kwargs["base"] = str(base)
            elif isinstance(kwargs.get("base"), Path):
                kwargs["base"] = str(kwargs["base"])
        errors = validate_tool_arguments(spec, kwargs)
        return (None, errors) if errors else (kwargs, [])

    def _invoke(self, spec: ToolSpec, kwargs: dict[str, Any]) -> Any:
        """Run a handler, converting failures into error dictionaries."""
        try:
            return spec.handler(**kwargs)
        except TypeError as exc:
            return {
                "success": False,
                "error": f"Invalid arguments for {spec.name}: {exc}",
                "tool": spec.name,
            }
        except Exception as exc:  # noqa: BLE001 - tool failures stay contained
            return {"success": False, "error": str(exc), "tool": spec.name}

    def dispatch(
        self,
        name: str,
        arguments: Any,
        *,
        base: str | Path | None = None,
    ) -> Any:
        """Invoke a tool by name and return its raw handler result.

        This is the legacy low-level entry point used by the graph's approved
        operations. New code should prefer :meth:`execute`, which always
        returns the normalized result envelope.
        """
        spec = self.get(name)
        if spec is None:
            return {"success": False, "error": f"Unknown tool: {name}", "tool": name}
        kwargs, errors = self._prepare_arguments(spec, arguments, base)
        if errors:
            return {
                "success": False,
                "error": f"Invalid arguments for {name}: " + "; ".join(errors),
                "invalid_arguments": errors,
                "tool": name,
            }
        assert kwargs is not None
        return self._invoke(spec, kwargs)

    def execute(
        self,
        name: str,
        arguments: Any,
        *,
        base: str | Path | None = None,
        max_output_chars: int = 0,
    ) -> dict[str, Any]:
        """Validate, execute, and normalize one tool call.

        Unknown tools, malformed arguments, invalid schemas, handler failures,
        and unexpected exceptions all produce a consistent envelope instead of
        raising into the agent loop.
        """
        started = time.perf_counter()
        spec = self.get(name)
        if spec is None:
            return tool_error_result(
                name,
                f"Unknown tool: {name}",
                duration_ms=_elapsed_ms(started),
                error_type="unknown_tool",
            )

        kwargs, errors = self._prepare_arguments(spec, arguments, base)
        if errors:
            envelope = tool_error_result(
                name,
                f"Invalid arguments for {name}: " + "; ".join(errors),
                duration_ms=_elapsed_ms(started),
                invalid_arguments=errors,
                error_type="invalid_arguments",
            )
        else:
            assert kwargs is not None
            raw = self._invoke(spec, kwargs)
            envelope = normalize_tool_result(
                name, raw, duration_ms=_elapsed_ms(started)
            )

        return truncate_tool_result(envelope, max_output_chars)


def _build_registry() -> ToolRegistry:
    registry = ToolRegistry()

    def add(spec: ToolSpec) -> None:
        registry.register(spec)

    # -- project exploration (read-only) ------------------------------------
    add(
        ToolSpec(
            name="list_directory",
            description="List the immediate contents of a directory.",
            parameters=_schema({"path": _PATH_PROP, "base": _BASE_PROP}, ["path"]),
            category=CATEGORY_PROJECT,
            permission=PERMISSION_READ,
            risk=RISK_READ,
            handler=project.list_directory,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="find_files",
            description="Find files matching a glob pattern under a directory.",
            parameters=_schema(
                {"path": _PATH_PROP, "pattern": {"type": "string"}, "base": _BASE_PROP},
                ["path", "pattern"],
            ),
            category=CATEGORY_PROJECT,
            permission=PERMISSION_READ,
            risk=RISK_READ,
            handler=project.find_files,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="get_project_structure",
            description="Build a nested representation of the project structure.",
            parameters=_schema(
                {
                    "path": _PATH_PROP,
                    "base": _BASE_PROP,
                    "max_depth": {"type": "integer", "default": 3},
                },
                ["path"],
            ),
            category=CATEGORY_PROJECT,
            permission=PERMISSION_READ,
            risk=RISK_READ,
            handler=project.get_project_structure,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="get_file_metadata",
            description="Return metadata (size, modified time, type) for a path.",
            parameters=_schema({"path": _PATH_PROP, "base": _BASE_PROP}, ["path"]),
            category=CATEGORY_PROJECT,
            permission=PERMISSION_READ,
            risk=RISK_READ,
            handler=project.get_file_metadata,
            read_only=True,
        )
    )

    # -- file reading / searching (read-only) -------------------------------
    add(
        ToolSpec(
            name="read_file",
            description=(
                "Read the complete contents of a file. Use for small files or "
                "when the whole file is needed; use read_file_lines for a "
                "specific line range in a large file."
            ),
            parameters=_schema({"path": _PATH_PROP, "base": _BASE_PROP}, ["path"]),
            category=CATEGORY_FILES,
            permission=PERMISSION_READ,
            risk=RISK_READ,
            handler=file_ops.read_file,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="read_file_lines",
            description=(
                "Read a specific inclusive 1-based line range from a single "
                "file. Use for targeted sections of large files; use read_file "
                "for the complete file."
            ),
            parameters=_schema(
                {
                    "path": _PATH_PROP,
                    "start_line": {"type": "integer"},
                    "end_line": {"type": "integer"},
                    "base": _BASE_PROP,
                },
                ["path", "start_line", "end_line"],
            ),
            category=CATEGORY_FILES,
            permission=PERMISSION_READ,
            risk=RISK_READ,
            handler=file_ops.read_file_lines,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="search_in_file",
            description=(
                "Search within one known file for a word or phrase, returning "
                "matching lines. Use search_project to find which files "
                "contain a term."
            ),
            parameters=_schema(
                {"path": _PATH_PROP, "query": {"type": "string"}, "base": _BASE_PROP},
                ["path", "query"],
            ),
            category=CATEGORY_SEARCH,
            permission=PERMISSION_READ,
            risk=RISK_READ,
            handler=file_ops.search_in_file,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="search_project",
            description=(
                "Search for a word or phrase across all text files in a "
                "directory tree, returning matching file locations. Use to "
                "locate files; use search_in_file to inspect matches within "
                "one known file."
            ),
            parameters=_schema(
                {"path": _PATH_PROP, "query": {"type": "string"}, "base": _BASE_PROP},
                ["path", "query"],
            ),
            category=CATEGORY_SEARCH,
            permission=PERMISSION_READ,
            risk=RISK_READ,
            handler=file_ops.search_project,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="find_function_or_class",
            description="Find a function or class definition by name in a file.",
            parameters=_schema(
                {"path": _PATH_PROP, "name": {"type": "string"}, "base": _BASE_PROP},
                ["path", "name"],
            ),
            category=CATEGORY_SEARCH,
            permission=PERMISSION_READ,
            risk=RISK_READ,
            handler=file_ops.find_function_or_class,
            read_only=True,
        )
    )

    # -- formatting / syntax (read-only checks) -----------------------------
    add(
        ToolSpec(
            name="detect_language",
            description=(
                "Detect a source language from a file extension or shebang. "
                "Use to choose language-specific inspection; this does not "
                "validate syntax."
            ),
            parameters=_schema({"path": _PATH_PROP, "base": _BASE_PROP}, ["path"]),
            category=CATEGORY_VALIDATION,
            permission=PERMISSION_READ,
            risk=RISK_READ,
            handler=lambda path, base=None: {
                "language": formatting.detect_language(path, base=base),
                "error": None,
            },
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="validate_syntax",
            description=(
                "Validate syntax of proposed in-memory content for a path "
                "before writing, without modifying the file. Use to pre-check "
                "replacement content; use check_python_syntax or "
                "check_source_syntax to check an existing project file."
            ),
            parameters=_schema(
                {"path": _PATH_PROP, "content": {"type": "string"}, "base": _BASE_PROP},
                ["path", "content"],
            ),
            category=CATEGORY_VALIDATION,
            permission=PERMISSION_READ,
            risk=RISK_READ,
            handler=formatting.validate_syntax,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="check_python_syntax",
            description=(
                "Check an existing file's Python syntax by compiling it "
                "(read-only). Use for Python files; use check_source_syntax "
                "for other supported languages, or validate_syntax for "
                "proposed content."
            ),
            parameters=_schema({"path": _PATH_PROP, "base": _BASE_PROP}, ["path"]),
            category=CATEGORY_VALIDATION,
            permission=PERMISSION_READ,
            risk=RISK_READ,
            handler=terminal.check_python_syntax,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="check_source_syntax",
            description=(
                "Check syntax of an existing file for supported source "
                "languages (read-only). Use for non-Python or multi-language "
                "files; use check_python_syntax for Python or "
                "validate_syntax for proposed content."
            ),
            parameters=_schema({"path": _PATH_PROP, "base": _BASE_PROP}, ["path"]),
            category=CATEGORY_VALIDATION,
            permission=PERMISSION_READ,
            risk=RISK_READ,
            handler=terminal.check_source_syntax,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="get_file_diff",
            description=(
                "Generate a unified diff between current and proposed content "
                "without writing. Use to preview edits; use git_diff for "
                "working-tree Git changes."
            ),
            parameters=_schema(
                {
                    "path": _PATH_PROP,
                    "proposed_content": {"type": "string"},
                    "base": _BASE_PROP,
                },
                ["path", "proposed_content"],
            ),
            category=CATEGORY_EDITING,
            permission=PERMISSION_READ,
            risk=RISK_READ,
            handler=edit_ops.get_file_diff,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="preview_delete",
            description="Describe what a deletion would remove (counts, size, paths) without deleting.",
            parameters=_schema({"path": _PATH_PROP, "base": _BASE_PROP}, ["path"]),
            category=CATEGORY_DELETION,
            permission=PERMISSION_READ,
            risk=RISK_READ,
            handler=edit_ops.preview_delete,
            read_only=True,
        )
    )

    # -- Git inspection / safe restore --------------------------------------
    add(
        ToolSpec(
            name="git_status",
            description=(
                "Inspect Git branch and working-tree changes in the approved "
                "project before modifying files."
            ),
            parameters=_schema({"base": _BASE_PROP}, []),
            category=CATEGORY_GIT,
            permission=PERMISSION_READ,
            risk=RISK_READ,
            handler=git_ops.git_status,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="git_diff",
            description=(
                "Inspect the Git diff of the project or one project file "
                "(read-only, shows existing user changes). Use get_file_diff "
                "to preview proposed content before writing."
            ),
            parameters=_schema(
                {
                    "base": _BASE_PROP,
                    "path": {
                        "type": "string",
                        "description": "Optional project-relative file path",
                    },
                    "staged": {"type": "boolean", "default": False},
                    "context_lines": {"type": "integer", "default": 3},
                },
                [],
            ),
            category=CATEGORY_GIT,
            permission=PERMISSION_READ,
            risk=RISK_READ,
            handler=git_ops.git_diff,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="git_log",
            description="Inspect recent Git commit history (read-only).",
            parameters=_schema(
                {
                    "base": _BASE_PROP,
                    "max_count": {"type": "integer", "default": 10},
                    "path": {
                        "type": "string",
                        "description": "Optional project-relative file path",
                    },
                },
                [],
            ),
            category=CATEGORY_GIT,
            permission=PERMISSION_READ,
            risk=RISK_READ,
            handler=git_ops.git_log,
            read_only=True,
        )
    )
    add(
        ToolSpec(
            name="git_restore",
            description=(
                "Restore one explicit project file from the Git index. "
                "Refuses to discard changes not made by the current agent "
                "session unless explicitly allowed; requires approval."
            ),
            parameters=_schema(
                {
                    "base": _BASE_PROP,
                    "path": {
                        "type": "string",
                        "description": (
                            "Explicit project-relative file path to restore; "
                            "restoring the whole project is refused"
                        ),
                    },
                    "allow_unrelated": {"type": "boolean", "default": False},
                },
                ["path"],
            ),
            category=CATEGORY_GIT,
            permission=PERMISSION_DESTRUCTIVE,
            risk=RISK_DESTRUCTIVE,
            handler=git_ops.git_restore,
            approval_stage="git_restore",
        )
    )

    # -- web research (read-only) -------------------------------------------
    add(
        ToolSpec(
            name="tavily_search",
            description=(
                "Perform a focused web search using Tavily. Registered but "
                "unoffered by default; opt-in only."
            ),
            parameters=_schema(
                {
                    "query": {"type": "string"},
                    "max_results": {"type": "integer", "default": 5},
                },
                ["query"],
            ),
            category=CATEGORY_WEB,
            permission=PERMISSION_READ,
            risk=RISK_READ,
            handler=web.tavily_search,
            read_only=True,
        )
    )

    # -- terminal execution --------------------------------------------------
    add(
        ToolSpec(
            name="run_command",
            description="Run a shell command and capture its output.",
            parameters=_schema(
                {
                    "command": {"type": "string"},
                    "working_directory": {"type": "string"},
                },
                ["command"],
            ),
            category=CATEGORY_EXECUTION,
            permission=PERMISSION_EXECUTE,
            risk=RISK_EXECUTE,
            handler=terminal.run_command,
        )
    )
    add(
        ToolSpec(
            name="run_tests",
            description="Run the available test runner (pytest or unittest) in a directory.",
            parameters=_schema({"working_directory": {"type": "string"}}, []),
            category=CATEGORY_EXECUTION,
            permission=PERMISSION_EXECUTE,
            risk=RISK_EXECUTE,
            handler=terminal.run_tests,
        )
    )

    # -- file modification (approval-gated operations) -----------------------
    add(
        ToolSpec(
            name="replace_text",
            description=(
                "Replace exact text in a file (must appear exactly once by "
                "default). Use for targeted in-place replacements; use "
                "replace_lines for a known line range or insert_lines to add "
                "content without replacing."
            ),
            parameters=_schema(
                {
                    "path": _PATH_PROP,
                    "old_text": {"type": "string"},
                    "new_text": {"type": "string"},
                    "base": _BASE_PROP,
                    "require_exact_match": {"type": "boolean", "default": True},
                },
                ["path", "old_text", "new_text"],
            ),
            category=CATEGORY_EDITING,
            permission=PERMISSION_WRITE,
            risk=RISK_WRITE,
            handler=edit_ops.replace_text,
            approval_stage="edit_file",
            operation="REPLACE_TEXT",
        )
    )
    add(
        ToolSpec(
            name="replace_lines",
            description=(
                "Replace an inclusive 1-based line range in a file with new "
                "content. Use after read_file_lines when line numbers are "
                "known; use replace_text for exact-match replacement or "
                "insert_lines to add lines without replacing."
            ),
            parameters=_schema(
                {
                    "path": _PATH_PROP,
                    "start_line": {"type": "integer"},
                    "end_line": {"type": "integer"},
                    "new_content": {"type": "string"},
                    "base": _BASE_PROP,
                },
                ["path", "start_line", "end_line", "new_content"],
            ),
            category=CATEGORY_EDITING,
            permission=PERMISSION_WRITE,
            risk=RISK_WRITE,
            handler=edit_ops.replace_lines,
            approval_stage="replace_content",
            operation="REPLACE_LINES",
        )
    )
    add(
        ToolSpec(
            name="insert_lines",
            description=(
                "Insert content before the given 1-based line in a file "
                "without replacing existing lines. Use replace_lines to "
                "replace a range or replace_text for exact-match replacement."
            ),
            parameters=_schema(
                {
                    "path": _PATH_PROP,
                    "line_number": {"type": "integer"},
                    "content": {"type": "string"},
                    "base": _BASE_PROP,
                },
                ["path", "line_number", "content"],
            ),
            category=CATEGORY_EDITING,
            permission=PERMISSION_WRITE,
            risk=RISK_WRITE,
            handler=edit_ops.insert_lines,
            approval_stage="insert_content",
            operation="INSERT_LINES",
        )
    )
    add(
        ToolSpec(
            name="create_file",
            description="Create a new file with complete content (idempotent if content matches).",
            parameters=_schema(
                {"path": _PATH_PROP, "content": {"type": "string"}, "base": _BASE_PROP},
                ["path", "content"],
            ),
            category=CATEGORY_EDITING,
            permission=PERMISSION_WRITE,
            risk=RISK_WRITE,
            handler=edit_ops.create_file,
            approval_stage="create_file",
            operation="CREATE_FILE",
        )
    )
    add(
        ToolSpec(
            name="delete_file",
            description="Delete a single file after backing it up.",
            parameters=_schema({"path": _PATH_PROP, "base": _BASE_PROP}, ["path"]),
            category=CATEGORY_DELETION,
            permission=PERMISSION_DESTRUCTIVE,
            risk=RISK_DESTRUCTIVE,
            handler=edit_ops.delete_file,
            approval_stage="delete_file",
            operation="DELETE_FILE",
        )
    )
    add(
        ToolSpec(
            name="delete_directory",
            description="Delete a directory tree after backing it up (refuses the project root).",
            parameters=_schema(
                {
                    "path": _PATH_PROP,
                    "base": _BASE_PROP,
                    "recursive": {"type": "boolean", "default": True},
                },
                ["path"],
            ),
            category=CATEGORY_DELETION,
            permission=PERMISSION_DESTRUCTIVE,
            risk=RISK_DESTRUCTIVE,
            handler=edit_ops.delete_directory,
            approval_stage="delete_folder",
        )
    )
    add(
        ToolSpec(
            name="delete_path",
            description="Delete a file, folder, or (with allow_project_root) the whole project.",
            parameters=_schema(
                {
                    "path": _PATH_PROP,
                    "base": _BASE_PROP,
                    "allow_project_root": {"type": "boolean", "default": False},
                },
                ["path"],
            ),
            category=CATEGORY_DELETION,
            permission=PERMISSION_DESTRUCTIVE,
            risk=RISK_DESTRUCTIVE,
            handler=edit_ops.delete_path,
            approval_stage="delete_folder",
            operation="DELETE_PATH",
        )
    )

    return registry


REGISTRY = _build_registry()


def __getattr__(name: str) -> Any:
    """Resolve the legacy starter-set name from the mode policy source."""
    if name == "STARTER_TOOL_NAMES":
        from ..modes import BUILD_TOOL_NAMES

        return BUILD_TOOL_NAMES
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
