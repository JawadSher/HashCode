# OpenTUI Migration Architecture

This document describes the current implementation; unverified installed
wheel behavior remains identified as pending validation.

## Current implemented state (updated through TASK-030 implementation)

### Runtime and entrypoint

- Python package: `coding_agent`, version `1.0.0`, requires Python >= 3.14.
- Console scripts: `hashcode` and `coding-agent` both point to
  `coding_agent.cli:main` (`pyproject.toml`).
- No-command `hashcode` and `coding-agent` invocations route through
  `opentui_launcher.main` in `src/coding_agent/cli.py`. The launcher provisions
  pinned Bun and starts the packaged OpenTUI frontend; its Python child runs
  `coding_agent.backend`. The legacy `_run_interactive_agent` remains available
  for compatibility tests, but normal interactive launch no longer calls it.
- Existing CLI flags include `--version`, `--session`, `--new-session`,
  `--list-sessions`, `--delete-session`, plus `setup`, `update`, and
  `uninstall` subcommands.
- Persistent sessions use SQLite checkpoints via
  `build_checkpoint_saver`/`SQLiteCheckpointSaver`; interactive sessions
  default to an in-memory checkpointer unless persistence is configured.
- `src/coding_agent/session_service.py` (TASK-009) owns the shared persistent
  session operations used by the CLI and available to the backend bridge:
  `normalize_session_id` (same regex/message), `new_session_id`,
  `list_sessions`/`has_session`/`delete_session` (absent store returns
  empty/False; storage failures wrap as user-facing `SessionStoreError`),
  `prepare_session` (resolves persistence from `persist_sessions`/explicit
  `session_id`/`new_session`, assigns the thread ID, opens the saver, rebuilds
  the graph via `graph_factory`, and reports `existing_session`), and
  `session_snapshot`/`task_state_with_session_fields` for resume info and
  session-scoped state carry (excluding `pending_tasks`). All storage/graph
  factories are injectable for tests; non-persistent preparation never
  resolves or touches the store path. `cli.py` delegates list/delete and
  interactive session preparation to this service while keeping identical
  messages, exit codes, parser flags, and existing test seams
  (`cli.session_checkpoint_path`, `cli.build_checkpoint_saver`,
  `cli.build_graph`, `cli.PERSIST_SESSIONS`, `cli.emit_event`, `cli.uuid`,
  and the `_normalize_session_id`/`_task_state_with_session_fields` imports).

### Python agent runtime (owns business logic)

- LangGraph workflow in `src/coding_agent/graph/builder.py`:
  `user_input` is the entry node; conditional edges route to
  `direct_response`, `analyze_request`, `inspect_project`,
  `investigate_error`, `research_problem`, `agent_loop`, `propose_solution`,
  `request_approval`, `apply_changes`, `validate_changes`,
  `prepare_next_task`, and `final_report`.
- `runtime/agent_loop.py` implements the dynamic LLM/tool loop. It delegates
  tool validation, permissions, approvals, and execution to
  `runtime/tool_executor.py`; it collects `tool_activity` entries and returns
  them to the graph node, which renders them after the loop. It also reports
  observable agent status changes (thinking/tool/responding plus one terminal
  status per outcome) through the presentation layer (TASK-008).
- `runtime/lifecycle.py` (TASK-008) owns live lifecycle emission semantics:
  status/outcome constants mirroring `ui/src/protocol.ts`, bounded
  content-free tool summaries (humanized tool name + 120-char target; never
  file contents, command output, or private reasoning), envelope-to-outcome
  mapping, and failure-proof emitters that resolve the active presenter and
  no-op safely. It never touches `events.jsonl`.
- `runtime/tool_executor.py` validates, authorizes, and executes each tool
  call and additionally reports its observable lifecycle as it happens
  (TASK-008): `tool_start` before validation, a `tool_update` +
  agent-status `approval` report in the ASK branch before the human decision,
  and `tool_end` with outcome `completed|failed|denied|blocked|cancelled` and
  duration after the envelope returns (stable `ToolCall.id` correlates
  start/update/end; the validation/permission/execution paths themselves are
  unchanged). `execute_tool_calls` resolves the presenter once in the calling
  thread and passes it into parallel read-worker futures because
  `ThreadPoolExecutor` threads do not inherit the ContextVar presenter.
- `runtime/commands.py` owns slash-command metadata, parsing, help, and
  execution (`CommandService`) with structured `CommandResult` outcomes; the
  graph's `user_input` node delegates slash-command input to it, while
  `ui/prompts.py` reuses its command definitions for completion/help.
