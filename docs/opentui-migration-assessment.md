# OpenTUI migration assessment

## Audit findings

- `hashcode` is a Python console script (`coding_agent.cli:main`) packaged as a universal wheel by uv. Setup, update, uninstall, session selection, and interactive launch all share this entry point.
- The interactive session owns a synchronous LangGraph loop in `cli._run_interactive_agent`. The graph's `user_input`, `direct_response`, approval, undo, and final-report paths call prompt_toolkit or Rich directly. `nodes._chat_with_events` also owns a Rich Live renderer for visible streaming.
- `events.py` is a redacted, append-only JSONL audit log. It intentionally omits user/assistant bodies and therefore cannot be replayed as the UI feed. Existing LLM streaming exposes visible content through an `on_content` callback; the tool runtime and approval manager have explicit execution boundaries.
- Persistent checkpoints are managed by `cli.py` and `graph/checkpoint_sqlite.py`; those should remain in Python. `/undo` routes through the graph and `ChangeJournal`, so approvals and undo need request/response bridge support rather than a replacement command implementation.
- The installer provisions Python and uv, but no JavaScript runtime or native UI assets. It supports Windows x64 and ARM64.

## Recommended boundary

Use a versioned JSONL protocol on a private child process's stdin/stdout. The OpenTUI host owns the terminal. The Python backend owns LangGraph, LLM calls, tools, permissions, sessions, and undo. Keep `events.jsonl` as an independent audit log. Explicit UI events should be emitted at observable lifecycle boundaries; the UI must not tail or parse the audit log.

The protocol needs monotonically increasing sequence numbers and stable message/tool IDs. The frontend reducer should ignore duplicate or out-of-order sequence numbers and update an existing assistant message for deltas. Approval and command requests must have correlated IDs. Stdout is protocol-only; diagnostics go to stderr. EOF or shutdown should cancel outstanding work and close child processes.

## Runtime and distribution facts

- Official OpenTUI 0.9.19 documentation accepts Bun 1.3.14+ or Node.js 26.4+; native Windows ARM64 requires Bun 1.4+.
- The docs list native Core packages for Windows x64 and ARM64. They report current Core tests on Windows x64, but do not report ARM64 acceptance. Node SEA acceptance is Linux x64 only.
- The local environment has Node.js 20.19.6 and no Bun. The OpenTUI package install warns that this Node version is unsupported. No actual renderer or Windows Terminal test can be run in this environment.
- OpenTUI's documented deploy paths require Bun at the target, a Bun executable built per platform/architecture, or a Node ESM runtime at the accepted version. The current Python wheel/installer has no tested strategy for including those runtime assets. A source launcher that assumes a developer-installed Bun would break the stated installation contract.

## Work started

`ui/` now contains an OpenTUI 0.9.19 + React 19 frontend shell, an initial versioned JSONL envelope and event/command types, and a reducer that maintains messages by stable IDs and ignores repeated sequence numbers. It is only a frontend foundation: it is not connected to Python, does not yet implement the full command/approval/streaming lifecycle, and must not be selected as the default CLI until the backend bridge and runtime packaging are complete.

## Required next implementation steps

1. Refactor visible output and input at graph/UI boundaries into explicit presentation and request interfaces, including approval, undo, direct responses, tool lifecycle, and final reports.
2. Add a Python backend mode with protocol-only stdout, correlated command handling, streaming deltas, cancellation, and process cleanup.
3. Finish the React UI interaction model and automated reducer/rendering/layout tests using OpenTUI testing utilities.
4. Select and build a self-contained Bun/Node runtime distribution for Windows x64 and ARM64; exercise the actual installed wheel and installer on both targets.
5. Switch the no-argument CLI launch only after the UI bridge passes the installed-distribution and Windows Terminal checks; keep setup/update/uninstall/session flags on the Python CLI.
