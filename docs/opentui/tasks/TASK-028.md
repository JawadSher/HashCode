# TASK-028: Bundle OpenTUI runtime and update packaging/installer for Windows

## Status
BLOCKED

## Objective
Devise and implement a reproducible packaging strategy so an installed HashCode
distribution can launch the OpenTUI frontend without assuming end users have a
global Bun or unsupported Node runtime, supporting Windows x64 and documenting
any Windows ARM64 limitation honestly.

## Context
The local audit shows OpenTUI 0.9.19 requires Bun >= 1.3.14 or Node >= 26.4.0
with native core packages; the current Python wheel/installer provides neither a
JS runtime nor frontend assets. `UI_UPGRADE.md` section 14 requires a practical
runtime/packaging strategy before switching the default CLI.

## Dependencies
- TASK-002 and TASK-026 must be DONE.

## Scope
### Included
- Inspect `pyproject.toml`, `distribution.py`, `setup_config.py`, installer/
  update/uninstall flows, and how data files currently ship.
- Choose and implement a supported runtime distribution strategy (e.g., bundle
  pinned Bun/Node runtime per platform/arch, deterministic download verified by
  checksum in installer/update, or documented equivalent) and package frontend
  JS/dependencies/native OpenTUI assets so an installed wheel resolves them
  outside the source checkout.
- Add a launch helper/entry for the installed frontend that locates runtime/
  assets/backend reliably (may be internal/non-default until TASK-030).
- Update install/update/uninstall to manage added assets safely and preserve
  existing Python-only commands and user files.
- Create packaging tests (wheel contents, asset discovery with temp installs,
  installer command construction) and update docs with supported platforms,
  Windows x64 evidence, and Windows ARM64 status (do not claim unverified ARM64
  support; genuine ARM64 renderer verification is tracked separately in
  TASK-031).
- If runtime/network constraints prevent actual installation/verification, mark
  task BLOCKED with exact commands/evidence and remaining steps.

### Excluded
- Switching the default interactive `hashcode` entrypoint (TASK-030).
- Windows Terminal end-to-end manual/automated validation (TASK-029).
- UI feature changes.

## Relevant Files
- `pyproject.toml`, `src/coding_agent/distribution.py`, `setup_config.py`,
  `cli.py`, `paths.py`
- `ui/package.json`, `ui/package-lock.json`, frontend source/build config
- New packaging scripts/assets metadata
- Packaging/installer tests, README/docs

## Implementation Requirements
- Do not assume a global Bun exists on end-user machines.
- Keep setup/update/uninstall/version/session CLI behavior intact and safe;
  preserve user config/API keys and existing project files.
- Pin runtime/frontend versions and verify integrity where downloaded; avoid
  executing unverified remote binaries silently.
- Keep source-checkout development workflow documented separately from installed
  distribution layout.
- Do not change default interactive launch in this task.

## Acceptance Criteria
- [ ] Installed wheel/distribution contains or reliably provisions the chosen
      supported JS runtime, native OpenTUI assets, and frontend code.
- [ ] A documented non-default launch path can start the OpenTUI app from an
      installed environment without the source checkout.
- [ ] Setup/update/uninstall remain functional and existing tests pass; new
      packaging tests verify asset discovery/install behavior.
- [ ] Windows x64 is supported/verified as far as environment permits; ARM64
      status is accurate and honestly documented, with no ARM64 support claim
      until TASK-031 passes on a genuine Windows ARM64 runner.
- [ ] Default `hashcode` CLI remains unchanged until TASK-030.

## Testing Requirements
- [ ] Add/run packaging tests (wheel/asset discovery, installer parsing/command
      construction, cleanup/update safety).
- [ ] Run existing installer/distribution tests and full Python suite.
- [ ] Record any verification that could not be executed in this environment.

