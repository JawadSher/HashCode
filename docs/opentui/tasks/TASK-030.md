# TASK-030: Switch default `hashcode` interactive entrypoint to OpenTUI

## Status
DONE

## Objective
After all integration, frontend, backend, packaging, and Windows validation
criteria pass, switch the no-argument interactive `hashcode` launch to the
OpenTUI application while preserving setup, update, uninstall, version, and
session CLI flags.

## Context
The final acceptance requires HashCode to launch using OpenTUI with the old
Rich interactive interface no longer used by the normal interactive launch.
`UI_UPGRADE.md` forbids switching early; TASK-029 is the required gate.

## Dependencies
- TASK-029 must be DONE.

## Scope
### Included
- Update `cli.main`/interactive launcher to start the installed OpenTUI
  frontend/backend bridge for no-command invocation with supported
  session/new-session behavior; remove Rich interactive path from normal launch.
- Preserve `--version`, `--session`, `--new-session`, `--list-sessions`,
  `--delete-session`, and `setup`/`update`/`uninstall` semantics and exit codes.
- Ensure failure when runtime/frontend assets are missing is a clear actionable
  error (not silent fallback to legacy UI unless explicitly authorized/documented).
- Update tests, docs, and final acceptance report; run full Python and frontend
  suites plus installed smoke validation.
- Confirm no dead mock/demo path, no stdout contamination, no security/approval
  regression, and old Rich UI not invoked by normal launch.

### Excluded
- New feature work beyond launch integration and necessary fixes.
- Unverified Windows ARM64 support claims; genuine ARM64 renderer verification
  is tracked in TASK-031.

## Relevant Files
- `src/coding_agent/cli.py`, launcher helper from TASK-028
- `pyproject.toml`, installer/distribution files if launch metadata changes
- CLI tests, E2E validation docs, `README.md`, `docs/opentui/*`

## Implementation Requirements
- Only switch after TASK-029 evidence exists and all dependencies are DONE.
- Keep legacy modules/tests intact where they support older tests, but normal
  no-arg interactive launch must use the OpenTUI app.
- Preserve session flags: validate IDs, pass/resume session behavior, keep
  list/delete working without starting the UI.
- Do not bypass permission/approval or hide backend failures; propagate clear
  errors and exit codes.

## Acceptance Criteria
- [x] Running `hashcode` with no command starts the OpenTUI application in the
      supported installed environment and can complete a real backend turn.
- [x] Legacy Rich interactive interface is no longer used by the normal
      interactive launch.
- [x] `--version`, session flags, `setup`, `update`, and `uninstall` work and
      are tested.
- [ ] Full Python/frontend tests and installed Windows validation pass with
      recorded results; unresolved limitations documented.
- [ ] Final acceptance report answers all required items in `UI_UPGRADE.md`.

## Testing Requirements
- [ ] Run full Python suite, full frontend suite, and installed CLI smoke tests
      including setup/update/uninstall/session flag regressions.
- [x] Verify no-argument launch reaches OpenTUI and exits cleanly in installed
      environment.
- [x] Record exact commands/results and any environment limitations.

## Implementation Notes
Started 2026-12-29 after the user reported the corrected TASK-029 installed
Windows Terminal interaction passed. Initial inspection found that
`coding_agent.cli:main` still invokes the Rich interactive loop for a
no-command launch. The standalone OpenTUI launcher starts the packaged UI but
does not yet pass initial `--session`/`--new-session` selection to the backend.
The first implementation increment is to route only interactive no-command
launches through OpenTUI, preserve command handlers, and carry validated
session flags into the backend process. That increment is implemented. The
legacy `_run_interactive_agent` remains available for existing functionality
tests, but `cli.main` no longer routes normal no-command launches to it.

## Files Changed
- `src/coding_agent/cli.py` — no-command launches now delegate to the OpenTUI
  launcher; `--session` and `--new-session` are forwarded.
