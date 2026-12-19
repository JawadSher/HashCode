# Test Matrix

Last updated: 2026-12-19 (validation pass post T-007)

## Validation pass (post T-007, 2026-12-19)

### Full suite (latest)

Command:

```bash
uv run python -m unittest discover -s tests -v
```

Result: **Ran 391 tests in 85.532s - OK (skipped=2)**, exit 0.
All previously failing `tests/test_ui.py` tests now pass after F-012, and the
mode-order leakage (F-013) and multi-subtask journal loss (F-014) are covered
by regression tests.

### Targeted validation suite (latest)

Command:

```bash
uv run python -m unittest tests.test_ui tests.test_cli_loop tests.test_agent_modes tests.test_task_state_reset tests.test_observability tests.test_event_logging tests.test_llm_retries tests.test_runtime tests.test_file_safety tests.test_permission_engine tests.test_agent_loop tests.test_conversation_routing tests.test_architecture -v
```

Result: **Ran 179 tests in 15.043s - OK (skipped=2)**, exit 0.

### Validation regression coverage

| Finding | Regression test(s) | Result |
|---|---|---|
| F-012 | `tests/test_ui.py` composer width cap/ratio (`width == 100`, `width == 22`), rail/gutter layout, startup hint | Pass |
| F-013 | `tests/test_cli_loop.py::CliLoopTests::test_main_startup_mode_does_not_leak_user_override`, `tests/test_agent_modes.py::AgentModeGraphTests::test_user_mode_override_wins_over_configured_mode` | Pass |
| F-014 | `tests/test_task_state_reset.py::MultiTaskGraphTests::test_subtasks_share_session_journal_and_combined_report` | Pass |

### Real-world scenario validation (isolated temp projects, scripted fake LLMs)

| Scenario | Actual result | Status |
|---|---|---|
| A - Multiple bug fixes | All three `calc.py` bugs fixed (`add` adds, `sub` subtracts, `mul` multiplies), validation passed, tests executed/passed, final report completed with tests, no `response.md`; 3 tool requests, 0 chat calls | Pass |
| B - No-change explanation | Explanation retained (`agent_loop_outcome=completed`, validation pending), proposal/apply outcomes pending, no proposed changes or approval prompt, no file changes, no `response.md`; 2 tool requests, 0 chat calls | Pass |
| C - Multiple independent tasks | Three subtasks create `alpha.py`, `beta.py`, `gamma.py`; 6 tool requests, 0 chat calls, no stale target/state between tasks, pending tasks empty; after F-014 fix session `change_summary` and `final_report` event include all three entries, output lists all three, rollback removes all created files; run marker count 1 | Pass (after F-014) |
| D - Interruption/recovery | Partial apply failure rolled back created file and reported `apply_outcome=failed`; already-applied reproposal returned `operation_status=already_applied` without repeating; interrupted before validation resumed same thread with 2 total tool requests and passed validation without LLM re-execution; retry limit reached `validation_status=failed` / `execution_status=validation_failed` with no false completion | Pass (in-memory checkpointer; cross-process resume remains roadmap) |
| E - Repeated tool calls | Repeated unchanged read bounded at `max_repeated_calls=2`, stopped with `doom_loop` after 2 tool executions; modified file between reads returned refreshed `VALUE = 99`; sufficient-evidence answer stopped after 2 steps/1 read | Pass (no read-result cache; see known limitations) |

### Security and permissions validation

All checks passed in isolated temp projects with fake secret markers (no real
credentials): in-boundary read allowed; `.env` secret read denied
(`secret_file`) without leaking content; `.env.example` allowed; absolute
outside path denied (`project_boundary`); `../` path traversal denied for read
and directory listing; protected project-internal `.git/HEAD` denied; readonly
mode allowed read and denied write without creating file; destructive
`delete_file` required approval and rejection left file intact; approved delete
created backup; dangerous `rm -rf /` denied before `subprocess.run`; command
access to `.env` denied; command referencing outside path denied by project
boundary.

### Observability validation

All checks passed: pre-existing event retained in append-only `events.jsonl`;
`run_started`, lifecycle events through `final_report` with `completed=true`;
every emitted record carried `run_id` and `session_id`; no prompt, reply, or
file-body markers appeared in the log; no `response.md` created; concurrent
threaded appends produced 4 x 16 complete parseable lines with 4 distinct runs;
simulated read-only log failure was non-fatal, emitted one warning, populated
`last_logging_error()`, and leaked no secret; transient LLM retry emitted
metadata-only `llm_retry` with attempt/max_retries/delay/error_type and no
prompt/response/key markers.

