# OpenTUI Migration Progress Log

Chronological record of completed tasks. Do not record a commit unless one was
actually created and verified.

## TASK-024 — Build session and slash-command UI surfaces

- **Status:** DONE
- **Completion date:** 2026-12-27
- **Commit:** none (uncommitted working-tree changes)
- **Implemented:** Added slash-command discovery/filter/palette/argument
  parsing and command feedback, plus session list/loading/empty/error surfaces
  and explicit two-step delete confirmation. Frontend state now stores session
  lists, command results, session loading/error metadata and handles
  `session_list`, `session_deleted`, and `command_result` events. Backend
  command/session semantics remain Python-owned.
- **Tests executed:**
  - `cd ui; npm run typecheck` -> PASS
  - `cd ui; npm test` -> PASS — 16 test files, 132 tests
  - Existing Bun renderer/shell/composer/conversation/status smokes -> PASS
- **Known limitations:** Transport/client wiring remains TASK-026.
- **Next available task:** TASK-025 — Harden scrolling, resizing, and narrow-terminal behavior.

## TASK-025 — Harden scrolling, resizing, and narrow-terminal behavior

- **Status:** DONE
- **Completion date:** 2026-12-27
- **Commit:** none (uncommitted working-tree changes)
- **Implemented:** Added sticky-bottom native conversation scrolling,
  scroll-follow state/affordance, PageUp/PageDown/Home/End controls, resize-aware
  follow restoration, pure scroll-state helpers, representative 40x12/56x18/
  80x24/120x40 layout tests, compact approval diff bounds, and shell minimum
  fixed-region sizing.
- **Tests executed:**
  - `cd ui; npm run typecheck` -> PASS
  - `cd ui; npm test` -> PASS — 17 test files, 137 tests
  - Existing Bun renderer/shell/composer/conversation/status smokes -> PASS
- **Next available task:** TASK-026 — Wire frontend application to backend
  transport and remove static shell data.

## TASK-026 — Wire frontend application to backend transport and remove static shell data

- **Status:** DONE
- **Completion date:** 2026-12-27
- **Commit:** none (uncommitted working-tree changes)
- **Implemented:** Added `useBackend` and production `main.tsx` transport
  wiring to `TransportClient`, with backend state synchronization, send,
  approval, command, session, cancel, and shutdown action surfaces,
  connection/error/diagnostic handling, and Ctrl+C cancel. Added fake-
  transport action tests.
- **Tests executed:**
  - `cd ui; npm run typecheck` -> PASS
  - `cd ui; npm test` -> PASS — 18 test files, 138 tests
  - `uv run python -m unittest tests.test_backend_bridge -v` -> PASS, 53 tests
- **Known limitations:** Runtime packaging/installer launch location remains TASK-028.
- **Next available task:** TASK-027.

## TASK-027 — Add frontend component and interaction test suite

- **Status:** DONE
- **Completion date:** 2026-12-27
- **Commit:** none (uncommitted working-tree changes)
- **Implemented:** Added `ui/scripts/test-renderer.tsx`, a real native
  in-memory OpenTUI React renderer suite for overview/conversation/tool/error,
  narrow/resize, composer, and approval rendering. Added `bun run test:renderer`.
  Existing focused Vitest suites cover the remaining frontend categories.
- **Tests executed:** `cd ui; npx tsc --noEmit` PASS; `bun x vitest run` PASS
  twice (18 files, 138 tests); `bun run test:renderer` PASS twice. OpenTUI
  test-utils emitted React act warnings, but both runs completed cleanly.
- **Next available task:** TASK-028; not started.

## TASK-028 — Bundle OpenTUI runtime and update packaging/installer for Windows

- **Status:** BLOCKED
- **Date:** 2026-12-27
- **Implemented so far:** Pinned Bun 1.5.0 x64/ARM64 metadata and checksum
  provisioning in `coding_agent/opentui_launcher.py`, staged frontend source
  under `coding_agent/opentui_ui`, added the non-default
  `hashcode-opentui` entrypoint, and documented cache/ARM64 limitations.
- **Tests executed:** `uv build` PASS; wheel contents PASS;
  `test_opentui_packaging` PASS (4); packaging/installer/distribution/opentui
  suites PASS (70); full Python suite exit 0.
- **Additional verification:** packaged frontend cache preparation, locked
  dependency install (63 packages), and renderer smoke PASS using the existing
  pinned Bun 1.5.0 runtime.
- **Blocker:** live GitHub release-asset download probes from urllib and
  PowerShell hung/failed in this environment. The launcher now reports
  bounded download failures; clean bootstrap/installed-wheel launch remains
  unverified. No Windows x64 installed-launch pass or ARM64 renderer claim is
  made.

### TASK-028 lifecycle correction addendum (2026-12-28)

- **Status:** BLOCKED (genuine Windows Terminal manual `/exit` verification
  still unavailable).
- **Implemented:** Bug A: added `AppState.exitRequested` from explicit
  `command_result.exit`, idempotent `createShutdownLifecycle`, and `main.tsx`
  wiring that shuts down the backend before unmounting/destroying the renderer
  and awaiting `renderer.closed`. Bug B: made `TransportClient.shutdown()`
  single-flight with the existing `shutdown` frame, correlation-matched
  `shutdown_ack` wait, bounded child-exit wait, controlled forced fallback,
  already-exited safety, and listener/stream/waiter cleanup. Fixed
  `JsonlReader.read_stream()` to read bounded lines (`readline`) so short
  interactive frames are delivered without waiting for 4096 bytes or EOF.
  Synchronized `src/coding_agent/opentui_ui` with `ui/` and added a packaging
  snapshot/wheel-content guard.
- **Files changed:** `ui/src/state.ts`, `state.test.ts`, `transport.ts`,
  `transport.test.ts`, `hooks/useBackend.ts`, `hooks/useBackend.test.ts`,
  `main.tsx`, new `lifecycle.ts`, `lifecycle.test.ts`,
  `lifecycle.integration.test.ts`, mirrored copies under
  `src/coding_agent/opentui_ui/src/`, `src/coding_agent/backend/transport.py`,
  `tests/test_backend_bridge.py`, `tests/test_opentui_packaging.py`, and
  TASK-028 tracking docs.
- **Tests executed:** frontend `npm run typecheck` PASS; `npm test` PASS (21
  files, 153 tests); Bun renderer/smokes PASS; targeted Python PASS (146
  tests); `test_opentui_packaging` PASS (15 tests including local HTTP/cache
  lock/snapshot/wheel checks); full Python `unittest discover -s tests` PASS
  (707 tests, 2 skipped). `uv build --wheel` PASS and reinstalled into the
  isolated temp venv; source and installed-wheel probes completed single
  `/exit` with correlated `shutdown_ack`, backend exit code 0, one renderer
  teardown, and cleared process/listeners/waiters. One parallel run hit the
  pre-existing deferred-uninstall timing race; clean sequential rerun passed.
- **Remaining blocker/limitations:** genuine Windows Terminal manual `/exit`
  evidence (UI closes, terminal restored, actual exit code, no lingering
  processes) still required; Windows ARM64 renderer unverified; narrow
  backend startup input race remains (wait for settled UI before `/exit`).
  TASK-029/030/031 not started.

## TASK-023 — Build approval interface with correlated decisions and typed deletion confirmation

- **Status:** DONE
- **Completion date:** 2026-12-27
- **Commit:** none (uncommitted working-tree changes)
- **Implemented:** Added an approval region to the OpenTUI app shell and integrated
  pending/resolved approval requests with the existing state model. Added
  approval panel rendering for prompt/details/target/reason/bounded
  preview/diff/risk/choices plus typed deletion challenges. The default choice
  is reject; session approval is shown only when advertised; deletion callbacks
  are emitted only after exact UI challenge validation; Python remains
  authoritative. Added pure keyboard/key, challenge, callback payload,
  component-view, and state correlation tests.
- **Files changed/created:**
  - `ui/src/components/Approval/ApprovalPanel.tsx`,
    `approval-utils.ts`, `Approval.test.tsx`, `index.ts`
  - `ui/src/components/index.ts`
  - `ui/src/app/App.tsx`, `ui/src/app/AppShell.tsx`
  - `ui/src/state.ts`, `ui/src/state.test.ts`
  - TASK-023 and task-management records
