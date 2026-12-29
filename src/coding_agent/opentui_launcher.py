"""Installed-distribution launcher for the OpenTUI frontend.

This is intentionally not the default ``hashcode`` entrypoint.  It provisions
pinned development assets in the per-user cache and launches the packaged
frontend source.  Runtime downloads are checksum verified.
"""

from __future__ import annotations

import argparse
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
from collections.abc import Sequence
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
    machine = (
        os.environ.get("PROCESSOR_ARCHITEW6432")
        or os.environ.get("PROCESSOR_ARCHITECTURE")
        or ""
    ).lower()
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


def _header_value(headers: object, name: str) -> str | None:
    if headers is None:
        return None
    getter = getattr(headers, "get", None)
    if callable(getter):
        value = getter(name)
        if value is not None:
            return value
        value = getter(name.lower())
        if value is not None:
            return value
    items = getattr(headers, "items", None)
    if callable(items):
        expected = name.lower()
        try:
            for key, value in items():
                if str(key).lower() == expected:
                    return value
        except TypeError, ValueError:
            return None
    return None


def _content_length(headers: object) -> int | None:
    raw = _header_value(headers, "Content-Length")
    if raw is None:
        return None
    try:
        value = int(str(raw).strip())
    except TypeError, ValueError:
        return None
    return value if value >= 0 else None


def _parse_content_range(value: str | None) -> tuple[int | None, int | None]:
    """Return ``(start, total)`` from a Content-Range header."""
    if not value:
        return None, None
    parts = str(value).strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bytes":
        return None, None
    range_part, separator, total_part = parts[1].partition("/")
    if not separator:
        return None, None
    total = int(total_part.strip()) if total_part.strip().isdigit() else None
    start = None
    if range_part.strip() != "*":
        start_text = range_part.split("-", 1)[0].strip()
        if start_text.isdigit():
            start = int(start_text)
    return start, total


def _response_status(response: object) -> int | None:
    status = getattr(response, "status", None)
    if isinstance(status, int):
        return status
    getcode = getattr(response, "getcode", None)
    if callable(getcode):
        code = getcode()
        if isinstance(code, int):
            return code
    return None


def _part_path(destination: Path) -> Path:
    return destination.with_name(destination.name + ".part")


def _verify_and_promote(
    part: Path,
    destination: Path,
    expected_sha256: str,
    downloaded: int,
) -> int:
    """Validate a completed part file and atomically replace destination."""
    if expected_sha256:
        actual_hash = _sha256(part)
        if actual_hash != expected_sha256:
            part.unlink(missing_ok=True)
            raise ValueError(
                f"SHA256 mismatch (expected {expected_sha256}, got {actual_hash})"
            )
    os.replace(part, destination)
    return downloaded