## Latest execution results

### Full suite (T-007, historical)

Command:

```bash
uv run python -m unittest discover -s tests
```

Result: **Ran 388 tests in 106.781s — FAILED (failures=5, skipped=2)**.
381 tests passed. The only 5 failures are the same pre-existing
`tests/test_ui.py` baseline failures:

- `PromptTests.test_composer_rows_are_responsive_and_capped`
- `PromptTests.test_composer_window_stays_content_sized_and_centered`
- `PromptTests.test_main_composer_frame_and_slash_completion`
- `PromptTests.test_terminal_enter_submits_and_control_enter_inserts_newline`
- `RenderTests.test_header_shows_exit_options_and_commands`

All non-UI suites pass, including the 7 new tests in
`tests/test_prompt_bounds.py`.

### Targeted checks (T-007)

- `uv run python -m unittest tests.test_prompt_bounds -v` → **OK**
  (7 tests, 0.036s).
- Combined targeted run of `tests.test_agent_modes`,
  `tests.test_prompt_bounds`, `tests.test_llm_output`,
  `tests.test_permission_engine`, `tests.test_validation_loop`,
  `tests.test_verification`, `tests.test_workflow_outcomes`,
  `tests.test_context`, `tests.test_context_engineering`,
  `tests.test_agent_loop`, `tests.test_conversation_routing`,
  `tests.test_llm_retries`, `tests.test_llm_tools`,
  `tests.test_task_state_reset`, `tests.test_observability`,
  `tests.test_cli_loop`, and `tests.test_architecture` → **OK**
  (179 tests, 13.910s).

### Full suite (T-006, historical)

- `uv run python -m unittest tests.test_mention_resolution -v` → **OK**
  (3 tests, 0.393s).
- Combined targeted run of `tests.test_agent_modes`,
  `tests.test_mention_resolution`, `tests.test_context`,
  `tests.test_context_engineering`, `tests.test_target_file_extraction`,
  `tests.test_task_state_reset`, `tests.test_observability`,
  `tests.test_workflow_outcomes`, `tests.test_validation_loop`,
  `tests.test_verification`, `tests.test_cli_loop`, `tests.test_architecture`,
  `tests.test_event_logging`, `tests.test_conversation_routing`, and
  `tests.test_file_safety` → **OK** (154 tests, 20.701s, 2 skipped).

### Full suite (T-005, historical)

Command:

```bash
uv run python -m unittest discover -s tests
```

Result: **Ran 378 tests in 82.574s — FAILED (failures=5, skipped=2)**.
371 tests passed. The only 5 failures are the same pre-existing
`tests/test_ui.py` baseline failures:

- `PromptTests.test_composer_rows_are_responsive_and_capped`
- `PromptTests.test_composer_window_stays_content_sized_and_centered`
- `PromptTests.test_main_composer_frame_and_slash_completion`
- `PromptTests.test_terminal_enter_submits_and_control_enter_inserts_newline`
- `RenderTests.test_header_shows_exit_options_and_commands`

All non-UI suites pass, including the 6 new tests in
`tests/test_llm_retries.py`.

### Targeted checks (T-005)

- `uv run python -m unittest tests.test_llm_retries -v` → **OK**
  (6 tests, 0.171s).
- Combined targeted run of `tests.test_agent_modes`,
  `tests.test_llm_retries`, `tests.test_llm_output`,
  `tests.test_llm_tools`, `tests.test_task_state_reset`,
  `tests.test_observability`, `tests.test_workflow_outcomes`,
  `tests.test_validation_loop`, `tests.test_verification`,
  `tests.test_cli_loop`, `tests.test_architecture`,
  `tests.test_event_logging`, `tests.test_conversation_routing`, and
  `tests.test_file_safety` → **OK** (157 tests, 12.598s, 2 skipped).
  (`test_agent_modes` was run first because the known pre-existing global
  prompt-mode pollution otherwise affects custom test order.)

### Full suite (T-004, historical)

Command:

```bash
uv run python -m unittest discover -s tests
```