- `llm.py` wraps Groq. `chat(..., stream=True)`/`stream_chat(...)` accept an
  `on_content` callback; `chat_with_tools(...)` currently returns a complete
  normalized response and is not streaming.
- `permissions/engine.py` classifies calls and exposes
  `PermissionPolicy.confirm_approval`, which uses `ApprovalManager`.
- `events.py` writes a redacted append-only `events.jsonl` audit log. It omits
  user/assistant bodies and is not a UI event feed.
- Direct Rich/prompt_toolkit coupling remains in `ui/*` and
  `presentation/legacy.py` (the sole adapter). Graph nodes route migrated
  rendering, streaming, and input/approval/confirmation requests through
  `presentation.get_presenter()`; interactive CLI header/session notices use
  the presenter too. `ApprovalManager.prompt` routes through typed presenter
  request hooks when no explicit `input_fn` is injected, retaining the injected
  path for tests/callers. Legacy prompt_toolkit behavior, approval rendering,
  activity pausing, and non-TTY fallback are preserved by the legacy adapter.
  See `AUDIT.md` for the original inventory.

### Legacy terminal UI

- `src/coding_agent/ui/` contains Rich console/components/markdown/formatter/
  logo/themes and prompt_toolkit composer/prompt handling (`prompts.py`).
- `ui/activity.py` owns a threaded spinner that writes directly to
  `sys.stdout`, plus an in-memory tool-activity drawer.
- `ui/prompts.py` owns prompt_toolkit `PromptSession`, slash completion, mode
  override globals, and plain `input()` fallback; it reuses `COMMANDS`,
  `Command`, `parse_command`, and `command_help` from `runtime/commands.py`.
- `ui/theme_manager.py` persists the selected Rich theme name in the user
  JSON config file.
- Slash commands (`/help`, `/theme`, `/mode`, `/thinking`, `/activity`,
  `/tools`, `/status`, `/undo`, `/clear`, `/exit`) are parsed and dispatched
  by `runtime/commands.py::CommandService`; `user_input` delegates each input
  line to the service and keeps the legacy prompt-input/theme/mode seams.

### Presentation boundary implemented by TASK-004, used by TASK-005/006/007/008

- Package `src/coding_agent/presentation/` provides the neutral Python
  presentation boundary. Graph nodes (`graph/nodes.py`), `ApprovalManager`
  (`permissions/approval.py`), and the interactive CLI shell
  (`cli.py::_run_interactive_agent`) route migrated rendering/streaming output
  and input/approval/confirmation requests through `get_presenter()`.
- `presentation/base.py` — the interface module. Imports no Rich or
  prompt_toolkit (enforced by tests; `AgentState`/`ApprovalRequest`/
  `ApprovalOutcome` are `TYPE_CHECKING`-only). Defines:
  - `Presentation` (`@runtime_checkable` Protocol): `render_header`,
    `begin_conversation`, `position_composer`, `clear`,
    `render_user_message`, `render_response`, `render_markdown`,
    `render_error`, `status`, `render_section`, `render_marked_line`,
    `activity`, `reset_activity`, `toggle_tool_activity`, `apply_theme`,
    `render_verification`, `render_task_summary`, `render_final_report`,
    `render_tool_activity`, `render_command_palette`, `render_approval`,
    `command_output`, `streaming(title, visible)`, legacy request hooks
    `request_input` / `request_approval`, typed blocking request hooks
    `request_composer_input`, `request_run_approval`,
    `request_operation_approval`, `request_deletion_confirmation`, and
    `request_undo_confirmation`, plus live lifecycle hooks (TASK-008)
    `tool_start {call_id,name,summary,target}`,
    `tool_update {call_id,summary}`,
    `tool_end {call_id,name,summary,target,outcome,success,duration_ms}`, and
    `set_agent_status {status,detail}` whose value enums mirror
    `ui/src/protocol.ts` (`AgentStatus`, `ToolOutcome`).
  - Typed request/result models (`presentation/requests.py`, Rich-free frozen
    dataclasses with unique stable `request_id`s): `ComposerInputRequest`/
    `Result`, `RunApprovalRequest`/`Result`, `OperationApprovalRequest`/`Result`
    (stage/tool/preview/diff/reason properties, choices
    `once|session|reject`), `DeletionConfirmationRequest`/`Result` (preview-
    authoritative `deletion_kind`, exact `prompt`/`expected_text`), and
    `UndoConfirmationRequest`/`Result`; results carry raw `answer` plus
    structured `choice`/`text` and `eof`/`cancelled` flags.
  - Thread-safe `RequestBroker` (`presentation/broker.py`): register, resolve,
    cancel, cancel_all, close, timeout-aware wait, pending IDs, resolve-before-
    wait preservation, waiter wakeups on cancel/close, and deterministic error
    types. Transport-neutral and usable from worker threads waiting on another
    thread's response.
  - `StreamingDisplay` protocol (context manager with `append`/`update`)
    for one streaming LLM call; visible content only, never private model
    reasoning.
  - `ToolActivityEntry` / `CommandPaletteEntry` TypedDicts.
  - `ContextVar`-based accessor `get_presenter` / `set_presenter` /
    `reset_presenter` with `default_presenter_factory`; per-context
    resolution means a worker thread does not inherit another thread's
    presenter. Thread-safety expectations for the future bridge worker
    thread are documented in the module docstring.