- **Tests executed:**
  - `cd ui; npm run typecheck` -> PASS
  - `cd ui; npm test` -> PASS — 14 test files, 125 tests
  - Existing Bun smokes (`smoke`, `smoke:shell`, `smoke:composer`,
    `smoke:conversation`, `smoke:status`) -> PASS
- **Known limitations:** This task is transport-independent; injected callback
  transport wiring remains TASK-026. No default CLI switch or backend
  integration is included.
- **Next available task:** TASK-024 — Build session and slash-command UI surfaces
  (gated and requires explicit authorization).

## Session start — 2026-12-24

- Read `UI_UPGRADE.md` and `docs/opentui-migration-assessment.md`.
- Inspected repository working tree: branch `main`, HEAD `a8b8ea6`, only
  untracked file `UI_UPGRADE.md` (preserved; not modified).
- Established the persistent task-management structure under `docs/opentui/`.
- Started TASK-001 (audit only) under the initial-session instruction in
  `UI_UPGRADE.md` section 17. TASK-002 remains TODO.

## TASK-001 — Audit UI coupling, architecture, and runtime baseline

- **Status:** DONE
- **Completion date:** 2026-12-24
- **Commit:** none (uncommitted working-tree changes)
- **Implemented:** Verified repository state and direct Rich/prompt_toolkit
  coupling across graph nodes, permissions/approval, CLI, UI modules, runtime
  boundaries, and LLM streaming; documented existing OpenTUI 0.9.19 frontend
  state, protocol/reducer gaps, runtime engine requirements, and backend
  integration constraints in `docs/opentui/AUDIT.md`; created the persistent
  task-management structure and 30-task roadmap with dependencies.
- **Files changed/created:**
  - `docs/opentui/AUDIT.md` (new)
  - `docs/opentui/README.md`, `IMPLEMENTATION_PLAN.md`, `TASK_BOARD.md`,
    `CURRENT_TASK.md`, `PROGRESS_LOG.md`, `ARCHITECTURE.md` (new)
  - `docs/opentui/tasks/TASK-001.md` through `TASK-030.md` (new)
- **Tests executed:**
  - `cd ui; npx tsc --noEmit` -> pass (exit 0)
  - `cd ui; npx vitest run` -> 1 file, 3 tests passed
  - `uv run python -m unittest discover -s tests` -> Ran 527 tests in 100.315s,
    OK (skipped=2)
  - Runtime/package inspection -> Node v20.19.6, npm 11.21.3, no `bun`, uv
    0.13.7, Python 3.14.6; `@opentui/core` 0.9.19 engines bun `>=1.3.14`,
    node `>=26.4.0`; optional `win32-x64` and `win32-arm64` native packages.
- **Architecture decisions:** Python remains the sole owner of agent/runtime/
  security/session/undo behavior; frontend owns rendering/input/layout/theme;
  communication uses a versioned JSONL child-process bridge on private
  stdin/stdout; legacy Rich/prompt_toolkit stays through adapters until the
  frontend/bridge/packaging pass; `events.jsonl` remains an independent audit
  log.
- **Known limitations:** no supported OpenTUI runtime installed locally, so
  renderer startup is unverified; Windows ARM64 validation and runtime
  packaging remain open tasks (TASK-002, TASK-028, TASK-029).
- **Next available task:** TASK-002 — Establish supported OpenTUI runtime
  toolchain and renderer smoke test.

## TASK-002 — Establish supported OpenTUI runtime toolchain and renderer smoke test

- **Status:** DONE
- **Completion date:** 2026-12-24
- **Commit:** none (uncommitted working-tree changes)
- **Implemented:** Inspected installed `@opentui/core` 0.9.19 testing exports
  (`createTestRenderer`, `TestRendererSetup`) and `@opentui/react/test-utils`
  (`testRender`); added pinned Bun 1.5.0 Windows x64/ARM64 bootstrap script
  `ui/scripts/ensure-bun.ps1` with release SHA256 verification and per-user
  install; added headless in-memory OpenTUI renderer smoke check
  `ui/scripts/smoke-renderer.tsx` and `bun run smoke` script; extended
  `ui/tsconfig.json` to typecheck scripts; updated runtime facts in AUDIT and
  ARCHITECTURE.
- **Files changed/created:**
  - `ui/scripts/ensure-bun.ps1` (new)
  - `ui/scripts/smoke-renderer.tsx` (new)
  - `ui/package.json` (added `smoke` script)
  - `ui/tsconfig.json` (included `scripts/`)
  - `docs/opentui/AUDIT.md`, `docs/opentui/ARCHITECTURE.md`,
    `docs/opentui/tasks/TASK-002.md`, `docs/opentui/TASK_BOARD.md`,
    `docs/opentui/CURRENT_TASK.md`, `docs/opentui/PROGRESS_LOG.md`
- **Tests executed:**
  - `ui\scripts\ensure-bun.ps1` -> returned
    `C:\Users\jawad\AppData\Local\hashcode-dev-tools\bun-1.5.0\bun.exe`
  - `bun --version` -> `1.5.0` (satisfies `@opentui/core` 0.9.19
    `engines.bun >=1.3.14`; downloaded zip 81,664,439 bytes, SHA256 matched
    release `SHASUMS256.txt`)
  - `cd ui; bun run smoke` -> `OpenTUI renderer smoke PASS`; captured frame
    contained `HashCode OpenTUI renderer smoke` and `ready`; exit 0
  - `cd ui; npx tsc --noEmit` -> exit 0, no diagnostics
  - `cd ui; npx vitest run` -> 1 file passed, 3 tests passed (Vitest 4.1.12)
  - Python tests not re-run (no Python files changed; TASK-001 baseline 527
    tests OK, skipped=2)
- **Architecture decisions:** Use pinned Bun 1.5.0 as supported local dev/test
  runtime rather than relying on the unsupported Node 20; smoke check uses the
  official `@opentui/react/test-utils` in-memory native test renderer, so no
  host TTY takeover. Runtime provisioning stays per-user for development;
  wheel/installer bundling and default CLI switch remain gated later tasks.
- **Known limitations:** Windows ARM64 native renderer execution is still
  unverified on this x64 host (bootstrap defines ARM64 asset; Bun 1.5.0 meets
  the >=1.4 ARM64 recommendation). Runtime packaging into the installed Python
  distribution remains TASK-028; installed Windows Terminal E2E remains
  TASK-029; default `hashcode` CLI unchanged (TASK-030).
- **Next available task:** TASK-003 — Harden JSONL protocol schema,
  validation, correlation IDs, and framing tests.

## Planning update — 2026-12-24

- User directed that TASK-028, TASK-029, and TASK-030 must not start early,
  that a separate future task be created for genuine Windows ARM64 CI
  verification, and that ARM64 support not be claimed until the renderer smoke
  test actually passes on a genuine Windows ARM64 runner.
- Added future task `docs/opentui/tasks/TASK-031.md` (dependencies TASK-002,
  TASK-026, TASK-027; status TODO), added it to `IMPLEMENTATION_PLAN.md`,
  `TASK_BOARD.md`, and cross-referenced it from TASK-028/TASK-029/TASK-030.
- TASK-003 remains TODO and no task is IN_PROGRESS; TASK-003 requires explicit
  user authorization before starting.

## TASK-003 — Harden JSONL protocol schema, validation, correlation IDs, and framing tests

- **Status:** DONE
- **Completion date:** 2026-12-24
- **Commit:** none (uncommitted working-tree changes)
- **Implemented:** Replaced `ui/src/protocol.ts` minimal contract with protocol
  version 1 envelope `{version, sequence, messageId, correlationId?, payload}`,
  complete backend event and frontend command discriminated unions, strict
  runtime validators (`validateBackendEvent`, `validateFrontendCommand`,
  `validatePayload`, `validateSequence`, `validateEnvelope`,
  `parseProtocolLine`, `decodeLine`, direction-specific decoders), framing
  encoders (`encodeLine`, `encodeBackendEvent`, `encodeFrontendCommand` with
  `ProtocolValidationError`), and documented correlation rules. Documented the
  contract in `ui/src/protocol.ts` and `docs/opentui/ARCHITECTURE.md`. Kept
  `ui/src/state.ts` unchanged and compile-compatible.