Result: **Ran 372 tests in 55.227s — FAILED (failures=5, skipped=2)**.
365 tests passed. The only 5 failures are the same pre-existing
`tests/test_ui.py` baseline failures:

- `PromptTests.test_composer_rows_are_responsive_and_capped`
- `PromptTests.test_composer_window_stays_content_sized_and_centered`
- `PromptTests.test_main_composer_frame_and_slash_completion`
- `PromptTests.test_terminal_enter_submits_and_control_enter_inserts_newline`
- `RenderTests.test_header_shows_exit_options_and_commands`

All non-UI suites pass, including the 7 new tests in
`tests/test_event_logging.py` and the updated installed-startup check in
`tests/test_packaging.py`.

### Targeted checks (T-004, historical)

- `uv run python -m unittest tests.test_event_logging tests.test_observability -v`
  → **OK** (15 tests, 3.758s).
- Combined targeted run of `tests.test_agent_modes`, `tests.test_event_logging`,
  `tests.test_observability`, `tests.test_llm_output`,
  `tests.test_workflow_outcomes`, `tests.test_task_state_reset`,
  `tests.test_cli_loop`, `tests.test_architecture`,
  `tests.test_conversation_routing`, `tests.test_validation_loop`, and
  `tests.test_file_safety` → **OK** (120 tests, 11.153s, 2 skipped).
- `uv run python -m unittest tests.test_packaging -v` → **OK** (6 tests,
  22.019s), including installed CLI startup event-log parsing and no-warning
  verification.

### Full suite (T-003, historical)

Command:

```bash
uv run python -m unittest discover -s tests
```

Result: **Ran 365 tests in 52.029s — FAILED (failures=5, skipped=2)**.
358 tests passed. The only 5 failures are the same pre-existing
`tests/test_ui.py` baseline failures:

- `PromptTests.test_composer_rows_are_responsive_and_capped`
- `PromptTests.test_composer_window_stays_content_sized_and_centered`
- `PromptTests.test_main_composer_frame_and_slash_completion`
- `PromptTests.test_terminal_enter_submits_and_control_enter_inserts_newline`
- `RenderTests.test_header_shows_exit_options_and_commands`

All non-UI suites pass, including the 7 new tests in
`tests/test_task_state_reset.py`.

### Targeted checks (T-003, historical)

- `uv run python -m unittest tests.test_task_state_reset -v` → **OK**
  (7 tests, 0.714s).
- Combined targeted run of `tests.test_task_state_reset`,
  `tests.test_validation_loop`, `tests.test_agent_modes`,
  `tests.test_workflow_outcomes`, `tests.test_file_safety`,
  `tests.test_cli_loop`, `tests.test_verification`,
  `tests.test_observability`, `tests.test_architecture`,
  `tests.test_conversation_routing`, `tests.test_context_engineering`, and
  `tests.test_target_file_extraction` → **OK** (138 tests, 8.619s, 2 skipped).

### Full suite (T-002, historical)

Command:

```bash
uv run python -m unittest discover -s tests
```

Result: **Ran 358 tests in 57.727s — FAILED (failures=5, skipped=2)**.
353 tests passed. The only 5 failures are the same pre-existing
`tests/test_ui.py` baseline failures:

- `PromptTests.test_composer_rows_are_responsive_and_capped`
- `PromptTests.test_composer_window_stays_content_sized_and_centered`
- `PromptTests.test_main_composer_frame_and_slash_completion`
- `PromptTests.test_terminal_enter_submits_and_control_enter_inserts_newline`
- `RenderTests.test_header_shows_exit_options_and_commands`

All non-UI suites pass, including the 16 new tests in
`tests/test_workflow_outcomes.py`.

### Targeted checks (T-002, historical)

- `uv run python -m unittest tests.test_workflow_outcomes -v` → **OK**
  (16 tests).
- Combined targeted run of `tests.test_architecture`,
  `tests.test_conversation_routing`, `tests.test_agent_modes`,
  `tests.test_agent_loop`, `tests.test_runtime`, `tests.test_verification`,
  `tests.test_permission_engine`, `tests.test_observability`,
  `tests.test_llm_output`, and `tests.test_workflow_outcomes` → **OK**
  (153 tests).

### Full suite (T-001, historical)

Command:

```bash
uv run python -m unittest discover -s tests
```

