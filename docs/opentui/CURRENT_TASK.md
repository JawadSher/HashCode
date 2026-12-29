# Current Task

## Active task

TASK-011 (Integrate backend bridge with LangGraph runtime and slash commands)
is DONE. All acceptance criteria met; see TASK-011.md for completion details.

TASK-012 (Add visible assistant streaming through LLM client, presentation, and bridge)
is DONE. All acceptance criteria met; see TASK-012.md for completion details.

TASK-013 (Full cancellation and forced shutdown) is DONE. All acceptance criteria met.

TASK-014 (Session operations protocol) is DONE. All acceptance criteria met.

TASK-015 (Deterministic fake-LLM backend bridge integration tests) is DONE. All acceptance criteria met.

TASK-016 (Implement frontend transport client with JSONL framing and process lifecycle) is DONE. All acceptance criteria met.

TASK-017 (Expand frontend state and reducer for full agent lifecycle) is DONE. All acceptance criteria met.

TASK-018 (Implement frontend theme system and remove hardcoded colors) is DONE.
All acceptance criteria met; see `tasks/TASK-018.md` for completion details.

TASK-019 (Build responsive OpenTUI application shell, header, and welcome
screen) is DONE. All acceptance criteria met; see `tasks/TASK-019.md` for
completion details.

TASK-020 (Build conversation view and message components) is DONE. All
acceptance criteria met; see `tasks/TASK-020.md` for completion details.
Frontend typecheck and Vitest pass (7 files, 62 tests); OpenTUI shell and
conversation renderer smoke tests pass.

TASK-021 (Build message composer and keyboard interactions) is DONE. All
acceptance criteria met; see `tasks/TASK-021.md` for completion details.
Frontend typecheck and Vitest pass (8 files, 77 tests); OpenTUI composer, shell,
conversation, and renderer smoke tests pass.

TASK-022 (Build tool activity, status bar, loading, and error components) is
DONE. All acceptance criteria met; see `tasks/TASK-022.md` for completion
details. Frontend typecheck and Vitest pass (13 files, 117 tests); OpenTUI
composition, status/activity, shell, conversation, and renderer smoke tests
pass.

TASK-023 (Build approval interface with correlated decisions and typed deletion
confirmation) is DONE. The approval panel, exact typed challenge handlers,
keyboard/pending/resolved states, app-shell integration, and tests are complete.
Frontend typecheck and Vitest pass (14 files, 125 tests); existing OpenTUI
smokes pass.

TASK-024 (Build session and slash-command UI surfaces) is DONE. Command
palette/discovery/feedback and session management surfaces, state handling,
and tests are complete. Frontend typecheck and Vitest pass (16 files, 132
tests); existing OpenTUI smokes pass.

TASK-025 (Harden scrolling, resizing, and narrow-terminal behavior) is DONE.
Conversation sticky scrolling/follow controls, resize-aware shell/layout
hardening, compact approval bounds, and tests are complete. Frontend typecheck
and Vitest pass (17 files, 137 tests); existing OpenTUI smokes pass.

TASK-026 (Wire frontend application to backend transport and remove static
shell data) is DONE. The production root is wired to the transport, backend
state/controller actions and error/connection handling are implemented, and
targeted fake-transport tests pass. Frontend typecheck and Vitest pass (18
files, 138 tests); backend bridge tests pass (53).

TASK-027 (Add frontend component and interaction test suite) is now
DONE. Added a native OpenTUI renderer suite and verified the full Vitest suite
twice under pinned Bun. Frontend typecheck and 18 Vitest files (138 tests)
pass; renderer suite passes twice. TASK-027 is complete.

TASK-028 (Bundle OpenTUI runtime and update packaging/installer for Windows)
is DONE. Automated packaging/downloader, installer/distribution, frontend, and
full Python suites passed; installed-wheel lifecycle probes passed; and the user
performed manual `/exit` verification in a genuine Windows PowerShell / Windows
Terminal session, with screenshots showing the running UI with `/exit` entered
and the restored `PS D:\HashCode>` prompt after the application closed. See
`tasks/TASK-028.md` for exact evidence and honest limitations.

## Completed recently

- TASK-011: Integrate backend bridge with LangGraph runtime and slash commands - DONE
- TASK-012: Add visible assistant streaming through LLM client, presentation, and bridge - DONE
- TASK-013: Add cancellation and clean shutdown to backend bridge - DONE
- TASK-014: Expose session operations through backend bridge - DONE
- TASK-015: Add deterministic fake-LLM backend bridge integration tests - DONE
- TASK-016: Implement frontend transport client with JSONL framing and process lifecycle - DONE
- TASK-017: Expand frontend state and reducer for full agent lifecycle - DONE
- TASK-018: Implement frontend theme system and remove hardcoded colors - DONE
- TASK-019: Build responsive OpenTUI application shell, header, and welcome screen - DONE
- TASK-020: Build conversation view and message components - DONE
- TASK-021: Build message composer and keyboard interactions - DONE
- TASK-022: Build tool activity, status bar, loading, and error components - DONE
- TASK-023: Build approval interface with correlated decisions and typed deletion confirmation - DONE
- TASK-024: Build session and slash-command UI surfaces - DONE
- TASK-025: Harden scrolling, resizing, and narrow-terminal behavior - DONE
- TASK-026: Wire frontend application to backend transport and remove static shell data - DONE