- `presentation/legacy.py` — `LegacyRichPresentation`, pure delegation to
  the existing `coding_agent.ui` functions (all imports lazy, inside
  methods). `streaming` reproduces `graph/nodes.py::_chat_with_events`:
  visible terminal path uses Rich `Live`+`Spinner`+`Group`; visible
  non-terminal path starts no spinner/live display and drops chunks; the
  non-visible path wraps `ui.activity` and drops appended chunks while
  updating label/detail, matching the original branches. `request_approval`
  delegates to `ApprovalManager().prompt(request, input_fn=...)`;
  `request_input` delegates to `ui.prompts.prompt_input`. Typed request methods
  render/prompt through the same legacy helpers, pause activities for
  operation/deletion approvals, and convert `EOFError` to `eof=True` results;
  no parsing or business decisions are duplicated. Live lifecycle hooks
  (TASK-008) update the active spinner's label/detail in place via
  `ui.activity.update_live_activity` — spinner and tool-activity drawer
  behavior are unchanged with no new printed output — and `set_agent_status`
  is a silent no-op.
- `presentation/__init__.py` re-exports the interface, typed requests/results,
  broker, and presenter accessors; the adapter is exposed lazily via module
  `__getattr__` so importing the package does not load terminal libraries.
- TASK-006 routing coverage: `ApprovalManager.prompt` uses
  `request_operation_approval` or `request_deletion_confirmation` when
  `input_fn` is `None`, keeping business rules in Python (once/session/reject
  parsing, `allow_session_approval`, rejection reasons, preview-authoritative
  `DELETE`/`DELETE <project name>`/file yes-no confirmation, EOF/cancel denial,
  no auto-approval) and preserving the injected `input_fn` path.
  `nodes.user_input` composer input/run approval and
  `nodes._undo_session_changes` confirmation use the typed hooks while keeping
  the module-level `nodes.prompt_input` patch seam and `builtins.input`
  fallback. The backend JSONL presentation adapter skeleton (TASK-010) maps
  these typed hooks to protocol frames, but the graph/runtime is not wired to
  it yet (TASK-011).
- TASK-007 command service coverage: `runtime/commands.py::CommandService`
  handles every existing slash command, aliases, invalid-input messages,
  state updates, and structured `CommandResult` outcomes while sending all
  visible output and side effects through the active `Presentation`
  (`command_output`, `apply_theme`, `toggle_tool_activity`, `clear`, and
  typed `request_undo_confirmation`). `/theme` still persists via
  `ThemeManager.select` and applies the selected theme through the presenter;
  `/mode` updates `state.agent_mode` and calls the prompt `set_mode`;
  `/undo` delegates confirmation to the typed request hook and rollback to
  `ChangeJournal`/`state.change_summary` with existing audit events; `/clear`
  calls `presenter.clear()`. `nodes.user_input` delegates command lines to the
  service and preserves blank/EOF handling, normal-request fallthrough, and
  the `theme_manager`/`THEMES`/`set_mode`/`emit_event`/`_undo_confirmation_answer`
  compatibility seams. Structured outputs/events let the backend JSONL
  adapter observe outcomes without terminal access; normal CLI/graph runs do
  not yet emit JSONL (backend wiring is TASK-011).
