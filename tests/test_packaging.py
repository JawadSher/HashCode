"""Build/validation and isolated uv-tool installation tests.

These tests use temporary tool, bin, and configuration directories. They do not
touch the developer's installed HashCode tool or user configuration and never
call a paid LLM API.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
UV = shutil.which("uv")
REQUIRED_WHEEL_FILES = {
    "coding_agent/__init__.py",
    "coding_agent/cli.py",
    "coding_agent/config.py",
    "coding_agent/distribution.py",
    "coding_agent/paths.py",
    "coding_agent/setup_config.py",
    "coding_agent/version.py",
    "coding_agent/assets/hashcode.svg",
}


def _project_version() -> str:
    with (REPO_ROOT / "pyproject.toml").open("rb") as handle:
        return str(tomllib.load(handle)["project"]["version"])


def _load_validator():
    script = REPO_ROOT / "scripts" / "validate_dist.py"
    spec = importlib.util.spec_from_file_location("hashcode_validate_dist", script)
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load distribution validator.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _build_distributions(out_dir: Path) -> None:
    result = subprocess.run(
        [UV or "uv", "build", "--out-dir", str(out_dir)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(
            "uv build failed:\n" f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )


@unittest.skipUnless(UV, "uv is required to build distributions")
class DistributionArtifactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._temp = tempfile.TemporaryDirectory(prefix="hashcode-dist-tests-")
        cls.dist_dir = Path(cls._temp.name)
        _build_distributions(cls.dist_dir)
        cls.validator = _load_validator()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._temp.cleanup()

    def test_package_builds_as_wheel_and_sdist_with_required_contents(self) -> None:
        version = _project_version()
        wheel = self.dist_dir / f"hashcode_cli-{version}-py3-none-any.whl"
        sdist = self.dist_dir / f"hashcode_cli-{version}.tar.gz"
        self.assertTrue(wheel.is_file(), wheel)
        self.assertTrue(sdist.is_file(), sdist)

        facts = self.validator.validate_distributions(
            self.dist_dir, expected_version=version
        )
        self.assertEqual(len(facts), 2)
        self.assertTrue(any("wheel" in fact for fact in facts))
        self.assertTrue(any("sdist" in fact for fact in facts))

        with zipfile.ZipFile(wheel) as archive:
            names = set(archive.namelist())
            self.assertTrue(REQUIRED_WHEEL_FILES.issubset(names))
            entry_metadata = next(name for name in names if name.endswith("/METADATA"))
            metadata = archive.read(entry_metadata).decode("utf-8")
            self.assertIn("Name: hashcode-cli", metadata)
            self.assertIn(f"Version: {version}", metadata)
            self.assertIn("Requires-Python: >=3.14", metadata)
            entry_points = archive.read(
                next(name for name in names if name.endswith("/entry_points.txt"))
            ).decode("utf-8")
            self.assertIn("hashcode = coding_agent.cli:main", entry_points)

    def test_distribution_validation_rejects_missing_or_mismatched_artifacts(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as empty_dir:
            with self.assertRaises(ValueError):
                self.validator.validate_distributions(Path(empty_dir))
        with self.assertRaises(ValueError):
            self.validator.validate_distributions(
                self.dist_dir, expected_version="99.99.99"
            )

    def test_distribution_validator_rejects_non_pep440_project_versions(
        self,
    ) -> None:
        for invalid_version in ("v1.0.0", "", "1.0 beta", "1.0;calc"):
            with self.subTest(version=invalid_version):
                with tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    (root / "pyproject.toml").write_text(
                        f'[project]\nname = "hashcode-cli"\nversion = "{invalid_version}"\n',
                        encoding="utf-8",
                    )
                    with self.assertRaises(ValueError):
                        self.validator._project_version(root)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pyproject.toml").write_text(
                '[project]\nname = "hashcode-cli"\nversion = "1.0.0"\n',
                encoding="utf-8",
            )
            self.assertEqual(self.validator._project_version(root), "1.0.0")


@unittest.skipUnless(
    os.name == "nt" and UV,
    "isolated uv tool installation tests require Windows and uv",
)
class InstalledToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._temp = tempfile.TemporaryDirectory(
            prefix="hashcode-installed-tests-", ignore_cleanup_errors=True
        )
        cls.base = Path(cls._temp.name)
        cls.dist_dir = cls.base / "dist"
        cls.dist_dir.mkdir()
        _build_distributions(cls.dist_dir)
        version = _project_version()
        cls.wheel = cls.dist_dir / f"hashcode_cli-{version}-py3-none-any.whl"
        cls.tool_dir = cls.base / "tools"
        cls.bin_dir = cls.base / "bin"
        cls.config_dir = cls.base / "config"
        cls.project = cls.base / "project"
        cls.project.mkdir()
        cls.env = os.environ.copy()
        for name in (
            "GROQ_API_KEY",
            "TAVILY_API_KEY",
            "PYTHONPATH",
            "PYTHONHOME",
            "VIRTUAL_ENV",
            "UV_INDEX",
            "UV_INDEX_URL",
            "UV_EXTRA_INDEX_URL",
            "UV_DEFAULT_INDEX",
            "UV_FIND_LINKS",
            "UV_NO_INDEX",
        ):
            cls.env.pop(name, None)
        cls.env.update(
            {
                "UV_TOOL_DIR": str(cls.tool_dir),
                "UV_TOOL_BIN_DIR": str(cls.bin_dir),
                "HASHCODE_CONFIG_DIR": str(cls.config_dir),
                "PYTHONUTF8": "1",
            }
        )
        cls.install_command = [
            UV,
            "tool",
            "install",
            "--no-config",
            "--default-index",
            "https://pypi.org/simple",
            "--python",
            sys.executable,
            str(cls.wheel),
        ]
        result = cls._run(cls.install_command, cwd=cls.project)
        if result.returncode != 0:
            raise AssertionError(
                "Isolated uv tool install failed:\n"
                f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            )
        cls.exe = cls.bin_dir / "hashcode.exe"
        cls.tool_python = cls.tool_dir / "hashcode-cli" / "Scripts" / "python.exe"
        if not cls.exe.is_file():
            raise AssertionError(f"hashcode.exe was not created at {cls.exe}")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._temp.cleanup()

    @classmethod
    def _run(cls, command, *, cwd: Path, input_text: str | None = None):
        kwargs = {
            "cwd": cwd,
            "env": cls.env,
            "capture_output": True,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "timeout": 120,
        }
        if input_text is not None:
            kwargs["input"] = input_text
        return subprocess.run(command, **kwargs)

    def test_installed_version_help_and_startup_from_any_directory(self) -> None:
        version = _project_version()
        elsewhere = self.base / "somewhere-else"
        elsewhere.mkdir()
        version_result = self._run([str(self.exe), "--version"], cwd=elsewhere)
        self.assertEqual(
            version_result.returncode,
            0,
            msg=version_result.stdout + version_result.stderr,
        )
        self.assertEqual(version_result.stdout.strip(), f"hashcode {version}")

        help_result = self._run([str(self.exe), "--help"], cwd=elsewhere)
        self.assertEqual(help_result.returncode, 0, msg=help_result.stderr)
        for command in ("setup", "update", "uninstall"):
            self.assertIn(command, help_result.stdout)

        launch_dir = self.base / "fresh-project"
        launch_dir.mkdir()
        (launch_dir / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
        launched = self._run([str(self.exe)], cwd=launch_dir, input_text="")
        self.assertEqual(
            launched.returncode,
            0,
            msg=launched.stdout[-2000:] + launched.stderr[-2000:],
        )
        self.assertFalse((launch_dir / "response.md").exists())
        events_path = launch_dir / "events.jsonl"
        self.assertTrue(events_path.is_file())
        event_lines = [
            json.loads(line)
            for line in events_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        self.assertTrue(event_lines)
        self.assertTrue(
            all(
                isinstance(event, dict) and event.get("type") and event.get("run_id")
                for event in event_lines
            )
        )
        self.assertNotIn("event logging failed", launched.stderr.lower())

    def test_installed_config_precedence_and_packaged_runtime_assets(self) -> None:
        self.assertTrue(self.tool_python.is_file(), self.tool_python)
        user_config = self.config_dir / "config.env"
        self.config_dir.mkdir(parents=True, exist_ok=True)
        user_config.write_text(
            "GROQ_API_KEY=gsk_userkey1234567890\n"
            "TAVILY_API_KEY=tvly-userkey12345678\n",
            encoding="utf-8",
        )
        project_env = self.project / ".env"
        project_env.write_text(
            "GROQ_API_KEY=gsk_projectkey1234567\n"
            "TAVILY_API_KEY=tvly-projectkey123456\n",
            encoding="utf-8",
        )
        probe = (
            "import os\n"
            "from pathlib import Path\n"
            "from importlib.metadata import version\n"
            "from coding_agent import config\n"
            "from coding_agent.ui.logo import _read_svg\n"
            "from coding_agent.ui.theme_manager import config_path\n"
            "print('groq=' + str(config.GROQ_API_KEY))\n"
            "print('tavily=' + str(config.TAVILY_API_KEY))\n"
            "print('root_is_cwd=' + str(config.PROJECT_ROOT == Path.cwd()))\n"
            "print('version=' + version('hashcode-cli'))\n"
            "print('logo=' + str(bool(_read_svg())))\n"
            "print('theme=' + str(config_path()))\n"
        )

        # Project .env outranks the per-user config file.
        result = self._run([str(self.tool_python), "-c", probe], cwd=self.project)
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        values = dict(line.split("=", 1) for line in result.stdout.strip().splitlines())
        self.assertEqual(values["groq"], "gsk_projectkey1234567")
        self.assertEqual(values["tavily"], "tvly-projectkey123456")
        self.assertEqual(values["root_is_cwd"], "True")
        self.assertEqual(values["version"], _project_version())
        self.assertEqual(values["logo"], "True")
        self.assertEqual(values["theme"], str(self.config_dir / "config.json"))

        # Explicit environment variables outrank both local and user config.
        override_env = self.env.copy()
        override_env["GROQ_API_KEY"] = "gsk_envkey12345678901"
        override_env.pop("TAVILY_API_KEY", None)
        override = subprocess.run(
            [str(self.tool_python), "-c", probe],
            cwd=self.project,
            env=override_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        self.assertEqual(override.returncode, 0, msg=override.stderr)
        override_values = dict(
            line.split("=", 1) for line in override.stdout.strip().splitlines()
        )
        self.assertEqual(override_values["groq"], "gsk_envkey12345678901")
        self.assertEqual(override_values["tavily"], "tvly-projectkey123456")

        # With no project .env, the per-user configuration is used.
        project_without_env = self.base / "project-without-env"
        project_without_env.mkdir()
        user_only = self._run(
            [str(self.tool_python), "-c", probe], cwd=project_without_env
        )
        self.assertEqual(user_only.returncode, 0, msg=user_only.stderr)
        user_values = dict(
            line.split("=", 1) for line in user_only.stdout.strip().splitlines()
        )
        self.assertEqual(user_values["groq"], "gsk_userkey1234567890")
        self.assertEqual(user_values["tavily"], "tvly-userkey12345678")

    def test_repeated_install_replaces_single_tool_and_preserves_config(self) -> None:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        config_file = self.config_dir / "config.env"
        sentinel = (
            "# keep this exact content\n"
            "GROQ_API_KEY=gsk_keepthis12345678\n"
            "TAVILY_API_KEY=tvly-keepthis1234567\n"
        )
        config_file.write_text(sentinel, encoding="utf-8")

        for _ in range(2):
            result = self._run(self.install_command, cwd=self.project)
            self.assertEqual(
                result.returncode,
                0,
                msg=result.stdout + result.stderr,
            )
        self.assertEqual(config_file.read_text(encoding="utf-8"), sentinel)
        self.assertEqual(
            [p.name for p in self.tool_dir.iterdir() if p.is_dir()],
            ["hashcode-cli"],
        )
        listed = self._run([UV, "tool", "list"], cwd=self.base)
        self.assertEqual(listed.returncode, 0, msg=listed.stderr)
        self.assertEqual(listed.stdout.count("hashcode-cli"), 1)
        self.assertIn(f"hashcode-cli v{_project_version()}", listed.stdout)
        version_result = self._run([str(self.exe), "--version"], cwd=self.base)
        self.assertEqual(version_result.returncode, 0)
        self.assertEqual(
            version_result.stdout.strip(), f"hashcode {_project_version()}"
        )

    def test_update_rejects_invalid_version_without_touching_install(self) -> None:
        result = self._run([str(self.exe), "update", "1.0;whoami"], cwd=self.base)
        self.assertEqual(result.returncode, 2, msg=result.stdout + result.stderr)
        self.assertIn("Version must look like", result.stdout)
        version_result = self._run([str(self.exe), "--version"], cwd=self.base)
        self.assertEqual(version_result.returncode, 0)
        self.assertEqual(
            version_result.stdout.strip(), f"hashcode {_project_version()}"
        )

    def test_z_uninstall_command_removes_tool_and_preserves_config(self) -> None:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        config_file = self.config_dir / "config.env"
        sentinel = "# keep config\nGROQ_API_KEY=gsk_keep1234567890\n"
        config_file.write_text(sentinel, encoding="utf-8")
        unrelated = self.config_dir / "notes.txt"
        unrelated.write_text("unrelated user file", encoding="utf-8")

        result = self._run([str(self.exe), "uninstall", "--yes"], cwd=self.base)
        self.assertEqual(
            result.returncode,
            0,
            msg=result.stdout + result.stderr,
        )
        self.assertIn("Uninstall scheduled", result.stdout)
        self.assertIn("preserved", result.stdout.lower())

        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and self.exe.exists():
            time.sleep(0.25)
        self.assertFalse(self.exe.exists(), "Deferred uninstall did not run.")

        listed = self._run([UV, "tool", "list"], cwd=self.base)
        self.assertEqual(listed.returncode, 0, msg=listed.stderr)
        self.assertNotIn("hashcode-cli", listed.stdout)
        self.assertEqual(config_file.read_text(encoding="utf-8"), sentinel)
        self.assertEqual(unrelated.read_text(encoding="utf-8"), "unrelated user file")

        # Reinstall into the same isolated tool environment and verify that
        # --purge-config removes only HashCode-owned files.
        reinstall = self._run(self.install_command, cwd=self.project)
        self.assertEqual(
            reinstall.returncode, 0, msg=reinstall.stdout + reinstall.stderr
        )
        self.assertTrue(self.exe.is_file(), self.exe)
        for name in (
            "config.json",
            "history",
            "sessions.sqlite3",
            ".config.env.tmp123",
        ):
            (self.config_dir / name).write_text("owned", encoding="utf-8")
        purge = self._run(
            [str(self.exe), "uninstall", "--purge-config", "--yes"],
            cwd=self.base,
        )
        self.assertEqual(purge.returncode, 0, msg=purge.stdout + purge.stderr)
        self.assertIn("Uninstall scheduled", purge.stdout)
        self.assertIn("HashCode-owned configuration files", purge.stdout)

        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and self.exe.exists():
            time.sleep(0.25)
        self.assertFalse(self.exe.exists(), "Deferred purge uninstall did not run.")
        listed = self._run([UV, "tool", "list"], cwd=self.base)
        self.assertEqual(listed.returncode, 0, msg=listed.stderr)
        self.assertNotIn("hashcode-cli", listed.stdout)
        self.assertEqual(
            sorted(path.name for path in self.config_dir.iterdir()), ["notes.txt"]
        )
        self.assertEqual(unrelated.read_text(encoding="utf-8"), "unrelated user file")


if __name__ == "__main__":
    unittest.main()
