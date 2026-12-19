# Progress

Last updated: 2026-12-19

## Task status

| Task ID | Phase / Title | Status | Last updated | Notes |
|---|---|---|---|---|
| T-001 | Phase 1: Remove legacy `response.md` transcript logging | `DONE` | 2026-12-18 | Removed `response_log.py`, config path, all writes/reset calls, UI/docs/test references; added regression tests. Full suite: 335 passed, 5 pre-existing `test_ui` failures (also fail at HEAD `36ae1a0`), 2 skipped. |
| T-002 | Explicit workflow outcomes and bounded loop fallback | `DONE` | 2026-12-18 | Added typed loop/proposal/apply outcomes; routed every outcome without parsing display status; stopped no-change loops terminate without proposal/edit LLM calls and stopped changed loops validate. Targeted 153 tests passed; full suite 353 passed, same 5 baseline `test_ui` failures, 2 skipped. |
| T-003 | Reset per-task workflow state safely between sub-tasks | `DONE` | 2026-12-18 | Centralized task defaults/reset in `state.py`; CLI and `prepare_next_task` now share model-derived defaults; clears `dependency_info`/`target_file` and all other per-task fields while preserving documented session fields. Added 7 tests; full suite 358 passed, same 5 baseline `test_ui` failures, 2 skipped. |
| T-004 | Session-safe event logging and non-fatal diagnostics | `DONE` | 2026-12-18 | Kept shared `events.jsonl` append-only with `run_id`/`session_id` attribution, `run_started` markers, locked atomic line writes, hardened `read_events`, and first-failure stderr/status diagnostics. Added 7 tests; targeted 120 + packaging 6 passed; full suite 365 passed, same 5 baseline `test_ui` failures, 2 skipped. |
| T-005 | Wire retry configuration and emit retry metadata | `DONE` | 2026-12-18 | Wired `MAX_RETRIES` into dynamic `AgentState.max_retries` and initial/CLI state defaults; added best-effort metadata-only `llm_retry`/`llm_retry_exhausted` events for transient provider retries and exhaustion. Added 6 tests; targeted 157 passed; full suite 371 passed, same 5 baseline `test_ui` failures, 2 skipped. |
| T-006 | Resolve `@mentions` against the approved project directory | `DONE` | 2026-12-19 | Unified project-root resolution in `inspect_project`; target/mention extraction and `resolve_mentions` use the resolved project directory via `resolve_project_path`, preserving boundary/secret skips. Added 3 tests; targeted 154 passed; full suite 381 tests: 374 passed, same 5 baseline `test_ui` failures, 2 skipped. |
| T-007 | Bound classic proposal and operation-generation prompts | `DONE` | 2026-12-19 | Added weighted `assemble_bounded_prompt()` and routed classic proposal, operation-generation, and error-investigation prompts through it; target content prioritized, correction evidence preserved, strict token clamp with markers. Added 7 tests; targeted 179 passed; full suite 388 tests: 381 passed, same 5 baseline `test_ui` failures, 2 skipped. |
| Validation pass | Full-suite, A-E scenario, security/permissions, and observability validation | `DONE` | 2026-12-19 | Fixed F-012 (composer width/hint), F-013 (startup mode override leak), F-014 (multi-subtask session journal loss); added regression tests. Full suite: 391 tests in 85.532s, OK (skipped=2). Scenarios A-E, security, and observability checks passed; no production project files modified by validation. |

## Execution log

### 2026-12-18 — T-001 (DONE)

- Completed Phase 0 audit and created `docs/workflow-reliability/` tracking
  system.
- Findings F-001 and F-010 mapped to T-001.
- Implementation completed:
  - deleted `src/coding_agent/response_log.py` and generated root `response.md`;
  - removed `RESPONSE_LOG_PATH` from `config.py`;
  - removed all `response_log` imports/calls from `llm.py`, `cli.py`, and
    `graph/nodes.py` while keeping `reset_events()` and event logging;
  - updated `paths.py`, final-report footer in `ui/components.py`, `.gitignore`,
    README, and `docs/architecture-assessment.md`;
  - removed obsolete test patches/assertions and added regression tests for
    module/config removal, no `response.md` creation across LLM modes, and
    stale `response.md` being left untouched.