- **Files changed/created:**
  - `ui/src/protocol.ts`
  - `ui/src/protocol.test.ts` (new, 14 tests)
  - `docs/opentui/ARCHITECTURE.md`
  - `docs/opentui/tasks/TASK-003.md`, `docs/opentui/TASK_BOARD.md`,
    `docs/opentui/CURRENT_TASK.md`, `docs/opentui/PROGRESS_LOG.md`
- **Tests executed:**
  - `cd ui; npx tsc --noEmit` -> exit 0, no diagnostics
  - `cd ui; npx vitest run` -> 2 files passed, 17 tests passed (14 protocol +
    3 existing reducer tests), Vitest 4.1.12, exit 0
  - No Python tests run (no Python files changed)
- **Architecture decisions:** Envelope carries stable `messageId` and optional
  `correlationId`; `approval_response` and backend response events
  (`command_result`, `session_list`, `session_deleted`, `shutdown_ack`) require
  non-empty correlation ids. Sequences are non-negative safe integers;
  `validateEnvelope`/`validateSequence` accept `lastSequence` for strict
  monotonic checks while reducer retains its own ordering guard. Encoding
  validates before writing and emits one newline-terminated JSON object with
  CR/LF escaped in string fields. Schema remains independent of `events.jsonl`.
- **Known limitations / follow-ups:** `state.ts` reducer still handles only the
  minimal subset (TASK-017 expands it). Python protocol mirror is TASK-010;
  frontend transport client is TASK-016. TASK-028/029/030 remain TODO with
  unmet dependencies; TASK-031 tracks genuine ARM64 CI verification and no
  ARM64 support is claimed.
- **Next available task:** TASK-004 — Add Python presentation interface and
  legacy Rich adapter.

## TASK-004 — Add Python presentation interface and legacy Rich adapter

- **Status:** DONE
- **Completion date:** 2026-12-24
- **Commit:** none (uncommitted working-tree changes)
- **Implemented:** Added `src/coding_agent/presentation/`:
  `base.py` defines the UI-agnostic `Presentation` protocol (render header/
  user message/response/markdown/error, status, verification/task summary/
  final report, tool activity, command palette, approval rendering, command
  output, `StreamingDisplay` streaming protocol, and blocking
  `request_input`/`request_approval` hooks), `ToolActivityEntry`/
  `CommandPaletteEntry` TypedDicts, and a `ContextVar`-based accessor with
  legacy default factory. `legacy.py` provides `LegacyRichPresentation`,
  which delegates every method to the existing `coding_agent.ui` functions
  (lazily imported) and mirrors `_chat_with_events` streaming (Rich
  Live+Spinner visible path, activity-spinner fallback that drops chunks).
  `__init__.py` re-exports the interface only and exposes the adapter
  lazily via `__getattr__`. Ownership boundaries and thread-safety
  expectations are documented in `base.py`. No graph/runtime/CLI/approval
  code changed; approval decisions remain in `ApprovalManager`.
- **Files changed/created:**
  - `src/coding_agent/presentation/__init__.py`, `base.py`, `legacy.py` (new)
  - `tests/test_presentation.py` (new, 18 tests: AST interface-purity,
    fresh-interpreter purity, lazy adapter export, context accessor
    isolation, delegation-equality for all render/status paths, streaming
    fallback, `request_input` patch, approval approve/reject via injected
    `input_fn`, fake-presenter protocol compliance)
  - `docs/opentui/tasks/TASK-004.md`, `docs/opentui/TASK_BOARD.md`,
    `docs/opentui/CURRENT_TASK.md`, `docs/opentui/PROGRESS_LOG.md`,
    `docs/opentui/ARCHITECTURE.md`
- **Tests executed:**
  - `uv run python -m unittest tests.test_presentation -v` -> Ran 18 tests,
    OK, exit 0
  - `uv run python -m unittest tests.test_ui tests.test_permissions
    tests.test_permission_engine` -> Ran 55 tests, OK, exit 0
  - `uv run python -m unittest discover -s tests` -> Ran 545 tests in
    109.404s, OK (skipped=2), exit 0 (baseline 527; +18 new, no regressions)
- **Architecture decisions:** Interface and adapter live in separate modules
  so the interface stays free of Rich/prompt_toolkit (the parent
  `coding_agent/__init__` still eagerly builds the graph, so runtime purity
  is enforced by loading `base.py` directly in a fresh interpreter).
  Presenters resolve per execution context via a ContextVar: worker threads
  do not inherit another thread's presenter, matching the future JSONL
  bridge's worker-thread model. The legacy adapter is pure delegation — no
  business logic duplicated; `request_approval` forwards to
  `ApprovalManager` and `request_input` to `ui.prompts.prompt_input`.
- **Known limitations / follow-ups:** Callers still use `coding_agent.ui`
  directly; routing is TASK-005 (rendering/streaming), TASK-006
  (input/approvals), TASK-007 (commands), TASK-008 (runtime lifecycle
  events). Visible-path `StreamingDisplay.append` is only covered via the
  non-terminal fallback until TASK-005/TASK-012 wiring. TASK-028/029/030
  remain TODO with unmet dependencies; TASK-031 tracks genuine ARM64 CI
  verification and no ARM64 support is claimed.
- **Next available task:** TASK-005 — Route graph rendering and visible
  streaming display through presentation (TASK-008 and TASK-009 are also
  dependency-eligible after TASK-004).

## TASK-005 — Route graph rendering and visible streaming display through presentation

- **Status:** DONE
- **Completion date:** 2026-12-25
- **Commit:** none (uncommitted working-tree changes)
- **Implemented:** Replaced direct Rich/UI rendering and streaming output in
  `src/coding_agent/graph/nodes.py` with `get_presenter()` calls for migrated
  paths: `status` wrapper (preserving the `nodes.status` patch target),
  `user_input` prompt positioning/command outputs/help/theme/mode/thinking/
  clear/activity reset/conversation frame/user message, `agent_loop`
  transient activity and tool-activity summary, `_chat_with_events`
  streaming via `StreamingDisplay`, proposal/approval-stage lines
  (`render_section`, `render_markdown`, `render_marked_line`,
  `command_output`), deletion preview failures, `validate_changes`
  verification/test/lint/diff lines, undo listings/results/confirmation
  output, `prepare_next_task` heading, and `final_report` response/error/task
  summary. Business decisions, permissions, validation, state transitions,
  prompt input hooks, command parsing, and event payloads are unchanged.
  `_chat_with_events` now always routes `llm.stream_chat(..., on_content=...)`
  visible chunks to `display.append` (and updates non-visible activity) with
  no inline Rich `Live`/`Spinner`; fallback uses `llm.chat(...)` inside a
  streaming context.
- **Presentation/CLI changes:** Extended Rich-free `Presentation` interface
  with `render_section`, `render_marked_line`, `activity`, `reset_activity`,
  `toggle_tool_activity`, and `apply_theme`; implemented them in
  `LegacyRichPresentation` as lazy delegation to existing `ui` helpers.
  `_LegacyStreamingDisplay` preserves visible-terminal Rich Live+Spinner
  output, visible non-terminal no-display chunk-drop behavior, and
  non-visible activity fallback. Migrated `_run_interactive_agent` header and
  session persistence/resume informational/error notices through the
  presenter; CLI flags and distribution commands unchanged.
- **Files changed/created:**
  - `src/coding_agent/graph/nodes.py`
  - `src/coding_agent/cli.py`
  - `src/coding_agent/presentation/base.py`, `legacy.py`
  - `tests/test_presentation.py`
  - `docs/opentui/tasks/TASK-005.md`, `docs/opentui/TASK_BOARD.md`,
    `docs/opentui/CURRENT_TASK.md`, `docs/opentui/PROGRESS_LOG.md`,
    `docs/opentui/ARCHITECTURE.md`
- **Tests executed:**
  - `uv run python -m unittest tests.test_presentation -v` -> Ran 32 tests in
    0.250s, OK, exit 0
  - `uv run python -m unittest tests.test_presentation tests.test_ui
    tests.test_llm_output tests.test_conversation_routing
    tests.test_workflow_outcomes tests.test_cli_loop
    tests.test_persistent_sessions tests.test_undo_command
    tests.test_task_state_reset tests.test_architecture tests.test_agent_loop`
    -> Ran 157 tests in 22.418s, OK, exit 0
  - `uv run python -m unittest discover -s tests` -> Ran 559 tests in 149.673s,
    OK (skipped=2), exit 0 (baseline 545; +14 new tests, no regressions)
