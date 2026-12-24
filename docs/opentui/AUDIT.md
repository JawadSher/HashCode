# OpenTUI Migration Audit (TASK-001)

Verified on 2026-12-24 from the repository working tree:
branch `main`, HEAD `a8b8ea6`, only untracked file `UI_UPGRADE.md` (preserved,
not modified). This audit records facts only; no application source was
changed.

## 1. Verified baseline

| Check | Command | Actual result |
|---|---|---|
| Runtime versions | `node --version`, `npm --version`, `bun --version`, `uv --version`, `uv run python --version` | Node `v20.19.6`, npm `11.21.3`, `bun` not found on PATH, uv `0.13.7`, Python `3.14.6` |
| OpenTUI package | Inspect `ui/node_modules/@opentui/core/package.json` and `@opentui/react/package.json` | `@opentui/core` 0.9.19 requires `bun >=1.3.14`, `node >=26.4.0`; optional native packages include `@opentui/core-win32-x64` and `@opentui/core-win32-arm64` |
| TypeScript | `cd ui; npx tsc --noEmit` | Passed, exit 0, no diagnostics |
| Frontend tests | `cd ui; npx vitest run` | 1 file passed, 3 tests passed (Vitest 4.1.12) |
| Python tests | `uv run python -m unittest discover -s tests` | `Ran 527 tests in 100.315s`, `OK (skipped=2)` |

Observed runtime limits:

- Local Node 20.19.6 is below the installed OpenTUI package's supported Node
  range, and Bun is not installed. OpenTUI renderer startup/rendering was
  therefore **not** verified in this baseline. Only TypeScript checking and pure
  reducer tests were executed under Node 20.
- `ui/package.json` `dev`/`start` scripts invoke `bun`; no supported runtime is
  currently provisioned by the repository or Python installer.
- `docs/opentui-migration-assessment.md` records that Windows ARM64 OpenTUI
  validation is not documented as passing, and that the installer currently
  provisions neither a JS runtime nor frontend/native UI assets. Those claims
  remain constraints until TASK-002/TASK-028 verify or resolve them.

### Update after TASK-002 (2026-12-24)

The local runtime blocker above was resolved for Windows x64 development:

- Pinned Bun `1.5.0` is provisioned by `ui/scripts/ensure-bun.ps1` (SHA256
  verified download; per-user/local dir; supports Windows x64 and ARM64 asset
  metadata). On the audit host it installed to
  `C:\Users\jawad\AppData\Local\hashcode-dev-tools\bun-1.5.0\bun.exe` and
  reported `1.5.0`.
- A real in-memory OpenTUI renderer smoke check was added at
  `ui/scripts/smoke-renderer.tsx` (run via `cd ui; bun run smoke`) using
  `@opentui/react/test-utils` `testRender`; it rendered the expected frame,
  printed `OpenTUI renderer smoke PASS`, and exited 0.
- Typecheck and Vitest remained passing after including `scripts/` in
  `ui/tsconfig.json`.
- Windows ARM64 renderer execution is still unverified on this x64 host, and
  Python wheel/installer runtime packaging remains unresolved in TASK-028.

## 2. Current architecture summary

- Entrypoint: `pyproject.toml` maps `hashcode` and `coding-agent` to
  `coding_agent.cli:main`.
- Interactive CLI: `cli._run_interactive_agent` (`src/coding_agent/cli.py`
  278-348) renders a Rich header and repeatedly invokes the compiled LangGraph
  application. `user_input` is the graph entry node.
- Graph (`src/coding_agent/graph/builder.py`, `edges.py`): routes from
  `user_input` to `direct_response`, `analyze_request` -> `inspect_project` ->
  `investigate_error`/`research_problem`/`agent_loop` ->
  `propose_solution`/`request_approval`/`apply_changes`/`validate_changes`/
  `prepare_next_task`/`final_report`.
- Business logic ownership (Python): LangGraph state/checkpoints, LLM calls,
  tool registry/validation/execution, permission policy and approvals,
  validation, change journal/undo, session persistence, slash-command
  semantics, audit logging.
