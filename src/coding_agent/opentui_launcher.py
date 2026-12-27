"""Installed-distribution launcher for the OpenTUI frontend.

This is intentionally not the default ``hashcode`` entrypoint.  It provisions
pinned development assets in the per-user cache and launches the packaged
frontend source.  Runtime downloads are checksum verified.
"""

from __future__ import annotations

import hashlib
from contextlib import contextmanager
import http.client
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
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
DOWNLOAD_CONNECT_TIMEOUT = 12.0
DOWNLOAD_READ_TIMEOUT = 15.0
DOWNLOAD_DEADLINE = 180.0
DOWNLOAD_RETRIES = 2
DOWNLOAD_CHUNK_SIZE = 1024 * 1024
_LOCK_POLL_SECONDS = 0.1
_LOCK_WAIT_SECONDS = 60.0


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


def _response_socket(response: object) -> socket.socket | None:
    """Find urllib/http.client's socket so each blocking read stays bounded."""
    candidates = (
        getattr(getattr(response, "fp", None), "raw", None),
        getattr(response, "fp", None),
    )
    for candidate in candidates:
        sock = getattr(candidate, "_sock", None)
        if sock is not None:
            return sock
    return None


def _download_asset(
    url: str,
    destination: Path,
    expected_sha256: str,
    *,
    connect_timeout: float = DOWNLOAD_CONNECT_TIMEOUT,
    read_timeout: float = DOWNLOAD_READ_TIMEOUT,
    deadline: float = DOWNLOAD_DEADLINE,
    retries: int = DOWNLOAD_RETRIES,
    progress: object | None = None,
) -> int:
    """Stream, validate, and atomically promote one downloaded asset."""
    started = time.monotonic()
    destination.parent.mkdir(parents=True, exist_ok=True)
    last_error: BaseException | None = None

    for attempt in range(retries + 1):
        temporary: Path | None = None
        downloaded = 0
        final_host = "unknown"
        try:
            remaining = deadline - (time.monotonic() - started)
            if remaining <= 0:
                raise TimeoutError("overall download deadline exceeded")
            descriptor, name = tempfile.mkstemp(
                prefix=f".{destination.name}.", suffix=".part", dir=destination.parent
            )
            os.close(descriptor)
            temporary = Path(name)
            request = urllib.request.Request(url, headers={"User-Agent": "HashCode/1"})
            with urllib.request.urlopen(
                request, timeout=min(connect_timeout, remaining)
            ) as response:
                final_url = response.geturl()
                final_host = urllib.parse.urlparse(final_url).hostname or "unknown"
                content_length_header = response.headers.get("Content-Length")
                expected_size = int(content_length_header) if content_length_header else None
                sock = _response_socket(response)
                if sock is not None:
                    sock.settimeout(min(read_timeout, remaining))
                digest = hashlib.sha256()
                with temporary.open("wb") as output:
                    while True:
                        elapsed = time.monotonic() - started
                        remaining = deadline - elapsed
                        if remaining <= 0:
                            raise TimeoutError("overall download deadline exceeded")
                        if sock is not None:
                            try:
                                sock.settimeout(min(read_timeout, remaining))
                            except OSError:
                                # http.client may close the socket as it returns
                                # the last buffered bytes; the next read is EOF.
                                pass
                        read_chunk = getattr(response, "read1", response.read)
                        chunk = read_chunk(DOWNLOAD_CHUNK_SIZE)
                        if not chunk:
                            break
                        output.write(chunk)
                        digest.update(chunk)
                        downloaded += len(chunk)
                        if callable(progress):
                            progress(downloaded, expected_size, elapsed)
                    output.flush()
                    os.fsync(output.fileno())
                if expected_size is not None and downloaded != expected_size:
                    raise http.client.IncompleteRead(b"", max(0, expected_size - downloaded))
                actual_hash = digest.hexdigest()
                if actual_hash != expected_sha256:
                    raise ValueError(
                        f"SHA256 mismatch (expected {expected_sha256}, got {actual_hash})"
                    )
            os.replace(temporary, destination)
            return downloaded
        except urllib.error.HTTPError as error:
            final_host = urllib.parse.urlparse(error.geturl()).hostname or final_host
            last_error = error
            error.close()
            if error.code < 500 or attempt >= retries:
                break
        except ValueError as error:
            last_error = error
            if "SHA256 mismatch" in str(error) or attempt >= retries:
                break
        except (OSError, TimeoutError, http.client.HTTPException) as error:
            last_error = error
            if attempt >= retries:
                break
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

        backoff = min(0.5 * (2**attempt), 4.0)
        if time.monotonic() - started + backoff >= deadline:
            break
        time.sleep(backoff)

    elapsed = time.monotonic() - started
    if isinstance(last_error, urllib.error.HTTPError):
        category = f"HTTP {last_error.code}"
    elif isinstance(last_error, (TimeoutError, socket.timeout)):
        category = "timeout"
    elif isinstance(last_error, ValueError) and "SHA256 mismatch" in str(last_error):
        category = "integrity verification"
    elif isinstance(last_error, http.client.IncompleteRead):
        category = "incomplete response"
    elif isinstance(last_error, OSError):
        category = "network or filesystem error"
    else:
        category = "download error"
    raise RuntimeError(
        f"Failed downloading {url} (final host: {final_host}; {category}; "
        f"elapsed: {elapsed:.1f}s; downloaded: {downloaded} bytes). "
        "Check network/firewall or proxy access, then retry."
    ) from last_error