- Verification:
  - Targeted suites (`test_llm_output`, `test_llm_tools`, `test_observability`,
    `test_verification`, `test_agent_modes`, etc.) passed in isolation; full
    discover run passed all non-UI suites.
  - `uv run python -m unittest discover -s tests`: Ran 342 tests — 335 passed,
    5 failed (`tests/test_ui.py` only), 2 skipped. The same 5 `test_ui`
    failures reproduce at baseline commit `36ae1a0` in a detached worktree
    (23 tests, 5 failures), so they are pre-existing environment/console
    failures unrelated to T-001.
  - `rg` over `src/` for legacy symbols returned no matches; root
    `response.md` no longer exists; `response_log.py` is gone.
- Updated `FINDINGS.md` mapping, `TEST_MATRIX.md`, and `SESSION_HANDOFF.md`.

### 2026-12-18 — T-002 (DONE)

- Findings F-004 and F-005 mapped to T-002 and completed.
- Implementation completed:
  - added explicit outcome enums/typed fields in `state.py`:
    `agent_loop_outcome` (`pending`/`skipped`/`completed`/`limit`/`doom_loop`/
    `cancelled`/`failed`), `proposal_outcome` (`pending`/`proposed`/`failed`),
    and `apply_outcome` (`pending`/`applied`/`already_applied`/`failed`/
    `not_approved`/`read_only`), initialized in `create_initial_state()` and
    reset in `prepare_next_task()`;
  - added typed `AgentLoopStatus` runtime statuses while preserving
    `execution_status` display/event strings and terminal streaming;
  - updated `graph/nodes.py` to record explicit outcomes for disabled/failed/
    completed/limit/doom-loop/cancelled loops, proposal success/failure, and
    every apply branch while preserving rollback and approval behavior;
  - replaced prefix routing in `graph/edges.py` with deterministic outcome
    routing: `pending`/`skipped` -> proposal fallback; `failed` -> final
    report; completed Build no-change answer -> final report, Build changed ->
    validation, completed non-Build -> proposal; safeguard stops (`limit`/
    `doom_loop`/`cancelled`) -> validation only when changes exist, else final
    report with no proposal/edit-generation fallback; only successful Build
    proposals request approval; only `applied`/`already_applied` Build results
    validate;
  - added `tests/test_workflow_outcomes.py` with exhaustive outcome routing,
    node outcome, full-graph mode coverage, and scripted LLM call-count tests
    after `max_steps`, `doom_loop`, cancellation, and failure; extended loop
    outcome assertions in `tests/test_agent_loop.py` and updated existing mode/
    conversation routing fixtures for explicit outcomes.
- Verification:
  - `uv run python -m unittest tests.test_workflow_outcomes -v`: Ran 16 tests —
    OK.
  - Combined targeted suites (`test_architecture`, `test_conversation_routing`,
    `test_agent_modes`, `test_agent_loop`, `test_runtime`, `test_verification`,
    `test_permission_engine`, `test_observability`, `test_llm_output`,
    `test_workflow_outcomes`): Ran 153 tests — OK.
  - `uv run python -m unittest discover -s tests`: Ran 358 tests in 57.727s —
    FAILED (failures=5, skipped=2); 353 passed. The only 5 failures are the
    same pre-existing `tests/test_ui.py` baseline failures recorded under
    T-001/baseline `36ae1a0`; all non-UI suites pass.
- Added ADR-007 and updated `FINDINGS.md` mapping, `TEST_MATRIX.md`,
  `PROGRESS.md`, and `SESSION_HANDOFF.md`.

### 2026-12-18 — T-003 (DONE)

- Finding F-003 mapped to T-003 and completed.
- Implementation completed:
  - added authoritative field inventory in `state.py`:
    `SESSION_SCOPED_FIELDS` covers only session configuration/permissions
    (`agent_mode`, `permission_mode`, `max_retries`, `session_allowlist`),
    the session rollback journal (`change_journal`, `change_summary`), and the
    remaining sub-task queue (`pending_tasks`); every other `AgentState` field
    is per-task;
  - added `initial_task_state()` to build CLI initial dicts from the model
    defaults and `reset_task_state()` to reset every per-task field in place,
    so `cli.create_initial_state()` and `nodes.prepare_next_task()` share one
    source of truth and new fields default to per-task reset;
  - `prepare_next_task()` now resets all per-task state, including
    `dependency_info` (clearing `target_file` and all discovery entries),
    `current_file`, approval/operation state, created/modified/deleted lists,
    rejected/skipped operations, retry state, task summary, context discovery
    fields, and T-002 outcomes, while preserving the journal, session
    allowlist, mode settings, and pending task queue;
  - classified `created_files`, `rejected_operations`, and
    `skipped_operations` as per-task fields and updated their descriptions;
    session change history remains in `change_journal`/`change_summary`;
  - added `tests/test_task_state_reset.py` with inventory/reset unit tests,
    stale `dependency_info`/`target_file` multi-task validation-loop coverage,
    CLI initial-state drift/independence tests, and a full-graph two-sub-task
    regression test.