- TASK-008 live lifecycle coverage: `runtime/lifecycle.py` provides the
  emission helpers and canonical status/outcome values (mirroring
  `protocol.ts`); `runtime/tool_executor.py::execute_tool_call` wraps the
  unchanged validation/permission/execution core with `tool_start`/
  `tool_update`/`tool_end` events using the stable `ToolCall.id` and bounded,
  content-free summaries (outcome mapping: success -> completed, denied ->
  denied, repeated/limit -> blocked, else failed; KeyboardInterrupt ->
  cancelled), and the ASK branch reports the approval-required stage and an
  `approval` agent status before the human decision.
  `runtime/agent_loop.py` emits `thinking` before each LLM call, `tool`
  before each batch, `responding` on the no-tool final reply, and one
  terminal status per outcome (idle/error/cancelled) in its `_result` funnel.
  `execute_tool_calls` resolves the presenter once in the calling thread and
  passes it into parallel read-worker futures (worker threads do not inherit
  the ContextVar presenter), keeping per-call start->end ordering consistent.
  Lifecycle emission never writes to `events.jsonl` (audit log unchanged and
  never read for UI events) and never alters tool, permission, approval, or
  validation behavior. The backend JSONL presentation adapter (TASK-010) can
  forward these lifecycle calls as protocol events; the graph/runtime is not
  wired to the backend adapter yet (TASK-011).
- TASK-005 routing coverage: `graph/nodes.py` uses the presenter for the
  `status` wrapper (preserving `nodes.status` as a patch target), user-input
  prompt positioning/command outputs/help/theme/mode/thinking/clear/goodbye/
  activity reset/conversation frame/user message, agent-loop activity and tool
  activity summary, `_chat_with_events` streaming, proposal and approval-stage
  lines, deletion preview failures, verification lines, undo output,
  next-task heading, and final report response/error/task summary. No Rich or
  direct `ui` rendering imports remain in `graph/nodes.py` for these paths.
- `tests/test_presentation.py` (52 tests) enforces interface purity (AST
  scan + fresh-interpreter load of `base.py`), lazy adapter export, context
  accessor isolation, delegation-equality with direct UI calls for all
  render/status/helper paths, streaming fallback/no-display behavior,
  approve/reject delegation via injected input, Rich-free graph-node
  imports, and recording-presenter coverage for graph streaming chunks,
  non-visible updates, chat fallback, conversation/project final reports,
  verification outputs, agent-loop activity/tool activity, user-input
  commands/task path, and CLI header/session notices; plus TASK-006 typed
  request/broker tests (worker-thread wait/resolve, cancel/close/timeout,
  composer/run/operation/deletion/undo requests with a fake broker, exact
  `DELETE`/`DELETE <project>` rules, EOF/cancel, session allowance, and legacy
  typed delegation). `tests/test_commands.py` (15 tests) covers every slash
  command, invalid theme/mode input, aliases, structured continue/exit
  outcomes, presenter-routed `user_input` integration, and broker-backed
  `/undo` confirmation from a worker thread. `tests/test_session_service.py`
  (17 tests, TASK-009) covers session ID normalization, missing-store
  behavior, list/has/delete against temporary SQLite storage, storage-error
  wrapping, persistence resolution and lazy store-path resolution, real
  checkpoint resume snapshot/state carry, and snapshot/task-state edge cases.
  `tests/test_lifecycle.py`
  (16 tests, TASK-008) covers tool start/end ordering and content for
  success, failure, permission/mode denial, unknown tool, invalid arguments,
  and approval rejection (with the approval update/status preceding the end
  event), content-leak guards and bounded targets, parallel per-call
  start/end ordering with a shared presenter, presenter-less silence,
  legacy spinner in-place updates, and loop status sequences
  (thinking/tool/responding/idle, error, cancelled).

### Backend JSONL bridge skeleton implemented by TASK-010