- Audit log: `src/coding_agent/events.py` writes redacted metadata-only records
  to `events.jsonl` (`emit_event`, `emit_debug`; debug diagnostics to stderr).
  It intentionally omits request/response bodies and is not a live UI feed.
- Frontend (`ui/`) is a frontend-only OpenTUI 0.9.19 + React 19 shell with a
  minimal protocol/state reducer and no connection to Python.

## 3. Direct UI coupling inventory (Python)

All paths below are under `src/coding_agent/`. Line numbers are from the audited
tree.

| File / lines | Direct interaction | Effect / migration requirement |
|---|---|---|
| `graph/nodes.py` 60-90 | Imports `ui.activity` (`activity`, `render_tool_activity`, `reset_thinking`, `toggle_tool_activity`), `ui.console.console`, `ui.markdown.style_markdown`, `ui.prompts` (`command_help`, mode globals, `parse_command`, `prompt_input`, `set_mode`), `ui.theme.THEMES`, `ui.theme_manager.theme_manager`, and `ui.components` render/status helpers | Graph nodes cannot run under a JSONL presentation adapter until these calls go through the presentation/request boundary (TASK-005–007) |
| `graph/nodes.py` 125-201 | `_chat_with_events` builds Rich `Live`, `Spinner`, `Group`, `Text` (151-180); in terminal mode updates `Live` from `on_content`; non-visible path uses `activity(...)` (184-196) | Visible streaming display must move to presentation streaming events (TASK-005/TASK-012); must not write Rich output to protocol stdout |
| `graph/nodes.py` 348-515 | `user_input`: `position_composer_at_bottom()`, `prompt_input("\n")` (357-358), `console.print` for EOF/exit/help/theme/mode/thinking/activity/status/clear/unknown (360-424), direct command side effects (`theme_manager.select`, `set_mode`, `toggle_tool_activity`, `_undo_session_changes`), `begin_conversation()`/`render_user_message` (436-438), run-level `prompt_input` approval (495-505) | Split into request broker (TASK-006), command service (TASK-007), presentation rendering (TASK-005); preserve prompt mode/state semantics |
| `graph/nodes.py` 531, 570, 794, 950, 1060, 1659, 1793, 2345, 2556 | `status(...)` calls | Route through presentation status events (TASK-005/008) |
| `graph/nodes.py` 1808-2072 | `request_approval` prints mode denial/solution/operations/diffs and calls `policy.confirm_approval` / `_policy(state).confirm_stage` (`_approve_deletion` 2054-2072) which reaches `ApprovalManager` | Approval text/preview/decisions must go through presentation/request broker and correlated frontend approval flow; preserve typed deletion safety (TASK-006/011/023) |
| `graph/nodes.py` 2608-2736 | `validate_changes` prints verification/test/lint output, `_undo_session_changes` prints undo/change summaries and calls `prompt_input` for confirmation (2725) | Present verification/undo/confirmation through presentation/request boundary (TASK-005/006) |
| `graph/nodes.py` 2826, 2931-2994 | `prepare_next_task` prints next task; `final_report` calls `render_response`, `render_error`, `render_task_summary` | Emit final response/report through presentation (TASK-005); bridge emits final report event |
| `graph/nodes.py` 1473-1498, 2529-2671 etc. | Graph wraps `run_agent_loop` in `activity(...)` and renders returned `tool_activity` after loop | Live tool lifecycle events needed at runtime boundaries (TASK-008); legacy summary remains via adapter |
| `permissions/approval.py` 90-181 | `ApprovalManager.prompt` imports/pauses `ui.activity`; `_prompt_paused` imports `ui.prompts.prompt_input`, renders `render_approval` from `ui.components`, prompts for once/always/no and typed deletion (`DELETE`, `DELETE <project>`) via terminal | Replace direct Rich/prompt_toolkit access with request broker/legacy adapter; keep all parsing/validation rules (TASK-006) |
| `permissions/engine.py` 570-741 | `PermissionPolicy.confirm_approval`/`confirm_stage`/`confirm_command` delegate to `ApprovalManager`; callers include `runtime/tool_executor.py` 745 | Runtime approval gate must remain mandatory in backend mode; no bypass |
| `runtime/tool_executor.py` 444-889 | Emits audit `emit_event`/`emit_debug` for call/selection/validation/permission/approval/execution; calls `policy.confirm_approval(request)` at 745; no UI observer hooks | Add presentation lifecycle hooks without changing audit/security behavior (TASK-008); approvals flow through TASK-006/010/011 |
| `runtime/agent_loop.py` 560-967 | Calls `chat_with_tools` (597-604), validates/executes tool calls via `execute_tool_calls`, appends `tool_activity` entries (841-869), returns result; no direct Rich calls | Tool activity currently summarized after loop; live events need runtime hooks (TASK-008); streaming tool-aware flow needed for visible tokens (TASK-012) |
| `ui/prompts.py` 76-742 | prompt_toolkit `PromptSession`, custom input/layout/completer/key bindings; `_plain_input` uses `builtins.input` and `console.print` (585-591); `prompt_input` creates/uses session and prints cancellation warnings (644-709); `parse_command`, `command_help`, mode override globals, slash command help list | Legacy-only adapter; backend must not invoke prompt_toolkit or write these messages to stdout (TASK-006/007) |
| `ui/console.py` 9-29 | `make_console` builds Rich `Console` writing to `sys.stdout` by default; global `console`, `refresh_console` | Backend mode must never use this console for protocol stdout; diagnostics go to stderr |
| `ui/components.py` (~554 lines) | Rich rendering for header/welcome/composer/messages/approval/task summary/task report/tool activity/command palette/verification; many `console.print` calls | Legacy adapter implements rendering via these; future frontend renders equivalents from protocol events (TASK-005/019–024) |
| `ui/activity.py` 37-126, 148-267 | Threaded spinner writes `\r\x1b[K...` directly to `sys.stdout` (65-93); `pause_activities` writes stdout escape when clearing (115-117); `ThinkingDrawer`/`toggle_tool_activity` print via Rich console (159-182, 232-267) | Backend mode must not start spinner/terminal control writes; status/tool lifecycle should be events; terminal cleanup matters on shutdown (TASK-008/013) |
| `cli.py` 239-275, 278-348, 361-381 | Session list/delete helpers print to stdout; `_run_interactive_agent` imports `render_header`, `console`, `get_mode`/`set_mode`, prints session/resume/errors; `main` parses session flags and interactive setup/update/uninstall | Session operations need shared service (TASK-009) and protocol exposure (TASK-014); keep setup/update/uninstall/session flags working; no default switch until TASK-030 |
| `distribution.py` 636-644 | Installer accepts `confirm`/`input` callable for interactive setup/update/uninstall confirmation | Outside live interactive agent bridge; preserve existing setup/update/uninstall behavior and tests |
| `events.py` 85-272 | `emit_event` redacts known secrets/long values and appends `events.jsonl`; `emit_debug` logs only in debug mode; `emit_event("run_started")` etc. | Keep as independent audit log; do not tail/serialize as live UI feed (protocol requires explicit events) |
| `llm.py` 160-225, 245-329 | `chat`/`stream_chat` support `on_content` visible delta callback (ignoring reasoning); `chat_with_tools` is non-streaming and returns normalized content/tool calls | Presentation can use `on_content` for classic paths (TASK-005); tool-loop streaming/tool-call delta support needed (TASK-012) with validation preserved |