- Verification:
  - `uv run python -m unittest tests.test_task_state_reset -v`: Ran 7 tests —
    OK.
  - Combined targeted suites (`test_task_state_reset`, `test_validation_loop`,
    `test_agent_modes`, `test_workflow_outcomes`, `test_file_safety`,
    `test_cli_loop`, `test_verification`, `test_observability`,
    `test_architecture`, `test_conversation_routing`,
    `test_context_engineering`, `test_target_file_extraction`): Ran 138 tests —
    OK (skipped=2).
  - `uv run python -m unittest discover -s tests`: Ran 365 tests in 52.029s —
    FAILED (failures=5, skipped=2); 358 passed. The only 5 failures are the
    same pre-existing `tests/test_ui.py` baseline failures; all non-UI suites
    pass.
- Added ADR-008 and updated `docs/architecture.md`, `FINDINGS.md` mapping,
  `TEST_MATRIX.md`, `PROGRESS.md`, and `SESSION_HANDOFF.md`.

### 2026-12-18 — T-004 (DONE)

- Findings F-002 and F-009 mapped to T-004 and completed.
- Implementation completed:
  - retained the documented shared `events.jsonl` as an append-only JSONL log;
    `reset_events()` now assigns a fresh `run_id` and appends a `run_started`
    marker instead of truncating prior or concurrent runs;
  - added per-record `run_id` attribution (assigned per context when needed)
    alongside active `session_id`, plus `current_run_id()` and
    `last_logging_error()` status helpers;
  - serialized full-line writes with a process thread lock and a cross-process
    file lock (Windows `msvcrt` / POSIX `fcntl`) around unbuffered binary
    append, checking short writes;
  - caught serialization/redaction/write failures inside `emit_event`; the first
    failure records a diagnostic in `last_logging_error()` and prints one
    non-fatal stderr warning, while later failures remain silent and never
    raise into the agent loop;
  - hardened `read_events()` with per-line UTF-8 decoding and JSON parsing that
    skips blank, malformed, non-object, and invalid-UTF-8 lines and returns an
    empty list on read errors;
  - updated config/nodes comments and README event-log documentation;
  - added `tests/test_event_logging.py` (7 tests) covering append-only run
    retention, concurrent threaded and cross-process writers, malformed log
    parsing, simulated read-only/directory failures, single-warning status, and
    successful logging; extended `tests/test_packaging.py` installed-startup
    check to parse JSONL and assert `run_id` attribution with no warning.
- Verification:
  - `uv run python -m unittest tests.test_event_logging tests.test_observability -v`:
    Ran 15 tests — OK (3.758s).
  - Combined targeted suites (`test_agent_modes`, `test_event_logging`,
    `test_observability`, `test_llm_output`, `test_workflow_outcomes`,
    `test_task_state_reset`, `test_cli_loop`, `test_architecture`,
    `test_conversation_routing`, `test_validation_loop`, `test_file_safety`):
    Ran 120 tests — OK (11.153s, skipped=2).
  - `uv run python -m unittest tests.test_packaging -v`: Ran 6 tests — OK
    (22.019s).
  - `uv run python -m unittest discover -s tests`: Ran 372 tests in 55.227s —
    FAILED (failures=5, skipped=2); 365 passed. The only 5 failures are the
    same pre-existing `tests/test_ui.py` baseline failures; all non-UI suites
    pass.
- Added ADR-009 and updated README, `FINDINGS.md` mapping, `TEST_MATRIX.md`,
  `PROGRESS.md`, and `SESSION_HANDOFF.md`.

### 2026-12-18 — T-005 (DONE)

- Findings F-006 and F-008 mapped to T-005 and completed.
- Implementation completed:
  - wired `config.MAX_RETRIES` into `AgentState.max_retries` via a dynamic
    default factory and into `initial_task_state()` unless an explicit override
    is supplied, so CLI initial state and per-task state use the configured
    limit (default 5);
  - added metadata-only provider retry events in `llm.py`: `llm_retry`
    (`attempt`, `max_retries`, `delay`, `error_type`) before each transient
    backoff and `llm_retry_exhausted` (`attempt`, `max_retries`, `error_type`)
    before reraising an exhausted transient failure; non-transient errors
    still raise immediately with no sleep or retry event;
  - wrapped retry event emission in a best-effort helper so failures in the
    event hook can never break the LLM call path or replace the provider
    exception;
  - updated README event/retry documentation and added ADR-010.