- Package `src/coding_agent/backend/` provides the Rich-free, import-side-effect
  free Python side of the private JSONL child-process transport:
  - `protocol.py` mirrors the authoritative `ui/src/protocol.ts` version 1
    schema and runtime validation in stdlib Python: constants/enums, strict
    envelope/event/command/payload/sequence validation, direction inference,
    required correlation ids, `ValidationResult(ok, value, error, issues)`,
    `ProtocolValidationError`, and one-line compact JSON encoding (CR/LF
    escaped, NaN/Infinity and non-JSON values rejected, serialization errors
    wrapped). `parse_protocol_line`/`decode_*` never raise on malformed JSON,
    deep nesting, invalid envelopes, wrong direction, or invalid payloads.
  - `transport.py` provides `JsonlWriter` (injectable stream, lock-serialized
    complete-line writes/flush from any worker thread, monotonic sequence
    numbers, message/correlation IDs, validation failures do not consume a
    sequence number, stream failures wrap as `TransportWriteError`, and the
    sequence advances once a line reached the stream) and `JsonlReader`
    (incremental parsing across arbitrary `str`/`bytes` chunks with a UTF-8
    incremental decoder, blank-line skipping, malformed/invalid/unknown/
    wrong-direction/sequence-regressing/oversized lines ignored with
    diagnostics and overflow recovery, strict monotonic sequence by default
    with opt-out, EOF flush of a final unterminated line, post-EOF data
    ignored, `read_stream`). Diagnostics go to stderr via
    `log_diagnostic_stderr`/`stderr_diagnostics`; `default_protocol_stream`
    lazily returns process stdout; `isolated_process_stdout` redirects stray
    `sys.stdout`/`print` output to diagnostics while yielding the dedicated
    protocol stream. Nothing writes to or depends on `events.jsonl`.
  - `registry.py` provides `BridgeRequestRegistry` over the existing
    `RequestBroker`: register pending request IDs with kinds, aliases, and
    metadata; resolve before or during waits across threads; resolve oldest
    pending of a kind (with optional predicate); cancel/discard; timeouts keep
    pending entries for a late reply; `cancel_all`; and `close`/`shutdown`
    cancel pending waits, reject future registrations, and clear registry
    bookkeeping.
  - `presentation.py` provides `JsonlPresentation`, a `Presentation`-protocol
    skeleton mapping output/lifecycle/streaming/approval/input hooks to
    validated protocol frames (lazy streaming emits nothing unless `append` is
    called). Approval/confirmation requests register before emitting
    `approval_required` with `messageId = request_id`, enforce offered
    choices, carry deletion challenge metadata, block on the registry, and
    emit `approval_resolved` for resolved/rejected/cancelled/timeout/EOF
    outcomes. `send_message` resolves pending composer input; `command`
    resolves pending command requests; frontend `shutdown` cancels pending
    waits without closing the registry; `handle_eof` closes it. Requests after
    close return deterministic `eof`/cancelled results. Legacy
    `request_approval` delegates through `ApprovalManager` under
    `presentation_scope(self)` so approval rules remain in
    `permissions/approval.py`. `presenter_scope` is exported from
    `presentation/__init__.py`.
- `tests/test_backend_bridge.py` (53 tests) covers protocol parity/validation/
  encoding, import purity (no Rich/prompt_toolkit/LangGraph, side-effect-free
  package load), chunked/byte/combined/malformed/oversized/EOF reader cases,
  writer monotonic/thread-safe/atomic/failure behavior, registry thread
  correlation/timeouts/aliases/close cleanup, adapter rendering/streaming/
  approvals/input/commands/timeout/EOF/shutdown flows, and stdout isolation
  against stray prints and diagnostics.
- Not yet implemented in this package: backend process entrypoint and graph/
  runtime/slash-command/session wiring (`hello`, `command_result`, sessions,
  `shutdown_ack`) is TASK-011/TASK-014; streaming LLM emission is TASK-012;
  full cancellation/shutdown semantics is TASK-013; frontend transport client
  is TASK-016. Normal imports of `coding_agent.backend` still execute the
  pre-existing eager `coding_agent/__init__.py` graph import, so the future
  bridge entrypoint must isolate protocol stdout before importing it.

### Existing OpenTUI frontend (`ui/`)

- Dependency versions: `@opentui/core` 0.9.19, `@opentui/react` 0.9.19,
  React 19.2, TypeScript 5.9, Vitest 4.1.12.
- `ui/src/main.tsx` is a frontend-only static shell: header, welcome text,
  message list from local initial state, uncontrolled `textarea`, status bar.
  It has no backend process, no event subscription, no command submission, no
  theme module, and no keyboard handlers beyond defaults. Colors are inline.
- `ui/src/protocol.ts` implements the hardened JSONL protocol version 1
  (schema, strict validation, framing helpers, message/correlation ids) — see
  the protocol contract below. `ui/src/protocol.test.ts` covers schema,
  round-trip, framing, malformed input, correlation, and sequence ordering.
- `ui/src/state.ts` still defines the minimal `AppState`/`applyEvent` reducer;
  it handles messages by stable ID, ignores duplicate/older sequence numbers,
  appends assistant deltas, and updates basic status/error fields. It remains
  compile-compatible with the expanded protocol schema but does not yet store
  tool activities, approval requests/choices, sessions, themes, command
  results, or final reports (planned in TASK-017).
- `ui/src/state.test.ts` contains 3 passing reducer tests; the protocol suite
  adds 14 passing tests (17 frontend tests total at TASK-003).