- **Architecture decisions:** Graph nodes and the interactive CLI chrome now
  depend on `coding_agent.presentation.get_presenter()` rather than Rich/UI
  render helpers. `presentation/base.py` stays Rich-free and is the only
  interface callers use; `presentation/legacy.py` remains the sole lazy Rich/
  prompt_toolkit adapter and only delegates. Prompt/approval request hooks
  remain unchanged pending TASK-006; command parsing remains inline pending
  TASK-007; runtime tool lifecycle events remain pending TASK-008.
- **Known limitations / follow-ups:** Request hooks (`prompt_input`,
  `ApprovalManager` confirmations) still call `coding_agent.ui` directly
  (TASK-006); command extraction (TASK-007), runtime lifecycle events
  (TASK-008), session service extraction (TASK-009), JSONL bridge/frontend
  (TASK-010+) remain future work. TASK-028/029/030 remain TODO with unmet
  dependencies; genuine Windows ARM64 renderer verification is tracked by
  TASK-031 and no ARM64 support is claimed.
- **Next available task:** TASK-006 — Route interactive input, approvals, and
  confirmations through a request broker (TASK-008 and TASK-009 are also
  dependency-eligible after TASK-004).

## TASK-006 — Route interactive input, approvals, and confirmations through a request broker

- **Status:** DONE
- **Completion date:** 2026-12-25
- **Commit:** none (uncommitted working-tree changes)
- **Implemented:** Added typed input/approval request and result dataclasses
  with unique stable `request_id`s in `presentation/requests.py`
  (`ComposerInputRequest`/`Result`, `RunApprovalRequest`/`Result`,
  `OperationApprovalRequest`/`Result`, `DeletionConfirmationRequest`/`Result`,
  `UndoConfirmationRequest`/`Result`) and a thread-safe `RequestBroker` in
  `presentation/broker.py` (register/resolve/cancel/cancel_all/close/wait,
  resolve-before-wait, cancel/close wakeups, timeout and closed-broker errors).
  Extended the Rich-free `Presentation` protocol and `LegacyRichPresentation`
  with `request_composer_input`, `request_run_approval`,
  `request_operation_approval`, `request_deletion_confirmation`, and
  `request_undo_confirmation`. `ApprovalManager.prompt` routes through the
  active presenter when no `input_fn` is injected, preserving exact prompt
  text, `yes`/`always`/session parsing, `allow_session_approval`, rejection
  reasons, preview-authoritative deletion stages (`DELETE` for folders, exact
  `DELETE <project name>` for projects, yes/no for files), EOF/cancel denial,
  and the injected-`input_fn` path. `nodes.user_input` composer input/run
  approval and `nodes._undo_session_changes` confirmation use typed presenter
  requests while preserving the module-level `nodes.prompt_input` patch seam
  and `builtins.input` fallback. Legacy adapter still delegates to
  `prompt_input`, `render_approval`, and `pause_activities`; counts
  `EOFError` as `eof=True`. No approval path auto-approves.
- **Files changed/created:**
  - `src/coding_agent/presentation/requests.py`, `broker.py` (new)
  - `src/coding_agent/presentation/base.py`, `legacy.py`, `__init__.py`
  - `src/coding_agent/permissions/approval.py`
  - `src/coding_agent/graph/nodes.py`
  - `tests/test_presentation.py`
  - `docs/opentui/tasks/TASK-006.md`, `docs/opentui/TASK_BOARD.md`,
    `docs/opentui/CURRENT_TASK.md`, `docs/opentui/PROGRESS_LOG.md`,
    `docs/opentui/ARCHITECTURE.md`
- **Tests executed:**
  - `uv run python -m unittest tests.test_presentation -v` -> Ran 52 tests, OK,
    exit 0 (20 new broker/typed-request/worker-thread tests)
  - `uv run python -m unittest tests.test_presentation tests.test_permissions
    tests.test_permission_engine tests.test_undo_command
    tests.test_delete_path tests.test_conversation_routing
    tests.test_llm_output tests.test_persistent_sessions
    tests.test_task_state_reset tests.test_workflow_outcomes tests.test_ui
    tests.test_cli_loop tests.test_agent_modes tests.test_observability
    tests.test_validation_loop tests.test_verification` -> Ran 284 tests in
    26.157s, OK, exit 0
  - `uv run python -m unittest discover -s tests` -> Ran 579 tests in 134.622s,
    OK (skipped=2), exit 0 (baseline 559; +20 new tests, no regressions)
- **Architecture decisions:** Typed request/result contracts live in
  `presentation/requests.py` (Rich-free, frozen dataclasses with stable IDs,
  preview/wrapped `ApprovalRequest` properties, structured `choice` plus raw
  `answer`/flags). `RequestBroker` is transport-neutral and thread-safe for the
  future JSONL bridge; no JSONL emission or child-process waiting was added
  (TASK-010+). Python retains all business rules and parsing; presenters only
  collect raw answers. Legacy adapter remains the sole lazy Rich/prompt_toolkit
  boundary and still pauses activities for live approvals/deletions.
- **Known limitations / follow-ups:** JSONL message emission/correlation and
  child-process waiting remain TASK-010+; slash commands remain inline pending
  TASK-007; runtime tool lifecycle events remain TASK-008; session operations
  extraction remains TASK-009; TASK-028/029/030 remain TODO with unmet
  dependencies; genuine Windows ARM64 renderer verification is tracked by
  TASK-031 and no ARM64 support is claimed.
- **Next available task:** TASK-007 — Extract slash command execution service
  preserving existing commands (TASK-008, TASK-009, and TASK-010 are also
  dependency-eligible now that TASK-004/005/006 are DONE).

## TASK-007 - Extract slash command execution service preserving existing commands

- **Status:** DONE
- **Completion date:** 2026-12-25
- **Commit:** none (uncommitted working-tree changes)
- **Implemented:** Added `src/coding_agent/runtime/commands.py` as the single
  owner of slash-command metadata, parsing, help text, and dispatch
  (`COMMANDS`, `Command`, `parse_command`, `command_help`, `CommandService`,
  `execute_command`, `undo_session_changes`, confirmation helpers). Added
  structured `CommandOutput`/`CommandEvent`/`CommandResult` outcomes
  (`handled`, `command`, `argument`, `should_exit`/`should_continue`, outputs,
  events, theme, mode, cleared, activity_enabled, undo_status). Preserved
  every command (`/help`, `/theme`, `/mode`, `/thinking`, `/activity`,
  `/tools`, `/status`, `/undo`, `/clear`, `/exit` plus `quit`/`q` and bare
  aliases), exact messages/styles, invalid theme/mode handling, theme
  selection persistence through `ThemeManager.select` + presenter theme
  application, prompt mode updates through `set_mode`, activity toggling via
  the presenter, clear via `presenter.clear()`, and `/undo` through the typed
  `request_undo_confirmation` hook plus existing `ChangeJournal.rollback`,
  `state.change_summary`, and `rollback_cancelled`/`rollback` audit events
  with `source="slash_command"`. No Rich/terminal/JSONL access in the service.
- **Node/UI refactor:** `nodes.user_input` now builds a `CommandService` using
  the active presenter and existing module seams (`theme_manager`, `THEMES`,
  `set_mode`, `emit_event`, `_undo_confirmation_answer`) and delegates each
  non-blank input line; EOF, blank-line skipping, normal-request fallthrough
  into run setup, exit returns, and no `reset_events` on command-only input
  are unchanged. Kept `nodes._undo_session_changes` and
  `nodes._undo_confirmation_answer` compatibility seams; removed the inline
  command block and duplicate undo rendering helpers from `nodes.py`.
  `ui/prompts.py` now reuses command metadata/parser/help from
  `runtime.commands` while keeping prompt_toolkit completion, prompt mode
  override globals, and its existing re-exports intact.