Result: **Ran 342 tests in 82.317s — FAILED (failures=5, skipped=2)**.
335 tests passed. The only 5 failures are in `tests/test_ui.py`:

- `PromptTests.test_composer_rows_are_responsive_and_capped`
- `PromptTests.test_composer_window_stays_content_sized_and_centered`
- `PromptTests.test_main_composer_frame_and_slash_completion`
- `PromptTests.test_terminal_enter_submits_and_control_enter_inserts_newline`
- `RenderTests.test_header_shows_exit_options_and_commands`

Baseline check: a detached worktree at `HEAD` (`36ae1a0`, before T-001) ran
`python -m unittest tests.test_ui` with the same interpreter/environment and
produced the identical 5 failures (23 tests, 5 failures). These are
pre-existing console/terminal-width environment failures, unrelated to T-001.

### Targeted checks (T-001, historical)

- `uv run python -m unittest tests.test_llm_output` → **OK** (9 tests).
- `uv run python -m unittest tests.test_agent_modes` → **OK** (25 tests).
- Full discover run above confirmed all non-UI suites pass; a combined custom
  ordering run can surface existing global prompt-mode test pollution if
  `test_cli_loop` runs before `test_agent_modes` (discover order avoids it).
- `rg -n "RESPONSE_LOG_PATH|response\.md|response_log|reset_response_log|append_response|start_streamed_response|append_stream_chunk|finish_streamed_response" src -S`
  → no matches.
- `Test-Path src\coding_agent\response_log.py` → `False`;
  `Test-Path response.md` → `False`.

## Existing regression coverage (baseline)

| Area | Behavior / scenario | Test location | Expected | Status |
|---|---|---|---|---|
| Architecture | Runtime/graph/LangGraph ownership boundary | `tests/test_architecture.py` | Pass | Pass (full suite) |
| Observability | Event log emission, redaction, debug mode, lifecycle | `tests/test_observability.py` | Pass | Pass (full suite) |
| LLM output | Streaming stays off terminal; operation/approval filtering | `tests/test_llm_output.py` | Pass | Pass (9 tests) |
| LLM tool calling | Native tool call normalization, schema validation, streaming callbacks | `tests/test_llm_tools.py` | Pass | Pass (full suite) |
| CLI loop | Closed input exits safely; fresh state per task; continuous loop | `tests/test_cli_loop.py` | Pass | Pass (full suite) |
| Conversation routing | Conversation vs project routing and direct response | `tests/test_conversation_routing.py` | Pass | Pass (full suite) |
| Agent modes | Mode restrictions and full-graph plan mode | `tests/test_agent_modes.py` | Pass | Pass (25 tests) |
| Verification | Validation lifecycle and final report evidence | `tests/test_verification.py` | Pass | Pass (full suite) |
| Packaging | Isolated install/startup, config precedence, assets | `tests/test_packaging.py` | Pass | Pass (full suite) |
| Agent loop | Bounded dynamic tool loop behavior | `tests/test_agent_loop.py` | Pass | Pass (full suite) |
| Runtime | Tool execution gates, parallelism, parser/validation | `tests/test_runtime.py` | Pass | Pass (full suite) |
| Context engineering | Discovery, retrieval, compaction | `tests/test_context_engineering.py` | Pass | Pass (full suite) |
| Validation loop | Retry/next-task/prepare state behavior | `tests/test_validation_loop.py` | Pass | Pass (full suite) |
| UI (pre-existing baseline failures) | Composer/header rendering in this non-console test environment | `tests/test_ui.py` | 5 baseline failures at `36ae1a0` | Fail (same 5 as baseline) |

## T-001 behavior coverage (new/changed)