- `ui/package.json` scripts use Bun (`bun src/main.tsx`) for dev/start and now
  include `smoke` (`bun scripts/smoke-renderer.tsx`) and `typecheck`.
  `ui/scripts/ensure-bun.ps1` provisions the pinned Bun runtime. Headless
  renderer tests can use `@opentui/react/test-utils` (`testRender`).

### Frontend approval surface (TASK-023)

- `ui/src/components/Approval/` implements the transport-independent approval
  panel and pure choice/key/challenge helpers. It renders request details,
  bounded preview/diff content, offered choices, typed deletion challenges,
  keyboard affordances, and resolved status using theme tokens.
- `ui/src/state.ts` stores pending/resolved approval requests keyed by request
  ID and `ui/src/app/App.tsx` presents the active request in a dedicated
  app-shell approval region. The composer is suppressed while an approval is
  pending. Resolved requests remain visible but cannot be submitted again.
- The frontend defaults to reject and advertises session approval only when it
  appears in the backend request choices. File confirmation accepts Python's
  yes/no words; folder and project confirmation require the exact backend
  challenge text. Callback payload construction validates typed text before
  invocation, while Python remains authoritative and re-validates it.
- Approval callback/transport wiring is not implemented by this task and
  remains TASK-026. Backend approval policy and decisions remain in Python.

### Frontend command and session surfaces (TASK-024)

- `ui/src/components/Commands/` provides slash-command discovery, filtering,
  argument parsing, palette rendering, and command-result feedback. The palette
  invokes injected callbacks and does not implement command side effects.
- `ui/src/components/Session/` provides session list/loading/empty/error
  rendering and explicit two-step delete confirmation with injected new,
  resume, delete, refresh, and close callbacks.
- `ui/src/state.ts` stores session lists and command results and handles
  `session_list`, `session_deleted`, and `command_result` protocol events.
  Python session and command services remain authoritative; transport wiring
  remains TASK-026.

### Frontend/backend application wiring (TASK-026)

- `ui/src/hooks/useBackend.ts` owns transport-controller integration: startup,
  backend state synchronization, connection/error/diagnostic handling,
  session-manager loading state, and injected send/cancel/approval/command/
  session/shutdown actions.
- `ui/src/main.tsx` creates the configured `TransportClient`, mounts the
  production `Root`, and passes backend state/actions into `App`. The default
  Python CLI remains unchanged; the backend module is launched only through
  configurable frontend transport options.
- Transport cleanup is owned by hook unmount cleanup and child-process stop;
  Ctrl+C is routed through cancel in the application rather than terminal
  renderer auto-exit.

### Frontend scroll and resize hardening (TASK-025)

- Conversation uses native sticky-bottom scrolling and an explicit
  follow-state affordance. PageUp/PageDown/Home/End controls update follow state
  and return to bottom when requested; keyboard handling is inactive for
  approval/palette/session modal states.
- A pure scroll-position model covers bottom detection and stick/unstick
  transitions. Conversation follow is restored after streaming/layout changes
  only when it was already following.
- Responsive shell/layout helpers cover representative narrow, short, and wide
  terminals. Compact approvals bound diff text and hide the preview, while fixed
  shell regions reserve minimum height and the content region remains bounded.

### Runtime baseline verified by TASK-001

### TASK-028 packaging state

- The Python wheel stages frontend source under
  `coding_agent/opentui_ui` and exposes the non-default
  `hashcode-opentui` entrypoint. The launcher provisions pinned Bun 1.5.0 in
  a per-user cache, checksum verifies downloads, copies frontend assets into
  the cache, runs locked dependency installation, and launches `bun run start`.
- At TASK-028 completion the default `hashcode` behavior remained unchanged;
  TASK-030 now routes no-command launches through OpenTUI.
- Downloads use bounded urllib streaming with connect/read timeouts, an overall
  deadline, progress and byte counts, content-length/SHA256 validation, limited
  retries, partial cleanup, and atomic promotion. A verified Bun is staged and
  version-checked before replacing the prior runtime. A cross-process cache
  lock serializes runtime verification and replacement across launches.
- The per-user cache is separate from user configuration. Frontend source is
  refreshed on launch, frozen Bun install reconciles dependencies, and
  uninstall leaves the cache in place.
- Bun 1.5.0 consumed the committed npm `package-lock.json` with
  `--frozen-lockfile` in a clean temporary directory (63 packages). No lockfile
  migration or dependency changes were needed.