Additional graph/CLI coupling notes:

- `cli.create_initial_state` (44-55) reads prompt mode override globals from
  `ui.prompts`; this global mode state is shared with `/mode` handling and must
  stay consistent when command handling moves to a service.
- `theme_manager` persists theme selection in user JSON config via
  `paths.user_json_config_file`; `/theme` mutates Rich console theme via
  `active_console.push_theme` (`graph/nodes.py` 384-386). Backend mode needs an
  equivalent theme-update event without Rich.
- `ui.console`/`ui.activity`/`ui.components` are module-level globals imported
  directly by nodes and approval code; presentation injection must account for
  existing tests that patch these modules/functions.

## 4. Integration seams and constraints

1. **Presentation boundary (output):** Graph nodes, approval prompts, runtime
   status/tool lifecycle, and CLI session/header output need a Python
   presentation interface. Legacy `RichPresentation` keeps current behavior;
   JSONL backend presentation emits protocol events and never writes terminal
   bytes to stdout.
2. **Request boundary (input):** Composer input, run approval, per-operation
   approval, typed deletion confirmation, and undo confirmation are blocking
   calls in Python today. They need stable request IDs and correlated
   frontend response handling while preserving exact validation rules in
   Python.
3. **Command boundary:** Slash commands are currently embedded in `user_input`
   and mix parsing, state updates, theme/mode globals, undo, and terminal
   writes. A command service returning structured outcomes lets legacy/backend
   adapters share semantics (TASK-007).
