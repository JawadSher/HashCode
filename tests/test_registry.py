"""Tests for the tool registry."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from coding_agent.tools.registry import (
    CATEGORY_EDITING,
    CATEGORY_EXECUTION,
    PERMISSION_CATEGORIES,
    REGISTRY,
    RISK_CLASSIFICATIONS,
    STARTER_TOOL_NAMES,
    TOOL_CATEGORIES,
    ToolRegistry,
    ToolSpec,
    normalize_tool_result,
    tool_error_result,
    truncate_tool_result,
    validate_tool_arguments,
)


class RegistryTests(unittest.TestCase):
    def test_all_expected_tools_registered(self) -> None:
        expected = {
            "list_directory",
            "find_files",
            "get_project_structure",
            "get_file_metadata",
            "read_file",
            "read_file_lines",
            "search_in_file",
            "search_project",
            "find_function_or_class",
            "detect_language",
            "validate_syntax",
            "check_python_syntax",
            "check_source_syntax",
            "get_file_diff",
            "preview_delete",
            "tavily_search",
            "run_command",
            "run_tests",
            "replace_text",
            "replace_lines",
            "insert_lines",
            "create_file",
            "delete_file",
            "delete_directory",
            "delete_path",
            "git_status",
            "git_diff",
            "git_log",
            "git_restore",
        }
        self.assertEqual(set(REGISTRY.names()), expected)

    def test_every_operation_maps_to_a_tool(self) -> None:
        for operation in (
            "REPLACE_TEXT",
            "REPLACE_LINES",
            "INSERT_LINES",
            "CREATE_FILE",
            "DELETE_FILE",
            "DELETE_PATH",
        ):
            self.assertIsNotNone(REGISTRY.by_operation(operation), operation)

    def test_read_only_tools_have_read_risk(self) -> None:
        for spec in REGISTRY.read_only_tools():
            self.assertEqual(spec.risk, "read", spec.name)
            self.assertTrue(spec.read_only, spec.name)

    def test_openai_tools_shape(self) -> None:
        tools = REGISTRY.openai_tools(read_only_only=True)
        self.assertTrue(tools)
        for tool in tools:
            self.assertEqual(tool["type"], "function")
            function = tool["function"]
            self.assertIn("name", function)
            self.assertIn("description", function)
            self.assertEqual(function["parameters"]["type"], "object")
        names = {tool["function"]["name"] for tool in tools}
        self.assertIn("read_file", names)
        self.assertNotIn("delete_path", names)
        self.assertNotIn("run_command", names)

    def test_dispatch_unknown_tool(self) -> None:
        result = REGISTRY.dispatch("no_such_tool", {})
        self.assertFalse(result["success"])
        self.assertIn("Unknown tool", result["error"])

    def test_dispatch_read_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "hello.py"
            target.write_text("VALUE = 1\n", encoding="utf-8")

            result = REGISTRY.dispatch("read_file", {"path": str(target)})

            self.assertIsNone(result["error"])
            self.assertIn("VALUE = 1", result["content"])

    def test_dispatch_injects_base_for_relative_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "hello.py"
            target.write_text("VALUE = 2\n", encoding="utf-8")

            result = REGISTRY.dispatch("read_file", {"path": "hello.py"}, base=temp_dir)

            self.assertIsNone(result["error"])
            self.assertIn("VALUE = 2", result["content"])

    def test_every_tool_has_a_consistent_definition(self) -> None:
        for spec in REGISTRY.all():
            self.assertTrue(spec.name.strip(), spec.name)
            self.assertTrue(spec.description.strip(), spec.name)
            self.assertIsInstance(spec.parameters, dict, spec.name)
            self.assertEqual(spec.parameters.get("type"), "object", spec.name)
            self.assertIn("properties", spec.parameters, spec.name)
            self.assertTrue(callable(spec.handler), spec.name)
            self.assertIn(spec.category, TOOL_CATEGORIES, spec.name)
            self.assertIn(spec.permission, PERMISSION_CATEGORIES, spec.name)
            self.assertIn(spec.risk, RISK_CLASSIFICATIONS, spec.name)

    def test_categories_cover_every_tool_exactly_once(self) -> None:
        grouped = REGISTRY.grouped()
        self.assertEqual(REGISTRY.categories(), list(grouped.keys()))
        grouped_names = [spec.name for specs in grouped.values() for spec in specs]
        self.assertEqual(len(grouped_names), len(REGISTRY.names()))
        self.assertEqual(set(grouped_names), set(REGISTRY.names()))
        for category in TOOL_CATEGORIES:
            self.assertTrue(REGISTRY.by_category(category), category)

    def test_build_tools_are_curated_and_have_no_destructive_tools(self) -> None:
        starter = REGISTRY.select(STARTER_TOOL_NAMES)
        self.assertEqual([spec.name for spec in starter], list(STARTER_TOOL_NAMES))
        self.assertEqual(
            {spec.category for spec in starter},
            {
                "project",
                "files",
                "search",
                "editing",
                "validation",
                "execution",
                "git",
            },
        )
        for spec in starter:
            self.assertNotEqual(spec.permission, "destructive", spec.name)
            self.assertNotEqual(spec.category, "deletion", spec.name)
            self.assertNotEqual(spec.category, "web", spec.name)

    def test_overlapping_tool_descriptions_disambiguate_usage(self) -> None:
        def description(name: str) -> str:
            return REGISTRY.get(name).description

        self.assertIn("read_file_lines", description("read_file"))
        self.assertIn("read_file", description("read_file_lines"))
        self.assertIn("search_project", description("search_in_file"))
        self.assertIn("search_in_file", description("search_project"))
        self.assertIn("check_python_syntax", description("validate_syntax"))
        self.assertIn("check_source_syntax", description("validate_syntax"))
        self.assertIn("check_source_syntax", description("check_python_syntax"))
        self.assertIn("validate_syntax", description("check_python_syntax"))
        self.assertIn("check_python_syntax", description("check_source_syntax"))
        self.assertIn("validate_syntax", description("check_source_syntax"))
        self.assertIn("replace_lines", description("replace_text"))
        self.assertIn("insert_lines", description("replace_text"))
        self.assertIn("replace_text", description("replace_lines"))
        self.assertIn("insert_lines", description("replace_lines"))
        self.assertIn("replace_lines", description("insert_lines"))
        self.assertIn("replace_text", description("insert_lines"))
        self.assertIn("get_file_diff", description("git_diff"))
        self.assertIn("git_diff", description("get_file_diff"))

    def test_openai_tools_filter_by_category_and_show_category(self) -> None:
        tools = REGISTRY.openai_tools(categories=[CATEGORY_EXECUTION])
        self.assertEqual(
            {tool["function"]["name"] for tool in tools},
            {"run_command", "run_tests"},
        )
        for tool in tools:
            self.assertTrue(tool["function"]["description"].startswith("[execution] "))

        starter = REGISTRY.openai_tools(names=STARTER_TOOL_NAMES)
        self.assertTrue(
            next(tool for tool in starter if tool["function"]["name"] == "read_file")[
                "function"
            ]["description"].startswith("[files] ")
        )

    def test_catalog_text_groups_tools_by_category(self) -> None:
        catalog = REGISTRY.catalog_text(names=STARTER_TOOL_NAMES)
        self.assertIn("project (", catalog)
        self.assertIn("files (", catalog)
        self.assertIn("execution (", catalog)
        self.assertIn(
            "  - read_file: Read the complete contents of a file. Use for small "
            "files or when the whole file is needed; use read_file_lines for a "
            "specific line range in a large file.",
            catalog,
        )
        self.assertIn("  - run_tests:", catalog)

    def test_get_returns_a_registered_spec_and_none_for_unknown_tools(self) -> None:
        spec = REGISTRY.get("read_file")
        self.assertIsNotNone(spec)
        self.assertEqual(spec.name, "read_file")
        self.assertIn(spec, REGISTRY.all())
        self.assertIsNone(REGISTRY.get("no_such_tool"))

    def test_register_rejects_duplicate_tool_names(self) -> None:
        registry = ToolRegistry()
        spec = REGISTRY.get("read_file")
        self.assertIsNotNone(spec)
        registry.register(spec)
        with self.assertRaises(ValueError):
            registry.register(spec)

    def test_tool_spec_rejects_invalid_definitions(self) -> None:
        with self.assertRaises(ValueError):
            ToolSpec(
                name="bad_permission",
                description="Bad permission.",
                parameters={"type": "object", "properties": {}},
                permission="launch",
                risk="read",
                handler=lambda: {"success": True},
            )
        with self.assertRaises(ValueError):
            ToolSpec(
                name="bad_risk",
                description="Bad risk.",
                parameters={"type": "object", "properties": {}},
                permission="read",
                risk="extreme",
                handler=lambda: {"success": True},
            )

    def test_dispatch_handles_malformed_argument_shapes(self) -> None:
        for arguments in (None, [], "not-a-dict"):
            result = REGISTRY.dispatch("read_file", arguments)
            self.assertFalse(result["success"])
            self.assertIn("JSON object", result["error"])

    def test_execute_returns_normalized_success_envelope(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "hello.py"
            target.write_text("VALUE = 3\n", encoding="utf-8")

            result = REGISTRY.execute("read_file", {"path": str(target)})

            self.assertTrue(result["success"])
            self.assertEqual(result["tool"], "read_file")
            self.assertIsNone(result["error"])
            self.assertIn("VALUE = 3", result["result"]["content"])
            self.assertFalse(result["truncated"])
            self.assertIsInstance(result["duration_ms"], int)

    def test_execute_returns_structured_errors(self) -> None:
        unknown = REGISTRY.execute("no_such_tool", {})
        self.assertFalse(unknown["success"])
        self.assertEqual(unknown["error_type"], "unknown_tool")
        self.assertIn("Unknown tool", unknown["error"])

        invalid = REGISTRY.execute("read_file", {})
        self.assertFalse(invalid["success"])
        self.assertEqual(invalid["error_type"], "invalid_arguments")
        self.assertIn("Missing required argument", invalid["error"])
        self.assertTrue(invalid["invalid_arguments"])

        malformed = REGISTRY.execute("read_file", None)
        self.assertFalse(malformed["success"])
        self.assertEqual(malformed["error_type"], "invalid_arguments")

    def test_execute_contains_handler_exceptions(self) -> None:
        registry = ToolRegistry()

        def _boom() -> dict:
            raise RuntimeError("handler exploded")

        registry.register(
            ToolSpec(
                name="boom",
                description="Raise an exception.",
                parameters={"type": "object", "properties": {}},
                category=CATEGORY_EDITING,
                permission="read",
                risk="read",
                handler=_boom,
                read_only=True,
            )
        )
        result = registry.execute("boom", {})
        self.assertFalse(result["success"])
        self.assertIn("handler exploded", result["error"])

    def test_execute_truncates_large_output(self) -> None:
        registry = ToolRegistry()
        registry.register(
            ToolSpec(
                name="large",
                description="Return a large payload.",
                parameters={"type": "object", "properties": {}},
                category=CATEGORY_EDITING,
                permission="read",
                risk="read",
                handler=lambda: {"content": "x" * 5000},
                read_only=True,
            )
        )
        result = registry.execute("large", {}, max_output_chars=600)
        self.assertTrue(result["truncated"])
        self.assertTrue(result["result"]["truncated"])
        self.assertIn("preview", result["result"])
        self.assertLessEqual(len(json.dumps(result)), 700)

    def test_result_helpers_are_consistent(self) -> None:
        success = normalize_tool_result("read_file", {"content": "ok", "error": None})
        self.assertTrue(success["success"])
        self.assertIsNone(success["error"])

        failure = normalize_tool_result(
            "read_file", {"content": "", "error": "missing"}
        )
        self.assertFalse(failure["success"])
        self.assertEqual(failure["error"], "missing")

        error = tool_error_result("read_file", "denied", denied=True)
        self.assertFalse(error["success"])
        self.assertTrue(error["denied"])

        truncated = truncate_tool_result(
            {"success": True, "tool": "x", "result": "x" * 1000}, 400
        )
        self.assertTrue(truncated["truncated"])

    def test_validate_arguments_accepts_valid_schema_values(self) -> None:
        spec = REGISTRY.get("read_file")
        self.assertIsNotNone(spec)
        self.assertEqual(validate_tool_arguments(spec, {"path": "a.py"}), [])


if __name__ == "__main__":
    unittest.main()