## Implementation Notes
Implemented bounded urllib streaming with explicit connect/read timeouts,
overall deadline, progress/byte counts, content-length validation, limited
exponential retries, redirect and proxy support, partial cleanup, SHA256
verification, and atomic promotion. Bun extracts to staging and must report
version 1.5.0 before the existing versioned runtime directory is replaced;
promotion rolls back if replacement fails. Existing architecture detection,
per-user cache, and x64/ARM64 hashes are preserved.

Cache policy: the wheel owns its packaged assets; the separate per-user
OpenTUI cache stages frontend files and is refreshed at launch. Frozen Bun
installation reconciles `node_modules` with the packaged lockfile. Uninstall
leaves the cache in place to avoid removing unrelated per-user data. API keys
and user configuration remain in their separate config directory.

The committed npm `package-lock.json` works with Bun 1.5.0 and
`bun install --frozen-lockfile`: a clean temporary install completed with 63
packages. No dependency versions changed and no `bun.lock` migration was made.
A repeated clean-install probe was not completed because Bun reported an
EPERM accessing its temporary directory.

Network diagnosis: DNS resolution succeeded for `github.com` and
`release-assets.githubusercontent.com`; all proxy environment variables were
unset. `curl.exe -I -L --connect-timeout 10 --max-time 25 -w ...` failed with
curl error 7 after 0.915515s, HTTP 000, before an HTTP response. This
environment did not reach GitHub's 302 redirect, final release-assets host, or
TLS. Python/curl behavior after redirect therefore remains unknown. Local HTTP
integration tests exercise successful streaming, redirects, HTTP failures,
timeouts, incomplete length, retry, cleanup, and atomic promotion.

The wheel was built and installed with `pip install --no-deps` into a fresh
venv outside the checkout. Installed metadata exposes `hashcode-opentui`, and
the launcher discovers `package.json`, `package-lock.json`, and `src/main.tsx`
under site-packages. The frontend/backend did not launch from this install:
the environment lacked `prompt_toolkit`; installing it failed at
`pypi.org:443` with TCP access denied (WinError 10013). This is not a successful
clean dependency install or installed-wheel launch.

## Files Changed
Not yet complete; in-scope implementation currently includes:
- `pyproject.toml`
- `src/coding_agent/opentui_launcher.py`
- `src/coding_agent/opentui_ui/*`
- `tests/test_opentui_packaging.py`
- `docs/opentui/README.md`
- `docs/opentui/CURRENT_TASK.md`, `TASK_BOARD.md`, `ARCHITECTURE.md`,
  `PROGRESS_LOG.md`, and this task record

## Test Results
The original result bullets below this section were superseded by this follow-up; see the latest verification addendum in Implementation Notes and the precise outcome recorded here:

- uv run --no-sync python -m unittest tests.test_opentui_packaging -v - PASS, 14 tests including local HTTP integration coverage and subprocess cache-lock serialization.
- uv build --wheel - PASS; wheel metadata and frontend asset discovery checked in a fresh venv outside the checkout.
- Full Python suite: 699 tests, 1 error, 2 skipped. Isolated uv tool setup could not fetch pypi.org/simple/langgraph/ (TCP connect denied, WinError 10013).
- Bun 1.5.0 install --frozen-lockfile in a clean temporary frontend directory - PASS, 63 packages; npm package-lock retained. A repeated probe hit Bun temporary-directory EPERM.
- GitHub Bun asset probe: blocked before HTTP with curl error 7, HTTP 000, 0.915515 seconds. DNS succeeded; no redirect, TLS, or final host reached.
- Installed backend process: blocked because fresh venv dependencies were omitted; prompt_toolkit was missing and network prevented installing it. No protocol stdout/stderr success claim is made.
- Windows ARM64 renderer execution: not tested; remains unverified.

