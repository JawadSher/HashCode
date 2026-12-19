# Phase 0 Architectural Audit Findings

- Audit date: 2026-12-18
- Snapshot: `main` at commit `36ae1a0` (working tree clean at audit start)
- Method: read the implementation (`src/coding_agent/`), tests (`tests/`),
  active docs (`README.md`, `docs/architecture.md`, `docs/architecture-assessment.md`),
  and ran repository-wide searches for legacy logging and state-flow symbols.
- Line references below refer to the pre-change snapshot commit `36ae1a0`.
- Severity scale: `Critical` = unsafe data loss/security; `High` = user-visible
  correctness, privacy, or workflow failure; `Medium` = reliability or wasted
  work under realistic conditions; `Low` = drift/maintainability.

## Findings

| ID | Severity | Component | Problem | Root cause | Evidence | Proposed fix | Regression risk |
|---|---|---|---|---|---|---|---|
| F-001 | High | Logging / privacy (`response_log.py`, `llm.py`, `config.py`, `nodes.py`, `cli.py`) | Every LLM prompt and full response (including project context, file bodies, and streamed chunks) is duplicated into an unredacted `response.md`; file creation/reset is wired into CLI startup and `user_input`; streamed responses are appended chunk-by-chunk. | A legacy Markdown transcript existed alongside structured event logging and was never removed; `reset_response_log()`/`append_response()` were called from multiple layers. | `src/coding_agent/response_log.py`; `llm.py:11-16,165,168-190,230,312-316`; `config.py:79`; `cli.py:21,222`; `nodes.py:39,359`; docs/tests listed in F-010. | Remove `response_log.py`, `RESPONSE_LOG_PATH`, all reset/append/stream write calls and imports, the UI footer reference, and active docs/tests. Keep only structured `events.jsonl` logging. | Low/Medium: diagnostics relying on `response.md` disappear; `events.jsonl` already records observable lifecycle metadata without prompt bodies. |
| F-002 | Medium | Event logging (`events.py`, `nodes.py`, `config.py`) | All tasks and concurrent processes in a project share one `events.jsonl`, and `reset_events()` truncates it at the start of every task, wiping prior/concurrent session events without warning. | Log location is a single cwd/repo-root file and reset is a plain `write_text("")`; no locking, session segmenting, or retention policy. | `config.py:82`; `events.py:123-152`; `nodes.py:360`. | Future task: define session-safe event retention (per-session files or append-only run markers, atomic writes) while keeping the documented path/behavior backward-compatible where required. | Medium: could change expected log location or `read_events()` behavior; needs explicit compatibility tests. |
| F-003 | Medium | Multi-task state (`nodes.py`, `state.py`) | `dependency_info` is not reset between sub-tasks, and `inspect_project` only updates `dependency_info["target_file"]` when a new `current_file` is found; the next sub-task can inherit the previous sub-task's `target_file` and stale discovery fields, which are injected into later prompts/operation generation. | `prepare_next_task()` manually resets a long list of fields (~30) but omits `dependency_info`; no single authoritative task-reset helper exists. | `nodes.py:686-690,1970-2026`; `state.py:33-36`. | Future task: centralized task initialization/reset for per-task fields, explicitly preserving only session-wide fields (change journal, session allowlist). Test multi-sub-task stale-field scenarios. | Medium: must preserve intentionally session-wide state (change journal, allowlist) and multi-task tests. |
| F-004 | Medium | Graph routing (`graph/edges.py`, `graph/nodes.py`) | Conditional routing depends on ad-hoc string prefixes/values in `execution_status`; `agent_loop_cancelled`, `agent_loop_doom_loop`, and `agent_loop_limit` are not handled as distinct outcomes and fall through to the proposal flow (or final report depending on files/mode), making terminal behavior implicit. | Status strings are overloaded as control-flow signals with `startswith(...)` checks and no explicit outcome enum. | `edges.py:38-50,53-59,71-77`; `nodes.py:939-957`. | Future task: separate explicit workflow outcome fields/enums from display status; define routing for cancelled/limit/doom-loop/llm-error outcomes and test each branch. | Medium: touches routing for all modes; requires full graph tests and conversation/plan/build regression coverage. |
| F-005 | Medium | Agent loop fallback (`edges.py`, `nodes.py`) | After `agent_loop` stops at `max_steps` or `doom_loop` without changes, routing goes to `propose_solution`, triggering additional solution and edit-operation LLM calls instead of terminating or reporting the partial findings; this can waste tokens and re-enter the edit flow after a safeguard fired. | `route_after_agent_loop` only special-cases `agent_loop_failed` and completed no-change answers; other stopped states have no explicit terminal policy. | `edges.py:38-50`; `nodes.py:942-953`; `runtime/agent_loop.py:510-544`. | Future task (with F-004): define explicit fallback policy for stopped loops, report partial findings directly when no changes were made, and test no extra LLM calls after safeguards. | Medium: changes expected fallback behavior for stopped loops; update loop/routing tests. |
| F-006 | Low | Configuration (`config.py`, `cli.py`, `state.py`) | `MAX_RETRIES` in `config.py` is unused; retry limits are hardcoded to `5` in `create_initial_state()` and in the `AgentState` default. Changing configuration has no effect. | Config constant was introduced but never wired into initial state/default. | `config.py:70-71`; `cli.py:63`; `state.py:137-140`. | Future task: wire `MAX_RETRIES` into initial state/default (or remove the unused constant) and add a config test. | Low: only changes an effective limit if environment/config changes are introduced; keep default 5. |
| F-007 | Medium | Project context (`nodes.py`) | `inspect_project` resolves `@mentions` using `Path.cwd()` (`extract_mentioned_file(target, Path.cwd())`) while project discovery and `resolve_mentions` use the resolved `project_dir`; a request targeting a directory/file outside the launch cwd can miss mentioned files or resolve them against the wrong root. | Two different base directories are used for mention resolution in the same node. | `nodes.py:630-632,663,706`; `context/__init__.py` mention assembly. | Future task: resolve mentions consistently against the resolved project directory; add tests running from a different cwd against a temp project. | Medium: path resolution behavior changes in edge cases; existing path-boundary tests must stay green. |
| F-008 | Low | LLM retries (`llm.py`, `events.py`) | `_create_with_retry()` sleeps and retries transient provider failures silently; no event/metadata records that a retry occurred, so observability cannot distinguish a delayed success from a first-try success. | Retry loop has no event callback/import and only raises after exhaustion. | `llm.py:129-139`. | Future task: emit bounded metadata-only retry events (attempt, delay, error type; never prompts/keys) via a safe hook, and test retry exhaustion/success. | Low: best-effort event emission must never break the call path. |
| F-009 | Low | Event logging error handling (`events.py`) | `emit_event`, `reset_events` and `emit_debug` swallow all `OSError` silently, so a read-only directory or permission error makes observability silently absent with no operator feedback. | Best-effort logging catches `OSError` and returns `None`. | `events.py:133-137,147-152`. | Future task (with F-002): expose a non-fatal diagnostic/status once per process (stderr warning or debug flag) without raising into the agent loop. | Low: avoid noisy terminal output; tests should verify non-fatal behavior. |
| F-010 | Low | Documentation and tests (`README.md`, `tests/`, `docs/architecture-assessment.md`) | Active README sections, install/uninstall notes, the UI footer, and packaging/verification tests present `response.md` as a required feature and assert its creation; historical docs still list `response_log.py`. | Documentation and tests were updated alongside the legacy feature and never migrated when event logging became primary. | `README.md:32,52,215,416,449,525,760-773,898`; `tests/test_packaging.py:230`; `tests/test_verification.py:344`; `tests/test_observability.py:98,152`; `docs/architecture-assessment.md:27,35,119`; `ui/components.py:432`. | Fixed with F-001 in Task T-001: update active docs/tests/UI, keep historical upgrade logs untouched. | Low: documentation-only plus test updates; verify no stale active references remain. |
| F-011 | Medium | Classic proposal flow (`nodes.py`) | `generate_edit_operations()` builds an unbounded manual prompt by concatenating the target file content, agent findings, project instructions, proposed solution, and task summary; unlike `build_context`, it does not enforce `CONTEXT_TOKEN_BUDGET`. Large files/instructions can exceed the model context or crowd out safety instructions. | Classic proposal prompt bypasses the bounded context assembly path. | `nodes.py:1379-1419`; `context/compaction.py` budget helpers. | Future task: assemble operation-generation prompt through the bounded context/budget utilities and test with oversized inputs that budget markers are applied. | Medium: prompt shape changes could affect operation JSON quality; cover with scripted LLM tests. |