- Tests added in `tests/test_llm_retries.py` (6 tests):
  - `MAX_RETRIES` drives `AgentState`, `initial_task_state()`, and CLI
    `create_initial_state()`, with explicit overrides respected;
  - transient retry success emits only retry metadata (no prompt, secret, or
    response body) and returns the recovered response;
  - transient exhaustion retries with exponential delays, emits each
    `llm_retry` plus `llm_retry_exhausted`, and reraises the provider error;
  - non-transient errors raise immediately with no retry events;
  - an exception-raising event hook does not break retry success or exhaustion.
- Verification:
  - `uv run python -m unittest tests.test_llm_retries -v`: Ran 6 tests — OK
    (0.171s).
  - Combined targeted suites (`test_agent_modes`, `test_llm_retries`,
    `test_llm_output`, `test_llm_tools`, `test_task_state_reset`,
    `test_observability`, `test_workflow_outcomes`, `test_validation_loop`,
    `test_verification`, `test_cli_loop`, `test_architecture`,
    `test_event_logging`, `test_conversation_routing`, `test_file_safety`):
    Ran 157 tests in 12.598s — OK (skipped=2).
  - `uv run python -m unittest discover -s tests`: Ran 378 tests in 82.574s —
    FAILED (failures=5, skipped=2); 371 passed. The only 5 failures are the
    same pre-existing `tests/test_ui.py` baseline failures; all non-UI suites
    pass.
- Added ADR-010 and updated README, `FINDINGS.md` mapping, `TEST_MATRIX.md`,
  `PROGRESS.md`, and `SESSION_HANDOFF.md`.

### 2026-12-19 — T-006 (DONE)

- Finding F-007 mapped to T-006 and completed.
- Implementation completed:
  - unified project-root resolution in `inspect_project`: an existing
    `state.project_directory` is authoritative; otherwise the root is derived
    from an explicit target file (nearest project marker or file parent) or
    target directory, falling back to resolved cwd only when no project target
    exists;
  - all target-file/mention extraction now resolves against that resolved
    project directory instead of `Path.cwd()`, including traceback, quoted
    target, and natural-language filename paths;
  - `extract_target_file` accepts an optional base and `extract_mentioned_file`
    enforces root containment and secret-file skips;
  - `resolve_mentions` now uses shared `resolve_project_path` boundary checks,
    rejects secret files, filters secret entries from directory listings, and
    fixes the shadowed `project` module alias;
  - target files discovered outside the resolved root or pointing at secret
    paths are not loaded into context.
- Tests added in `tests/test_mention_resolution.py` (3 tests):
  - pre-resolved temp project outside cwd resolves `@file` mentions from the
    project directory and ignores launch-cwd decoys, traversal, secret, and
    outside absolute mentions;
  - explicit target file outside cwd resolves its project root and `@mentions`
    from the target project;
  - mention resolution and target extraction preserve boundary/secret skips,
    including directory-listing secret filtering and secret target-file skips.
- Verification:
  - `uv run python -m unittest tests.test_mention_resolution -v`: Ran 3 tests —
    OK (0.393s).
  - Combined targeted suites (`test_agent_modes`, `test_mention_resolution`,
    `test_context`, `test_context_engineering`, `test_target_file_extraction`,
    `test_task_state_reset`, `test_observability`, `test_workflow_outcomes`,
    `test_validation_loop`, `test_verification`, `test_cli_loop`,
    `test_architecture`, `test_event_logging`, `test_conversation_routing`,
    `test_file_safety`): Ran 154 tests in 20.701s — OK (skipped=2).
  - `uv run python -m unittest discover -s tests`: Ran 381 tests in 191.191s —
    FAILED (failures=5, skipped=2); 374 passed. The only 5 failures are the
    same pre-existing `tests/test_ui.py` baseline failures; all non-UI suites
    pass.
- Added ADR-011 and updated README, `docs/architecture.md`, `FINDINGS.md`
  mapping, `TEST_MATRIX.md`, `PROGRESS.md`, and `SESSION_HANDOFF.md`.

### 2026-12-19 — T-007 (DONE)

- Finding F-011 mapped to T-007 and completed.
- Implementation completed:
  - added `assemble_bounded_prompt()` in `context/compaction.py` (exported by
    `context`) with weighted water-filling section allocation, per-section
    explicit truncation markers, and strict final clamping to
    `CONTEXT_TOKEN_BUDGET`;
  - routed `generate_edit_operations`, `propose_solution`, and
    `investigate_error` manual prompt assembly through the bounded helper;
  - operation generation prioritizes current target content (highest weight)
    so exact edit text stays available within the budget;
  - retry proposals include a dedicated validation/verification evidence
    section and preserve mode/safety preambles;
  - nodes resolve the active budget dynamically from config or node overrides.
