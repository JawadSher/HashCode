# TASK-028: Bundle OpenTUI runtime and update packaging/installer for Windows

## Status
DONE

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
- [x] Installed wheel/distribution contains or reliably provisions the chosen
      supported JS runtime, native OpenTUI assets, and frontend code.
- [x] A documented non-default launch path can start the OpenTUI app from an
      installed environment without the source checkout.
- [x] Setup/update/uninstall remain functional and existing tests pass; new
      packaging tests verify asset discovery/install behavior.
- [x] Windows x64 is supported/verified as far as environment permits; ARM64
      status is accurate and honestly documented, with no ARM64 support claim
      until TASK-031 passes on a genuine Windows ARM64 runner.
- [x] Default `hashcode` CLI remains unchanged until TASK-030.

## Testing Requirements
- [x] Add/run packaging tests (wheel/asset discovery, installer parsing/command
      construction, cleanup/update safety).
- [x] Run existing installer/distribution tests and full Python suite.
- [x] Record any verification that could not be executed in this environment.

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
- Status: DONE
- Completed date: 2026-12-29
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

## Final interactive shutdown inspection (2026-12-28)

No Windows Terminal interaction was attempted in this turn. The available command session is a tool-managed PTY, not a genuine Windows Terminal session. The installed computer-use skill requires `node_repl` + `@oai/sky`, but this session exposes no `node_repl` tool; it also explicitly prohibits automating terminal applications. Previous `write_stdin` text did not submit composer input. Therefore there is no genuine interactive `/exit` evidence, and the app was not relaunched or force-stopped for this inspection.

Code path inspected (read-only):
- `ui/src/components/Composer/Composer.tsx`: Enter submit calls `onSubmit(action.text)`.
- `ui/src/main.tsx`: `onSubmit` calls `backend.sendMessage(text)`. Renderer is created with `exitOnCtrlC: false`; Ctrl+C is intercepted and sends a cancel request, not app exit. SIGINT/SIGTERM only destroy the renderer.
- `src/coding_agent/runtime/commands.py`: command service recognizes `/exit`, emits “Goodbye.”, and returns `should_exit=True` with execution status `exited`.
- `src/coding_agent/backend/presentation.py`: observes the command result and emits `command_result` with `exit: true`.
- `ui/src/state.ts`: stores `command_result.exit`, but no frontend path consumes it to destroy the renderer or stop the app. `ui/src/main.tsx` and `ui/src/hooks/useBackend.ts` have no exit-result handler. Thus typing `/exit` is expected to stop the backend graph, but code inspection indicates it does not itself close the frontend process.
- `ui/src/transport.ts`: `shutdown()` writes a frontend `shutdown` frame, ends stdin, then immediately calls `child.kill()` without waiting for `shutdown_ack` or process exit. `stop()` destroys stdin and kills the child. These are not evidence of graceful child shutdown.
- `src/coding_agent/backend/runtime.py`: on a valid shutdown frame the backend emits correlated `shutdown_ack`, closes its adapter, stops the worker, and returns 0 after join. This backend-only path passed the installed-wheel protocol probe previously; it does not verify UI `/exit` lifecycle.

Manual Windows Terminal procedure needed (no result claimed):
1. Open a genuine Windows Terminal tab and record its initial prompt/state.
2. In PowerShell, run:
   `$base = 'C:\Users\jawad\AppData\Local\Temp\hashcode-wheel-final-8d560f100fd64255a2ea92d3d5ab4e98'`
   `$env:HASHCODE_OPENTUI_CACHE = 'C:\Users\jawad\AppData\Local\Temp\hashcode-opentui-provision-7016cccf9c1d4de6a7ebcf6061a614c4'`
   `Set-Location (Join-Path $base 'external-project')`
   `& (Join-Path $base 'venv\Scripts\hashcode-opentui.exe')`