@contextmanager
def _runtime_cache_lock(lock_path: Path):
    """Serialize Bun verification and replacement across launcher processes."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+b")
    if handle.seek(0, os.SEEK_END) == 0:
        handle.write(b"\0")
        handle.flush()
    handle.seek(0)
    started = time.monotonic()
    locked = False
    try:
        if os.name == "nt":
            import msvcrt

            while not locked:
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    locked = True
                except OSError:
                    if time.monotonic() - started >= _LOCK_WAIT_SECONDS:
                        raise TimeoutError("timed out waiting for the Bun cache lock")
                    time.sleep(_LOCK_POLL_SECONDS)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            locked = True
        yield
    finally:
        if locked:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def ensure_bun(cache_root: Path) -> Path:
    architecture = _architecture()
    cache_root.mkdir(parents=True, exist_ok=True)
    lock_path = cache_root / f".bun-{BUN_VERSION}-{architecture}.lock"
    with _runtime_cache_lock(lock_path):
        return _ensure_bun_locked(cache_root, architecture)


def _ensure_bun_locked(cache_root: Path, architecture: str) -> Path:
    asset, expected_hash = BUN_ASSETS[architecture]
    install_dir = cache_root / f"bun-{BUN_VERSION}-{architecture}"
    bun = install_dir / "bun.exe"
    if bun.is_file():
        try:
            version = subprocess.run(
                [str(bun), "--version"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            version = None
        if (
            version is not None
            and version.returncode == 0
            and version.stdout.strip() == BUN_VERSION
        ):
            return bun

    fd, temp_name = tempfile.mkstemp(suffix=".zip", dir=cache_root)
    os.close(fd)
    archive = Path(temp_name)
    url = f"https://github.com/oven-sh/bun/releases/download/bun-v{BUN_VERSION}/{asset}"
    try:
        print(f"Downloading pinned Bun {BUN_VERSION} for Windows {architecture}...", file=sys.stderr)
        _download_asset(url, archive, expected_hash, progress=lambda n, total, elapsed: print(
            f"\rDownloaded {n} bytes"
            + (f" / {total} ({n * 100 // total}%)" if total else "")
            + f" in {elapsed:.1f}s", end="", file=sys.stderr, flush=True
        ))
        print(file=sys.stderr)
        staged_dir = Path(tempfile.mkdtemp(prefix=f".bun-{BUN_VERSION}-", dir=cache_root))
        try:
            with zipfile.ZipFile(archive) as package:
                package.extractall(staged_dir)
            candidates = list(staged_dir.rglob("bun.exe"))
            if len(candidates) != 1:
                raise RuntimeError("Verified Bun archive did not contain exactly one bun.exe")
            extracted = candidates[0]
            version = subprocess.run(
                [str(extracted), "--version"], capture_output=True, text=True,
                timeout=10, check=False,
            )
            if version.returncode != 0 or version.stdout.strip() != BUN_VERSION:
                raise RuntimeError(
                    f"Staged Bun reported '{version.stdout.strip()}', expected {BUN_VERSION}"
                )
            staged_bun = staged_dir / "bun.exe"
            if extracted != staged_bun:
                shutil.copy2(extracted, staged_bun)
            backup = cache_root / f".bun-backup-{BUN_VERSION}-{architecture}"
            if install_dir.exists():
                if backup.exists():
                    shutil.rmtree(backup)
                os.replace(install_dir, backup)
            try:
                os.replace(staged_dir, install_dir)
            except BaseException:
                if backup.exists() and not install_dir.exists():
                    os.replace(backup, install_dir)
                raise
            if backup.exists():
                shutil.rmtree(backup)
        finally:
            if staged_dir.exists():
                shutil.rmtree(staged_dir, ignore_errors=True)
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
    project_root = Path.cwd().resolve()
    cache_root = _cache_root()
    bun = ensure_bun(cache_root)
    frontend = prepare_frontend(cache_root)
    environment = os.environ.copy()
    environment["HASHCODE_BACKEND_COMMAND"] = sys.executable
    environment["HASHCODE_PROJECT_ROOT"] = str(project_root)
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
