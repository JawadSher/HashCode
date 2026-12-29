import os
import hashlib
import io
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
import threading
import time
import tempfile
import unittest
import urllib.error
import zipfile
from unittest.mock import patch

from coding_agent import opentui_launcher


class _DownloadHandler(BaseHTTPRequestHandler):
    attempts: dict[str, int] = {}

    def log_message(self, _format, *_args):
        pass

    def do_GET(self):
        payload = b"verified local bun archive bytes"
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/ok")
            self.end_headers()
            return
        if self.path == "/404":
            self.send_error(404)
            return
        if self.path == "/500":
            self.attempts[self.path] = self.attempts.get(self.path, 0) + 1
            self.send_error(500)
            return
        if self.path == "/retry":
            count = self.attempts.get(self.path, 0) + 1
            self.attempts[self.path] = count
            if count == 1:
                self.send_error(503)
                return
        if self.path == "/stall":
            time.sleep(0.2)
            return
        if self.path == "/slow":
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload[:4])
            self.wfile.flush()
            time.sleep(0.2)
            try:
                self.wfile.write(payload[4:])
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        if self.path == "/body-stall":
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload[:4])
            self.wfile.flush()
            time.sleep(0.2)
            try:
                self.wfile.write(payload[4:])
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        body = payload[:8] if self.path == "/short" else payload
        declared = len(payload) if self.path == "/short" else len(body)
        self.send_response(200)
        self.send_header("Content-Length", str(declared))
        self.end_headers()
        self.wfile.write(body)


class _LocalDownloadServer:
    def __enter__(self):
        _DownloadHandler.attempts = {}
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _DownloadHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"
        return self

    def __exit__(self, *_exc):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)


class _FakeDownloadResponse:
    def __init__(self, status, headers, chunks, url="https://example.invalid/archive.zip"):
        self.status = status
        self.headers = headers
        self._chunks = list(chunks)
        self._url = url

    def geturl(self):
        return self._url

    def getcode(self):
        return self.status

    def read1(self, _size):
        if not self._chunks:
            return b""
        item = self._chunks.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    read = read1

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class _FakeBunRunResult:
    def __init__(self, stdout="1.5.0\n"):
        self.returncode = 0
        self.stdout = stdout
        self.stderr = ""