| ID | Behavior / requirement | Test location | Expected | Status |
|---|---|---|---|---|
| T1-01 | `response_log` module and `RESPONSE_LOG_PATH` no longer exist | `tests/test_llm_output.py::LegacyResponseLogRemovalTests::test_response_log_module_and_config_path_are_removed` | `find_spec(...) is None`; config lacks constant; no node reset attr | Pass |
| T1-02 | Normal `chat`, `structured_chat`, `chat_with_tools`, and streamed `stream_chat` create no `response.md` in the working directory | `tests/test_llm_output.py::LegacyResponseLogRemovalTests::test_llm_calls_do_not_create_response_md` | No `response.md`; expected responses returned; streaming callback intact | Pass |
| T1-03 | Pre-existing stale `response.md` is not modified or reset by `user_input` | `tests/test_llm_output.py::LegacyResponseLogRemovalTests::test_user_input_leaves_existing_response_md_untouched` | File bytes unchanged | Pass |
| T1-04 | `user_input` still resets and writes structured events (no reliance on removed reset) | `tests/test_observability.py::EventLogTests::test_user_input_records_request_and_run_approval` | Event log contains request/approval events | Pass (full suite) |
| T1-05 | CLI loop no longer calls a response-log reset; still invokes graph per task | `tests/test_cli_loop.py::CliLoopTests::test_main_returns_to_a_fresh_task_after_completion` | `graph.invoke` called twice; passes without removed patch | Pass (full suite) |
| T1-06 | Conversation routing tests run without patching removed symbol | `tests/test_conversation_routing.py` (`UserInputRoutingTests`, integration graph test) | Pass | Pass (full suite) |
| T1-07 | Plan mode full graph runs without removed patch | `tests/test_agent_modes.py::AgentModeGraphTests::test_full_graph_plan_mode_never_writes_or_prompts_for_approval` | Pass | Pass (25 tests) |
| T1-08 | Final report names only `events.jsonl` and never `response.md` | `tests/test_verification.py::FinalReportTests::test_report_never_claims_tests_passed_when_none_ran` | Contains `Full details: events.jsonl`; not `response.md` | Pass (full suite) |
| T1-09 | Installed CLI startup does not create `response.md`; does create `events.jsonl` | `tests/test_packaging.py::IsolatedToolTests::test_installed_version_help_and_startup_from_any_directory` | `response.md` absent; `events.jsonl` present | Pass (full suite) |
| T1-10 | Full suite passes after changes (except recorded baseline UI failures) | `uv run python -m unittest discover -s tests` | No new failures beyond baseline | Pass with 5 baseline `test_ui` failures |
| T1-11 | No stale active references to `RESPONSE_LOG_PATH`, `response.md`, or `response_log` in source/tests/active docs | `rg` verification | Production `src/` none; tests only assert absence; README only states no transcript is created; tracking/history docs retain context | Pass (with documented exceptions) |

## T-002 behavior coverage (new/changed)

