import os
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
import threading
import time
import tempfile
import unittest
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


class OpenTuiPackagingTests(unittest.TestCase):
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

    def test_http_404_reports_host_and_keeps_existing_file(self):
        with _LocalDownloadServer() as server, tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "bun.zip"
            destination.write_bytes(b"keep")
            with self.assertRaisesRegex(RuntimeError, "HTTP 404") as raised:
                self._fetch(server.base_url, "404", destination, retries=0)
            self.assertIn("127.0.0.1", str(raised.exception))
            self.assertIn("downloaded: 0 bytes", str(raised.exception))
            self.assertEqual(destination.read_bytes(), b"keep")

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

    def test_stalled_headers_hit_timeout_and_cleanup_partial_file(self):
        with _LocalDownloadServer() as server, tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "bun.zip"
            with self.assertRaisesRegex(RuntimeError, "timeout"):
                self._fetch(server.base_url, "stall", target, connect_timeout=0.05, retries=0)
            self.assertFalse(target.exists())
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_stalled_body_hits_read_timeout_and_cleanup_partial_file(self):
        with _LocalDownloadServer() as server, tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "bun.zip"
            with self.assertRaisesRegex(RuntimeError, "timeout"):
                self._fetch(server.base_url, "body-stall", target, read_timeout=0.05, retries=0)
            self.assertFalse(target.exists())
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_content_length_mismatch_and_hash_mismatch_do_not_promote(self):
        with _LocalDownloadServer() as server, tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "bun.zip"
            target.write_bytes(b"old")
            with self.assertRaises(RuntimeError):
                self._fetch(server.base_url, "short", target, retries=0)
            self.assertEqual(target.read_bytes(), b"old")
            with self.assertRaisesRegex(RuntimeError, "integrity verification"):
                opentui_launcher._download_asset(
                    f"{server.base_url}/ok", target, "0" * 64, retries=0
                )
            self.assertEqual(target.read_bytes(), b"old")
            self.assertEqual(list(Path(temp).glob("*.part")), [])

    def test_overall_deadline_is_bounded(self):
        with _LocalDownloadServer() as server, tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "bun.zip"
            started = time.monotonic()
            with self.assertRaises(RuntimeError):
                self._fetch(server.base_url, "stall", target, deadline=0.05, retries=2)
            self.assertLess(time.monotonic() - started, 1.0)


if __name__ == "__main__":
    unittest.main()