- **Files changed/created:**
  - `src/coding_agent/runtime/commands.py` (new)
  - `tests/test_commands.py` (new)
  - `src/coding_agent/graph/nodes.py`
  - `src/coding_agent/ui/prompts.py`
  - `src/coding_agent/presentation/base.py` (ownership docstring only)
  - `docs/opentui/tasks/TASK-007.md`, `docs/opentui/TASK_BOARD.md`,
    `docs/opentui/CURRENT_TASK.md`, `docs/opentui/PROGRESS_LOG.md`,
    `docs/opentui/ARCHITECTURE.md`
- **Tests executed:**
  - `uv run python -m unittest tests.test_commands -v` -> 15 tests, OK
    (includes fake presenter integration through `nodes.user_input` and a
    real `RequestBroker` worker-thread `/undo` confirmation).
  - `uv run python -m unittest tests.test_ui tests.test_undo_command
    tests.test_presentation tests.test_agent_modes tests.test_cli_loop
    tests.test_conversation_routing tests.test_commands
    tests.test_task_state_reset tests.test_workflow_outcomes
    tests.test_permission_engine tests.test_permissions` -> Ran 216 tests in
    19.109s, OK, exit 0.
  - `uv run python -m unittest discover -s tests` -> Ran 594 tests in 124.337s,
    OK (skipped=2), exit 0 (baseline 579; +15 new tests, no regressions).
- **Architecture decisions:** Slash-command semantics now live in
  `runtime/commands.py`, shared by legacy and future backend presenters; all
  visible output and side effects go through `Presentation` (including typed
  undo confirmation), and structured results let a backend adapter observe
  outputs/theme/mode/clear/exit/undo/activity without terminal access.
  Python still owns command validation, state transitions, theme persistence,
  prompt mode overrides, and `ChangeJournal` undo. `ui/prompts.py` only keeps
  prompt/completion/theme-prompt UI and reuses the service's command
  definitions.
- **Known limitations / follow-ups:** JSONL transport/correlation and backend
  command event emission remain TASK-010/TASK-011; runtime tool lifecycle
  events remain TASK-008; session operations extraction remains TASK-009;
  TASK-028/029/030 remain TODO with unmet dependencies; genuine Windows ARM64
  verification is tracked by TASK-031 and no ARM64 support is claimed.
- **Next available task:** None until explicit user authorization; TASK-008,
  TASK-009, and TASK-010 are dependency-eligible after TASK-004/005/006/007.

## TASK-008: Emit tool lifecycle and agent status events at runtime boundaries

- **Status:** DONE (2026-12-25). No commit; changes remain in the working tree.
- **What changed:**
  - New `src/coding_agent/runtime/lifecycle.py`: canonical agent-status and
    tool-outcome constants mirroring `ui/src/protocol.ts` (`AgentStatus`,
    `ToolOutcome`), `resolve_presenter` (explicit or context presenter, never
    raises), `summarize_tool_call` (humanized tool name + bounded 120-char
    target from path/working_directory/command; never file contents, command
    output, or private reasoning), `outcome_from_envelope`, and failure-proof
    `emit_tool_start`/`emit_tool_update`/`emit_tool_end`/`emit_agent_status`
    helpers that no-op when a presenter lacks the hooks.
  - `presentation/base.py`: `Presentation` protocol gained `tool_start`,
    `tool_update`, `tool_end` (kw-only summary/target/outcome/success/
    duration_ms), and `set_agent_status`.
  - `presentation/legacy.py`: legacy lifecycle methods update the active
    spinner label/detail in place via new `ui.activity.update_live_activity`
    (spinner and drawer behavior unchanged, no new printed output);
    `set_agent_status` is a silent no-op.
  - `runtime/tool_executor.py`: `execute_tool_call` became a lifecycle wrapper
    around the renamed, otherwise unchanged `_execute_tool_call_core`; emits
    start before validation and end (success/failure/denied/blocked, or
    cancelled on KeyboardInterrupt) after the envelope returns. The ASK branch
    emits `tool_update("approval required")` and `set_agent_status("approval")`
    before the human decision. `execute_tool_calls`/`_execute_read_segment`
    accept a presenter and pass it into parallel worker futures (worker threads
    do not inherit the ContextVar presenter, so it is resolved once in the
    calling thread and shared explicitly; per-call start->end ordering stays
    consistent).
  - `runtime/agent_loop.py`: resolves the presenter once per run; emits
    `thinking` before each LLM call, `tool` before each batch, `responding` on
    the no-tool final reply, and one terminal status per outcome through the
    `_result` funnel (complete/max_steps/doom_loop/blocked/needs_input/
    incomplete -> idle, llm_error/invalid_response -> error, cancelled ->
    cancelled).
  - Audit logging untouched: lifecycle emission never calls `emit_event`;
    `events.jsonl` is neither read nor serialized for UI events; post-loop
    `tool_activity` rendering unchanged.
- **Files changed/created:**
  - `src/coding_agent/runtime/lifecycle.py` (new)
  - `src/coding_agent/runtime/tool_executor.py`
  - `src/coding_agent/runtime/agent_loop.py`
  - `src/coding_agent/presentation/base.py`
  - `src/coding_agent/presentation/legacy.py`
  - `src/coding_agent/ui/activity.py`
  - `tests/test_lifecycle.py` (new, 16 tests)
  - `tests/test_presentation.py`, `tests/test_commands.py` (fake presenters
    implement the new protocol methods)
  - `docs/opentui/tasks/TASK-008.md`, `docs/opentui/TASK_BOARD.md`,
    `docs/opentui/CURRENT_TASK.md`, `docs/opentui/PROGRESS_LOG.md`,
    `docs/opentui/ARCHITECTURE.md`
- **Tests executed:**
  - `uv run python -m unittest tests.test_lifecycle` -> 16 tests, OK.
  - `uv run python -m unittest tests.test_runtime tests.test_agent_loop
    tests.test_presentation tests.test_commands tests.test_ui
    tests.test_architecture tests.test_permission_engine
    tests.test_permissions` -> 194 tests, OK.
  - `uv run python -m unittest discover -s tests` -> Ran 610 tests in
    140.139s, OK (skipped=2) (baseline 594; +16 new tests, no regressions).
- **Architecture decisions:** The runtime owns when observable events happen
  (validation/permission/execution boundaries and loop stages); the
  presentation layer owns how they are shown. Status/outcome values mirror
  `protocol.ts` enums so a JSONL adapter can forward them verbatim. Emission
  is strictly additive and best-effort: presenter failures never break tool
  execution, and the legacy adapter reproduces current spinner/drawer
  behavior with no new output. Parallel segments share the calling thread's
  presenter explicitly because `ThreadPoolExecutor` workers do not inherit the
  ContextVar presenter.
- **Known limitations / follow-ups:** Repeated/blocked calls filtered by the
  loop's repetition guard emit no lifecycle events (still visible in the
  post-loop drawer); `tool_update` currently fires only at the observable
  approval-required stage. JSONL transport/correlation and backend protocol
  event emission remain TASK-010/011; frontend tool/status components remain
  TASK-022; session operations extraction remains TASK-009; TASK-028/029/030
  remain TODO with unmet dependencies; genuine Windows ARM64 verification is
  tracked by TASK-031 and no ARM64 support is claimed.
- **Next available task:** None until explicit user authorization; TASK-009,
  TASK-010, and TASK-011 are dependency-eligible after TASK-008.

## TASK-009 — Extract session operations service shared by CLI and backend bridge

- **Status:** DONE
- **Completion date:** 2026-12-26
- **Commit:** none (uncommitted working-tree changes)
- **Implemented:**
  - `src/coding_agent/session_service.py` (new) now owns persistent-session
    operations: `normalize_session_id` (unchanged regex/message),
    `new_session_id`, `list_sessions`/`has_session`/`delete_session`
    (`SessionSummary` results, absent store -> empty/False, storage errors
    wrapped as user-facing `SessionStoreError`), `prepare_session` (resolves
    persistence from `persist_sessions`/explicit `session_id`/`new_session`,
    assigns the thread ID, opens the saver and rebuilds the graph through
    `graph_factory`, reports `existing_session`; store path may be a path or a
    zero-arg callable resolved lazily only for persistent runs),
    `session_snapshot` (next nodes + checkpoint values for resume), and
    `task_state_with_session_fields` (carries session-scoped checkpoint
    fields, excluding `pending_tasks`, copying list values).
  - `cli.py` delegates `_list_sessions`, `_delete_session`, and
    `_run_interactive_agent` session setup/snapshot/carry to the service while
    preserving identical messages, return codes, parser flags, and test seams
    (`cli.session_checkpoint_path`, `cli.build_checkpoint_saver`,
    `cli.build_graph`, `cli.PERSIST_SESSIONS`, `cli.emit_event`, `cli.uuid`
    patching, and the `_normalize_session_id`/`_task_state_with_session_fields`
    import wrappers). Checkpoint schema, SQLite saver, and persistence defaults
    are unchanged.