## Remaining Issues
1. Interactive installed-wheel UI graceful exit remains unverified because the available PTY input did not submit the documented exit command; the test UI was stopped by terminating its exact Bun processes. A Windows terminal automation run that submits /exit and observes process exit/child cleanup is the smallest remaining check.
2. The full Python suite previously reported one network-dependent uv tool-install error and two skips; it was not rerun for this final installed-wheel change.
3. Windows ARM64 renderer execution remains unverified; do not claim renderer support.
## Completion
- Status: BLOCKED
- Completed date:
- Commit: none

## Latest verification addendum (2026-12-27)
The earlier result bullets were superseded by the audit follow-up below. The bounded downloader and local HTTP test suite now pass 14 tests, including cross-process cache-lock serialization. The wheel builds and installs in a fresh venv outside the checkout; installed metadata exposes hashcode-opentui and package.json, package-lock.json, and src/main.tsx resolve from site-packages.

Bun 1.5.0 with install --frozen-lockfile completed a clean temporary frontend install (63 packages) using the committed npm lockfile. A repeat probe hit Bun temporary-directory EPERM. No bun.lock migration or dependency upgrade was made.

Full Python suite: 699 tests, 1 error, 2 skipped. The error was the isolated uv tool install setup, which could not connect to pypi.org/simple/langgraph/ (WinError 10013). The installed backend could not be verified because the fresh venv omitted dependencies and prompt_toolkit could not be fetched (same denied TCP connect).

GitHub download diagnosis: DNS resolved github.com and release-assets.githubusercontent.com; proxy environment variables were unset. curl.exe failed TCP connect to github.com:443 with curl error 7, HTTP 000, after 0.915515 seconds. The request never reached HTTP, redirect, TLS, or the final release-assets host. Bun checksumed download and installed frontend/backend launch remain blocked. Windows ARM64 remains unverified.

## Audit follow-up (2026-12-27)
Review of the handoff diff found a concurrent provisioning race around the shared versioned runtime directory. Added a cross-process lock with bounded wait around cached Bun validation/download/replacement, and existing cached Bun is now accepted only when the version command exits successfully and reports 1.5.0. Added a subprocess lock serialization test. Latest targeted suite: 14 packaging/downloader tests pass. Frontend typecheck: `bun run typecheck` passes. No lockfile migration or dependency change.

## Supplied Bun archive and launcher verification (2026-12-27)

Launcher inspection confirmed the supported override is `HASHCODE_OPENTUI_CACHE`; `_cache_root()` maps it directly to the per-user OpenTUI cache. `ensure_bun()` provisions `bun-1.5.0-x64/bun.exe` under that root, downloads the pinned official URL through `_download_asset()`, verifies the x64 SHA256, stages extraction, checks `bun.exe --version`, and atomically promotes it. No production cache variable was added.

The supplied archive `C:\Users\jawad\AppData\Local\Temp\bun-windows-x64.zip` was 81,664,439 bytes. `Get-FileHash -LiteralPath $archive -Algorithm SHA256` returned `a0d14cdac6a3b97cb232fa0786fd371f2634241067e3e6b7f0ed73dcb305451`, matching the pinned x64 hash.

For a clean-cache provisioning test, set `HASHCODE_OPENTUI_CACHE` to `C:\Users\jawad\AppData\Local\Temp\hashcode-opentui-provision-7016cccf9c1d4de6a7ebcf6061a614c4` (created empty first) and `BUN_TEST_ARCHIVE` to the supplied archive, then ran `uv run --no-sync python -`. The short Python harness served the supplied archive from a loopback HTTP server and routed only the launcher's exact official Bun URL to that server; it invoked the real `coding_agent.opentui_launcher.ensure_bun()` without changing production code. Result: one GET, 81,664,439 bytes streamed, archive SHA256 verified by the launcher, installed executable reported `1.5.0` (exit 0). A second `ensure_bun()` call made zero GET requests and returned the same path.

