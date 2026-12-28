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
is active and remains BLOCKED on environment-dependent installed launch checks.
The bounded downloader and local HTTP integration tests are implemented; see
`tasks/TASK-028.md` for exact network evidence and remaining steps. Do not start
TASK-029, TASK-030, or TASK-031.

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

## Next available task

TASK-028 (Bundle OpenTUI runtime and update packaging/installer for Windows)
is BLOCKED pending genuine Windows Terminal `/exit` verification and lifecycle
handling. The installed wheel launches outside the checkout and the backend
protocol shutdown/ack path exits cleanly, but code inspection found no frontend
handler for `command_result.exit`; transport shutdown also kills the child
immediately after writing its shutdown request. This session cannot control
Windows Terminal: the available PTY is not genuine Terminal input, and the
computer-use skill forbids terminal-app automation. See TASK-028.md for the
manual procedure. Windows ARM64 remains unverified.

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

TASK-028 remains **BLOCKED** on the genuine Windows Terminal manual `/exit`
verification (UI close, terminal restore, actual `$LASTEXITCODE`, process
cleanup) because genuine Windows Terminal interaction is unavailable here.
Windows ARM64 remains unverified. A pre-existing narrow startup input race
(backend emits `hello` before the graph worker registers composer input) is
documented as a remaining limitation. TASK-029, TASK-030, and TASK-031 remain
unstarted. See `tasks/TASK-028.md` for the exact manual procedure.