- **Files changed/created:**
  - `src/coding_agent/session_service.py` (new)
  - `src/coding_agent/cli.py`
  - `tests/test_session_service.py` (new, 17 tests)
  - `docs/opentui/tasks/TASK-009.md`, `docs/opentui/TASK_BOARD.md`,
    `docs/opentui/CURRENT_TASK.md`, `docs/opentui/PROGRESS_LOG.md`,
    `docs/opentui/ARCHITECTURE.md`
- **Tests executed:**
  - `uv run python -m unittest tests.test_session_service` -> 17 tests, OK.
  - `uv run python -m unittest tests.test_persistent_sessions
    tests.test_presentation tests.test_cli_loop tests.test_architecture` -> 76
    tests, OK.
  - `uv run python -m unittest discover -s tests` -> Ran 627 tests in
    151.990s, OK (skipped=2) (baseline 610; +17 new tests, no regressions).
- **Architecture decisions:** Session storage/validation/persistence resolution
  belongs to Python in one service shared by the CLI and the future backend
  bridge; presentation (printing, exit codes, presenter notices) stays in the
  CLI. Storage/graph/saver factories and store-path resolution are injectable
  so the service is testable without starting the interactive CLI and
  non-persistent runs never touch the store location. Existing SQLite
  checkpointing, audit events, and CLI behavior are unchanged.
- **Known limitations / follow-ups:** Protocol events/commands for sessions
  remain TASK-014; frontend session UI remains TASK-024. `SessionSummary` is
  intentionally minimal (session ID only) until protocol integration needs
  richer metadata. TASK-028/029/030 remain TODO with unmet dependencies;
  genuine Windows ARM64 verification is tracked by TASK-031 and no ARM64
  support is claimed.
- **Next available task:** None until explicit user authorization; TASK-010
  is dependency-eligible after TASK-009 (TASK-011 additionally depends on
  TASK-010).

## TASK-010 — Implement Python JSONL bridge transport and request correlation

- **Status:** DONE
- **Completion date:** 2026-12-26
- **Commit:** none (uncommitted working-tree changes)
- **Implemented:**
  - Added `src/coding_agent/backend/` (import-side-effect free, no Rich/
    prompt_toolkit/LangGraph imports, never touches `events.jsonl`):
    - `protocol.py` mirrors `ui/src/protocol.ts` version 1 schema and
      validation in Python (envelope/sequence/event/command/payload
      validators with strict required/optional field, enum, choices,
      direction, correlation, and command-name rules; `ValidationResult` and
      `ProtocolValidationError`; parse/decode helpers never raise on malformed
      JSON, deep nesting, non-JSON constants, invalid envelopes, wrong
      direction, or invalid payloads; `encode_*` validates and serializes one
      compact newline-terminated JSON line with CR/LF escaped, deterministic
      fallback message IDs, and wrapped serialization errors).
    - `transport.py` adds `JsonlWriter` (injectable stream, lock-serialized
      atomic complete-line writes/flush, monotonic sequence numbers, message
      and correlation IDs, validation failures leave the sequence unchanged,
      stream failures wrap as `TransportWriteError`, sequence advances once a
      line reached the stream) and `JsonlReader` (arbitrary text/bytes chunks
      with incremental UTF-8 decoding, blank-line skipping, malformed/invalid/
      unknown/wrong-direction/sequence-regressing/oversized line skipping with
      diagnostics and overflow recovery, EOF flush of a final unterminated
      line, post-EOF data ignored, `read_stream`). Diagnostics helpers write
      to stderr; `default_protocol_stream` lazily returns process stdout and
      `isolated_process_stdout` redirects stray stdout to diagnostics while
      yielding the dedicated protocol stream.
    - `registry.py` adds `BridgeRequestRegistry` over `RequestBroker` with
      request kinds, aliases (resolve before or during wait), metadata
      snapshots, oldest-kind resolution, per-request cancel/discard, timeouts
      leaving entries for a late reply, `cancel_all`, and `close`/`shutdown`
      which cancel pending waits, reject new registrations, and clear
      registry bookkeeping.
    - `presentation.py` adds `JsonlPresentation`, a `Presentation` skeleton
      emitting validated protocol events for conversation/error/status/theme/
      final report/tool lifecycle/agent status and lazy streamed assistant
      output. Approval/confirmation hooks register before emitting
      `approval_required` with `messageId = request_id`, enforce offered
      choices, carry deletion challenges, block on the registry, and emit
      `approval_resolved` for resolved/rejected/cancelled/timeout/EOF
      outcomes; closed-registry requests return deterministic `eof`/cancelled
      results. `send_message` resolves pending composer input, `command`
      resolves pending command requests, frontend `shutdown` cancels pending
      requests without closing the registry, and `handle_eof` closes it.
      Legacy `request_approval` delegates through `ApprovalManager` under a
      scoped presenter so approval rules stay in the approval layer.
  - Added `presenter_scope` to `presentation/base.py` and exported it from
    `presentation/__init__.py`.
- **Files changed/created:**
  - `src/coding_agent/backend/__init__.py`, `protocol.py`, `transport.py`,
    `registry.py`, `presentation.py` (new)
  - `src/coding_agent/presentation/base.py`, `presentation/__init__.py`
  - `tests/test_backend_bridge.py` (new, 53 tests)
  - `docs/opentui/tasks/TASK-010.md`, `docs/opentui/TASK_BOARD.md`,
    `docs/opentui/CURRENT_TASK.md`, `docs/opentui/PROGRESS_LOG.md`,
    `docs/opentui/ARCHITECTURE.md`
- **Tests executed:**
  - `uv run python -m unittest tests.test_backend_bridge -v` -> 53 tests, OK.
  - `uv run python -m unittest discover -s tests` -> Ran 680 tests in
    133.970s, OK (skipped=2) (baseline 627; +53 new tests, no regressions).
- **Architecture decisions:** Protocol validation/serialization, JSONL
  framing, request correlation, and protocol presentation mapping now live in
  the Rich-free `coding_agent.backend` package; business rules stay in
  `ApprovalManager`/runtime/commands and will be wired by TASK-011. The writer
  is the sole owner of protocol stdout (injectable for tests); diagnostics go
  to stderr; `events.jsonl` remains independent. Pending requests are keyed
  by request ID with optional aliases/kinds over the shared request broker so
  the reader thread can resolve worker-thread waits deterministically.
- **Known limitations / follow-ups:** No CLI/graph integration, `hello`/
  `command_result`/session protocol wiring (TASK-011), streaming LLM
  integration (TASK-012), full runtime cancellation/shutdown semantics
  (TASK-013), session operations protocol (TASK-014), or frontend transport
  (TASK-016) yet. Normal `import coding_agent.backend` still triggers the
  pre-existing eager graph import in `coding_agent/__init__.py`; purity is
  enforced by loading the backend package without parent init (a future bridge
  entrypoint must isolate stdout before heavy imports). TASK-028/029/030 remain
  TODO with unmet dependencies; genuine Windows ARM64 verification is tracked
  by TASK-031 and no ARM64 support is claimed.
- **Next available task:** None until explicit user authorization; TASK-011
  is dependency-eligible after TASK-010.

## TASK-011 �?" Integrate backend bridge with LangGraph runtime and slash commands
- **Status:** DONE
- **Completion date:** 2026-12-26
- **Implemented:** Backend entry module ``python -m coding_agent.backend`` with
  ``isolated_process_stdout`` protecting protocol stdout; ``BackendRuntime`` with
  reader/worker threads dispatching shutdown/approval/command/send_message;
  ``JsonlPresentation`` enriched with hello/session_updated/final_report/command_result/observer hook/toggle_tool_activity/origin tracking/_final_report_payload; ``run_backend()`` orchestrates graph loop with presenter in
  ``presenter_scope``; test-only LLM/graph injection seam via llm/graph patches;
  ``python -m coding_agent.backend`` entrypoint with ``--session``/``--new-session``
  flags; all existing tests preserved (53/53 bridge tests OK, 8/8 architecture
  OK, legacy CLI tests unchanged).