| ID | Behavior / requirement | Test location | Expected | Status |
|---|---|---|---|---|
| T2-01 | Every agent-loop outcome has a deterministic route: pending/skipped, failed (with/without changes), completed answer/changes/empty, and non-Build completed behavior | `tests/test_workflow_outcomes.py::WorkflowOutcomeRoutingTests::test_agent_loop_routes_every_explicit_outcome` | Routes to proposal, final report, or validation per ADR-007 | Pass |
| T2-02 | Safeguard stops (`limit`, `doom_loop`, `cancelled`) validate only with changes and otherwise terminate | `WorkflowOutcomeRoutingTests::test_safeguard_stops_validate_only_when_changes_exist` | No changes → `final_report`; modified/deleted → `validate_changes` | Pass |
| T2-03 | Routing ignores stale/fake `execution_status` prefixes | `WorkflowOutcomeRoutingTests::test_routing_uses_outcomes_instead_of_execution_status_prefixes` | Explicit outcomes win for loop/proposal/apply routes | Pass |
| T2-04 | Every proposal outcome routes explicitly in Build and non-Build modes | `WorkflowOutcomeRoutingTests::test_proposal_routes_every_explicit_outcome` | Only Build + `proposed` → `request_approval`; rest final | Pass |
| T2-05 | Every apply outcome routes explicitly in Build and non-Build modes | `WorkflowOutcomeRoutingTests::test_apply_routes_every_explicit_outcome` | Only Build + `applied`/`already_applied` → validation; rest final | Pass |
| T2-06 | Initial state initializes explicit outcomes as pending | `WorkflowOutcomeRoutingTests::test_initial_state_initializes_all_outcomes_as_pending` | All three fields are `pending` | Pass |
| T2-07 | Proposal node records success/failure outcomes while preserving status text | `ProposalAndApplyOutcomeNodeTests::test_propose_solution_records_success_and_failure` | `proposed`/`failed` plus existing `execution_status` strings | Pass |
| T2-08 | Apply node records all outcomes (`read_only`, `not_approved`, `already_applied`, `failed`, `applied`) and preserves rollback/status | `ProposalAndApplyOutcomeNodeTests::test_apply_changes_records_every_outcome` | Outcomes set; failed file not left behind; applied file exists | Pass |
| T2-09 | Build completed no-change answer terminates directly with no proposal LLM call | `BoundedLoopGraphTests::test_build_completed_no_change_answer_makes_no_proposal_calls` | One tool call; 0 chat calls; outcome `completed` | Pass |
| T2-10 | Build completed changes validate without proposal/edit-generation calls | `BoundedLoopGraphTests::test_build_completed_changes_validate_without_proposal_calls` | File created, validation passed, 0 chat calls | Pass |
| T2-11 | Non-Build modes preserve completed-loop proposal behavior and never write/prompt approval | `BoundedLoopGraphTests::test_non_write_modes_keep_completed_loop_proposal_behavior` (plan/explore/review) | 2 tool calls, 1 proposal chat call, approval not required, file unchanged | Pass |
| T2-12 | `max_steps` with no changes makes no proposal/edit calls in all modes | `BoundedLoopGraphTests::test_max_steps_no_change_stops_without_proposal_calls_in_all_modes` | Outcome `limit`, 1 tool call, 0 chat calls, partial findings/status | Pass |
| T2-13 | `doom_loop` with no changes makes no proposal/edit calls in all modes | `BoundedLoopGraphTests::test_doom_loop_no_change_stops_without_proposal_calls_in_all_modes` | Outcome `doom_loop`, 4 repeated tool calls, 0 chat calls | Pass |
| T2-14 | Cancelled loop stops directly without extra LLM calls | `BoundedLoopGraphTests::test_cancelled_loop_stops_without_proposal_calls` | Outcome `cancelled`, 0 tool requests, 0 chat calls | Pass |
| T2-15 | Failed loop terminates directly without proposal/edit calls | `BoundedLoopGraphTests::test_failed_loop_terminates_without_proposal_calls` | Outcome `failed`, 1 tool request, 0 chat calls | Pass |
| T2-16 | Safeguard stop with already-applied changes routes to validation | `BoundedLoopGraphTests::test_limit_with_applied_changes_routes_to_validation` | File exists, validation passed, 0 chat calls | Pass |
| T2-17 | Agent-loop node records explicit outcome alongside display status | `tests/test_agent_loop.py::AgentLoopTests` | completed/failed/skipped outcomes asserted | Pass |

## T-003 behavior coverage (new/changed)

| ID | Behavior / requirement | Test location | Expected | Status |
|---|---|---|---|---|
| T3-01 | Authoritative inventory classifies every `AgentState` field and documents exact session-scoped fields | `tests/test_task_state_reset.py::StateInventoryAndResetTests::test_field_inventory_classifies_every_agent_state_field` | Session and task field sets are disjoint and cover all model fields | Pass |
| T3-02 | Resetting task state clears every per-task field while preserving journal, summary, allowlist, queue, modes, and retry config | `StateInventoryAndResetTests::test_reset_task_state_clears_all_task_fields_and_preserves_session_fields` | All task fields equal fresh defaults; session objects preserved | Pass |
| T3-03 | `prepare_next_task` clears stale `dependency_info`/`target_file` and every other per-task field | `StateInventoryAndResetTests::test_prepare_next_task_clears_stale_discovery_and_task_state` | Discovery dict empty, current/project paths cleared, stale lists/status/retries reset, boundary summary only | Pass |
| T3-04 | Multi-sub-task validation loop does not inherit first target file or discovery entries into second sub-task with no target file | `MultiTaskValidationLoopTests::test_second_subtask_does_not_inherit_target_file_or_discovery` | `target_file`/`input_category` absent; fresh profile/languages/retrieved/inspected state only | Pass |
| T3-05 | CLI initial state derives from authoritative model defaults and covers every persisted field | `InitialStateTests::test_cli_initial_state_matches_authoritative_task_defaults` | Keys match model fields except `change_journal`; all task defaults match; outcomes pending | Pass |
| T3-06 | CLI initial-state mutable containers are fresh per task | `InitialStateTests::test_cli_initial_state_has_independent_mutable_containers` | Mutating first state does not leak into second | Pass |
| T3-07 | Full graph across two sub-tasks resets stale target/discovery, preserves session allowlist/journal summary, and runs each task's loop | `MultiTaskGraphTests::test_full_graph_second_subtask_has_no_stale_target_or_discovery` | Second task `target_file`/`input_category` absent; session allowlist and change summary persist; 3 tool requests, 0 chat calls | Pass |

