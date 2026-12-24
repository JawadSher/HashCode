# OpenTUI Migration Architecture

This document separates the **verified current architecture** from the
**target architecture**. Nothing under "Target architecture" is implemented
unless it also appears under "Current implemented state".

## Current implemented state (updated through TASK-004)

### Runtime and entrypoint

- Python package: `coding_agent`, version `1.0.0`, requires Python >= 3.14.
- Console scripts: `hashcode` and `coding-agent` both point to
  `coding_agent.cli:main` (`pyproject.toml`).
- No-argument CLI calls `_run_interactive_agent` in
  `src/coding_agent/cli.py`, which renders the Rich header and invokes the
  compiled LangGraph application in a synchronous loop.
- Existing CLI flags include `--version`, `--session`, `--new-session`,
  `--list-sessions`, `--delete-session`, plus `setup`, `update`, and
  `uninstall` subcommands.
- Persistent sessions use SQLite checkpoints via
  `build_checkpoint_saver`/`SQLiteCheckpointSaver`; interactive sessions
  default to an in-memory checkpointer unless persistence is configured.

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
  them to the graph node, which renders them after the loop.
- `llm.py` wraps Groq. `chat(..., stream=True)`/`stream_chat(...)` accept an
  `on_content` callback; `chat_with_tools(...)` currently returns a complete
  normalized response and is not streaming.
- `permissions/engine.py` classifies calls and exposes
  `PermissionPolicy.confirm_approval`, which uses `ApprovalManager`.
- `events.py` writes a redacted append-only `events.jsonl` audit log. It omits
  user/assistant bodies and is not a UI event feed.
- Direct Rich/prompt_toolkit coupling still exists in `graph/nodes.py`,
  `permissions/approval.py`, `ui/*`, and the CLI interactive loop. See
  `AUDIT.md` for the full inventory.

### Legacy terminal UI

- `src/coding_agent/ui/` contains Rich console/components/markdown/formatter/
  logo/themes and prompt_toolkit composer/prompt handling (`prompts.py`).
- `ui/activity.py` owns a threaded spinner that writes directly to
  `sys.stdout`, plus an in-memory tool-activity drawer.
- `ui/prompts.py` owns prompt_toolkit `PromptSession`, slash completion, mode
  override globals, and plain `input()` fallback.
- `ui/theme_manager.py` persists the selected Rich theme name in the user
  JSON config file.
- Slash commands (`/help`, `/theme`, `/mode`, `/thinking`, `/activity`,
  `/tools`, `/status`, `/undo`, `/clear`, `/exit`) are handled inline inside
  the graph's `user_input` node.

### Presentation boundary implemented by TASK-004

- New package `src/coding_agent/presentation/` introduces the neutral
  Python presentation boundary. It is not yet referenced by any caller;
  graph/runtime/approval code still calls `coding_agent.ui` directly until
  TASK-005 through TASK-008 route them through it.
- `presentation/base.py` — the interface module. Imports no Rich or
  prompt_toolkit (enforced by tests; `AgentState`/`ApprovalRequest`/
  `ApprovalOutcome` are `TYPE_CHECKING`-only). Defines:
  - `Presentation` (`@runtime_checkable` Protocol): `render_header`,
    `begin_conversation`, `position_composer`, `clear`,
    `render_user_message`, `render_response`, `render_markdown`,
    `render_error`, `status`, `render_verification`, `render_task_summary`,
    `render_final_report`, `render_tool_activity`,
    `render_command_palette`, `render_approval`, `command_output`,
    `streaming(title, visible)`, and blocking request hooks
    `request_input` / `request_approval`.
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
  visible terminal path uses Rich `Live`+`Spinner`+`Group`; otherwise it
  wraps `ui.activity` and drops appended chunks, matching the current
  fallback. `request_approval` delegates to
  `ApprovalManager().prompt(request, input_fn=...)`; `request_input`
  delegates to `ui.prompts.prompt_input`. No business logic is
  duplicated.
- `presentation/__init__.py` re-exports the interface only; the adapter is
  exposed lazily via module `__getattr__` so importing the package does not
  load terminal libraries.
- `tests/test_presentation.py` (18 tests) enforces interface purity (AST
  scan + fresh-interpreter load of `base.py`), lazy adapter export, context
  accessor isolation, delegation-equality with direct UI calls for all
  render/status paths, streaming fallback behavior, and approve/reject
  delegation via injected input.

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

### Runtime baseline verified by TASK-001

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
- Windows ARM64 native renderer execution is still not validated on this x64
  host; genuine ARM64 CI verification is tracked as future task TASK-031, and
  no ARM64 support is claimed until it passes. Runtime bundling into the Python
  wheel/installer remains TASK-028 (dependency TASK-002 now satisfied), and
  installed-distribution validation remains TASK-029. The default `hashcode` CLI
  is still unchanged.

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
