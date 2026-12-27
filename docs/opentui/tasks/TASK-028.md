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
Implemented a pinned per-user Bun provisioning/verification launcher and staged
frontend source into the Python wheel. Added `hashcode-opentui` as a non-default
entrypoint and documented cache/architecture behavior. The wheel build and
packaging tests pass, as do packaging/installer tests and the full Python suite.

Actual GitHub-release download could not be completed in this session:
urllib and PowerShell asset-download probes both remained blocked/hanging.
The launcher now has bounded download timeout/error reporting. Packaged
frontend cache preparation, locked dependency installation, and renderer smoke
were verified using the already-provisioned pinned local Bun 1.5.0 runtime.
End-user download/bootstrap and `hashcode-opentui` from a clean installed
environment remain unverified.

## Files Changed
Not yet complete; in-scope implementation currently includes:
- `pyproject.toml`
- `src/coding_agent/opentui_launcher.py`
- `src/coding_agent/opentui_ui/*`
- `tests/test_opentui_packaging.py`
- `docs/opentui/README.md`

## Test Results
- `uv build` — PASS
- Wheel asset inspection — PASS
- `uv run python -m unittest tests.test_opentui_packaging -v` — PASS, 4 tests
- Packaging/installer/distribution/opentui suites — PASS, 70 tests
- Full Python suite — PASS, exit 0 (long-running; final output exceeded tool
  limit)
- GitHub Bun asset download: BLOCKED/HUNG in urllib and PowerShell probes.
- Prepared packaged frontend cache with existing pinned Bun 1.5.0: PASS.
- Locked dependency install in prepared cache: PASS, 63 packages.
- Packaged cache renderer smoke: PASS.

## Remaining Issues
1. Verify checksumed Bun download/bootstrap from GitHub in an environment with
   working outbound release-assets access.
2. Verify `hashcode-opentui` from an installed wheel outside the source
   checkout on Windows x64.
3. Update/uninstall cache ownership behavior should be decided and tested.
4. ARM64 remains unverified; do not claim support.

## Completion
- Status: BLOCKED
- Completed date:
- Commit: none