## T-004 behavior coverage (new/changed)

| ID | Behavior / requirement | Test location | Expected | Status |
|---|---|---|---|---|
| T4-01 | Starting a task appends `run_started` markers with stable `run_id` and preserves prior unrelated events | `tests/test_event_logging.py::SessionSafeEventLogTests::test_reset_appends_run_markers_without_truncating_prior_events` | Prior line untouched; markers and task events retain correct run IDs; second run distinct | Pass |
| T4-02 | Concurrent threaded tasks append complete lines attributable to session/run | `SessionSafeEventLogTests::test_concurrent_threads_keep_complete_attributed_lines` | 6 sessions × (marker + 25 events), all payloads intact and attributed | Pass |
| T4-03 | Concurrent processes append without clobbering or interleaving lines | `SessionSafeEventLogTests::test_concurrent_processes_append_without_clobbering_or_interleaving` | 2 processes × (marker + 20 events), complete JSON and correct run/session IDs | Pass |
| T4-04 | `read_events()` skips blanks, malformed JSON, non-object JSON, invalid UTF-8, and read errors | `SessionSafeEventLogTests::test_read_events_skips_blank_malformed_and_non_object_lines` | Only valid dict events returned; missing path/directory return empty | Pass |
| T4-05 | Read-only log directory failure does not raise; first failure warns once and exposes status | `SessionSafeEventLogTests::test_readonly_log_failure_warns_once_and_exposes_status` | One stderr warning, `last_logging_error()` populated, no field leak, repeated failures quiet | Pass |
| T4-06 | Log path that is a directory fails non-fatally with one warning | `SessionSafeEventLogTests::test_log_path_directory_failure_is_nonfatal` | No exception; one warning; empty reads | Pass |
| T4-07 | Successful logging leaves diagnostic status empty | `SessionSafeEventLogTests::test_successful_logging_leaves_diagnostic_status_empty` | Log created and `last_logging_error()` remains `None` | Pass |
| T4-08 | Installed CLI startup produces parseable attributed JSONL and no logging warning | `tests/test_packaging.py::InstalledToolTests::test_installed_version_help_and_startup_from_any_directory` | `events.jsonl` contains objects with `type` and `run_id`; stderr has no logging warning | Pass |

## T-005 behavior coverage (new/changed)

| ID | Behavior / requirement | Test location | Expected | Status |
|---|---|---|---|---|
| T5-01 | `MAX_RETRIES` drives `AgentState.max_retries`, `initial_task_state()`, and CLI initial state; explicit override wins | `tests/test_llm_retries.py::RetryConfigurationTests::test_config_max_retries_drives_state_defaults_and_initial_state`, `...::test_explicit_initial_state_max_retries_override_is_respected` | Default 5; patched config value flows to all defaults; explicit `max_retries=7` retained | Pass |
| T5-02 | Transient retry success emits metadata-only retry event and returns recovered response | `LLMRetryMetadataTests::test_transient_retry_success_emits_metadata_without_prompt_or_secret` | One `llm_retry` with attempt/max/delay/error_type and run_id; no prompt, secret, or response body in log | Pass |
| T5-03 | Transient exhaustion retries with exponential delays, emits retry and exhaustion metadata, reraises provider error | `LLMRetryMetadataTests::test_transient_retry_exhaustion_emits_attempts_and_reraises_provider_error` | 3 calls for max 2; delays [0.5, 1.0]; attempts [1, 2]; one `llm_retry_exhausted` attempt 3; same final error raised | Pass |
| T5-04 | Non-transient provider error raises immediately with no sleep or retry events | `LLMRetryMetadataTests::test_non_transient_error_raises_immediately_without_retry_events` | One provider call; no sleep; no `llm_retry*` events; original error raised | Pass |
| T5-05 | Retry event hook failure never breaks retry success or exhaustion | `LLMRetryMetadataTests::test_retry_event_hook_failure_never_breaks_success_or_exhaustion` | Success after transient and exhaustion reraising both proceed when event hook raises | Pass |