## Active task

TASK-029 (Perform Windows Terminal end-to-end validation of installed
distribution) is DONE based on the user's report that the corrected installed
Windows Terminal interaction checklist passed. TASK-030 (switch the default
interactive `hashcode` launch to OpenTUI) is DONE after the user reported
completing the installed default-entrypoint check. TASK-031 is DONE after its
native Windows ARM64 renderer smoke passed in GitHub Actions.

### 2026-12-28 lifecycle update

Bug A and Bug B are now implemented and verified by automated tests and
non-Windows-Terminal integration probes: `command_result.exit` sets an
idempotent frontend exit signal, `createShutdownLifecycle` shuts down the
backend before unmounting/destroying the renderer and awaiting
`renderer.closed`, and `TransportClient.shutdown()` sends the existing
`shutdown` frame, waits for a correlation-matched `shutdown_ack` and child
exit within a bounded timeout, then uses controlled fallback termination and
cleans up listeners/waiters. A blocking `JsonlReader.read_stream()` bug that
prevented short interactive frames such as `/exit` from arriving was also
fixed; the packaged `opentui_ui` snapshot was synchronized with `ui/`.

Actual results: frontend typecheck PASS; Vitest PASS (21 files, 153 tests);
Bun renderer/smokes PASS; targeted Python PASS (146 tests); packaging/downloader
tests PASS (15 tests); full Python suite PASS (707 tests, 2 skipped); wheel
rebuilt/reinstalled and source + installed-wheel probes completed single
`/exit` with correlated `shutdown_ack`, backend exit code 0, one renderer
teardown, and cleared handles.

Historical status as of 2026-12-28: TASK-028 was **BLOCKED** on the genuine Windows Terminal manual `/exit`
verification (UI close, terminal restore, actual `$LASTEXITCODE`, process
cleanup) because genuine Windows Terminal interaction was unavailable here.
At that checkpoint Windows ARM64 remained unverified. A pre-existing narrow startup input race
(backend emits `hello` before the graph worker registers composer input) is
documented as a remaining limitation. TASK-029, TASK-030, and TASK-031 remain
unstarted at that checkpoint. The dated TASK-028 completion and TASK-029 transition below supersede this status.

### 2026-12-29 TASK-028 completion

TASK-028 is DONE. Manual Windows Terminal verification evidence: screenshots
show HashCode running with `/exit` in the composer and the restored
`PS D:\HashCode>` prompt afterward. Only UI closure and return of control are
claimed from the screenshots; process cleanup, backend acknowledgement, forced
termination, and `$LASTEXITCODE` are not claimed from them.

### 2026-12-29 TASK-029 start checkpoint (historical)

TASK-029 is IN_PROGRESS. TASK-028 is DONE and its manual record remains scoped
to UI closure and return to the PowerShell prompt. TASK-029 must run the
installed distribution outside the checkout with a deterministic fake LLM,
record the full terminal interaction checklist, and verify process cleanup;
until that evidence exists TASK-029 is not complete. Default `hashcode` CLI
remains unchanged.

### 2026-12-29 TASK-029 installed-wheel backend harness

`tests/test_installed_backend_e2e.py` passes against the previously verified
wheel venv from the external project directory. It verifies installed package
origin, the real LangGraph backend's run and tool approvals, a successful
`create_file` call, confirmed `/undo` rollback, final report, correlated
`shutdown_ack`, and backend exit 0. This backend-only probe was followed by the
user's report that the corrected installed Windows Terminal interaction passed,
including create-file completion and session creation/deletion. The user did
not provide a final transcript, terminal version, exact `$LASTEXITCODE`, or
process inventory; those details are not claimed. TASK-029 is DONE based on
the user's completion report. The TASK-014 board/spec inconsistency remains
unrelated. TASK-030 is now active; TASK-031 remains TODO.

### 2026-12-29 TASK-030 started

The first implementation increment routes no-command `hashcode` through the
OpenTUI launcher and forwards `--session`/`--new-session` into the backend.
The 96-test focused Python set, frontend typecheck, and all 155 Vitest tests
pass. A fresh wheel and all 56 dependencies installed offline; installed
version/help and mocked dispatch checks passed outside the checkout. The full
Python suite ran 723 tests with 2 skips and one PyPI socket-access setup error.
The user deferred TASK-030's remaining installed default-entrypoint check.
TASK-030 is BLOCKED, not DONE. TASK-031 is now active because TASK-002,
TASK-026, and TASK-027 are DONE. A native ARM64 renderer workflow was added;
its genuine hosted run is still required.

### 2026-12-29 TASK-031 completion

Native Windows ARM64 renderer smoke passed on `windows-11-vs2026-arm` in
[GitHub Actions run 52553155035, job 162600501193](https://github.com/JawadSher/HashCode/actions/runs/52553155035/job/162600501193),
commit `401cbf3cddbdc437d60d74f5b8b82e586b0686c8` on `main`. The workflow's
architecture, pinned Bun `1.5.0` ARM64 asset/checksum, frozen install, smoke
PASS, and artifact upload gates succeeded. TASK-031 is DONE. Full interactive
Windows ARM64 E2E is not covered by this renderer smoke task. The user then
reported completing TASK-030's installed default-entrypoint check and requested
closure. The earlier full Python suite's PyPI setup error and the unreported
interactive process inventory/exit code remain documented in TASK-030.md.
