# OpenTUI Migration Progress Log

Chronological record of completed tasks. Do not record a commit unless one was
actually created and verified.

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