## T-006 behavior coverage (new/changed)

| ID | Behavior / requirement | Test location | Expected | Status |
|---|---|---|---|---|
| T6-01 | Pre-resolved project directory outside launch cwd resolves `@file` mentions from the project root, ignoring launch-cwd decoys and traversal/secret/outside mentions | `tests/test_mention_resolution.py::ProjectMentionResolutionTests::test_mentions_resolve_from_project_dir_not_launch_cwd` | Project dir, current file, mentioned files, and snippets use target project only; decoys/secrets/outside content absent | Pass |
| T6-02 | Explicit target file outside launch cwd derives the target project root and resolves `@mentions` against it | `ProjectMentionResolutionTests::test_explicit_target_file_outside_cwd_resolves_project_mentions` | Project root and mention content come from target project; launch-cwd decoy absent | Pass |
| T6-03 | Mention resolution and target extraction enforce project boundary and secret skips, including directory listings and secret target files | `ProjectMentionResolutionTests::test_mentions_and_target_extraction_keep_boundary_and_secret_skips` | Only in-project non-secret notes loaded; traversal/outside/secret content excluded; list hides secret entries; secret target not loaded | Pass |

## T-007 behavior coverage (new/changed)

| ID | Behavior / requirement | Test location | Expected | Status |
|---|---|---|---|---|
| T7-01 | Small bounded-prompt assembly is unchanged; weighted sections are truncated to budget with markers while preserving fixed preamble and headings | `tests/test_prompt_bounds.py::BoundedPromptHelperTests::test_small_prompt_is_returned_unchanged`, `...::test_weighted_sections_fit_budget_with_markers` | Small prompt exact; oversized prompt ≤ budget, marker present, higher-weight section receives more space | Pass |
| T7-02 | Oversized operation-generation inputs produce a bounded prompt with marker while scripted JSON operations still parse | `ClassicPromptBoundsTests::test_operation_generation_prompt_is_bounded_and_scripted_parse_works` | Prompt ≤ `CONTEXT_TOKEN_BUDGET` chars; schema and target head present; marker present; CREATE_FILE parsed | Pass |
| T7-03 | Exact target content stays available when it fits alongside oversized findings/instructions/solution | `ClassicPromptBoundsTests::test_exact_target_content_survives_alongside_oversized_sections` | Target head and exact tail present; prompt ≤ budget; marker present | Pass |
| T7-04 | Patched `CONTEXT_TOKEN_BUDGET` config is respected by classic prompt assembly | `ClassicPromptBoundsTests::test_operation_generation_respects_patched_config_budget` | Prompt ≤ patched 1000-token budget; marker present; operations parsed | Pass |
| T7-05 | Oversized retry proposal prompt stays bounded with mode/correction instructions and correction evidence preserved | `ClassicPromptBoundsTests::test_proposal_correction_prompt_is_bounded_and_keeps_evidence` | Prompt ≤ budget; marker, build mode, correction text, validation-error head, and target head present; proposal outcome proposed | Pass |
| T7-06 | Oversized traceback investigation prompt stays bounded | `ClassicPromptBoundsTests::test_error_investigation_prompt_is_bounded` | Prompt ≤ budget; marker and error head present; root cause recorded | Pass |

## Future task coverage (planned)

| Task | Required new tests | Status |
|---|---|---|
| T-002 | Explicit route per loop/proposal/apply outcome; no extra solution/edit LLM calls after stopped loop with no changes; all modes | `DONE` (T2-01 through T2-17) |
| T-003 | Multi-sub-task stale `dependency_info`/target_file regression; session-wide fields preserved | `DONE` (T3-01 through T3-07) |
| T-004 | Concurrent/session event retention; read-only log failure non-fatal diagnostic | `DONE` (T4-01 through T4-08) |
| T-005 | `MAX_RETRIES` wiring; LLM retry metadata events on transient success/exhaustion | `DONE` (T5-01 through T5-05) |
| T-006 | Mentions resolved from different cwd against target project; boundary/secret skips | `DONE` (T6-01 through T6-03) |
| T-007 | Oversized inputs to operation-generation prompt stay within budget with truncation marker | `DONE` (T7-01 through T7-06) |

No planned tasks remain in `IMPLEMENTATION_PLAN.md`; T-001 through T-007 are
`DONE`.