## Finding-to-task mapping

| Finding | Task | Status |
|---|---|---|
| F-001 | T-001 (Phase 1: remove `response.md` logging) | `DONE` (see `PROGRESS.md`) |
| F-010 | T-001 (Phase 1: update active docs/tests/UI) | `DONE` (see `PROGRESS.md`) |
| F-004, F-005 | T-002 (explicit outcomes and bounded loop fallback) | `DONE` (see `PROGRESS.md`) |
| F-003 | T-003 (centralized per-task reset) | `DONE` (see `PROGRESS.md`) |
| F-002, F-009 | T-004 (append-only run-attributed event log and non-fatal diagnostics) | `DONE` (see `PROGRESS.md`) |
| F-006, F-008 | T-005 (config-derived task retry limit and metadata-only LLM retry events) | `DONE` (see `PROGRESS.md`) |
| F-007 | T-006 | `DONE` (see `PROGRESS.md`) |
| F-011 | T-007 | `DONE` (see `PROGRESS.md`) |
| F-012, F-013, F-014 | Validation pass (post T-007) | `FIXED` (see `PROGRESS.md`) |

## Validation-discovered findings (2026-12-19, post T-007)

### F-012 - UI composer width ignored its responsive ratio and cap (Medium)

- **Reproduction:** Run `uv run python -m unittest tests.test_ui -v`; five
  composer/header tests fail. At a wide terminal `_composer_width()` returned
  the full terminal width instead of the capped value, and `render_header()`
  omitted the concise startup command hint.