Corrupt-cache recovery initially exposed a bug: overwriting cached `bun.exe` with invalid bytes made `subprocess.run(... --version)` raise Windows error 216 and aborted provisioning. The launcher now treats `OSError` or `TimeoutExpired` from that cached version probe as an invalid cache and provisions again. Re-running `ensure_bun()` on the same cache caused one GET, restored Bun 1.5.0, and a following call made zero GET requests. This recovery path used the same verified archive through the loopback server.

Then ran the actual source-checkout console entrypoint with the isolated cache:
`$env:HASHCODE_OPENTUI_CACHE='C:\Users\jawad\AppData\Local\Temp\hashcode-opentui-provision-7016cccf9c1d4de6a7ebcf6061a614c4'; uv run --no-sync hashcode-opentui`
It reused cached Bun, installed the 63 frozen frontend packages, started `bun src/main.tsx`, and the UI displayed `connected` for its Python backend. Ctrl+C stopped the interactive UI and the command returned exit 1. This verifies the actual source-checkout launcher path; it does not verify an installed wheel. Process enumeration via `Get-CimInstance Win32_Process` and `tasklist.exe` returned Access denied, so orphan-process absence could not be established.

After the corrupt-cache fix, `uv run --no-sync python -m unittest tests.test_opentui_packaging -v` passed all 14 tests. TASK-028 remains BLOCKED until installed-wheel launch/lifecycle and process cleanup are verified from a fully provisioned environment. The user-provided archive establishes the official download and checksum, while this sandbox exercised the launcher's transport against identical bytes on loopback rather than repeating the external GitHub request.

## Installed-wheel dependency retry (2026-12-27)
Rebuilt the current wheel with `uv build --wheel` (PASS), then attempted a full dependency install outside the checkout:
`uv venv C:\Users\jawad\AppData\Local\Temp\hashcode-wheel-full-895e773404f54ddb8469b39f9f08bcdb\venv`
`uv pip install --python C:\Users\jawad\AppData\Local\Temp\hashcode-wheel-full-895e773404f54ddb8469b39f9f08bcdb\venv\Scripts\python.exe C:\Users\jawad\AppData\Local\Temp\hashcode_cli-1.0.0-py3-none-any.whl`
The install failed before installation while fetching `https://pypi.org/simple/black/`: TCP connect denied, WinError 10013. Therefore the current wheel with full dependencies still could not be launched outside the checkout. Previously, `pip install --no-deps` into an external venv verified wheel entrypoint and asset discovery only.

Process enumeration after stopping the source-checkout UI was denied (`Get-CimInstance Win32_Process`: Access denied; `tasklist.exe`: Access denied). `Get-Process` showed Python processes but no Bun process; without command-line/parent inspection, orphan absence is not claimed.

## Actual entrypoint from an empty cache (2026-12-27)
To verify the complete entrypoint path, a Python harness started with a separate empty cache at `C:\Users\jawad\AppData\Local\Temp\hashcode-opentui-main-\5277685247a9`, set `HASHCODE_OPENTUI_CACHE` to that path, served the supplied verified archive on loopback, routed the exact official asset URL to loopback, and called the actual `coding_agent.opentui_launcher.main()`. It logged one archive request and streamed 81,664,439 bytes; Bun reported 1.5.0. Bun installed 63 frozen frontend packages and started `bun src/main.tsx`; the UI showed `connected` for the Python backend. No production URL or cache setting was changed.

The UI is interactive and did not exit through the sent terminal input. I stopped the two Bun processes by exact PIDs after confirming both executable paths were inside this isolated cache. `main()` returned Windows status `4294967295` after that forced stop. A subsequent `Get-Process -Name bun,python,pythonw` check found no matching processes. This verifies launch/backend connection and cleanup after explicit process termination, but not graceful clean exit. The run used the source-checkout Python environment, so installed-wheel startup remains unverified.

`uv run --no-sync python -m unittest tests.test_opentui_packaging -v` after the invalid-cache fix: 14 tests PASS. The cache override is supported as `HASHCODE_OPENTUI_CACHE`; the run did not rely on an undocumented setting.
