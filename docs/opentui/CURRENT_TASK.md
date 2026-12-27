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
is BLOCKED pending automated graceful exit verification for the interactive
installed-wheel UI. The wheel now installs with all 56 dependencies from the
trusted uv cache and launches outside the checkout with backend connection;
the installed backend protocol shutdown/ack path exits cleanly. The UI stayed
interactive under available terminal automation and required test-process
termination. Windows ARM64 remains unverified.