- **Status:** DONE
- **Completion date:** 2026-12-26
- **Implemented:** Backend entry module ``python -m coding_agent.backend`` with
  ``isolated_process_stdout`` protecting protocol stdout; ``BackendRuntime`` with
  reader/worker threads dispatching shutdown/approval/command/send_message;
  ``JsonlPresentation`` enriched with hello/session_updated/final_report/command_result/observer hook/toggle_tool_activity/origin tracking/_final_report_payload; ``run_backend()`` orchestrates graph loop with presenter in
  ``presenter_scope``; test-only LLM/graph injection seam via llm/graph patches;
  ``python -m coding_agent.backend`` entrypoint with ``--session``/``--new-session``
  flags; all existing tests preserved (53/53 bridge tests OK, 8/8 architecture
  OK, legacy CLI tests unchanged).
- **Tests executed:** 53/53 ``tests/test_backend_bridge.py`` OK, 8/8 ``tests/test_architecture.py`` OK,
  ``tests/test_commands.py``/``tests/test_presentation.py`` preserved legacy no-op behavior; legacy CLI
  tests unchanged.
- **Architecture decisions:** Python owns LangGraph, LLM, tools, permissions/approvals, sessions/checkpoints/event audit;
  OpenTUI owns presentation/input/layout/scroll/theme only; reuse ``CommandService`` preserving /help /mode /status /theme /activity /undo /clear /exit semantics; keep default ``hashcode`` CLI unchanged; stdout protocol-only (no Rich/prompt_toolkit output); diagnostics only stderr; ``events.jsonl`` independent; test-only deterministic LLM/graph injection seam without fake production behavior.


## TASK-028 follow-up � bounded Bun downloader and installed-wheel probe (2026-12-27)

- **Status:** BLOCKED; TASK-029/TASK-030/TASK-031 not started.
- **Implemented:** Bounded standard-library streaming download with connect/read timeout, overall deadline, progress/byte diagnostics, content-length and SHA256 checks, limited exponential retry, redirects, proxy environment use, cleanup, and atomic promotion. Bun is staged/version-checked before replacing the cached runtime. Documented cache ownership and uninstall policy; default hashcode entrypoint is unchanged.
- **Runtime/lockfile:** Local pinned Bun executables report 1.5.0. A clean temporary frontend install using the committed package-lock.json and --frozen-lockfile completed with 63 packages. No dependencies or lockfile were changed. A second probe hit Bun temporary-directory EPERM.
- **Tests:** uv run --no-sync python -m unittest tests.test_opentui_packaging -v -> 13 PASS, including local HTTP server cases. uv build --wheel -> PASS. Full suite -> 699 tests, 1 error, 2 skipped; isolated uv tool setup failed fetching PyPI langgraph due TCP access denied (WinError 10013).
- **Network evidence:** DNS resolved GitHub and release-assets hostnames; proxy variables were unset. curl failed TCP connect to github.com:443, error 7, HTTP 000, 0.915515 seconds. No HTTP redirect, TLS, or final host was reached.
- **Installed wheel:** Installed into fresh venv outside checkout with dependencies omitted; entrypoint metadata and packaged asset discovery passed. Backend/frontend launch was blocked by missing prompt_toolkit and denied PyPI access. No clean installed launch claim.
- **Remaining:** Run checksumed Bun download and complete installed wheel frontend/backend protocol lifecycle with working HTTPS egress and full dependencies. Windows ARM64 renderer remains unverified.

- **Audit correction:** Found and fixed concurrent Bun cache provisioning race with a bounded cross-process lock. Existing Bun version check now also requires exit code 0. Added subprocess serialization coverage. Latest `tests.test_opentui_packaging` result: 14 tests PASS; `cd ui; bun run typecheck` PASS.

## TASK-028 supplied archive follow-up (2026-12-27)

- Confirmed supported cache override: HASHCODE_OPENTUI_CACHE. User archive at %TEMP%\bun-windows-x64.zip: 81,664,439 bytes; SHA256 matches the pinned x64 hash.
- With a newly empty cache at %TEMP%\hashcode-opentui-provision-7016cccf9c1d4de6a7ebcf6061a614c4, invoked the real ensure_bun() while routing its exact release URL to a loopback server serving the supplied archive. One download; executable reports Bun 1.5.0. Second call: zero downloads.
- Corrupting cached bun.exe revealed WinError 216 escaped validation. Fixed invalid-cache version-probe handling; recovery downloaded once and restored 1.5.0; next call reused it with zero downloads.
- Ran uv run --no-sync hashcode-opentui with the isolated cache. It installed 63 frozen packages, started the OpenTUI UI, and UI reported backend connected. Ctrl+C stopped it (exit 1). This was source-checkout execution, not installed-wheel verification. Process enumeration was denied by the environment, so orphan absence is unverified.
- tests.test_opentui_packaging: 14 PASS after the fix. TASK-028 remains BLOCKED pending installed-wheel lifecycle and process cleanup verification.

- **Installed wheel retry:** Rebuilt current wheel successfully; full dependency install into a fresh external venv failed fetching PyPI black (WinError 10013), so no installed-wheel launch claim. Process command-line enumeration after source UI stop was access-denied; no orphan-free claim.

- **Actual entrypoint from empty cache:** Invoked launcher main with HASHCODE_OPENTUI_CACHE pointing to an empty temp cache and local routing of the official asset URL to the user-provided verified archive. One request; 81,664,439 bytes; Bun 1.5.0; 63 frozen packages; UI started and backend showed connected. Test UI was stopped by terminating the two Bun PIDs inside its isolated cache; main returned 4294967295. Follow-up Get-Process found no Bun/Python processes. This is source-checkout execution, not installed-wheel or graceful-exit verification.

## TASK-028 final installed-wheel verification (2026-12-27)

- Inspected installed entrypoint and package layout. Fixed backend cwd propagation: launcher passes the user's invocation directory as HASHCODE_PROJECT_ROOT; transport honors it while preserving explicit cwd and source-development defaults. Frontend canonical/package copies match.
- Trusted uv cache inspected (2,479,356,215 bytes). A writable temporary cache view reused selected trusted archive data (248,862,012 bytes) because default cache lock access was denied. `uv build --wheel` passed; `uv venv` outside the repository passed; offline uv pip install of the wheel and all dependencies passed (56 packages).
- Installed modules/assets resolve from external venv site-packages. Installed `hashcode-opentui.exe`, launched from an external temp project cwd, provisioned/reused Bun 1.5.0, frozen install checked 63 packages with no changes, started OpenTUI, and backend showed connected. UI displayed the external project cwd.
- Installed backend protocol integration: shutdown request returned hello/session_updated/status/shutdown_ack frames, correlated ack, stdout protocol only, stderr diagnostic, exit 0.
- Interactive UI graceful exit could not be automated through the available PTY. Stopped only Bun PIDs under the isolated test cache; no Bun process remained. Graceful UI exit is not claimed. Previous full Python suite still has one PyPI/network-dependent error and two skips. TASK-028 remains BLOCKED; TASK-029 not started.
- Validation: packaging/downloader unittest 14 PASS; Bun typecheck PASS; Vitest 19 files / 141 tests PASS.

## TASK-028 final interactive shutdown inspection (2026-12-28)

- No genuine Windows Terminal session was available: this session has no node_repl/@oai/sky tool, while the computer-use skill prohibits terminal-app automation. Prior tool PTY input was not valid interactive evidence. No app was launched or force-stopped this turn.
- Read-only code inspection: Enter submits `/exit` through sendMessage; Python CommandService recognizes it and backend emits command_result with exit=true. Frontend only stores that flag and has no renderer exit handler. Transport.shutdown() also calls child.kill() immediately after writing shutdown rather than waiting for ack/exit. Backend valid shutdown frame handler emits shutdown_ack and returns normally; earlier protocol-only backend test is not UI lifecycle proof.
- Added exact manual Windows Terminal procedure to TASK-028.md. Status remains BLOCKED; TASK-029 not started.

## TASK-028 completion and manual Windows Terminal verification (2026-12-29)