- **Actual vs expected:** Composer width was the full terminal width (and
  header omitted `/help commands  ·  /exit to leave`); expected width is
  `min(int(width * 0.94), 100, width)`, with concise exit/help hint shown.
- **Verified root cause:** `prompts._composer_width()` had an unconditional
  `if width: return width` before the ratio/cap calculation, making
  `_COMPOSER_WIDTH_RATIO` and `_MAX_COMPOSER_WIDTH` dead code. `components`
  also lacked the concise startup hint expected by the header tests, and
  several UI tests still asserted the pre-rail/padding layout.
- **Affected components:** `src/coding_agent/ui/prompts.py`,
  `src/coding_agent/ui/components.py`, `tests/test_ui.py`.
- **Fix:** Removed the early return; restored concise startup hint in
  `render_header()`; updated stale layout assertions to verify the rail/padding
  layout and expected widths without weakening assertions.
- **Regression tests:** `tests/test_ui.py` (composer metadata/footer width
  assertions `width == 100` and `width == 22`, rail/gutter margins, header
  startup hint).
- **Status:** `FIXED`.

### F-013 - CLI startup marked configured mode as a user override (Medium)

- **Reproduction:** With global prompt state reset, run
  `test_cli_loop` before `test_agent_modes` or call `main()` with patched
  `AGENT_MODE`; later `create_initial_state()` used stale `get_mode()` instead
  of configured `AGENT_MODE`.
