"""Installed-distribution launcher for the OpenTUI frontend.

This is intentionally not the default ``hashcode`` entrypoint.  It provisions
pinned development assets in the per-user cache and launches the packaged
frontend source.  Runtime downloads are checksum verified.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile


BUN_VERSION = "1.5.0"
BUN_ASSETS = {
    "x64": (
        "bun-windows-x64.zip",
        "a0d14cdac6a3b97cb232fa0786fd371f2634241067e3e6b7f0ed73dcb3054511",
    ),
    "arm64": (
        "bun-windows-aarch64.zip",
        "57487677cf4310a3770b6eab8758611cb267a40b50df5f13eefd0bcdff2e42c5",
    ),
}


def _architecture() -> str:
    machine = (os.environ.get("PROCESSOR_ARCHITEW6432") or os.environ.get("PROCESSOR_ARCHITECTURE") or "").lower()
    if "arm64" in machine:
        return "arm64"
    if "amd64" in machine or "x86_64" in machine:
        return "x64"
    import platform
    machine = platform.machine().lower()
    if "arm64" in machine or "aarch64" in machine:
        return "arm64"
    if "amd64" in machine or "x86_64" in machine:
        return "x64"
    raise RuntimeError(f"Unsupported Windows architecture: {machine or 'unknown'}")


def _cache_root() -> Path:
    override = os.environ.get("HASHCODE_OPENTUI_CACHE")
    if override:
        return Path(override).expanduser()
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "hashcode" / "opentui"
    return Path.home() / ".cache" / "hashcode" / "opentui"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_bun(cache_root: Path) -> Path:
    architecture = _architecture()
    asset, expected_hash = BUN_ASSETS[architecture]
    install_dir = cache_root / f"bun-{BUN_VERSION}-{architecture}"
    bun = install_dir / "bun.exe"
    if bun.is_file():
        version = subprocess.run(
            [str(bun), "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if version.stdout.strip() == BUN_VERSION:
            return bun

    install_dir.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(suffix=".zip")
    os.close(fd)
    archive = Path(temp_name)
    url = f"https://github.com/oven-sh/bun/releases/download/bun-v{BUN_VERSION}/{asset}"
    try:
        print(f"Downloading pinned Bun {BUN_VERSION} for Windows {architecture}...", file=sys.stderr)
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                with archive.open("wb") as destination:
                    shutil.copyfileobj(response, destination)
        except Exception as error:
            raise RuntimeError(
                f"Unable to download Bun {BUN_VERSION} from {url}: {error}"
            ) from error
        actual_hash = _sha256(archive)
        if actual_hash != expected_hash:
            raise RuntimeError(
                f"Bun SHA256 mismatch (expected {expected_hash}, got {actual_hash})"
            )
        with zipfile.ZipFile(archive) as package:
            package.extractall(install_dir)
        candidates = list(install_dir.rglob("bun.exe"))
        if not candidates:
            raise RuntimeError("Downloaded Bun archive did not contain bun.exe")
        extracted = candidates[0]
        if extracted != bun:
            shutil.copy2(extracted, bun)
    finally:
        archive.unlink(missing_ok=True)

    version = subprocess.run(
        [str(bun), "--version"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    if version.returncode != 0 or version.stdout.strip() != BUN_VERSION:
        raise RuntimeError(
            f"Installed Bun reported '{version.stdout.strip()}', expected {BUN_VERSION}"
        )
    return bun


def packaged_frontend() -> Path:
    package_root = Path(__file__).resolve().parent / "opentui_ui"
    if (package_root / "package.json").is_file():
        return package_root
    checkout = Path(__file__).resolve().parents[2]
    source = checkout / "ui"
    if (source / "package.json").is_file():
        return source
    raise RuntimeError("Packaged OpenTUI frontend assets were not found")


def prepare_frontend(cache_root: Path) -> Path:
    source = packaged_frontend()
    target = cache_root / "frontend"
    target.mkdir(parents=True, exist_ok=True)
    for name in ("package.json", "package-lock.json", "tsconfig.json"):
        source_file = source / name
        if source_file.is_file():
            shutil.copy2(source_file, target / name)
    for name in ("src", "scripts"):
        source_dir = source / name
        if not source_dir.is_dir():
            continue
        target_dir = target / name
        if target_dir.exists():
            shutil.rmtree(target_dir)
        shutil.copytree(source_dir, target_dir)
    return target


def main() -> int:
    if os.name != "nt":
        print("HashCode OpenTUI packaging is currently supported on Windows only.", file=sys.stderr)
        return 2
    cache_root = _cache_root()
    bun = ensure_bun(cache_root)
    frontend = prepare_frontend(cache_root)
    environment = os.environ.copy()
    environment["HASHCODE_BACKEND_COMMAND"] = sys.executable
    install = subprocess.run(
        [str(bun), "install", "--frozen-lockfile"],
        cwd=frontend,
        env=environment,
    )
    if install.returncode != 0:
        return install.returncode
    launched = subprocess.run(
        [str(bun), "run", "start"],
        cwd=frontend,
        env=environment,
    )
    return launched.returncode