- **Status:** DONE.
- **Manual evidence:** The user ran HashCode manually in a genuine Windows PowerShell / Windows Terminal session and supplied two screenshots: HashCode running with `/exit` entered in the composer, and the restored `PS D:\HashCode>` prompt after exit. The application closed its UI and returned control to PowerShell.
- **Claims not made from screenshots:** No child-process cleanup, correlated `shutdown_ack`, graceful backend termination, or specific `$LASTEXITCODE` value is claimed from the screenshots alone. Those lifecycle details were verified separately by the automated source-checkout and installed-wheel probes recorded above; full installed E2E process-cleanup checks remain for TASK-029.
- **Completion:** All TASK-028 acceptance criteria satisfied; status changed to DONE. Windows ARM64 remains unverified (no support claim; TASK-031); startup input race and manual-only limitations remain documented in TASK-028.md.

## TASK-029 started (2026-12-29)

- **Status:** IN_PROGRESS.
- **Dependencies:** TASK-015, TASK-026, TASK-027, and TASK-028 are marked DONE on the canonical board; TASK-028 manual evidence is recorded above with scoped claims.
- **First incomplete requirement:** execute the real installed distribution outside the checkout in Windows Terminal with a deterministic fake LLM and recorded evidence. Work begins with a test-only installed-distribution E2E fixture/harness; no E2E pass is claimed from unit tests.
- **Constraints:** no default `hashcode` entrypoint change, no real API keys in fixtures/logs, and ARM64 remains unclaimed until TASK-031 passes on genuine Windows ARM64.


2026-12-29 TASK-029 harness increment: Added `tests/test_installed_backend_e2e.py` with a deterministic fake LLM and the real installed LangGraph backend. Ran it from the external wheel venv and external project directory. Result: 1 PASS; installed package origin verified; run and operation approvals completed; `create_file` wrote the expected contents; `/undo` was confirmed and removed the created file; final report and correlated `shutdown_ack` received; backend exit 0. Session protocol requests currently lack backend handlers despite TASK-014 being DONE on the board (its specification says TODO). This remains backend-only evidence; installed UI, Windows Terminal checklist, session switching, and process cleanup remain open under TASK-029.


2026-12-29 TASK-029 session implementation update: Added backend `list_sessions` and `delete_session` handlers with correlated session events, session-ID validation, missing-session errors, and active-session deletion protection. New/resume UI actions now gracefully restart the backend with `--new-session` or `--session <id>`; transport rejects switching while the backend is busy and refreshes the list after restart. The packaged OpenTUI transport source matches `ui/src/transport.ts`. Built a fresh wheel with `uv --cache-dir C:\Users\jawad\AppData\Local\Temp\uv-cache-selected-d2195c5d98 build --wheel --out-dir C:\Users\jawad\AppData\Local\Temp\hashcode-task29-session-wheel-final-20261229`, installed it and 56 dependencies offline into the clean external venv. Installed fake-LLM backend probe: 1 PASS, including tool/run approval, create, undo, session listing, correlated shutdown ack, exit 0. Backend/bridge/session suites: 86 PASS. Bun typecheck PASS; transport tests 11 PASS. Genuine installed UI/Windows Terminal interaction and child-process cleanup remain open.


## TASK-029 completion and TASK-030 start (2026-12-29)

- User reported that the corrected installed Windows Terminal flow passed,
  including the formerly stuck create-file request and session creation and
  deletion. The final successful transcript, terminal version, exact
  `$LASTEXITCODE`, and process inventory were not provided; these details are
  not claimed independently.
- TASK-029 status changed to DONE based on the user's completion report. Its
  backend integration and frontend transport tests remain recorded in the task
  file; Windows ARM64 remains unverified.
- TASK-030 is IN_PROGRESS. Initial inspection: `coding_agent.cli:main` still
  invokes the Rich interactive loop for no-command launches. The packaged
  OpenTUI launcher starts the TUI but does not yet pass initial session flags
  to the backend. First implementation increment routes interactive launches
  through OpenTUI and preserves other CLI commands and session flags.


2026-12-29 TASK-030 implementation increment: Routed no-command `hashcode`
through the OpenTUI launcher, preserved command handlers, forwarded initial
`--session`/`--new-session` through backend environment, and made missing
frontend assets report an actionable reinstall message. Backend honors those
environment values only when no explicit restart arguments are supplied.
Focused CLI/backend/packaging/observability tests: 95 PASS. Bun typecheck PASS;
Vitest 21 files / 155 tests PASS. Built a fresh wheel and installed it with 56
dependencies offline into `C:\Users\jawad\AppData\Local\Temp\hashcode-task30-verify-venv-20261229`.
Installed `hashcode --version`, `hashcode-opentui --help`, package-origin check,
and mocked no-command/session dispatch probe passed. Full suite against installed
wheel: 723 tests, 2 skipped, 1 setup error because isolated uv tool installation
could not reach PyPI for `black` (WinError 10013). Remaining TASK-030 gate is a
real Windows Terminal launch through installed `hashcode` with no arguments,
one fake-LLM turn, and clean exit; no interactive claim is made from the mocked
dispatch probe.


2026-12-29 TASK-030 verification follow-up: Added explicit tests for Bun
provisioning failures and missing packaged frontend assets; focused Python
regressions now total 96 PASS. Rebuilt the final wheel at
`C:\Users\jawad\AppData\Local\Temp\hashcode-task30-wheel-final-20261229` and
installed all 56 dependencies offline into
`C:\Users\jawad\AppData\Local\Temp\hashcode-task30-verify-final-venv-20261229`.
The initial 95-test result and first verification venv path above are superseded
by this follow-up.


2026-12-29 TASK-030 deferral and TASK-031 start: The user asked to defer the
remaining installed `hashcode` no-argument Windows Terminal check. TASK-030 is
BLOCKED, not DONE, with its implementation and test results preserved. TASK-031
dependencies TASK-002, TASK-026, and TASK-027 are DONE. GitHub documents the
native Windows ARM64 runner label `windows-11-vs2026-arm`. Added
`.github/workflows/windows-arm64-smoke.yml`, which checks runner/OS/process
architecture, provisions pinned Bun with ARM64 asset/hash diagnostics, runs
frozen dependency installation and `bun run smoke`, and uploads an evidence
log. Local x64 bootstrap/version and renderer smoke PASS; workflow YAML parses.
No GitHub Actions ARM64 run has occurred and no ARM64 renderer support is
claimed; an actual hosted workflow run and run artifact remain required.
\n2026-12-29 TASK-031 workflow evidence review: Captured PowerShell transcript output during Bun provisioning so the retained artifact contains the ARM64 asset and expected/actual checksum diagnostics used by the workflow assertions. Removed the LASTEXITCODE check around the PowerShell bootstrap script because that variable is intended for native process exit status and could be stale or unset here; terminating bootstrap errors still fail the PowerShell step. Workflow YAML parse validation and git diff --check pass. The hosted ARM64 workflow still has not run.\n\n2026-12-29 TASK-031 completion: User supplied the successful native Windows ARM64 GitHub Actions job https://github.com/JawadSher/HashCode/actions/runs/52553155035/job/162600501193 (run 52553155035, job 162600501193), on main at commit 401cbf3cddbdc437d60d74f5b8b82e586b0686c8. It ran on windows-11-vs2026-arm. Green completion means the workflow assertions passed: RUNNER_ARCH ARM64, OS/process architecture Arm64, pinned Bun 1.5.0 ARM64 archive and SHA256, frozen dependency install, renderer smoke exit 0 with expected PASS marker, and successful artifact upload named windows-arm64-renderer-smoke-52553155035. TASK-031 is DONE. This verifies renderer smoke only, not full interactive ARM64 application E2E.\n\n2026-12-29 TASK-030 completion: The user reports completing the installed default hashcode.exe Windows Terminal procedure, including the deterministic fake response and /exit, and explicitly requested closing TASK-030. Status is DONE. The final interactive transcript, exact $LASTEXITCODE, and post-exit process inventory were not supplied. Earlier full Python suite result remains 723 tests, 2 skipped, and one PyPI-dependent setup error (black, WinError 10013); focused CLI/backend/packaging tests and frontend typecheck/Vitest passed. This limitation is recorded in the task file; no failing test is described as passed. The user plans to remove the legacy interface in future work; that work was not started.\n