def _resolve_unsatisfied_range(
    part: Path,
    destination: Path,
    expected_sha256: str,
    known_size: int | None,
    content_range: str | None,
) -> tuple[int | None, ValueError | None]:
    """Handle HTTP 416: finalize a complete part, else discard it for restart."""
    offset = part.stat().st_size if part.is_file() else 0
    _start, header_total = _parse_content_range(content_range)
    target_size = header_total if header_total is not None else known_size
    if offset > 0:
        try:
            if target_size is not None:
                if offset == target_size:
                    return (
                        _verify_and_promote(part, destination, expected_sha256, offset),
                        None,
                    )
            elif expected_sha256 and _sha256(part) == expected_sha256:
                os.replace(part, destination)
                return offset, None
        except ValueError as error:
            return None, error
        except OSError:
            pass
    part.unlink(missing_ok=True)
    return None, None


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
    """Stream, validate, and atomically promote one downloaded asset.

    Partial bytes are kept in ``<destination>.part`` across retries and across
    launcher invocations so a subsequent attempt can continue with a byte-range
    request instead of starting over.
    """
    started = time.monotonic()
    destination.parent.mkdir(parents=True, exist_ok=True)
    part = _part_path(destination)
    last_error: BaseException | None = None
    final_host = urllib.parse.urlparse(url).hostname or "unknown"

    # Reuse an already complete and verified archive without touching the
    # network. A corrupt existing archive is removed before downloading a fresh
    # copy.
    if destination.is_file():
        try:
            if not expected_sha256 or _sha256(destination) == expected_sha256:
                part.unlink(missing_ok=True)
                return destination.stat().st_size
        except OSError:
            pass
        destination.unlink(missing_ok=True)

    expected_size: int | None = None
    downloaded = part.stat().st_size if part.is_file() else 0
    attempt = 0

    while True:
        if attempt > 0:
            backoff = min(0.5 * (2 ** (attempt - 1)), 4.0)
            if time.monotonic() - started + backoff >= deadline:
                break
            time.sleep(backoff)

        remaining = deadline - (time.monotonic() - started)
        if remaining <= 0:
            if last_error is None:
                last_error = TimeoutError("overall download deadline exceeded")
            break

        resume_offset = part.stat().st_size if part.is_file() else 0
        downloaded = resume_offset
        headers = {"User-Agent": "HashCode/1"}
        if resume_offset > 0:
            headers["Range"] = f"bytes={resume_offset}-"
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(
                request, timeout=min(connect_timeout, remaining)
            ) as response:
                final_url = response.geturl()
                final_host = urllib.parse.urlparse(final_url).hostname or "unknown"
                status = _response_status(response)
                response_headers = getattr(response, "headers", None)
                content_range = _header_value(response_headers, "Content-Range")

                if status == 416:
                    completed, mismatch = _resolve_unsatisfied_range(
                        part,
                        destination,
                        expected_sha256,
                        expected_size,
                        content_range,
                    )
                    if completed is not None:
                        return completed
                    if mismatch is not None:
                        last_error = mismatch
                        break
                    last_error = urllib.error.HTTPError(
                        final_url,
                        416,
                        "Range Not Satisfiable",
                        response_headers,
                        None,
                    )
                    if attempt >= retries:
                        break
                    attempt += 1
                    continue

                content_length = _content_length(response_headers)
                if status == 206:
                    range_start, range_total = _parse_content_range(content_range)
                    if range_start is not None and range_start != resume_offset:
                        part.unlink(missing_ok=True)
                        raise http.client.HTTPException(
                            f"unexpected Content-Range start {range_start}, "
                            f"expected {resume_offset}"
                        )
                    if range_total is not None:
                        expected_size = range_total
                    elif content_length is not None:
                        expected_size = resume_offset + content_length
                    mode = "ab" if resume_offset > 0 else "wb"
                    downloaded = resume_offset
                else:
                    # 200 OK (or another full-content response) means the
                    # server ignored Range; truncate so a stale prefix can
                    # never corrupt the downloaded archive.
                    expected_size = content_length
                    mode = "wb"
                    downloaded = 0

                sock = _response_socket(response)
                if sock is not None:
                    sock.settimeout(min(read_timeout, remaining))
                with part.open(mode) as output:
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
                        output.flush()
                        downloaded += len(chunk)
                        if callable(progress):
                            progress(downloaded, expected_size, elapsed)
                    output.flush()
                    os.fsync(output.fileno())
                if expected_size is not None and downloaded != expected_size:
                    raise http.client.IncompleteRead(
                        b"", max(0, expected_size - downloaded)
                    )
                return _verify_and_promote(
                    part, destination, expected_sha256, downloaded
                )
        except urllib.error.HTTPError as error:
            final_host = urllib.parse.urlparse(error.geturl()).hostname or final_host
            status_code = error.code
            error_headers = getattr(error, "headers", None) or getattr(
                error, "hdrs", None
            )
            content_range = _header_value(error_headers, "Content-Range")
            error.close()
            if status_code == 416:
                completed, mismatch = _resolve_unsatisfied_range(
                    part,
                    destination,
                    expected_sha256,
                    expected_size,
                    content_range,
                )
                if completed is not None:
                    return completed
                if mismatch is not None:
                    last_error = mismatch
                    break
                last_error = error
                if attempt >= retries:
                    break
                attempt += 1
                continue
            last_error = error
            if status_code in (408, 429) or status_code >= 500:
                if attempt >= retries:
                    break
                attempt += 1
                continue
            break
        except ValueError as error:
            last_error = error
            if "SHA256 mismatch" in str(error) or attempt >= retries:
                break
            attempt += 1
            continue
        except (OSError, TimeoutError, http.client.HTTPException) as error:
            # Keep the .part file so the next retry/invocation can resume.
            last_error = error
            if attempt >= retries:
                break
            attempt += 1
            continue

    elapsed = time.monotonic() - started
    try:
        downloaded = part.stat().st_size if part.is_file() else 0
    except OSError:
        pass
    if isinstance(last_error, urllib.error.HTTPError):
        category = f"HTTP {last_error.code}"
    elif isinstance(last_error, (TimeoutError, socket.timeout)) or (
        isinstance(last_error, urllib.error.URLError)
        and isinstance(last_error.reason, (TimeoutError, socket.timeout))
    ):
        category = "timeout"
    elif isinstance(last_error, ValueError) and "SHA256 mismatch" in str(last_error):
        category = "integrity verification"
    elif isinstance(last_error, http.client.IncompleteRead):
        category = "incomplete response"
    elif isinstance(last_error, OSError):
        category = "network or filesystem error"
    else:
        category = "download error"
    partial_hint = (
        f" Partial data was saved to {part}; rerun to resume." if downloaded > 0 else ""
    )
    error_detail = f" {last_error}." if last_error is not None else ""
    raise RuntimeError(
        f"Failed downloading {url} (final host: {final_host}; {category}; "
        f"elapsed: {elapsed:.1f}s; downloaded: {downloaded} bytes).{partial_hint}"
        f"{error_detail} Check network/firewall or proxy access, then retry."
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
        except OSError, subprocess.TimeoutExpired:
            version = None
        if (
            version is not None
            and version.returncode == 0
            and version.stdout.strip() == BUN_VERSION
        ):
            return bun

    archive = cache_root / asset
    url = f"https://github.com/oven-sh/bun/releases/download/bun-v{BUN_VERSION}/{asset}"
    archive_verified = False
    if archive.is_file():
        try:
            archive_verified = _sha256(archive) == expected_hash
        except OSError:
            archive_verified = False
    if archive_verified:
        print(
            f"Using verified cached Bun {BUN_VERSION} for Windows {architecture}...",
            file=sys.stderr,
        )
    else:
        print(
            f"Downloading pinned Bun {BUN_VERSION} for Windows {architecture}...",
            file=sys.stderr,
        )
        _download_asset(
            url,
            archive,
            expected_hash,
            progress=lambda n, total, elapsed: print(
                f"\rDownloaded {n} bytes"
                + (f" / {total} ({n * 100 // total}%)" if total else "")
                + f" in {elapsed:.1f}s",
                end="",
                file=sys.stderr,
                flush=True,
            ),
        )
        print(file=sys.stderr)
    staged_dir = Path(tempfile.mkdtemp(prefix=f".bun-{BUN_VERSION}-", dir=cache_root))
    try:
        with zipfile.ZipFile(archive) as package:
            package.extractall(staged_dir)
        candidates = list(staged_dir.rglob("bun.exe"))
        if len(candidates) != 1:
            raise RuntimeError(
                "Verified Bun archive did not contain exactly one bun.exe"
            )
        extracted = candidates[0]
        version = subprocess.run(
            [str(extracted), "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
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


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hashcode-opentui")
    session_group = parser.add_mutually_exclusive_group()
    session_group.add_argument("--session", metavar="ID")
    session_group.add_argument("--new-session", action="store_true")
    args = parser.parse_args(argv)
    if os.name != "nt":
        print(
            "HashCode OpenTUI packaging is currently supported on Windows only.",
            file=sys.stderr,
        )
        return 2
    project_root = Path.cwd().resolve()
    cache_root = _cache_root()
    try:
        frontend = prepare_frontend(cache_root)
    except RuntimeError as exc:
        print(
            f"Unable to start HashCode OpenTUI: {exc}. "
            "Reinstall HashCode so its OpenTUI frontend assets are included.",
            file=sys.stderr,
        )
        return 1
    try:
        bun = ensure_bun(cache_root)
    except (OSError, RuntimeError) as exc:
        print(
            f"Unable to provision the pinned Bun runtime: {exc}",
            file=sys.stderr,
        )
        return 1
    environment = os.environ.copy()
    environment["HASHCODE_BACKEND_COMMAND"] = sys.executable
    environment["HASHCODE_PROJECT_ROOT"] = str(project_root)
    if args.session is not None:
        environment["HASHCODE_BACKEND_SESSION_ID"] = args.session
        environment.pop("HASHCODE_BACKEND_NEW_SESSION", None)
    elif args.new_session:
        environment["HASHCODE_BACKEND_NEW_SESSION"] = "1"
        environment.pop("HASHCODE_BACKEND_SESSION_ID", None)
    else:
        environment.pop("HASHCODE_BACKEND_SESSION_ID", None)
        environment.pop("HASHCODE_BACKEND_NEW_SESSION", None)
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
