"""Tests for HashCode distribution metadata, CLI commands, and configuration."""

from __future__ import annotations

import importlib.metadata
import io
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from coding_agent import distribution, paths, setup_config
from coding_agent import config as config_module
from coding_agent import version as version_module
from coding_agent.cli import _resolve_argv, main
from coding_agent.distribution import (
    DISTRIBUTION_NAME,
    OFFICIAL_INDEX,
    normalize_version,
    uninstall,
    update,
)
from coding_agent.version import FALLBACK_VERSION, get_version

REPO_ROOT = Path(__file__).resolve().parents[1]


def _completed(returncode: int = 0, stdout: str = "", stderr: str = ""):
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


class PackageMetadataTests(unittest.TestCase):
    def test_version_reports_installed_metadata_with_fallback(self) -> None:
        self.assertEqual(get_version(), importlib.metadata.version(DISTRIBUTION_NAME))
        with patch.object(
            version_module,
            "version",
            side_effect=importlib.metadata.PackageNotFoundError(DISTRIBUTION_NAME),
        ):
            self.assertEqual(version_module.get_version(), FALLBACK_VERSION)
        with patch.object(version_module, "version", return_value="9.8.7"):
            self.assertEqual(version_module.get_version(), "9.8.7")
        with patch.object(version_module, "version", return_value=""):
            self.assertEqual(version_module.get_version(), FALLBACK_VERSION)

    def test_pyproject_metadata_and_entry_points(self) -> None:
        with (REPO_ROOT / "pyproject.toml").open("rb") as handle:
            project = tomllib.load(handle)["project"]
        self.assertEqual(project["name"], DISTRIBUTION_NAME)
        self.assertEqual(project["name"], "hashcode-cli")
        self.assertEqual(project["version"], FALLBACK_VERSION)
        self.assertRegex(
            project["version"],
            r"^[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?$",
        )
        self.assertFalse(project["version"].lower().startswith("v"))
        with (REPO_ROOT / "uv.lock").open("rb") as handle:
            lock = tomllib.load(handle)
        locked_hashcode = [
            package
            for package in lock["package"]
            if package.get("name") == DISTRIBUTION_NAME
        ]
        self.assertEqual(len(locked_hashcode), 1)
        self.assertEqual(locked_hashcode[0]["version"], project["version"])
        self.assertEqual(project["requires-python"], ">=3.14")
        self.assertEqual(project["license"], "MIT")
        self.assertEqual(project["license-files"], ["LICENSE"])
        self.assertEqual(project["readme"], "README.md")
        self.assertEqual(project["scripts"]["hashcode"], "coding_agent.cli:main")
        self.assertEqual(project["scripts"]["coding-agent"], "coding_agent.cli:main")
        dependencies = {item.split(">=", 1)[0] for item in project["dependencies"]}
        self.assertTrue(
            {
                "groq",
                "langgraph",
                "python-dotenv",
                "tavily-python",
                "black",
                "rich",
                "prompt_toolkit",
            }.issubset(dependencies)
        )
        self.assertTrue((REPO_ROOT / "README.md").is_file())
        self.assertTrue((REPO_ROOT / "LICENSE").is_file())

    def test_packaged_logo_matches_root_asset(self) -> None:
        root_asset = REPO_ROOT / "assets" / "hashcode.svg"
        packaged_asset = REPO_ROOT / "src" / "coding_agent" / "assets" / "hashcode.svg"
        self.assertEqual(root_asset.read_bytes(), packaged_asset.read_bytes())

    def test_find_uv_honors_user_install_dir(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hashcode-find-uv-") as directory:
            install_dir = Path(directory) / "custom-uv"
            install_dir.mkdir()
            uv_exe = install_dir / "uv.exe"
            uv_exe.write_text("fake", encoding="ascii")
            with (
                patch.object(distribution.shutil, "which", return_value=None),
                patch.dict(
                    os.environ,
                    {"UV_INSTALL_DIR": str(install_dir), "PATH": ""},
                    clear=False,
                ),
            ):
                found = distribution.find_uv()
            self.assertEqual(Path(found).resolve(), uv_exe.resolve())


class CliTests(unittest.TestCase):
    def test_version_and_help(self) -> None:
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["--version"]), 0)
        self.assertEqual(output.getvalue().strip(), f"hashcode {get_version()}")

        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["--help"]), 0)
        help_text = output.getvalue()
        for command in ("setup", "update", "uninstall"):
            self.assertIn(command, help_text)

    def test_unknown_arguments_return_usage_error(self) -> None:
        error = io.StringIO()
        with redirect_stderr(error):
            self.assertEqual(main(["made-up-command"]), 2)
        self.assertIn("invalid choice", error.getvalue())

    def test_update_command_dispatch_and_pinning(self) -> None:
        with patch("coding_agent.cli.update", return_value=0) as mocked_update:
            self.assertEqual(main(["update"]), 0)
            mocked_update.assert_called_once_with(None)
            mocked_update.reset_mock()
            self.assertEqual(main(["update", "v1.2.3"]), 0)
            mocked_update.assert_called_once_with("v1.2.3")
            mocked_update.reset_mock()
            self.assertEqual(main(["update", "--version", "2.0.0"]), 0)
            mocked_update.assert_called_once_with("2.0.0")
            mocked_update.reset_mock()
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(main(["update", "1.0.0", "--version", "2.0.0"]), 2)
            self.assertIn("only once", output.getvalue())
            mocked_update.assert_not_called()

    def test_setup_and_uninstall_dispatch_flags(self) -> None:
        with patch("coding_agent.cli.run_setup", return_value=0) as setup_mock:
            self.assertEqual(main(["setup"]), 0)
            setup_mock.assert_called_once_with()
        with patch("coding_agent.cli.uninstall", return_value=0) as uninstall_mock:
            self.assertEqual(main(["uninstall"]), 0)
            uninstall_mock.assert_called_once_with(purge_config=False, yes=False)
            uninstall_mock.reset_mock()
            self.assertEqual(main(["uninstall", "--purge-config", "--yes"]), 0)
            uninstall_mock.assert_called_once_with(purge_config=True, yes=True)

    def test_argument_resolution_ignores_unrelated_test_runner_arguments(self) -> None:
        with patch.object(sys, "argv", ["runner", "discover", "-s", "tests"]):
            self.assertEqual(_resolve_argv(None), [])
        with patch.object(sys, "argv", ["C:/Tools/hashcode.exe", "update", "1.2.3"]):
            self.assertEqual(_resolve_argv(None), ["update", "1.2.3"])
        with patch.object(sys, "argv", ["runner", "setup"]):
            self.assertEqual(_resolve_argv(None), ["setup"])
        self.assertEqual(_resolve_argv(["--version"]), ["--version"])