- The task remains BLOCKED for a live Windows download and installed-wheel
  frontend launch. DNS resolves GitHub and the release-assets hostname, but
  curl fails at TCP connect to github.com:443 (curl 7, HTTP 000, ~0.9s); no
  HTTP response, redirect, or TLS handshake occurs. An installed wheel was
  inspected outside the checkout and exposes its entrypoint/assets, but the
  frontend did not launch because the fresh environment lacked
  `prompt_toolkit` and PyPI TCP access is denied. At this TASK-028 verification
  checkpoint Windows ARM64 had not yet been verified; TASK-031 later records
  the successful native renderer smoke run.
- Follow-up: the user supplied the official x64 archive (81,664,439 bytes),
  whose SHA256 matches the pin. The launcher provisioned from an empty isolated
  cache using those exact bytes served locally, reused the runtime on a second
  call, recovered a deliberately corrupted executable, and the source-checkout
  entrypoint started the UI with backend status connected. Fresh full wheel
  dependencies were installed from the trusted uv cache, and the installed
  entrypoint launched from outside the checkout with backend status connected.
  The installed backend protocol returned a correlated shutdown acknowledgement
  on protocol-only stdout and exited 0. Automated interactive UI graceful exit
  is still unverified.

- Local environment: Windows, Node v20.19.6, npm 11.21.3, no `bun` on PATH,
  uv 0.13.7, Python 3.14.6.
- `@opentui/core` 0.9.19 declares `engines.bun >=1.3.14` and
  `engines.node >=26.4.0`; optional native packages include
  `@opentui/core-win32-x64` and `@opentui/core-win32-arm64`.
- The local Node 20 runtime is unsupported for OpenTUI 0.9.19; no renderer
  startup was verified during TASK-001. TypeScript checking and pure Vitest
  reducer tests run successfully on the installed toolchain.
- Existing assessment (`docs/opentui-migration-assessment.md`) records that
  Windows ARM64 Core validation is not documented as passing and that the
  installer/wheel currently bundles no JS runtime or native OpenTUI assets.

### Supported runtime provisioned by TASK-002

- Pinned dev/test runtime: Bun `1.5.0` (x64 ZIP SHA256 verified), installed by
  `ui/scripts/ensure-bun.ps1` to a per-user directory
  (`%LOCALAPPDATA%\hashcode-dev-tools\bun-1.5.0\bun.exe` on this host);
  the script defines the x64 and ARM64 Windows assets with SHA256 checksums.
  On this Windows 11 x64 host the script returned the existing verified binary.
- `bun --version` -> `1.5.0`.
- `cd ui; bun run smoke` runs `scripts/smoke-renderer.tsx` using the official
  `@opentui/react/test-utils` `testRender` in-memory native renderer; it
  rendered the expected frame and exited 0 (`OpenTUI renderer smoke PASS`).
- `cd ui; npx tsc --noEmit` -> exit 0; `cd ui; npx vitest run` -> 3 tests pass
  (unchanged reducer tests). Node 20 remains sufficient for typecheck/Vitest,
  but renderer execution requires Bun (or Node >= 26.4.0 with ESM/FFI).
- Windows ARM64 native renderer smoke passed on GitHub-hosted runner
  `windows-11-vs2026-arm` in run `52553155035` (job `162600501193`, commit
  `401cbf3cddbdc437d60d74f5b8b82e586b0686c8`). The workflow verified native
  ARM64 OS/process architecture, Bun `1.5.0` from the pinned ARM64 asset and
  checksum, frozen frontend dependencies, and the expected renderer smoke frame
  with exit 0. This validates the renderer smoke gate; it does not represent a
  full interactive Windows ARM64 application E2E. Runtime bundling into the
  Python wheel/installer is recorded under TASK-028; installed-distribution
  validation is recorded under TASK-029. The TASK-030 default CLI switch is
  implemented and the user reports completing its installed default-entrypoint
  check. TASK-030 is marked DONE; its task record retains the full-suite PyPI
  setup error and the unreported exact process/exit-code details.

### JSONL protocol contract implemented by TASK-003

Authoritative TypeScript implementation: `ui/src/protocol.ts`. Python backend
and transport tasks must mirror this contract.

- **Envelope:** `{ version: 1, sequence, messageId, correlationId?, payload }`.
  - `version` must be numeric `1`.
  - `sequence` must be a non-negative safe integer; where a previous sequence
    is supplied (`lastSequence` / `validateSequence`), it must be strictly
    greater. Reducers/transports also enforce ordering across frames.
  - `messageId` must be a non-empty string, unique per writer stream.
  - `correlationId`, when present, must be a non-empty string. It is required
    for frontend `approval_response` (references the `approval_required`
    envelope `messageId`) and backend response events `command_result`,
    `session_list`, `session_deleted`, and `shutdown_ack` (references the
    request `messageId`). Optional on other events.