3. In the focused composer, type `/exit` and press Enter. Record whether “Goodbye.” appears, whether the backend disconnects, whether the UI exits to the PowerShell prompt, and `$LASTEXITCODE`.
4. Before and after, inspect processes for Bun and the venv's Python executable. Record whether the backend emits a correlated `shutdown_ack`, whether child processes exit without termination, and whether the terminal returns to its original prompt/input state.

If `/exit` leaves the UI open as the inspected code suggests, TASK-028 remains blocked on an application lifecycle correction and subsequent genuine-terminal rerun. No code was changed in this verification turn. Do not treat Ctrl+C or manual process termination as graceful `/exit` evidence. TASK-029 remains unstarted.


## Lifecycle corrections and verification (2026-12-28)

### Root causes and fixes

- **Bug A - `/exit` did not close the frontend.** `ui/src/state.ts` stored
  `command_result.exit`, but no frontend path consumed it. `ui/src/main.tsx`
  only destroyed the renderer on SIGINT/SIGTERM and did not request backend
  shutdown. Added `exitRequested` to `AppState` (set only for an explicit
  `command_result` with `exit: true`), an idempotent `createShutdownLifecycle`,
  and wiring in `main.tsx` so `/exit` completes backend shutdown first, then
  unmounts/destroys the renderer and awaits `renderer.closed`. Repeated exit
  results or signals share one shutdown promise. Other command results remain
  unchanged.
- **Bug B - transport shutdown killed the backend immediately.**
  `TransportClient.shutdown()` wrote the shutdown frame, ended stdin, and
  immediately called `child.kill()` without waiting for the correlated
  `shutdown_ack` or process exit. Reworked shutdown into a cached, idempotent
  promise: it sends the existing `shutdown` protocol frame (no new message
  types), records its `messageId`, accepts only a `shutdown_ack` whose
  `correlationId` matches, waits for child close/exit with a bounded timeout
  (default 5000 ms), and only then falls back to a controlled kill with a
  bounded cleanup wait. Already-exited/short-lived children resolve safely;
  `stop()` does not force-kill during an active graceful shutdown; listeners,
  streams, and waiter arrays are cleared.
- **Integration blocker - short interactive frames never reached Python.**
  Live backend probing showed `JsonlReader.read_stream()` used
  `stream.read(4096)` on interactive stdin, which on Windows buffered pipes
  waits for a full 4096-character chunk or EOF before returning a single short
  `/exit` frame. Changed it to bounded `readline(chunk_size)` (with fallback to
  `read` for streams without `readline`) and added a real-pipe regression test.
  Single `/exit` frames are now processed immediately.
- **Installed wheel snapshot sync.** The launcher serves packaged frontend
  files from `src/coding_agent/opentui_ui`, so the fixes were mirrored there.
  Added a packaging test requiring the packaged snapshot and `ui/` sources to
  match (CRLF-normalized), and extended wheel content checks for
  `coding_agent/opentui_ui/src/lifecycle.ts`.

### Files changed

- Frontend source (and mirrored packaged snapshot):
  - `ui/src/state.ts`, `ui/src/state.test.ts`
  - `ui/src/lifecycle.ts`, `ui/src/lifecycle.test.ts` (new)
  - `ui/src/lifecycle.integration.test.ts` (new)
  - `ui/src/transport.ts`, `ui/src/transport.test.ts`
  - `ui/src/hooks/useBackend.ts`, `ui/src/hooks/useBackend.test.ts`
  - `ui/src/main.tsx`
  - `src/coding_agent/opentui_ui/src/**` matching copies of the above
    (including new lifecycle files)
- Backend transport:
  - `src/coding_agent/backend/transport.py`
  - `tests/test_backend_bridge.py`
- Packaging test:
  - `tests/test_opentui_packaging.py`
- Documentation: this file, `CURRENT_TASK.md`, `TASK_BOARD.md`,
  `PROGRESS_LOG.md`.

### Tests executed (actual results)