- `src/coding_agent/opentui_launcher.py` — accepts initial session flags,
  forwards them through backend environment, and reports missing packaged UI
  assets and Bun provisioning failures clearly.
- `src/coding_agent/backend/__main__.py` — consumes initial session environment
  only when no explicit backend restart arguments were supplied.
- `tests/test_backend_cli.py`, `tests/test_cli_loop.py`,
  `tests/test_persistent_sessions.py`, `tests/test_observability.py`, and
  `tests/test_opentui_packaging.py` — route, session, error, and compatibility
  coverage. Installed-wheel E2E test skips package-origin checking only when
  the full suite is intentionally running from the source checkout.
- `src/coding_agent/opentui_ui/src/transport.test.ts` — synchronized with the
  source UI snapshot after the package snapshot check found it stale.
- `README.md`, `docs/opentui/README.md`, and
  `docs/opentui/ARCHITECTURE.md` — document the OpenTUI default.

## Test Results
2026-12-29 — focused CLI/backend/packaging/observability tests:

- Command: `python -m unittest tests.test_backend_cli tests.test_cli_loop tests.test_persistent_sessions tests.test_distribution tests.test_opentui_packaging tests.test_observability -q`
- Environment: external TASK-029 venv Python, with `PYTHONPATH=D:\HashCode\src;D:\HashCode`.
- Result: PASS, 96 tests (including clear missing-runtime/frontend startup errors).
- Bun 1.5.0: `bun run typecheck` PASS; `bun x vitest run` PASS (21 files,
  155 tests).

Fresh installed-wheel checks:

- Wheel built with `uv --cache-dir C:\Users\jawad\AppData\Local\Temp\uv-cache-selected-d2195c5d98 build --wheel --out-dir C:\Users\jawad\AppData\Local\Temp\hashcode-task30-wheel-final-20261229`.
- Installed wheel and 56 dependencies offline from the trusted uv cache into
  `C:\Users\jawad\AppData\Local\Temp\hashcode-task30-verify-final-venv-20261229`.
- Installed `hashcode --version` PASS (`hashcode 1.0.0`); standalone
  `hashcode-opentui --help` PASS with session options.
- External installed-package import and patched dispatch probe PASS: no-command
  and `--session resume-1` both reached the OpenTUI launcher; package resolved
  from venv site-packages outside the checkout. This verifies dispatch but is
  not an interactive TUI/backend turn.

Full Python suite from the external wheel venv and external cwd:

- Command: `python -m unittest discover -s D:\HashCode\tests -q`.
- Result: 723 tests ran, 2 skipped; suite ended with one setup error in
  `test_packaging.InstalledToolTests` because its uv tool install could not
  reach `https://pypi.org/simple/black/` (Windows socket access denied,
  WinError 10013). The remaining tests completed without a reported failure.

## Remaining Issues
The user reports completing the installed `hashcode.exe` Windows Terminal
procedure: the no-argument default launch, deterministic fake-LM turn, and
`/exit` flow. The exact `$LASTEXITCODE` and post-exit process inventory were not
provided and are not claimed. The full Python suite previously ran 723 tests
with 2 skipped and one setup error because the isolated uv tool install could
not access PyPI (`black`, WinError 10013); focused CLI/backend/packaging tests
and the frontend suite passed. This environment limitation is retained in the
record.
The user explicitly directed closing TASK-030 as DONE after confirming the
installed interactive check. The remaining full-suite network setup error and
missing process/exit-code details are recorded rather than represented as
passed evidence.

## Completed installed Windows Terminal check
The user confirms completing the procedure below in genuine Windows Terminal
PowerShell using the installed `hashcode.exe` from the external venv and project
directory. The reported procedure included the deterministic fake response and
`/exit`. The default entrypoint was used, so this validates the TASK-030 switch.
The user did not provide a transcript, exact `$LASTEXITCODE`, or process
inventory; those details remain unknown.

## Completion
- Status: DONE
- Completed date: 2026-12-29
- Commit: none