class ConfigPathsTests(unittest.TestCase):
    def test_user_config_directory_resolution(self) -> None:
        with patch.dict(
            os.environ,
            {"APPDATA": "C:/AppData", "XDG_CONFIG_HOME": "C:/Xdg"},
            clear=True,
        ):
            self.assertEqual(paths.user_config_dir(), Path("C:/AppData/hashcode"))
            self.assertEqual(
                paths.user_env_file(), Path("C:/AppData/hashcode/config.env")
            )
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": "C:/Xdg"}, clear=True):
            self.assertEqual(paths.user_config_dir(), Path("C:/Xdg/hashcode"))
        with patch.dict(
            os.environ, {"HASHCODE_CONFIG_DIR": "C:/Custom/HashCode"}, clear=True
        ):
            self.assertEqual(
                paths.user_env_file(), Path("C:/Custom/HashCode/config.env")
            )

    def test_installed_package_uses_working_directory_for_logs(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            site_package = Path(directory) / "site-packages" / "coding_agent"
            site_package.mkdir(parents=True)
            fake_paths_file = site_package / "paths.py"
            fake_paths_file.write_text("", encoding="utf-8")
            workdir = Path(directory) / "project"
            workdir.mkdir()
            old_cwd = os.getcwd()
            os.chdir(workdir)
            try:
                with patch.object(paths, "__file__", str(fake_paths_file)):
                    self.assertIsNone(paths.source_checkout_root())
                    self.assertEqual(paths.runtime_data_root(), Path.cwd())
                    self.assertEqual(config_module.runtime_data_root(), Path.cwd())
            finally:
                os.chdir(old_cwd)

    def test_user_env_defaults_do_not_override_explicit_environment(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_file = Path(directory) / "config.env"
            config_file.write_text(
                "GROQ_API_KEY=gsk_from_user_file\n"
                "TAVILY_API_KEY=tvly-from-user-file\n"
                "UNRELATED_KEY=ignored\n",
                encoding="utf-8",
            )
            with patch.dict(
                os.environ, {"GROQ_API_KEY": "gsk_from_environment"}, clear=True
            ):
                loaded = config_module.load_user_env_defaults(config_file)
                self.assertEqual(loaded, ["TAVILY_API_KEY"])
                self.assertEqual(os.environ["GROQ_API_KEY"], "gsk_from_environment")
                self.assertEqual(os.environ["TAVILY_API_KEY"], "tvly-from-user-file")
                self.assertNotIn("UNRELATED_KEY", os.environ)
            self.assertEqual(
                config_module.load_user_env_defaults(Path(directory) / "missing.env"),
                [],
            )

    def test_local_env_loading_order_and_deduplication(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            checkout = base / "checkout"
            checkout.mkdir()
            project = base / "project"
            project.mkdir()
            (checkout / ".env").write_text("A=1\n", encoding="utf-8")
            (project / ".env").write_text("B=2\n", encoding="utf-8")
            calls: list[Path] = []
            old_cwd = os.getcwd()
            os.chdir(project)
            try:
                with (
                    patch.object(
                        config_module,
                        "load_dotenv",
                        side_effect=lambda value=None, *a, **k: calls.append(
                            Path(value)
                        ),
                    ),
                    patch.object(
                        config_module, "source_checkout_root", return_value=checkout
                    ),
                ):
                    config_module._load_local_env_files()
                self.assertEqual(calls, [project / ".env", checkout / ".env"])
                calls.clear()
                with (
                    patch.object(
                        config_module,
                        "load_dotenv",
                        side_effect=lambda value=None, *a, **k: calls.append(
                            Path(value)
                        ),
                    ),
                    patch.object(
                        config_module, "source_checkout_root", return_value=project
                    ),
                ):
                    config_module._load_local_env_files()
                self.assertEqual(calls, [project / ".env"])
            finally:
                os.chdir(old_cwd)


class SetupCommandTests(unittest.TestCase):
    def test_api_key_validation_rules(self) -> None:
        self.assertIsNone(
            setup_config.validate_api_key("GROQ_API_KEY", "gsk_testkey123456")
        )
        self.assertIsNone(
            setup_config.validate_api_key("TAVILY_API_KEY", "tvly-testkey123456")
        )
        invalid_values = {
            "GROQ_API_KEY": [
                "",
                "   ",
                "short",
                "gsk_",
                "wrong_prefix_123456",
                "gsk_has space123456",
                "gsk_your_api_key_here",
                "gsk_abcdefghijkl\tmno",
                "gsk_" + "a" * 600,
            ],
            "TAVILY_API_KEY": [
                "",
                "tvly-123",
                "gsk_wrongprefix123456",
                "tvly-placeholder123456",
                "tvly-has\nnewline",
            ],
        }
        for name, values in invalid_values.items():
            for value in values:
                with self.subTest(name=name, value=value):
                    self.assertIsNotNone(setup_config.validate_api_key(name, value))

    def test_env_text_update_preserves_comments_and_unrelated_keys(self) -> None:
        existing = (
            "# keep this comment\n"
            "OTHER_SETTING=still-here\n"
            "export GROQ_API_KEY=old-value\n"
            "GROQ_API_KEY=duplicate-old\n"
            "TAVILY_API_KEY=old-tavily\n"
            "# trailing comment\n"
        )
        updated = setup_config.updated_env_text(
            existing,
            {
                "GROQ_API_KEY": "gsk_newvalue123456",
                "TAVILY_API_KEY": "tvly-newvalue123456",
            },
        )
        self.assertIn("# keep this comment\nOTHER_SETTING=still-here\n", updated)
        self.assertIn("export GROQ_API_KEY=gsk_newvalue123456\n", updated)
        self.assertNotIn("duplicate-old", updated)
        self.assertIn("TAVILY_API_KEY=tvly-newvalue123456\n", updated)
        self.assertIn("# trailing comment\n", updated)

    def test_interactive_setup_updates_invalid_existing_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_file = Path(directory) / "config.env"
            config_file.write_text(
                "# Developer settings\n"
                "OTHER=preserved\n"
                "GROQ_API_KEY=bad\n"
                "TAVILY_API_KEY=also-bad\n",
                encoding="utf-8",
            )
            answers = iter(
                [
                    "",
                    "badprefix1234567890",
                    "gsk_newsecret1234567890",
                    "tvly-newsecret1234567890",
                ]
            )
            output: list[str] = []
            prompts: list[str] = []

            def reader(prompt: str) -> str:
                prompts.append(prompt)
                return next(answers)

            code = setup_config.run_setup(
                config_file, secret_reader=reader, output=output.append
            )
            self.assertEqual(code, 0)
            text = config_file.read_text(encoding="utf-8")
            self.assertIn("# Developer settings\n", text)
            self.assertIn("OTHER=preserved\n", text)
            self.assertIn("GROQ_API_KEY=gsk_newsecret1234567890\n", text)
            self.assertIn("TAVILY_API_KEY=tvly-newsecret1234567890\n", text)
            combined_output = "\n".join(output)
            self.assertIn("invalid format", combined_output)
            self.assertIn("required", combined_output)
            self.assertIn("Invalid GROQ_API_KEY", combined_output)
            self.assertIn("API configuration saved.", combined_output)
            for secret in (
                "badprefix1234567890",
                "gsk_newsecret1234567890",
                "tvly-newsecret1234567890",
            ):
                self.assertNotIn(secret, combined_output)
            self.assertTrue(prompts and all("GROQ_API_KEY" in p for p in prompts[:3]))

    def test_setup_cancel_does_not_modify_existing_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_file = Path(directory) / "config.env"
            original = (
                "GROQ_API_KEY=gsk_existing12345678\n"
                "TAVILY_API_KEY=tvly-existing123456\n"
                "# untouched\n"
            )
            config_file.write_text(original, encoding="utf-8")
            output: list[str] = []

            def cancel(_prompt: str) -> str:
                raise KeyboardInterrupt

            code = setup_config.run_setup(
                config_file, secret_reader=cancel, output=output.append
            )
            self.assertEqual(code, 1)
            self.assertEqual(config_file.read_text(encoding="utf-8"), original)
            self.assertIn("Setup cancelled", "\n".join(output))

    def test_setup_creates_missing_file_and_requires_missing_keys(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_file = Path(directory) / "config.env"
            answers = iter(["", "gsk_created123456789", "tvly-created12345678"])
            output: list[str] = []
            code = setup_config.run_setup(
                config_file,
                secret_reader=lambda _prompt: next(answers),
                output=output.append,
            )
            self.assertEqual(code, 0)
            text = config_file.read_text(encoding="utf-8")
            self.assertIn("GROQ_API_KEY=gsk_created123456789\n", text)
            self.assertIn("TAVILY_API_KEY=tvly-created12345678\n", text)
            self.assertIn("required", "\n".join(output))
            self.assertNotIn("gsk_created123456789", "\n".join(output))
            self.assertNotIn("tvly-created12345678", "\n".join(output))

    def test_setup_blank_input_keeps_valid_existing_keys(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_file = Path(directory) / "config.env"
            original = (
                "GROQ_API_KEY=gsk_existing12345678\n"
                "TAVILY_API_KEY=tvly-existing123456\n"
            )
            config_file.write_text(original, encoding="utf-8")
            output: list[str] = []
            code = setup_config.run_setup(
                config_file,
                secret_reader=lambda _prompt: "",
                output=output.append,
            )
            self.assertEqual(code, 0)
            self.assertEqual(config_file.read_text(encoding="utf-8"), original)

    def test_setup_uses_user_config_location_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "user-config" / "config.env"
            answers = iter(["gsk_defaultloc123456", "tvly-defaultloc12345"])
            with patch.object(setup_config, "user_env_file", return_value=target):
                code = setup_config.run_setup(
                    secret_reader=lambda _prompt: next(answers),
                    output=lambda _line: None,
                )
            self.assertEqual(code, 0)
            self.assertTrue(target.is_file())


class UpdateCommandTests(unittest.TestCase):
    def test_version_normalization_rejects_unsafe_values(self) -> None:
        self.assertEqual(normalize_version(" v1.2.3 "), "1.2.3")
        self.assertEqual(normalize_version("0.1.0rc1"), "0.1.0rc1")
        for value in (
            "",
            "   ",
            "1.0;calc",
            "1.0 2.0",
            "1.0\n2.0",
            "https://evil.example",
            "../1.0",
            "1.0 && whoami",
        ):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    normalize_version(value)

    def test_update_uses_official_index_and_cleans_index_environment(self) -> None:
        calls: list[tuple[list[str], dict[str, object]]] = []

        def runner(command, **kwargs):
            command_list = list(command)
            if command_list[1:3] == ["tool", "dir"]:
                return _completed(1)
            if command_list[1:4] == ["tool", "list", "--no-config"]:
                return _completed(0, stdout="hashcode-cli v1.0.0\n")
            calls.append((command_list, kwargs))
            return _completed(0)

        captured_environment = {
            "UV_INDEX": "https://evil.example/simple",
            "UV_INDEX_URL": "https://evil.example/simple",
            "UV_EXTRA_INDEX_URL": "https://evil.example/extra",
            "UV_DEFAULT_INDEX": "https://evil.example/default",
            "UV_FIND_LINKS": "C:/untrusted-wheels",
            "UV_NO_INDEX": "1",
            "UV_NO_SOURCES": "1",
            "UV_CONFIG_FILE": "C:/untrusted/uv.toml",
            "UV_INDEX_PRIVATE_URL": "https://evil.example/private",
            "UV_TOOL_DIR": "C:/Users/Test/uv/tools",
            "UNRELATED": "keep-me",
        }
        output: list[str] = []
        with patch.dict(os.environ, captured_environment, clear=True):
            code = update(output=output.append, uv_path="uv", runner=runner)
            self.assertEqual(
                os.environ["UV_INDEX_URL"], captured_environment["UV_INDEX_URL"]
            )
        self.assertEqual(code, 0)
        command, kwargs = calls[0]
        self.assertEqual(command[:3], ["uv", "tool", "install"])
        self.assertIn("--force", command)
        self.assertIn("--no-config", command)
        self.assertIn("--upgrade", command)
        self.assertIn("--default-index", command)
        self.assertEqual(command[command.index("--default-index") + 1], OFFICIAL_INDEX)
        python_index = command.index("--python")
        self.assertTrue(Path(command[python_index + 1]).is_file())
        self.assertEqual(command[-1], "hashcode-cli")
        environment = kwargs["environment"]
        for key in (
            "UV_INDEX",
            "UV_INDEX_URL",
            "UV_EXTRA_INDEX_URL",
            "UV_DEFAULT_INDEX",
            "UV_FIND_LINKS",
            "UV_NO_INDEX",
            "UV_NO_SOURCES",
            "UV_CONFIG_FILE",
            "UV_INDEX_PRIVATE_URL",
        ):
            self.assertNotIn(key, environment)
        self.assertEqual(environment["UV_TOOL_DIR"], "C:/Users/Test/uv/tools")
        self.assertEqual(environment["UNRELATED"], "keep-me")
        self.assertIn("updated", "\n".join(output).lower())

    def test_update_can_pin_a_release_version(self) -> None:
        calls: list[list[str]] = []

        def runner(command, **kwargs):
            command_list = list(command)
            if command_list[1:3] == ["tool", "dir"]:
                return _completed(1)
            if command_list[1:4] == ["tool", "list", "--no-config"]:
                return _completed(0, stdout="hashcode-cli v1.2.3\n")
            calls.append(command_list)
            return _completed(0)

        output: list[str] = []
        code = update("v1.2.3", output=output.append, uv_path="uv", runner=runner)
        self.assertEqual(code, 0)
        command = calls[0]
        self.assertNotIn("--upgrade", command)
        self.assertEqual(command[-1], "hashcode-cli==1.2.3")
        self.assertIn("1.2.3", "\n".join(output))

    def test_update_handles_missing_uv_invalid_version_and_failure(self) -> None:
        calls: list[list[str]] = []

        def runner(command, **kwargs):
            if list(command)[1:3] == ["tool", "dir"]:
                return _completed(1)
            calls.append(list(command))
            return _completed(7)

        output: list[str] = []
        with patch.object(distribution, "find_uv", return_value=None):
            self.assertEqual(update(output=output.append, runner=runner), 1)
        self.assertEqual(calls, [])
        self.assertIn("uv was not found", "\n".join(output))

        output = []
        code = update("bad version", output=output.append, uv_path="uv", runner=runner)
        self.assertEqual(code, 2)
        self.assertEqual(calls, [])
        self.assertIn("Version must look like", "\n".join(output))

        output = []
        code = update(output=output.append, uv_path="uv", runner=runner)
        self.assertEqual(code, 7)
        self.assertIn(
            "existing configuration was not changed", "\n".join(output).lower()
        )

    def test_update_verifies_installed_version_and_fails_safely(self) -> None:
        calls: list[list[str]] = []

        def runner_with_listing(listing: str, returncode: int = 0):
            def runner(command, **kwargs):
                command_list = list(command)
                if command_list[1:3] == ["tool", "dir"]:
                    return _completed(1)
                if command_list[1:4] == ["tool", "list", "--no-config"]:
                    return _completed(returncode, stdout=listing)
                calls.append(command_list)
                return _completed(0)

            return runner

        output: list[str] = []
        code = update(
            output=output.append,
            uv_path="uv",
            runner=runner_with_listing(""),
        )
        self.assertEqual(code, 1)
        self.assertIn("could not verify", "\n".join(output).lower())
        self.assertIn(
            "existing configuration was not changed", "\n".join(output).lower()
        )

        output = []
        code = update(
            "1.2.3",
            output=output.append,
            uv_path="uv",
            runner=runner_with_listing("hashcode-cli v9.9.9\n"),
        )
        self.assertEqual(code, 1)
        self.assertIn("does not match requested version", "\n".join(output))
        self.assertIn("1.2.3", "\n".join(output))

        output = []
        code = update(
            output=output.append,
            uv_path="uv",
            runner=runner_with_listing("", returncode=3),
        )
        self.assertEqual(code, 1)
        self.assertIn("could not verify", "\n".join(output).lower())

    def test_update_inside_uv_tool_environment_is_deferred(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            tools_dir = Path(directory) / "tools"
            spawned: list[tuple[list[str], dict[str, object]]] = []

            def runner(command, **kwargs):
                if list(command)[1:3] == ["tool", "dir"]:
                    return _completed(0, stdout=str(tools_dir) + "\n")
                raise AssertionError(f"update ran uv in-process: {command}")

            def fake_popen(command, **kwargs):
                spawned.append((list(command), kwargs))
                return object()

            with (
                patch.object(
                    distribution.sys,
                    "prefix",
                    str(tools_dir / "hashcode-cli"),
                ),
                patch.object(
                    distribution.shutil, "which", return_value="powershell.exe"
                ),
                patch.object(distribution.os, "name", "nt"),
            ):
                output: list[str] = []
                code = update(
                    output=output.append,
                    uv_path="C:/Tools/uv.exe",
                    runner=runner,
                    popen=fake_popen,
                )
                pinned_output: list[str] = []
                pinned_code = update(
                    "v1.2.3",
                    output=pinned_output.append,
                    uv_path="C:/Tools/uv.exe",
                    runner=runner,
                    popen=fake_popen,
                )
        self.assertEqual(code, 0)
        self.assertEqual(pinned_code, 0)
        self.assertEqual(len(spawned), 2)
        self.assertIn("scheduled", "\n".join(output).lower())
        self.assertIn("existing user configuration", "\n".join(output).lower())
        latest_script = spawned[0][0][-1]
        self.assertIn("Wait-Process -Id", latest_script)
        self.assertIn("tool install --force --no-config", latest_script)
        self.assertIn("--default-index 'https://pypi.org/simple'", latest_script)
        self.assertIn("--upgrade", latest_script)
        self.assertIn("'hashcode-cli'", latest_script)
        pinned_script = spawned[1][0][-1]
        self.assertNotIn("--upgrade", pinned_script)
        self.assertIn("'hashcode-cli==1.2.3'", pinned_script)
        self.assertIn("1.2.3", "\n".join(pinned_output))
        self.assertFalse(any("--upgrade" in part for part in spawned[1][0][:-1]))

    def test_deferred_update_scripts_quote_and_preserve_official_index(self) -> None:
        windows = distribution._build_deferred_update_powershell(
            r"C:\Tools\uv.exe",
            package="hashcode-cli==1.2.3",
            python=r"C:\Python 3.14\python.exe",
            upgrade=False,
            parent_pid=4321,
        )
        self.assertIn("$targetPid = 4321", windows)
        self.assertIn(r"& 'C:\Tools\uv.exe' tool install --force", windows)
        self.assertIn("--default-index 'https://pypi.org/simple'", windows)
        self.assertIn(r"--python 'C:\Python 3.14\python.exe'", windows)
        self.assertIn("'hashcode-cli==1.2.3'", windows)
        self.assertNotIn("--upgrade", windows)
        self.assertNotIn("http://", windows)
        self.assertIn("tool list --no-config", windows)
        self.assertIn("if ($installedMatch.Groups[1].Value -ne '1.2.3')", windows)
        posix = distribution._build_deferred_update_posix(
            "/usr/bin/uv",
            package="hashcode-cli",
            python="/usr/bin/python3.14",
            upgrade=True,
            parent_pid=4321,
        )
        self.assertIn("kill -0 4321", posix)
        self.assertIn("--default-index 'https://pypi.org/simple'", posix)
        self.assertIn("--upgrade 'hashcode-cli'", posix)
        self.assertIn("tool list --no-config", posix)
        self.assertIn("grep -Eq", posix)
        self.assertNotIn("tool uninstall", posix)

    def test_deferred_update_scheduling_failure_is_reported(self) -> None:
        output: list[str] = []
        with (
            patch.object(distribution, "is_uv_tool_installation", return_value=True),
            patch.object(distribution, "_spawn_deferred_script", return_value=False),
        ):
            code = update(
                output=output.append, uv_path="uv", runner=lambda *a, **k: None
            )
        self.assertEqual(code, 1)
        self.assertIn("scheduling", "\n".join(output).lower())


class UninstallCommandTests(unittest.TestCase):
    def test_uninstall_cancellation_removes_nothing(self) -> None:
        calls: list[list[str]] = []

        def runner(command, **kwargs):
            calls.append(list(command))
            return _completed(0)

        for answer in ("n", "", "no"):
            output: list[str] = []
            code = uninstall(
                confirm=lambda _prompt, value=answer: value,
                output=output.append,
                uv_path="uv",
                runner=runner,
            )
            self.assertEqual(code, 0)
            self.assertIn("cancelled", "\n".join(output).lower())
        self.assertEqual(calls, [])

        def cancelled(_prompt: str) -> str:
            raise EOFError

        output = []
        self.assertEqual(
            uninstall(
                confirm=cancelled,
                output=output.append,
                uv_path="uv",
                runner=runner,
            ),
            0,
        )
        self.assertEqual(calls, [])

    def test_uninstall_preserves_configuration_by_default(self) -> None:
        calls: list[list[str]] = []

        def runner(command, **kwargs):
            calls.append(list(command))
            if list(command)[1:3] == ["tool", "dir"]:
                return _completed(0, stdout="C:/somewhere/else\n")
            return _completed(0)

        with patch.dict(
            os.environ, {"HASHCODE_CONFIG_DIR": "C:/HashCodeConfig"}, clear=True
        ):
            output: list[str] = []
            code = uninstall(
                yes=True,
                output=output.append,
                uv_path="uv",
                runner=runner,
            )
        self.assertEqual(code, 0)
        self.assertIn(["uv", "tool", "uninstall", "hashcode-cli"], calls)
        self.assertIn("preserved", "\n".join(output).lower())

    def test_uninstall_purge_removes_only_owned_config_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_dir = Path(directory) / "hashcode"
            config_dir.mkdir()
            (config_dir / "config.env").write_text("KEY=old\n", encoding="utf-8")
            (config_dir / "config.json").write_text("{}", encoding="utf-8")
            (config_dir / "history").write_text("hi\n", encoding="utf-8")
            (config_dir / ".config.env.tmp123").write_text("temp", encoding="utf-8")
            unrelated = config_dir / "notes.txt"
            unrelated.write_text("keep me", encoding="utf-8")

            def runner(command, **kwargs):
                if list(command)[1:3] == ["tool", "dir"]:
                    return _completed(0, stdout="C:/somewhere/else\n")
                return _completed(0)

            output: list[str] = []
            with patch.dict(
                os.environ, {"HASHCODE_CONFIG_DIR": str(config_dir)}, clear=True
            ):
                code = uninstall(
                    purge_config=True,
                    yes=True,
                    output=output.append,
                    uv_path="uv",
                    runner=runner,
                )
            self.assertEqual(code, 0)
            self.assertEqual(
                sorted(item.name for item in config_dir.iterdir()), ["notes.txt"]
            )
            self.assertEqual(unrelated.read_text(encoding="utf-8"), "keep me")
            self.assertIn("Removed 4 HashCode-owned", "\n".join(output))

    def test_uninstall_repeat_is_safe_and_purges_config_when_requested(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_dir = Path(directory) / "hashcode"
            config_dir.mkdir()
            config_file = config_dir / "config.env"
            config_file.write_text("KEY=keep\n", encoding="utf-8")
            unrelated = config_dir / "notes.txt"
            unrelated.write_text("keep me", encoding="utf-8")
            calls: list[list[str]] = []

            def runner(command, **kwargs):
                calls.append(list(command))
                if list(command)[1:3] == ["tool", "dir"]:
                    return _completed(0, stdout="C:/somewhere/else\n")
                if list(command)[1:3] == ["tool", "uninstall"]:
                    return _completed(
                        2,
                        stderr="error: `hashcode-cli` is not installed\n",
                    )
                raise AssertionError(f"unexpected command: {command}")

            with patch.dict(
                os.environ, {"HASHCODE_CONFIG_DIR": str(config_dir)}, clear=True
            ):
                output: list[str] = []
                code = uninstall(
                    yes=True,
                    output=output.append,
                    uv_path="uv",
                    runner=runner,
                )
                self.assertEqual(code, 0)
                self.assertIn("already uninstalled", "\n".join(output).lower())
                self.assertEqual(config_file.read_text(encoding="utf-8"), "KEY=keep\n")

                purge_output: list[str] = []
                purge_code = uninstall(
                    purge_config=True,
                    yes=True,
                    output=purge_output.append,
                    uv_path="uv",
                    runner=runner,
                )
            self.assertEqual(purge_code, 0)
            self.assertFalse(config_file.exists())
            self.assertEqual(unrelated.read_text(encoding="utf-8"), "keep me")
            self.assertIn("HashCode-owned", "\n".join(purge_output))
            self.assertIn(["uv", "tool", "uninstall", "hashcode-cli"], calls)

    def test_uninstall_preserves_config_when_removal_cannot_be_verified(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_dir = Path(directory) / "hashcode"
            config_dir.mkdir()
            config_file = config_dir / "config.env"
            config_file.write_text("KEY=keep\n", encoding="utf-8")

            def runner(command, **kwargs):
                if list(command)[1:3] == ["tool", "dir"]:
                    return _completed(0, stdout="C:/somewhere/else\n")
                if list(command)[1:3] == ["tool", "uninstall"]:
                    return _completed(0)
                if list(command)[1:4] == ["tool", "list", "--no-config"]:
                    return _completed(0, stdout="hashcode-cli v1.0.0\n")
                raise AssertionError(f"unexpected command: {command}")

            output: list[str] = []
            with patch.dict(
                os.environ, {"HASHCODE_CONFIG_DIR": str(config_dir)}, clear=True
            ):
                code = uninstall(
                    purge_config=True,
                    yes=True,
                    output=output.append,
                    uv_path="uv",
                    runner=runner,
                )
            self.assertEqual(code, 1)
            self.assertTrue(config_file.is_file())
            self.assertIn("could not verify", "\n".join(output).lower())
            self.assertIn("preserved", "\n".join(output).lower())

    def test_uninstall_preserves_config_when_tool_listing_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_file = Path(directory) / "config.env"
            config_file.write_text("KEY=keep\n", encoding="utf-8")

            def runner(command, **kwargs):
                if list(command)[1:3] == ["tool", "dir"]:
                    return _completed(0, stdout="C:/somewhere/else\n")
                if list(command)[1:3] == ["tool", "uninstall"]:
                    return _completed(0)
                if list(command)[1:4] == ["tool", "list", "--no-config"]:
                    return _completed(5, stderr="uv tool list failed")
                raise AssertionError(f"unexpected command: {command}")

            output: list[str] = []
            with patch.dict(os.environ, {"HASHCODE_CONFIG_DIR": directory}, clear=True):
                code = uninstall(
                    purge_config=True,
                    yes=True,
                    output=output.append,
                    uv_path="uv",
                    runner=runner,
                )
            self.assertEqual(code, 1)
            self.assertTrue(config_file.is_file())
            self.assertIn("could not verify", "\n".join(output).lower())
            self.assertIn("preserved", "\n".join(output).lower())

    def test_purge_user_config_removes_empty_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_dir = Path(directory) / "hashcode"
            config_dir.mkdir()
            (config_dir / "config.env").write_text("x", encoding="utf-8")
            with patch.dict(
                os.environ, {"HASHCODE_CONFIG_DIR": str(config_dir)}, clear=True
            ):
                removed = distribution.purge_user_config()
            self.assertEqual([path.name for path in removed], ["config.env"])
            self.assertFalse(config_dir.exists())

    def test_uninstall_handles_missing_uv_and_uv_failure(self) -> None:
        output: list[str] = []
        with patch.object(distribution, "find_uv", return_value=None):
            self.assertEqual(uninstall(yes=True, output=output.append), 1)
        self.assertIn("uv was not found", "\n".join(output))

        with tempfile.TemporaryDirectory() as directory:
            config_file = Path(directory) / "config.env"
            config_file.write_text("GROQ_API_KEY=keep\n", encoding="utf-8")

            def failing_runner(command, **kwargs):
                if list(command)[1:3] == ["tool", "dir"]:
                    return _completed(0, stdout="C:/somewhere/else\n")
                return _completed(4)

            output = []
            with patch.dict(os.environ, {"HASHCODE_CONFIG_DIR": directory}, clear=True):
                code = uninstall(
                    purge_config=True,
                    yes=True,
                    output=output.append,
                    uv_path="uv",
                    runner=failing_runner,
                )
            self.assertEqual(code, 4)
            self.assertTrue(config_file.is_file())
            self.assertIn("preserved", "\n".join(output).lower())

    def test_detects_uv_tool_environment(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            tools_dir = Path(directory) / "tools"

            def runner(command, **kwargs):
                return _completed(0, stdout=str(tools_dir) + "\n")

            with patch.object(
                distribution.sys, "prefix", str(tools_dir / "hashcode-cli")
            ):
                self.assertTrue(
                    distribution.is_uv_tool_installation("uv", runner=runner)
                )
            with patch.object(distribution.sys, "prefix", directory):
                self.assertFalse(
                    distribution.is_uv_tool_installation("uv", runner=runner)
                )
            with patch.object(
                distribution, "sys", type("FakeSys", (), {"prefix": "/x"})()
            ):
                self.assertFalse(
                    distribution.is_uv_tool_installation(
                        "uv", runner=lambda *a, **k: _completed(1)
                    )
                )

    def test_deferred_uninstall_scripts_preserve_config_unless_requested(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_dir = Path(directory) / "hashcode"
            with patch.dict(
                os.environ, {"HASHCODE_CONFIG_DIR": str(config_dir)}, clear=True
            ):
                preserve = distribution._build_deferred_powershell(
                    r"C:\Tools\uv.exe", purge_config=False, parent_pid=1234
                )
                purge = distribution._build_deferred_powershell(
                    r"C:\Tools\uv.exe", purge_config=True, parent_pid=1234
                )
                posix_preserve = distribution._build_deferred_posix(
                    "/usr/bin/uv", purge_config=False, parent_pid=1234
                )
                posix_purge = distribution._build_deferred_posix(
                    "/usr/bin/uv", purge_config=True, parent_pid=1234
                )
        self.assertIn("$targetPid = 1234", preserve)
        self.assertIn("tool uninstall hashcode-cli", preserve)
        self.assertIn("if ($uninstallText -match 'is not installed')", preserve)
        self.assertNotIn("Remove-Item", preserve)
        self.assertIn("if ($uninstallExit -eq 0)", purge)
        self.assertIn(str(config_dir / "config.env"), purge)
        self.assertIn("Remove-Item", purge)
        self.assertIn("while kill -0 1234", posix_preserve)
        self.assertIn("tool uninstall hashcode-cli", posix_preserve)
        self.assertIn("if out=$(", posix_preserve)
        self.assertNotIn("If out=", posix_preserve)
        self.assertNotIn("If printf", posix_preserve)
        self.assertNotIn("rm -f", posix_preserve)
        self.assertIn("rm -f --", posix_purge)
        self.assertIn(str(config_dir / "config.env"), posix_purge)
        self.assertIn(".config.env.*", posix_purge)

    def test_deferred_uninstall_schedules_detached_helper(self) -> None:
        spawned: list[tuple[list[str], dict[str, object]]] = []

        def fake_popen(command, **kwargs):
            spawned.append((list(command), kwargs))
            return object()

        output: list[str] = []
        with (
            patch.object(distribution.shutil, "which", return_value="powershell.exe"),
            patch.object(distribution.os, "name", "nt"),
            patch.object(
                distribution,
                "_build_deferred_powershell",
                return_value="helper-script",
            ),
        ):
            scheduled = distribution._schedule_deferred_uninstall(
                "uv.exe", purge_config=False, output=output.append, popen=fake_popen
            )
        self.assertTrue(scheduled)
        self.assertEqual(len(spawned), 1)
        command, kwargs = spawned[0]
        self.assertEqual(command[0], "powershell.exe")
        self.assertIn("-NoProfile", command)
        self.assertIn("helper-script", command)
        self.assertIs(kwargs["stdin"], subprocess.DEVNULL)
        self.assertIs(kwargs["stdout"], subprocess.DEVNULL)
        self.assertIs(kwargs["stderr"], subprocess.DEVNULL)
        self.assertTrue(kwargs["close_fds"])

    def test_owned_config_paths_are_limited_to_hashcode_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_dir = Path(directory) / "hashcode"
            config_dir.mkdir()
            for name in ("config.env", "unrelated.txt", ".config.env.tmp"):
                (config_dir / name).write_text("x", encoding="utf-8")
            with patch.dict(
                os.environ, {"HASHCODE_CONFIG_DIR": str(config_dir)}, clear=True
            ):
                paths_list = distribution.owned_config_paths()
            names = {path.name for path in paths_list}
            self.assertTrue(
                {"config.env", "config.json", "history", ".config.env.tmp"}.issubset(
                    names
                )
            )
            self.assertNotIn("unrelated.txt", names)


if __name__ == "__main__":
    unittest.main()