- **Actual vs expected:** CLI startup called `set_mode(...)`, setting
  `prompts._mode_overridden = True`; expected startup configuration not to be
  recorded as an interactive user override, so `has_mode_override()` remains
  false and `create_initial_state()` reads configured `AGENT_MODE` unless the
  user explicitly ran `/mode`.
- **Verified root cause:** `prompts.set_mode()` always set
  `_mode_overridden = True`, and `_run_interactive_agent()` used it for startup
  configuration; global mode state leaked across tests/calls.
- **Affected components:** `src/coding_agent/ui/prompts.py`,
  `src/coding_agent/cli.py`, `tests/test_cli_loop.py`,
  `tests/test_agent_modes.py`.
- **Fix:** Added `set_mode(mode, *, override=True)` and passed
  `override=False` from CLI startup; user `/mode` changes remain overrides.
- **Regression tests:**
  `tests/test_cli_loop.py::CliLoopTests::test_main_startup_mode_does_not_leak_user_override`,
  `tests/test_agent_modes.py::AgentModeGraphTests::test_user_mode_override_wins_over_configured_mode`.
- **Status:** `FIXED`.

### F-014 - Multi-subtask agent runs replaced the session change journal (High)

- **Reproduction:** In an isolated temp project, submit a request with three
  numbered sub-tasks that each create a file (`alpha.py`, `beta.py`,
  `gamma.py`). All files are created and each task runs, but the session
  `change_summary` and `final_report` event contain only the last task's
  `gamma.py`; session rollback can only undo the last task.
- **Actual vs expected:** Earlier subtask entries disappeared from
  `change_summary`/`final_report`; expected the session-scoped
  `ChangeJournal` and `change_summary` to accumulate all subtasks so the
  combined report and session rollback cover every task.
- **Verified root cause:** `run_agent_loop()` created a fresh `AgentSession`
  (with an empty `ChangeJournal`) whenever no session was passed;
  `nodes.agent_loop()` did not pass `state.change_journal`, then assigned the
  fresh journal/summary back to state, overwriting prior session history.
- **Affected components:** `src/coding_agent/runtime/agent_loop.py`,
  `src/coding_agent/graph/nodes.py`, `src/coding_agent/tools/change_tracker.py`
  (session journal behavior), `tests/test_task_state_reset.py`.
- **Fix:** `run_agent_loop()` accepts an optional `change_journal` and seeds
  the fresh `AgentSession` with it; `nodes.agent_loop()` passes the existing
  session journal; `created_files` accumulates only newly added journal
  entries from the current run (prior subtask entries remain in
  `change_summary`).
- **Regression tests:**
  `tests/test_task_state_reset.py::MultiTaskGraphTests::test_subtasks_share_session_journal_and_combined_report`
  (verifies combined `change_summary`, final report event, per-run
  `created_files`, and rollback of both files).
- **Status:** `FIXED`.

## Weaknesses noted but not yet converted to findings

These were observed during the audit and are recorded for follow-up triage;
they are not counted as confirmed bugs until reproduced.

- `log_section` labels remain useful as UI spinner/progress labels; after T-001
  they no longer imply any file persistence.
- Historical upgrade documents (`UPGRADES.md`, `UPGRADE_PROGRESS.md`) retain
  `response.md` mentions as history; they are not active behavior documentation.

## Validation notes and known limitations

- Scenario E repeated tool calls: the runtime has no read-result cache/reuse
  path; repeated reads re-execute (bounded by `max_repeated_calls` and doom-loop
  detection), and modified files are refreshed. This is a documented
  optimization limitation, not a confirmed correctness defect.
- Scenario D checkpoint recovery uses the existing in-memory LangGraph
  checkpointer (`MemorySaver`) for same-process interruption/resume; persistent
  cross-process session resume remains on the roadmap.
- Multi-subtask per-task fields (`modified_files`, `created_files`,
  `deleted_paths`) intentionally reset between subtasks per ADR-008; the
  combined session record is `change_summary` and journal-backed rollback.
