# HashCode Phase 2 Audit — Post-Implementation Opportunities

**Status:** In progress; P2-02 (session-scoped `/undo`) is implemented. The
remaining P2-01 and P2-03 through P2-05 items are proposals.

**Scope:** Verified gaps remaining after Phase 1 (TASK-01 through TASK-11)
completed. This audit reuses the Ground Rules from
`IMPLEMENTATION_PLAN.md`: keep LangGraph as the orchestrator, add no new
frameworks/dependencies without explicit approval, preserve all security and
approval boundaries, never store or expose private chain-of-thought, and do
not trade correctness for token savings.

## Verified Findings

### P2-01 — Session state is process-local only
- `graph/builder.py` compiles with `MemorySaver`; checkpoints exist only in
  the current process.
- `cli.py` creates a random `thread_id` at every startup, so a new process
  cannot resume an interrupted task or retain session context.
- **Impact:** Important for long tasks, crashes, and user restarts.
- **Proposed direction:** Optional persistent checkpoint store (for example a
  standard-library SQLite-backed checkpointer if compatible with the installed
  LangGraph version) with explicit session IDs/resume controls. Must preserve
  per-task state reset and session-scoped change journal semantics.

### P2-02 — Rollback exists internally but is not user-accessible
- Conflict-aware rollback is implemented in `tools/change_tracker.py`,
  `graph/nodes.py:rollback_changes`, and session-level rollback APIs, but
  there is no CLI flag, slash command, or graph route exposing it.
- At audit time the slash command set was `/help`, `/theme`, `/mode`,
  `/thinking`, `/activity`, `/status`, `/tools`, `/clear`, `/exit`.
- **Impact:** Users cannot undo an approved agent change without manual file
  restoration; cross-process undo also depends on P2-01.
- **Proposed direction:** Add a session-scoped `/undo` (or `/rollback`) slash
  command with conflict reporting and confirmation, reusing the existing
  journal rather than adding a new change mechanism.

### P2-03 — Cancellation is modeled but not wired to the interactive loop
- `run_agent_loop` accepts `cancel_event` and returns a `cancelled` outcome,
  and routing tests cover it, but the CLI does not create or set a cancel
  event around `graph.invoke`.
- `KeyboardInterrupt` is handled during prompt input, not while the graph or
  tool loop is running.
- **Impact:** Ctrl+C during long model/tool work may terminate the process
  abruptly instead of producing the bounded cancelled outcome and safe final
  report.
- **Proposed direction:** Wire an interrupt handler to a cancellation flag or
  event with clear UX, ensuring pending approvals/tool calls still respect
  safety boundaries.

### P2-04 — No provider-reported token usage or cost visibility
- `LLMClient.chat_with_tools` normalizes content, tool calls, and
  `finish_reason` but drops response `usage` data.
- Diagnostics report estimated context tokens and compaction usage only; no
  actual prompt/completion/total token counts are emitted or shown.
- **Impact:** Users cannot inspect real token consumption or compare
  efficiency changes from Phase 1.
- **Proposed direction:** Capture provider `usage` metadata where available,
  emit content-free per-request totals, and show a compact session summary
  without logging prompts or responses.

### P2-05 — Project instructions are single-file only
- `context/instructions.py` loads only the first existing file from
  `AGENTS.md`, `CLAUDE.md`, `.cursorrules`, Copilot instructions, `.cursor/rules`,
  or `README.md`.
- There is no project/global hierarchy, path-scoped rules, or explicit
  indication when lower-precedence instruction files are ignored.
- **Impact:** Teams using multiple instruction files (for example root
  `AGENTS.md` plus nested module rules) only get one file.
- **Proposed direction:** Bounded, deterministic instruction layering
  (global → project root → nested path), clearly labeled untrusted with size
  caps and precedence notes. Keep this lower priority than P2-01/P2-02.

## Suggested Priority

| Order | Task | Priority | Dependencies |
| --- | --- | --- | --- |
| 1 | P2-01 Persistent session/checkpoint storage | High | None (evaluate standard library vs existing deps) |
| 2 | P2-02 User-facing `/undo` rollback command | High | P2-01 for cross-process use; session-only version can land first |
| 3 | P2-03 Wire cancellation through CLI and graph invocation | Medium | None |
| 4 | P2-04 Provider usage/token accounting | Medium | None |
| 5 | P2-05 Layered project instruction loading | Low/Medium | None |

## Implementation Status

| Task | Status | Notes |
| --- | --- | --- |
| P2-01 Persistent session/checkpoint storage | Proposed | Awaiting storage/compatibility decision |
| P2-02 User-facing `/undo` rollback command | Implemented | Session-scoped `/undo` with tracked-change preview, confirmation, conflict reporting, journal reuse, and `rollback`/`rollback_cancelled` events |
| P2-03 Wire cancellation through CLI and graph invocation | Proposed | — |
| P2-04 Provider usage/token accounting | Proposed | — |
| P2-05 Layered project instruction loading | Proposed | — |

## Explicit Non-Goals for Phase 2 Kickoff

- No new frameworks, workflow engines, or model providers.
- No MCP, subagent framework, or OS sandbox until separately scoped.
- No change to permission ordering, approval requirements, path boundaries,
  Git inspection gate, or typed deletion confirmations.
- No storage/display of private chain-of-thought.

## Next Task

P2-02 is complete. The next recommended candidate is **P2-01** if durable
cross-process sessions are the priority, or **P2-03** for bounded Ctrl+C
cancellation during active runs. P2-01 needs a dependency/compatibility check;
P2-03 can build on the existing `cancel_event` loop support.
