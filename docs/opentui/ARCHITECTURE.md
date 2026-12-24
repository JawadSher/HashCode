# OpenTUI Migration Architecture

This document separates the **verified current architecture** from the
**target architecture**. Nothing under "Target architecture" is implemented
unless it also appears under "Current implemented state".

## Current implemented state (as of TASK-001)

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

### Existing OpenTUI frontend (`ui/`)

- Dependency versions: `@opentui/core` 0.9.19, `@opentui/react` 0.9.19,
  React 19.2, TypeScript 5.9, Vitest 4.1.12.
- `ui/src/main.tsx` is a frontend-only static shell: header, welcome text,
  message list from local initial state, uncontrolled `textarea`, status bar.
  It has no backend process, no event subscription, no command submission, no
  theme module, and no keyboard handlers beyond defaults. Colors are inline.
- `ui/src/protocol.ts` defines protocol version `1`, a small `BackendEvent`
  union, `FrontendCommand` union, `Envelope<T>` as
  `{ version, sequence, payload }`, plus minimal `decodeLine`/`encodeLine`.
  There are no correlation IDs and no per-payload runtime validation.
- `ui/src/state.ts` defines `AppState` and `applyEvent`; it handles messages by
  stable ID, ignores duplicate/older sequence numbers, appends assistant
  deltas, and updates basic status/error fields. It lacks tool activity,
  approval request/choice state, sessions, themes, command results, and final
  reports.
- `ui/src/state.test.ts` contains 3 passing reducer tests.
- `ui/package.json` scripts require Bun (`bun src/main.tsx`) for dev/start.
  There is no OpenTUI testing-library test configuration yet.

### Runtime baseline verified by TASK-001

- Local environment: Windows, Node v20.19.6, npm 11.21.3, no `bun` on PATH,
  uv 0.13.7, Python 3.14.6.
- `@opentui/core` 0.9.19 declares `engines.bun >=1.3.14` and
  `engines.node >=26.4.0`; optional native packages include
  `@opentui/core-win32-x64` and `@opentui/core-win32-arm64`.
- The local Node 20 runtime is unsupported for OpenTUI 0.9.19; no renderer
  startup was verified. TypeScript checking and pure Vitest reducer tests run
  successfully on the installed toolchain.
- Existing assessment (`docs/opentui-migration-assessment.md`) records that
  Windows ARM64 Core validation is not documented as passing and that the
  installer/wheel currently bundles no JS runtime or native OpenTUI assets.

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