class OpenTuiPackagingTests(unittest.TestCase):
    def test_launcher_forwards_initial_session_selection_to_backend_environment(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            frontend = root / "frontend"
            frontend.mkdir()
            bun = root / "bun.exe"
            with (
                patch.object(opentui_launcher.os, "name", "nt"),
                patch.object(opentui_launcher.Path, "cwd", return_value=root),
                patch.object(
                    opentui_launcher, "_cache_root", return_value=root / "cache"
                ),
                patch.object(opentui_launcher, "ensure_bun", return_value=bun),
                patch.object(
                    opentui_launcher, "prepare_frontend", return_value=frontend
                ),
                patch.object(
                    opentui_launcher.subprocess,
                    "run",
                    side_effect=[
                        subprocess.CompletedProcess([], 0),
                        subprocess.CompletedProcess([], 9),
                    ],
                ) as run,
                patch.dict(
                    os.environ,
                    {
                        "HASHCODE_BACKEND_NEW_SESSION": "1",
                        "HASHCODE_BACKEND_SESSION_ID": "stale-id",
                    },
                    clear=False,
                ),
            ):
                self.assertEqual(opentui_launcher.main(["--session", "resume-1"]), 9)

            environment = run.call_args_list[0].kwargs["env"]
            self.assertEqual(environment["HASHCODE_BACKEND_SESSION_ID"], "resume-1")
            self.assertNotIn("HASHCODE_BACKEND_NEW_SESSION", environment)
            self.assertEqual(
                run.call_args_list[0].args[0],
                [str(bun), "install", "--frozen-lockfile"],
            )

    def test_launcher_forwards_new_session_selection(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            frontend = root / "frontend"
            frontend.mkdir()
            with (
                patch.object(opentui_launcher.os, "name", "nt"),
                patch.object(opentui_launcher.Path, "cwd", return_value=root),
                patch.object(opentui_launcher, "_cache_root", return_value=root / "cache"),
                patch.object(opentui_launcher, "ensure_bun", return_value=root / "bun.exe"),
                patch.object(opentui_launcher, "prepare_frontend", return_value=frontend),
                patch.object(
                    opentui_launcher.subprocess,
                    "run",
                    side_effect=[
                        subprocess.CompletedProcess([], 0),
                        subprocess.CompletedProcess([], 0),
                    ],
                ) as run,
            ):
                self.assertEqual(opentui_launcher.main(["--new-session"]), 0)

        environment = run.call_args_list[0].kwargs["env"]
        self.assertEqual(environment["HASHCODE_BACKEND_NEW_SESSION"], "1")
        self.assertNotIn("HASHCODE_BACKEND_SESSION_ID", environment)

    def test_launcher_reports_missing_frontend_assets_without_running_bun(self):
        with (
            patch.object(opentui_launcher.os, "name", "nt"),
            patch.object(opentui_launcher, "_cache_root", return_value=Path("cache")),
            patch.object(
                opentui_launcher,
                "prepare_frontend",
                side_effect=RuntimeError(
                    "Packaged OpenTUI frontend assets were not found"
                ),
            ),
            patch.object(opentui_launcher, "ensure_bun") as ensure_bun,
            patch.object(
                opentui_launcher.sys, "stderr", new_callable=io.StringIO
            ) as stderr,
        ):
            self.assertEqual(opentui_launcher.main([]), 1)
        ensure_bun.assert_not_called()
        self.assertIn("Reinstall HashCode", stderr.getvalue())

    def test_launcher_reports_bun_provision_failure_without_traceback(self):
        with tempfile.TemporaryDirectory() as temp:
            frontend = Path(temp) / "frontend"
            frontend.mkdir()
            with (
                patch.object(opentui_launcher.os, "name", "nt"),
                patch.object(opentui_launcher, "_cache_root", return_value=Path(temp)),
                patch.object(opentui_launcher, "prepare_frontend", return_value=frontend),
                patch.object(
                    opentui_launcher,
                    "ensure_bun",
                    side_effect=RuntimeError("download failed"),
                ),
                patch.object(
                    opentui_launcher.sys, "stderr", new_callable=io.StringIO
                ) as stderr,
            ):
                self.assertEqual(opentui_launcher.main([]), 1)
        self.assertIn("Unable to provision the pinned Bun runtime", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())

    def test_bun_assets_are_pinned_and_x64_hash_matches_documented_release(self):
        self.assertEqual(opentui_launcher.BUN_VERSION, "1.5.0")
        self.assertEqual(
            opentui_launcher.BUN_ASSETS["x64"][1],
            "a0d14cdac6a3b97cb232fa0786fd371f2634241067e3e6b7f0ed73dcb3054511",
        )
        self.assertEqual(
            opentui_launcher.BUN_ASSETS["arm64"][1],
            "57487677cf4310a3770b6eab8758611cb267a40b50df5f13eefd0bcdff2e42c5",
        )

    def test_packaged_frontend_assets_are_discoverable_in_source_checkout(self):
        frontend = opentui_launcher.packaged_frontend()
        self.assertTrue((frontend / "package.json").is_file())
        self.assertTrue((frontend / "package-lock.json").is_file())
        self.assertTrue((frontend / "src" / "main.tsx").is_file())

    def test_prepare_frontend_copies_source_to_isolated_cache(self):
        with tempfile.TemporaryDirectory() as temp:
            prepared = opentui_launcher.prepare_frontend(Path(temp))
            self.assertTrue((prepared / "package.json").is_file())
            self.assertTrue((prepared / "package-lock.json").is_file())
            self.assertTrue((prepared / "src" / "main.tsx").is_file())
            self.assertNotEqual(prepared, opentui_launcher.packaged_frontend())

    def test_prepare_frontend_replaces_owned_source_and_preserves_other_cache_data(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "source"
            (source / "src").mkdir(parents=True)
            (source / "package.json").write_text("{}", encoding="utf-8")
            (source / "src" / "main.tsx").write_text("new", encoding="utf-8")
            cache = Path(temp) / "cache"
            target = cache / "frontend"
            (target / "src").mkdir(parents=True)
            (target / "src" / "stale.tsx").write_text("stale", encoding="utf-8")
            unrelated = cache / "user-note.txt"
            unrelated.write_text("preserve", encoding="utf-8")
            with patch.object(opentui_launcher, "packaged_frontend", return_value=source):
                prepared = opentui_launcher.prepare_frontend(cache)
            self.assertFalse((prepared / "src" / "stale.tsx").exists())
            self.assertEqual(unrelated.read_text(encoding="utf-8"), "preserve")
            self.assertEqual((prepared / "src" / "main.tsx").read_text(encoding="utf-8"), "new")

    def test_runtime_cache_lock_serializes_processes(self):
        with tempfile.TemporaryDirectory() as temp:
            lock_path = Path(temp) / "runtime.lock"
            child_code = (
                "from pathlib import Path\n"
                "from coding_agent.opentui_launcher import _runtime_cache_lock\n"
                "print('ready', flush=True)\n"
                f"with _runtime_cache_lock(Path({str(lock_path)!r})):\n"
                "    print('acquired')\n"
            )
            with opentui_launcher._runtime_cache_lock(lock_path):
                child = subprocess.Popen(
                    [sys.executable, "-c", child_code],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                self.assertEqual(child.stdout.readline().strip(), "ready")
                time.sleep(0.1)
                self.assertIsNone(child.poll(), "child bypassed the held runtime lock")
            stdout, stderr = child.communicate(timeout=3)
            self.assertEqual(child.returncode, 0, stderr)
            self.assertEqual(stdout.strip(), "acquired")

    def test_packaged_frontend_snapshot_matches_source_ui(self):
        repo = Path(__file__).resolve().parents[1]
        source = repo / "ui"
        packaged = repo / "src" / "coding_agent" / "opentui_ui"
        skip_parts = {"node_modules", ".git"}

        def snapshot(root: Path) -> dict[str, bytes]:
            files: dict[str, bytes] = {}
            for path in root.rglob("*"):
                relative = path.relative_to(root)
                if not path.is_file() or any(part in skip_parts for part in relative.parts):
                    continue
                files[relative.as_posix()] = path.read_bytes().replace(b"\r\n", b"\n")
            return files

        source_files = snapshot(source)
        packaged_files = snapshot(packaged)
        self.assertEqual(sorted(source_files), sorted(packaged_files))
        for relative in sorted(source_files):
            with self.subTest(file=relative):
                self.assertEqual(source_files[relative], packaged_files[relative])

    def test_built_wheel_contains_frontend_and_launcher(self):
        dist = Path(__file__).resolve().parents[1] / "dist"
        wheels = list(dist.glob("hashcode_cli-*.whl"))
        if not wheels:
            self.skipTest("wheel not built")
        with zipfile.ZipFile(wheels[-1]) as wheel:
            names = set(wheel.namelist())
        self.assertIn("coding_agent/opentui_launcher.py", names)
        self.assertIn("coding_agent/opentui_ui/package.json", names)
        self.assertIn("coding_agent/opentui_ui/package-lock.json", names)
        self.assertIn("coding_agent/opentui_ui/src/main.tsx", names)
        self.assertIn("coding_agent/opentui_ui/src/lifecycle.ts", names)


class BunDownloaderIntegrationTests(unittest.TestCase):
    payload = b"verified local bun archive bytes"
    digest = hashlib.sha256(payload).hexdigest()

    def _fetch(self, base, route, target, **kwargs):
        return opentui_launcher._download_asset(
            f"{base}/{route}", target, self.digest, **kwargs
        )

    def test_success_redirect_and_atomic_promotion(self):
        with _LocalDownloadServer() as server, tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "bun.zip"
            destination.write_bytes(b"previous valid asset")
            count = self._fetch(server.base_url, "redirect", destination)
            self.assertEqual(count, len(self.payload))
            self.assertEqual(destination.read_bytes(), self.payload)
            self.assertEqual(list(Path(temp).glob("*.part")), [])

    def test_http_404_reports_host_and_does_not_create_file(self):
        with _LocalDownloadServer() as server, tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "bun.zip"
            with self.assertRaisesRegex(RuntimeError, "HTTP 404") as raised:
                self._fetch(server.base_url, "404", destination, retries=0)
            self.assertIn("127.0.0.1", str(raised.exception))
            self.assertIn("downloaded: 0 bytes", str(raised.exception))
            self.assertFalse(destination.exists())
            self.assertEqual(list(Path(temp).glob("*.part")), [])

    def test_http_500_is_retried_but_limited(self):
        with _LocalDownloadServer() as server, tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "bun.zip"
            with self.assertRaisesRegex(RuntimeError, "HTTP 500"):
                self._fetch(server.base_url, "500", destination, retries=1)
            self.assertEqual(_DownloadHandler.attempts.get("/500", 0), 2)
            _DownloadHandler.attempts["/retry"] = 0
            self.assertEqual(self._fetch(server.base_url, "retry", destination), len(self.payload))
            self.assertEqual(_DownloadHandler.attempts["/retry"], 2)

    def test_slow_response_succeeds_within_read_timeout(self):
        with _LocalDownloadServer() as server, tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "bun.zip"
            self._fetch(server.base_url, "slow", target, read_timeout=1, deadline=2)
            self.assertEqual(target.read_bytes(), self.payload)

    def test_stalled_headers_hit_timeout_without_partial_file(self):
        with _LocalDownloadServer() as server, tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "bun.zip"
            with self.assertRaisesRegex(RuntimeError, "timeout"):
                self._fetch(server.base_url, "stall", target, connect_timeout=0.05, retries=0)
            self.assertFalse(target.exists())
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_stalled_body_hits_read_timeout_and_preserves_partial_file(self):
        with _LocalDownloadServer() as server, tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "bun.zip"
            part = target.with_name(target.name + ".part")
            with self.assertRaisesRegex(RuntimeError, "timeout"):
                self._fetch(server.base_url, "body-stall", target, read_timeout=0.05, retries=0)
            self.assertFalse(target.exists())
            self.assertEqual(part.read_bytes(), self.payload[:4])
            self.assertEqual(list(Path(temp).glob("*.part")), [part])

    def test_content_length_mismatch_preserves_partial_and_hash_mismatch_cleans_up(self):
        with _LocalDownloadServer() as server, tempfile.TemporaryDirectory() as temp:
            short_target = Path(temp) / "short.zip"
            with self.assertRaises(RuntimeError):
                self._fetch(server.base_url, "short", short_target, retries=0)
            self.assertFalse(short_target.exists())
            short_part = short_target.with_name(short_target.name + ".part")
            self.assertEqual(short_part.read_bytes(), self.payload[:8])

            bad_hash_target = Path(temp) / "bad-hash.zip"
            with self.assertRaisesRegex(RuntimeError, "integrity verification"):
                opentui_launcher._download_asset(
                    f"{server.base_url}/ok", bad_hash_target, "0" * 64, retries=0
                )
            self.assertFalse(bad_hash_target.exists())
            self.assertFalse(
                bad_hash_target.with_name(bad_hash_target.name + ".part").exists()
            )

    def test_resumes_partial_with_range_after_midstream_timeout(self):
        payload = self.payload
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "bun.zip"
            part = destination.with_name(destination.name + ".part")
            calls = []
            responses = [
                _FakeDownloadResponse(
                    200,
                    {"Content-Length": str(len(payload))},
                    [payload[:4], TimeoutError("simulated read timeout")],
                ),
                _FakeDownloadResponse(
                    206,
                    {
                        "Content-Length": str(len(payload) - 4),
                        "Content-Range": f"bytes 4-{len(payload) - 1}/{len(payload)}",
                    },
                    [payload[4:]],
                ),
            ]

            def fake_urlopen(request, timeout=None):
                calls.append(
                    (request, timeout, part.read_bytes() if part.exists() else None)
                )
                return responses.pop(0)

            progress = []
            with patch.object(
                opentui_launcher.urllib.request,
                "urlopen",
                side_effect=fake_urlopen,
            ), patch.object(opentui_launcher.time, "sleep", return_value=None):
                count = opentui_launcher._download_asset(
                    "https://example.invalid/bun.zip",
                    destination,
                    self.digest,
                    retries=1,
                    progress=lambda n, total, _elapsed: progress.append((n, total)),
                )

            self.assertEqual(count, len(payload))
            self.assertEqual(destination.read_bytes(), payload)
            self.assertFalse(part.exists())
            self.assertEqual(len(calls), 2)
            self.assertIsNone(calls[0][0].get_header("Range"))
            self.assertEqual(calls[0][0].get_header("User-agent"), "HashCode/1")
            self.assertEqual(calls[1][0].get_header("Range"), "bytes=4-")
            self.assertEqual(calls[1][2], payload[:4])
            self.assertEqual(progress[0], (4, len(payload)))
            self.assertEqual(progress[-1], (len(payload), len(payload)))

    def test_http_200_ignoring_range_restarts_part_from_zero(self):
        stale = b"stale-prefix-bytes"
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "bun.zip"
            part = destination.with_name(destination.name + ".part")
            part.write_bytes(stale)
            seen_ranges = []

            def fake_urlopen(request, timeout=None):
                seen_ranges.append(request.get_header("Range"))
                return _FakeDownloadResponse(
                    200,
                    {"Content-Length": str(len(self.payload))},
                    [self.payload],
                )

            with patch.object(
                opentui_launcher.urllib.request,
                "urlopen",
                side_effect=fake_urlopen,
            ):
                count = opentui_launcher._download_asset(
                    "https://example.invalid/bun.zip",
                    destination,
                    self.digest,
                    retries=0,
                )

            self.assertEqual(seen_ranges, [f"bytes={len(stale)}-"])
            self.assertEqual(count, len(self.payload))
            self.assertEqual(destination.read_bytes(), self.payload)
            self.assertFalse(part.exists())

    def test_http_416_complete_part_is_verified_and_promoted(self):
        url = "https://example.invalid/bun.zip"
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "bun.zip"
            part = destination.with_name(destination.name + ".part")
            part.write_bytes(self.payload)
            seen_ranges = []

            def fake_urlopen(request, timeout=None):
                seen_ranges.append(request.get_header("Range"))
                raise urllib.error.HTTPError(
                    url,
                    416,
                    "Range Not Satisfiable",
                    {"Content-Range": f"bytes */{len(self.payload)}"},
                    None,
                )

            with patch.object(
                opentui_launcher.urllib.request,
                "urlopen",
                side_effect=fake_urlopen,
            ):
                count = opentui_launcher._download_asset(
                    url, destination, self.digest, retries=0
                )

            self.assertEqual(seen_ranges, [f"bytes={len(self.payload)}-"])
            self.assertEqual(count, len(self.payload))
            self.assertEqual(destination.read_bytes(), self.payload)
            self.assertFalse(part.exists())

    def test_http_416_mismatched_part_is_deleted_and_restarted(self):
        url = "https://example.invalid/bun.zip"
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "bun.zip"
            part = destination.with_name(destination.name + ".part")
            part.write_bytes(self.payload[:4])
            calls = []

            def fake_urlopen(request, timeout=None):
                calls.append(request)
                if len(calls) == 1:
                    raise urllib.error.HTTPError(
                        url,
                        416,
                        "Range Not Satisfiable",
                        {"Content-Range": f"bytes */{len(self.payload)}"},
                        None,
                    )
                return _FakeDownloadResponse(
                    200,
                    {"Content-Length": str(len(self.payload))},
                    [self.payload],
                )

            with patch.object(
                opentui_launcher.urllib.request,
                "urlopen",
                side_effect=fake_urlopen,
            ), patch.object(opentui_launcher.time, "sleep", return_value=None):
                count = opentui_launcher._download_asset(
                    url, destination, self.digest, retries=1
                )

            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[0].get_header("Range"), "bytes=4-")
            self.assertIsNone(calls[1].get_header("Range"))
            self.assertEqual(count, len(self.payload))
            self.assertEqual(destination.read_bytes(), self.payload)
            self.assertFalse(part.exists())

    def test_sha256_mismatch_deletes_part_and_raises(self):
        url = "https://example.invalid/bun.zip"
        corrupt = b"corrupt archive bytes"
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "bun.zip"
            part = destination.with_name(destination.name + ".part")
            calls = []

            def fake_urlopen(request, timeout=None):
                calls.append(request)
                return _FakeDownloadResponse(
                    200,
                    {"Content-Length": str(len(corrupt))},
                    [corrupt],
                )

            with patch.object(
                opentui_launcher.urllib.request,
                "urlopen",
                side_effect=fake_urlopen,
            ):
                with self.assertRaisesRegex(
                    RuntimeError, "integrity verification"
                ) as raised:
                    opentui_launcher._download_asset(
                        url, destination, self.digest, retries=2
                    )

            self.assertEqual(len(calls), 1)
            self.assertIn("SHA256 mismatch", str(raised.exception))
            self.assertFalse(destination.exists())
            self.assertFalse(part.exists())

    def test_existing_verified_archive_is_reused_without_network(self):
        url = "https://example.invalid/bun.zip"
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "bun.zip"
            part = destination.with_name(destination.name + ".part")
            destination.write_bytes(self.payload)
            part.write_bytes(b"stale partial bytes")
            with patch.object(
                opentui_launcher.urllib.request,
                "urlopen",
                side_effect=AssertionError("network should not be used"),
            ):
                count = opentui_launcher._download_asset(
                    url, destination, self.digest, retries=0
                )

            self.assertEqual(count, len(self.payload))
            self.assertEqual(destination.read_bytes(), self.payload)
            self.assertFalse(part.exists())

    def test_overall_deadline_is_bounded(self):
        with _LocalDownloadServer() as server, tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "bun.zip"
            started = time.monotonic()
            with self.assertRaises(RuntimeError):
                self._fetch(server.base_url, "stall", target, deadline=0.05, retries=2)
            self.assertLess(time.monotonic() - started, 1.0)


class EnsureBunArchiveReuseTests(unittest.TestCase):
    asset = "bun-windows-x64.zip"

    @staticmethod
    def _archive_payload() -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("bun-windows-x64/bun.exe", b"fake bun executable")
        return buffer.getvalue()

    def test_ensure_bun_reuses_verified_preexisting_archive(self):
        payload = self._archive_payload()
        digest = hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as temp:
            cache = Path(temp)
            (cache / self.asset).write_bytes(payload)

            def fake_run(command, **_kwargs):
                return _FakeBunRunResult()

            with patch.object(
                opentui_launcher, "_architecture", return_value="x64"
            ), patch.object(
                opentui_launcher,
                "BUN_ASSETS",
                {"x64": (self.asset, digest)},
            ), patch.object(
                opentui_launcher.subprocess, "run", side_effect=fake_run
            ), patch.object(
                opentui_launcher,
                "_download_asset",
                side_effect=AssertionError("should reuse verified archive"),
            ):
                bun = opentui_launcher.ensure_bun(cache)

            self.assertEqual(bun, cache / "bun-1.5.0-x64" / "bun.exe")
            self.assertTrue(bun.is_file())

    def test_ensure_bun_resumes_matching_part_file(self):
        payload = self._archive_payload()
        digest = hashlib.sha256(payload).hexdigest()
        split = len(payload) // 2
        with tempfile.TemporaryDirectory() as temp:
            cache = Path(temp)
            part = cache / f"{self.asset}.part"
            part.write_bytes(payload[:split])
            calls = []

            def fake_urlopen(request, timeout=None):
                calls.append(request)
                return _FakeDownloadResponse(
                    206,
                    {
                        "Content-Length": str(len(payload) - split),
                        "Content-Range": (
                            f"bytes {split}-{len(payload) - 1}/{len(payload)}"
                        ),
                    },
                    [payload[split:]],
                )

            def fake_run(command, **_kwargs):
                return _FakeBunRunResult()

            with patch.object(
                opentui_launcher, "_architecture", return_value="x64"
            ), patch.object(
                opentui_launcher,
                "BUN_ASSETS",
                {"x64": (self.asset, digest)},
            ), patch.object(
                opentui_launcher.subprocess, "run", side_effect=fake_run
            ), patch.object(
                opentui_launcher.urllib.request,
                "urlopen",
                side_effect=fake_urlopen,
            ):
                bun = opentui_launcher.ensure_bun(cache)

            self.assertEqual(bun, cache / "bun-1.5.0-x64" / "bun.exe")
            self.assertTrue(bun.is_file())
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0].get_header("Range"), f"bytes={split}-")
            self.assertFalse(part.exists())
            self.assertEqual((cache / self.asset).read_bytes(), payload)

    def test_ensure_bun_promotes_verified_complete_part_after_416(self):
        payload = self._archive_payload()
        digest = hashlib.sha256(payload).hexdigest()
        url = (
            "https://github.com/oven-sh/bun/releases/download/"
            f"bun-v{opentui_launcher.BUN_VERSION}/{self.asset}"
        )
        with tempfile.TemporaryDirectory() as temp:
            cache = Path(temp)
            part = cache / f"{self.asset}.part"
            part.write_bytes(payload)
            seen_ranges = []

            def fake_urlopen(request, timeout=None):
                seen_ranges.append(request.get_header("Range"))
                raise urllib.error.HTTPError(
                    url,
                    416,
                    "Range Not Satisfiable",
                    {"Content-Range": f"bytes */{len(payload)}"},
                    None,
                )

            def fake_run(command, **_kwargs):
                return _FakeBunRunResult()

            with patch.object(
                opentui_launcher, "_architecture", return_value="x64"
            ), patch.object(
                opentui_launcher,
                "BUN_ASSETS",
                {"x64": (self.asset, digest)},
            ), patch.object(
                opentui_launcher.subprocess, "run", side_effect=fake_run
            ), patch.object(
                opentui_launcher.urllib.request,
                "urlopen",
                side_effect=fake_urlopen,
            ):
                bun = opentui_launcher.ensure_bun(cache)

            self.assertEqual(bun, cache / "bun-1.5.0-x64" / "bun.exe")
            self.assertTrue(bun.is_file())
            self.assertEqual(seen_ranges, [f"bytes={len(payload)}-"])
            self.assertFalse(part.exists())
            self.assertEqual((cache / self.asset).read_bytes(), payload)


if __name__ == "__main__":
    unittest.main()