- Added `tests/test_prompt_bounds.py` (7 tests):
  - small prompts unchanged and weighted sections stay within budget with
    markers;
  - oversized operation-generation inputs stay within budget, mark truncation,
    and preserve exact target content while scripted JSON operations still
    parse and filter correctly;
  - patched config budget is respected;
  - oversized correction proposal stays bounded with correction evidence and
    target content present;
  - oversized traceback investigation stays bounded.
- Verification:
  - `uv run python -m unittest tests.test_prompt_bounds -v`: Ran 7 tests —
    OK (0.036s).
  - Combined targeted suites (`test_agent_modes`, `test_prompt_bounds`,
    `test_llm_output`, `test_permission_engine`, `test_validation_loop`,
    `test_verification`, `test_workflow_outcomes`, `test_context`,
    `test_context_engineering`, `test_agent_loop`,
    `test_conversation_routing`, `test_llm_retries`, `test_llm_tools`,
    `test_task_state_reset`, `test_observability`, `test_cli_loop`,
    `test_architecture`): Ran 179 tests in 13.910s — OK.
  - `uv run python -m unittest discover -s tests`: Ran 388 tests in 106.781s —
    FAILED (failures=5, skipped=2); 381 passed. The only 5 failures are the
    same pre-existing `tests/test_ui.py` baseline failures; all non-UI suites
    pass.
- Added ADR-012 and updated README, `docs/architecture.md`, `FINDINGS.md`
  mapping, `TEST_MATRIX.md`, `PROGRESS.md`, and `SESSION_HANDOFF.md`.

### 2026-12-19 - Validation pass (post T-007, DONE)

- Validated completed T-001..T-007 behavior and ran the full suite, isolated
  scenarios A-E, security/permissions checks, and observability checks without
  modifying production project files or using real credentials.
- Confirmed and fixed three defects (recorded in `FINDINGS.md`):
  - **F-012 (Medium):** `ui.prompts._composer_width()` returned full terminal
    width due to dead-code early return, and concise startup hint was missing;
    restored ratio/cap (`min(int(width*0.94), 100, width)`) and hint, updated
    stale UI layout assertions to verify rail/padding and capped widths.
  - **F-013 (Medium):** CLI startup `set_mode(...)` set
    `_mode_overridden=True`, leaking configured mode as a user override across
    calls/tests; added `override` flag and passed `override=False` at startup.
  - **F-014 (High):** per-subtask dynamic agent loops created fresh
    `AgentSession`/`ChangeJournal` and overwrote `state.change_journal` and
    `change_summary`, losing earlier subtasks from final report and rollback;
    `run_agent_loop()` now accepts/uses the session journal and
    `nodes.agent_loop()` accumulates only current-run created files.
- Regression tests added: UI width/header assertions, CLI/mode override tests,
  and `test_subtasks_share_session_journal_and_combined_report`.
- Verification:
  - Full suite `uv run python -m unittest discover -s tests -v`: Ran 391 tests
    in 85.532s - OK (skipped=2), exit 0.
  - Targeted 13-suite run: Ran 179 tests in 15.043s - OK (skipped=2).
  - Scenarios A-E: A/B/C/D/E pass after F-014 (C combined `change_summary`,
    final report, and rollback verified); D in-memory checkpoint recovery and
    E repeated-call safeguards verified; no read cache (known limitation) and
    no cross-process session resume (roadmap).
  - Security/permissions: all boundary escape, traversal, secret/env,
    protected path, readonly, destructive approval/rejection, dangerous
    command, and command boundary checks passed.
  - Observability: append-only retention, run/session attribution, concurrent
    append integrity, metadata-only retry, non-fatal logging failure, lifecycle
    reconstruction, no prompt/response/file-body leakage, no `response.md` all
    passed.
- Updated `FINDINGS.md`, `TEST_MATRIX.md`, `PROGRESS.md`,
  `SESSION_HANDOFF.md`, and ADR-008 note.

## Next task

No remaining planned tasks; T-001 through T-007 are `DONE` and the validation
pass is complete. Known limitations: no read-result cache/reuse (bounded
repeated calls), in-memory checkpointer only (cross-process session resume is
roadmap), and per-task change count fields reset while session journal/change
summary persist.
