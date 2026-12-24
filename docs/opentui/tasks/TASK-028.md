# TASK-028: Bundle OpenTUI runtime and update packaging/installer for Windows

## Status
TODO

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
Not started.

## Files Changed
None yet.

## Test Results
Not run yet.

## Remaining Issues
Pending implementation.

## Completion
- Status: TODO
- Completed date:
- Commit: none