- `cd ui; npm run typecheck` -> PASS.
- `cd ui; npm test` -> PASS, 21 test files, 153 tests. Includes state exit
  signal tests, lifecycle idempotence/order/error tests, a fake-backend
  lifecycle integration test, and transport shutdown tests for correlated ack,
  ack-only timeout, wrong correlation, graceful exit, forced fallback,
  already-exited child, repeated shutdown, and listener/waiter cleanup.
- Bun 1.5.0 (`C:\Users\jawad\AppData\Local\hashcode-dev-tools\bun-1.5.0\bun.exe`):
  `test:renderer`, `smoke`, `smoke:shell`, `smoke:conversation`,
  `smoke:composer`, `smoke:status` -> all PASS (existing React act warnings in
  renderer tests only).
- Targeted Python:
  `uv run --no-sync python -m unittest tests.test_backend_bridge tests.test_integration_fake_llm tests.test_opentui_packaging tests.test_installer tests.test_distribution tests.test_packaging -v`
  -> PASS, 146 tests (91.9s). An initial parallel run hit the pre-existing
  deferred-uninstall timing race in
  `test_packaging.InstalledToolTests.test_z_uninstall_command_removes_tool_and_preserves_config`;
  it passed in isolation and on a clean sequential rerun.
- Packaging/downloader tests:
  `uv run --no-sync python -m unittest tests.test_opentui_packaging -v`
  -> PASS, 15 tests (5.9s), including local HTTP downloader cases, cache-lock
  serialization, wheel contents (including `lifecycle.ts`), and snapshot sync.
- Full Python suite:
  `uv run --no-sync python -m unittest discover -s tests`
  -> PASS, 707 tests, 2 skipped (125.0s). No network failure occurred in this
  rerun; the two skips are existing environment/conditional skips.
- Wheel and installed artifacts:
  `uv build --wheel` -> PASS. Reinstalled into
  `C:\Users\jawad\AppData\Local\Temp\hashcode-wheel-final-8d560f100fd64255a2ea92d3d5ab4e98\venv`
  with `uv pip install --no-deps --reinstall dist\hashcode_cli-1.0.0-py3-none-any.whl`.
  Installed `main.tsx`, `state.ts`, `transport.ts`, `lifecycle.ts`,
  `hooks/useBackend.ts`, and backend `transport.py` match the repository.

### Integration probes (not a substitute for manual Windows Terminal verification)

- Source checkout probe (Bun running `ui/src/transport.ts` + `ui/src/lifecycle.ts`
  against `.venv\Scripts\python.exe -m coding_agent.backend`, cwd external temp
  directory): connected at 2393 ms; one `/exit` produced
  `command_result {name: "exit", exit: true}` at 2396 ms; correlated
  `shutdown_ack` received; backend stdout closed at 2778 ms; backend exited
  code 0 at 2780 ms; lifecycle resolved at 2780 ms; destroy count 1; repeated
  exit returned the same promise; no errors; process handle, listeners, and
  waiters cleared.
- Installed wheel probe (Bun importing the installed wheel's
  `opentui_ui/src/transport.ts` and `lifecycle.ts`, launching the installed
  venv Python backend from `external-project`): after a 2-second post-connect
  settle, one `/exit` produced `command_result exit: true`, correlated
  `shutdown_ack`, backend exit code 0, one renderer teardown, and cleared
  process/listener/waiters. An immediate send at the exact connection instant
  was dropped once before the settle (see limitations).

### Remaining limitations and blockers

1. **Manual genuine Windows Terminal verification remains BLOCKED.**
   This environment still exposes no genuine interactive Windows Terminal
   session; the tool-managed PTY is not Windows Terminal and terminal-app
   automation is prohibited by the installed computer-use skill. Therefore
   the actual `/exit` UI close, terminal restore, and PowerShell
   `$LASTEXITCODE` acceptance criterion are not verified.
2. **Windows ARM64 renderer execution remains unverified.** No ARM64 support
   claim is made; TASK-031 remains TODO.