4. **Tool/status lifecycle:** The runtime already has safe boundaries around
   validation/permission/approval/execution; hooks there can emit start/update/
   end events with stable call IDs without reading `events.jsonl` (TASK-008).
5. **Streaming:** Classic nodes call `stream_chat` with `on_content`; the agent
   loop uses non-streaming `chat_with_tools`. Visible token streaming in the
   tool loop requires extending the LLM/runtime path while keeping tool-call
   parsing/validation intact (TASK-012).
6. **Sessions:** `cli.py` and `graph/checkpoint_sqlite.py` own persistence;
   extract shared service (TASK-009) and protocol operations (TASK-014).
7. **Stdout isolation:** `events.py` writes only to `events.jsonl` (with debug
   diagnostics to stderr), but `ui.console`/`ui.activity`/CLI helpers write to
   stdout. Backend mode must avoid those adapters entirely and capture/protect
   protocol stdout; diagnostics go to stderr.
8. **Process lifecycle:** Backend runs graph work and waits for approvals/input;
   needs worker thread plus reader/dispatcher, cancellation, shutdown/EOF
   handling, and deterministic unblocking of pending requests (TASK-010/011/
   013).
9. **No mock business logic:** Frontend must render protocol state and send
   commands only; Python keeps permission checks, approval validity, tool
   execution, sessions, validation, and undo.

## 5. Existing frontend (`ui/`) audit

| File | Current implementation | Gaps / implications |
|---|---|---|
| `ui/package.json` | `@opentui/core` + `@opentui/react` 0.9.19, React 19.2, TypeScript 5.9, Vitest 4.1.12; scripts use `bun` for dev/start, `tsc --noEmit`, `vitest run` | No supported runtime provisioned; no build/launch integration with Python; scripts require Bun locally |
| `ui/src/main.tsx` (1-54) | Static `App` renders header, welcome or message list from `useState(initialState)` without setter, uncontrolled `textarea` (`initialValue=""`), status row; hardcoded inline `theme` object and error color `#D97777`; calls `createCliRenderer`/`createRoot` at module top level | No backend client, no event handling, no command submission, no keyboard handlers, no theme module, no modular components, no state updates; not acceptable final UI |
| `ui/src/protocol.ts` (1-42) | `PROTOCOL_VERSION = 1`; `BackendEvent` union for hello/user/assistant/tool/approval/status/session/error/cancelled; `FrontendCommand` for send/cancel/approval/command/shutdown; `Envelope<T> = {version, sequence, payload}`; `decodeLine` checks version/sequence/payload only; `encodeLine` adds newline | Missing correlation IDs/message IDs, strict per-payload validation, many required event/command categories (theme/command results/final report/session operations/tool progress fields/deletion challenge details); malformed payloads accepted; no framing robustness tests |
| `ui/src/state.ts` (1-56) | `Message` role user/assistant/tool/error/text/streaming; `AppState` has messages/status/detail/session metadata/lastSequence; `applyEvent` ignores non-increasing/invalid sequences, handles hello, user_message, assistant start/delta/end, tool start/update/end, status, error, cancelled, approval_required (status/detail only), session_updated | Missing structured tool activities, pending approvals/choices/details/resolution, themes, sessions list, command feedback, final report, connection state; error fixed ID uses sequence; approval cannot be answered from state; needs comprehensive tests |
| `ui/src/state.test.ts` (1-32) | 3 tests: sequence ordering/duplicate ignore, assistant streaming updates one message, stable ID dedup | Only reducer basics covered; no protocol/transport/component/renderer/interaction tests |
| `ui/node_modules/@opentui/*` (0.9.19) | Installed packages with Node/Bun exports and native optional platform packages | Requires supported runtime for real renderer/testing; inspect actual API before using (TASK-002+) |

