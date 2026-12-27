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
1. Re-run the pinned Bun release download with working HTTPS egress and confirm x64 SHA256 plus bun.exe --version.
2. Install wheel dependencies in a fresh Windows x64 environment and verify frontend/backend launch, JSONL-only stdout, stderr diagnostics, clean exit, and no orphan processes.
3. Repeat clean-cache frozen dependency installation twice and record resolved versions.
4. Windows ARM64 remains unverified; do not claim renderer support.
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