3. **Backend startup input race (pre-existing, outside this lifecycle fix).**
   The backend emits `hello`/`idle` before its graph worker necessarily
   registers a pending `composer_input`; a frame sent in that narrow startup
   window can be dropped. The installed probe observed this once on an
   immediate send; after the UI/backend is settled for a couple of seconds,
   single `/exit` works. Manual testing should wait for the rendered UI to
   settle before typing `/exit`.
4. **TASK-028 remains BLOCKED** until the genuine Windows Terminal rerun below
   succeeds. TASK-029, TASK-030, and TASK-031 were not started.

### Exact manual verification procedure (still required)

1. In a genuine Windows Terminal tab, record the initial prompt/state and
   process list for `bun.exe` and the venv Python path.
2. In PowerShell run:
   `$base = 'C:\Users\jawad\AppData\Local\Temp\hashcode-wheel-final-8d560f100fd64255a2ea92d3d5ab4e98'`
   `$env:HASHCODE_OPENTUI_CACHE = 'C:\Users\jawad\AppData\Local\Temp\hashcode-opentui-provision-7016cccf9c1d4de6a7ebcf6061a614c4'`
   `Set-Location (Join-Path $base 'external-project')`
   `& Join-Path $base 'venv\Scripts\hashcode-opentui.exe'`
3. Wait for the rendered UI/composer to settle, then type `/exit` once and
   press Enter. Record whether `Goodbye.`/exit feedback appears, whether the
   UI closes to the PowerShell prompt, and capture `$LASTEXITCODE` (expected
   `0`).
4. Confirm through backend/transport evidence or diagnostics that the
   correlated `shutdown_ack` was received and backend exited normally without
   forced termination.
5. Verify terminal input restored by running a harmless command (for example
   `Write-Output terminal-restored`) and confirm no `bun.exe` or venv Python
   backend process from that launch remains (inspect command lines before
   stopping anything; do not terminate unrelated processes).
6. Record actual output/exit codes in this task file. If any check fails,
   TASK-028 remains BLOCKED and TASK-029 stays TODO.


## Manual Windows Terminal verification and completion (2026-12-29)

The user performed the manual verification in a genuine Windows PowerShell /
Windows Terminal session and supplied two screenshots:

1. HashCode running with `/exit` entered in the composer.
2. The returned `PS D:\HashCode>` prompt after the application exited.

Observed result:
- `/exit` was accepted in the running UI.
- The UI closed and control returned to the Windows PowerShell prompt.

Claims intentionally not derived from the screenshots alone:
- Child-process cleanup / absence of orphaned `bun.exe` or backend Python processes.
- Correlated `shutdown_ack` receipt in that manual session.
- Graceful backend exit without forced termination in that manual session.
- The exact PowerShell `$LASTEXITCODE` value.

The automated source-checkout and installed-wheel lifecycle probes recorded
above separately verified correlated `shutdown_ack`, backend exit code 0,
renderer teardown, and cleared in-process handles; the screenshots are recorded
only as evidence that `/exit` closed the UI and returned control to PowerShell.
Full installed-distribution process-cleanup and interaction verification belong
to TASK-029.

All TASK-028 acceptance criteria are satisfied; status changed to DONE on
2026-12-29. Remaining limitations: Windows ARM64 renderer execution remains
unverified (no ARM64 support claim; TASK-031 tracks it), the narrow backend
startup input race remains documented, and manual process cleanup / ack /
exit-code details are not claimed from screenshots.


## Status clarification (2026-12-29)

The earlier BLOCKED statements and manual-procedure checklist are historical checkpoints. The user's genuine Windows PowerShell / Windows Terminal screenshots show `/exit` in the running composer and the restored `PS D:\HashCode>` prompt after the UI closed. TASK-028 is DONE; no acceptance criterion remains open. Screenshots alone do not establish process cleanup, backend acknowledgement, graceful backend termination, or the exact `$LASTEXITCODE`. At this checkpoint Windows ARM64 was still tracked by TASK-031; the later TASK-031 completion records the successful native renderer smoke run.