## 6. Runtime and Windows compatibility findings

- OpenTUI 0.9.19 package engines: Bun `>=1.3.14`, Node `>=26.4.0`.
- Optional native packages include Windows x64 (`@opentui/core-win32-x64`) and
  Windows ARM64 (`@opentui/core-win32-arm64`).
- Current environment at audit time: Windows, Node 20.19.6, no Bun. Therefore:
  - TypeScript typecheck and pure Vitest reducer tests are verified.
  - Actual renderer startup/render behavior was not verified at TASK-001; it
    was subsequently verified on Windows x64 with Bun 1.5.0 in TASK-002 (see
    update above). Windows ARM64 execution remains unverified.
- Existing assessment facts to re-verify in TASK-002/028/029:
  - Official docs accept Bun 1.3.14+ or Node 26.4+; Windows ARM64 native Core
    requires Bun 1.4+ per the assessment and ARM64 acceptance is not reported.
  - Node SEA acceptance reported Linux x64 only.
  - Current Python wheel/installer has no strategy for bundling JS runtime or
    native OpenTUI assets; a source launcher requiring globally installed Bun
    would break end-user installation expectations.
- Per `UI_UPGRADE.md` section 14, the default `hashcode` CLI must not switch to
  OpenTUI until integration and packaged Windows validation pass.

## 7. Risks and open questions for upcoming tasks

- **Protocol contract duplication:** TypeScript and Python validators must
  agree; keep a single documented schema and shared test vectors/fixtures where
  practical (TASK-003/010/011).
- **Stdout safety:** Rich console/spinner and any `print` in imported modules
  can corrupt protocol stdout. Backend mode needs explicit output isolation and
  tests asserting stdout is JSONL-only (TASK-010/011/015).
- **Blocking input inside graph:** `user_input` is the graph entry node, so the
  backend must either keep it as the request point via a blocking presentation
  broker or route carefully without breaking checkpoints/state carry; TASK-011
  should preserve existing graph/checkpoint behavior.
- **Streaming tool calls:** `chat_with_tools` non-streaming; must not bypass
  normalization/validation when adding streaming (TASK-012).
- **Thread/process lifecycle:** waiting approvals/input, cancellation, and
  Ctrl+C/EOF must not hang or leak threads/processes (TASK-013/026).
- **Runtime/packaging:** supported runtime must be reproducibly provisioned and
  packaged; Windows ARM64 claims must remain accurate (TASK-002/028/029).
- **Legacy regressions:** every refactor must keep existing 527 Python tests
  (2 skipped) and CLI commands working until the final gated switch.

## 8. Audit conclusion

The repository has a working Rich/prompt_toolkit interactive Python agent with
well-defined runtime boundaries but direct UI coupling across graph,
permissions, and CLI modules. The `ui/` OpenTUI app is only a static frontend
foundation. The migration requires, in order: supported runtime/tooling,
hardened protocol, Python presentation/request/command boundaries, Python JSONL
bridge with streaming/cancellation/sessions, full state-driven frontend,
integration tests, runtime packaging, Windows validation, and finally the
default CLI switch.
