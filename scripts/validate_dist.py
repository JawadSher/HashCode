"""Validate built HashCode wheel and source-distribution artifacts.

Used by release automation and runnable locally after ``uv build``:

    python scripts/validate_dist.py dist [--expected-version 1.0.0]
"""

from __future__ import annotations

import argparse
import configparser
import re
import tarfile
import tomllib
import zipfile
from email.parser import Parser
from pathlib import Path

DISTRIBUTION_NAME = "hashcode-cli"
REQUIRED_DEPENDENCIES = {
    "groq",
    "langgraph",
    "python-dotenv",
    "tavily-python",
    "black",
    "rich",
    "prompt-toolkit",
}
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
REQUIRED_SDIST_FILES = {
    "LICENSE",
    "README.md",
    "pyproject.toml",
    "src/coding_agent/cli.py",
    "src/coding_agent/config.py",
    "src/coding_agent/distribution.py",
    "src/coding_agent/paths.py",
    "src/coding_agent/setup_config.py",
    "src/coding_agent/version.py",
    "src/coding_agent/assets/hashcode.svg",
}


_PEP440_RE = re.compile(r"^[0-9]+(\.[0-9]+)*([.-][0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?$")


def _project_version(root: Path) -> str:
    with (root / "pyproject.toml").open("rb") as handle:
        version = str(tomllib.load(handle)["project"]["version"])
    if version[:1].lower() == "v" or not _PEP440_RE.fullmatch(version):
        raise ValueError(
            f"pyproject.toml version {version!r} must be a standard PEP 440 version "
            "without a leading 'v' (for example 1.0.0)."
        )
    return version


def _single(paths: list[Path], kind: str) -> Path:
    if len(paths) != 1:
        raise ValueError(
            f"Expected exactly one {kind} in distribution directory, found {len(paths)}."
        )
    return paths[0]


def validate_distributions(
    dist_dir: Path,
    *,
    expected_version: str | None = None,
) -> list[str]:
    """Return a list of validated facts, or raise ``ValueError`` on failure."""
    root = Path(__file__).resolve().parents[1]
    version = expected_version or _project_version(root)
    if expected_version is not None and _project_version(root) != expected_version:
        raise ValueError(
            "pyproject.toml version does not match the expected release version."
        )

    wheel = _single(
        sorted(dist_dir.glob(f"{DISTRIBUTION_NAME.replace('-', '_')}-*.whl")), "wheel"
    )
    sdist = _single(
        sorted(dist_dir.glob(f"{DISTRIBUTION_NAME.replace('-', '_')}-*.tar.gz")),
        "sdist",
    )
    wheel_name = f"{DISTRIBUTION_NAME.replace('-', '_')}-{version}-py3-none-any.whl"
    sdist_name = f"{DISTRIBUTION_NAME.replace('-', '_')}-{version}.tar.gz"
    if wheel.name != wheel_name:
        raise ValueError(
            f"Unexpected wheel filename {wheel.name!r}; expected {wheel_name!r}."
        )
    if sdist.name != sdist_name:
        raise ValueError(
            f"Unexpected sdist filename {sdist.name!r}; expected {sdist_name!r}."
        )

    facts: list[str] = []
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        missing = sorted(REQUIRED_WHEEL_FILES - names)
        if missing:
            raise ValueError(f"Wheel is missing required files: {', '.join(missing)}")
        dist_info = next(
            (name for name in names if name.endswith(".dist-info/METADATA")), None
        )
        if dist_info is None:
            raise ValueError("Wheel is missing dist-info/METADATA.")
        metadata = Parser().parsestr(archive.read(dist_info).decode("utf-8"))
        if metadata.get("Name") != DISTRIBUTION_NAME:
            raise ValueError(f"Wheel name metadata is {metadata.get('Name')!r}.")
        if metadata.get("Version") != version:
            raise ValueError(f"Wheel version metadata is {metadata.get('Version')!r}.")
        if (metadata.get("Requires-Python") or "").strip() != ">=3.14":
            raise ValueError("Wheel Requires-Python must be >=3.14.")
        if not (metadata.get("License-Expression") or "").strip() == "MIT":
            raise ValueError("Wheel License-Expression must be MIT.")
        dependencies = {
            requirement.split(";", 1)[0]
            .split("[", 1)[0]
            .split(" ", 1)[0]
            .split(">", 1)[0]
            .split("=", 1)[0]
            .split("<", 1)[0]
            .split("~", 1)[0]
            .strip()
            .lower()
            for requirement in (metadata.get_all("Requires-Dist") or [])
        }
        missing_dependencies = sorted(REQUIRED_DEPENDENCIES - dependencies)
        if missing_dependencies:
            raise ValueError(
                f"Wheel metadata is missing runtime dependencies: {', '.join(missing_dependencies)}"
            )
        if metadata.get("Description-Content-Type") != "text/markdown":
            raise ValueError("Wheel README metadata is missing or not Markdown.")
        entry_points_name = next(
            (name for name in names if name.endswith(".dist-info/entry_points.txt")),
            None,
        )
        if entry_points_name is None:
            raise ValueError("Wheel is missing entry_points.txt.")
        entry_points = configparser.ConfigParser()
        entry_points.read_string(archive.read(entry_points_name).decode("utf-8"))
        if (
            entry_points.get("console_scripts", "hashcode", fallback="")
            != "coding_agent.cli:main"
        ):
            raise ValueError("Wheel is missing the hashcode console entry point.")
        license_files = [name for name in names if "/licenses/LICENSE" in name]
        if not license_files:
            raise ValueError("Wheel is missing its license file.")
    facts.append(
        f"wheel {wheel.name}: metadata, entry point, dependencies, logo, license OK"
    )

    with tarfile.open(sdist) as archive:
        names = archive.getnames()
        prefix = f"{DISTRIBUTION_NAME.replace('-', '_')}-{version}/"
        relative_names = {
            name[len(prefix) :] for name in names if name.startswith(prefix)
        }
        missing = sorted(REQUIRED_SDIST_FILES - relative_names)
        if missing:
            raise ValueError(f"Sdist is missing required files: {', '.join(missing)}")
    facts.append(f"sdist {sdist.name}: README, license, runtime modules, logo OK")
    return facts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist_dir", nargs="?", default="dist", type=Path)
    parser.add_argument("--expected-version")
    args = parser.parse_args(argv)
    try:
        facts = validate_distributions(
            args.dist_dir, expected_version=args.expected_version
        )
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, tarfile.TarError) as exc:
        print(f"Distribution validation failed: {exc}")
        return 1
    for fact in facts:
        print(fact)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