- **Backend events (`BackendEvent`):**
  - `hello`: `sessionId`, `cwd`, `model`, `provider`, `mode`, optional `theme`,
    optional `themes: string[]`.
  - Conversation: `user_message {id,text}`, `assistant_start {id}`,
    `assistant_delta {id,text}`, `assistant_end {id}`.
  - Tool lifecycle: `tool_start {id,name,summary,target?}`,
    `tool_update {id,summary}`, `tool_end {id,summary,success,outcome?}`
    where `outcome` is `completed|failed|denied|blocked|cancelled`.
  - Approvals: `approval_required {id,prompt,choices,stage?,tool?,target?,reason?,preview?,diff?,deletionChallenge?}`
    where `choices` is a non-empty subset of `once|session|reject` and
    `deletionChallenge` is `{kind: file|folder|project, expectedText, prompt?}`;
    `approval_resolved {id,choice,status: approved|rejected|cancelled, message?}`.
  - Lifecycle: `status {status: idle|thinking|responding|tool|approval|error|cancelled, detail?}`,
    `cancelled {reason?}`, `error {message, code?, detail?}`,
    `final_report {id, summary, details?, success}`, `shutdown_ack {reason?}`.
  - Sessions/themes: `session_updated {sessionId}`,
    `session_list {sessions: SessionInfo[]}`,
    `session_deleted {sessionId, message?}`,
    `theme_updated {theme, themes?}`. `SessionInfo` has required `id` and
    optional `active`, `cwd`, `title`, `updatedAt`, `messageCount`.
  - Commands: `command_result {name, success, output?, error?, exit?, clear?}`.
- **Frontend commands (`FrontendCommand`):**
  - `send_message {text}` (non-empty text).
  - `approval_response {id, choice, confirmation?, reason?}` (requires
    envelope `correlationId`).
  - `cancel {reason?}`.
  - `command {name, argument?}` where `name` matches `^[a-z][a-z0-9_-]*$`.
  - Session operations: `list_sessions`, `new_session`,
    `resume_session {sessionId}`, `delete_session {sessionId}`.
  - `shutdown {reason?}`.
- **Framing/helpers:** `encodeLine`/`encodeBackendEvent`/`encodeFrontendCommand`
  validate and emit exactly one newline-terminated JSON object (raw CR/LF in
  fields is JSON-escaped) and throw `ProtocolValidationError` on invalid
  input; `decodeLine`/`parseProtocolLine` never throw on malformed JSON or
  invalid payloads; `decodeBackendEventLine`/`decodeFrontendCommandLine`
  validate the expected direction. `validateBackendEvent`,
  `validateFrontendCommand`, `validatePayload`, `validateEnvelope`, and
  `validateSequence` return `ValidationResult` objects for transport/reducer
  use. Unknown payload types, wrong versions, invalid sequences, missing
  required fields, invalid enums/arrays, and missing required correlation ids
  are rejected.
- This protocol is independent of `events.jsonl`; the audit log is not part of
  the UI transport schema.

## Target architecture (NOT yet implemented)

```text
hashcode (Python CLI)
  -> interactive launcher selects frontend
       -> OpenTUI React app (owns terminal, layout, input, scrolling, theme)
            -> frontend transport client (JSONL over child stdin/stdout)
                 -> Python backend bridge process
                      -> presentation adapter + request broker
                           -> existing LangGraph runtime (LLM, tools, security,
                              approvals, sessions, undo)
```

- Frontend responsibilities: rendering, keyboard input, user interaction,
  terminal layout, message presentation, visual feedback, scrolling, themes.
- Python responsibilities: all application logic, LLM calls, tool validation and
  execution, permissions/approvals, session/checkpoint management, validation,
  undo, slash command semantics, and final reports.
- Transport: private child-process stdin/stdout, one JSON object per line,
  stdout reserved for protocol messages, diagnostics to stderr. Envelope
  carries protocol version, monotonic sequence, message id, optional
  correlation id, and validated payload. `events.jsonl` remains independent.
- Backend modes: legacy `RichPresentation`/prompt_toolkit adapters keep the
  existing CLI behavior; a JSONL presentation/request adapter drives the new
  frontend without Rich or prompt_toolkit touching stdout.
- Runtime distribution: a supported Bun/Node runtime and native OpenTUI assets
  must be packaged with or located reproducibly by the installed HashCode
  distribution before the default entrypoint switches.
