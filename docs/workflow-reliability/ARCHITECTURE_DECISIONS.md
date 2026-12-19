# Architecture Decisions

Status legend: `Accepted`, `Proposed`, `Superseded`.

## ADR-001 — Structured events are the only persistent run log

- **Status:** Accepted (2026-12-18, Task T-001)
- **Context:** HashCode maintained a second Markdown transcript (`response.md`)
  containing full prompts and responses, including project context and file
  bodies. It duplicated LLM calls, was unredacted, and created partial sections
  during streaming. `events.jsonl` already records observable lifecycle facts
  (requests, routing, tool selection, validation, permission decisions,
  approvals, verification, reports) with redaction and no prompt/file bodies.
- **Decision:** Remove `response_log.py`, the `response.md` path/config,
  automatic creation/reset/append/stream writes, UI references, active docs,
  and generated artifact. `events.jsonl` is the sole persistent run log.
- **Consequences:**
  - No full prompt/response transcript file is produced; debugging relies on
    structured event metadata and terminal output.
  - User/project content and model replies are no longer duplicated to disk by
    the agent transcript logger.
  - `log_section` arguments remain as UI progress labels/compatibility metadata
    for LLM calls and never cause persistence.

## ADR-002 — LangGraph orchestrates; runtime owns the tool loop

- **Status:** Accepted (existing architecture constraint)
- **Decision:** `graph/` owns high-level workflow nodes and routing;
  `runtime/agent_loop.py` and `runtime/tool_executor.py` own the LLM ↔ tool
  conversation, validation, permission/approval gating, and execution. The
  runtime must not import LangGraph or `graph/`.
- **Consequences:** T-001 and later reliability tasks must preserve this
  boundary and `tests/test_architecture.py`.

## ADR-003 — Permission and approval enforcement stays centralized

- **Status:** Accepted (existing architecture constraint)
- **Decision:** The model's proposed tool calls are classified by the central
  permission policy/engine (`allow` / `ask` / `deny`) and approval prompts;
  model-supplied risk/approval hints are ignored. Project boundaries, secret
  paths, protected paths, and dangerous commands remain enforced in the
  permission layer.
- **Consequences:** Logging cleanup must not bypass, duplicate, or weaken
  permission enforcement; no permission behavior changes in T-001.

## ADR-004 — Remove active legacy logging references; preserve history

- **Status:** Accepted (2026-12-18, Task T-001)
- **Decision:** Remove/update `response.md` references in active code, tests,
  UI, README, and active architecture reference docs. Leave historical upgrade
  records (`UPGRADES.md`, `UPGRADE_PROGRESS.md`) untouched as history.
- **Consequences:** Repository-wide searches for active legacy symbols should
  return no matches outside historical documents (and possibly this tracking
  directory's own historical explanation).

## ADR-005 — Keep `log_section` as a UI/progress label only

- **Status:** Accepted (2026-12-18, Task T-001)
- **Context:** `_chat_with_events` in `graph/nodes.py` uses `log_section` to
  derive the spinner/activity title; LLM methods accept it for caller
  compatibility.
- **Decision:** Keep existing `log_section` parameters/labels as UI labels, but
  they are inert with respect to persistence after T-001.
- **Consequences:** Removes behavior without breaking callers/tests that pass a
  section label; a later cleanup may rename it if desired.

## ADR-006 — One reliability task per session

- **Status:** Accepted (2026-12-18)
- **Decision:** Each session implements at most one planned task, records actual
  verification results, updates tracking docs, and stops with the next task ID.
- **Consequences:** Prevents scope creep and keeps changes reviewable; future
  tasks remain `PENDING` until their own session.

## ADR-007 — Explicit workflow outcomes drive routing; display status is inert

- **Status:** Accepted (2026-12-18, Task T-002)
- **Context:** Graph conditional edges previously parsed `execution_status`
  string prefixes, mixing display state with control flow. Stopped agent loops
  (`max_steps`/`doom_loop`/`cancelled`) fell through to `propose_solution`,
  causing extra solution/edit-generation LLM calls after a safeguard fired.
- **Decision:** Add typed outcome values to `AgentState`
  (`agent_loop_outcome`, `proposal_outcome`, `apply_outcome`) and a typed
  `AgentLoopStatus` on the runtime result. Keep `execution_status` for display
  and events only; edges route solely from explicit outcomes. Deterministic
  policy:
  - loop `pending`/`skipped` -> `propose_solution`; loop `failed` ->
    `final_report`;
  - loop `completed` in Build -> `validate_changes` when files changed,
    `final_report` for a no-change answer with findings, otherwise proposal;
    in non-Build modes -> `propose_solution` (preserve plan/explore/review);
  - loop `limit`/`doom_loop`/`cancelled` -> `validate_changes` only when
    changes exist, otherwise `final_report` with partial findings/status and no
    proposal or edit-generation fallback;
  - proposal `proposed` in Build -> `request_approval`, every other proposal
    outcome/mode -> `final_report`;
  - apply `applied`/`already_applied` in Build -> `validate_changes`, every
    other apply outcome/mode -> `final_report`.
- **Consequences:** Routing branches are explicit and testable without string
  matching; safeguard stops cannot trigger additional LLM edit calls; existing
  mode restrictions, approval receipts, rollback, terminal status text, and
  event payloads remain intact.

## ADR-008 — Per-task state is reset from one authoritative field inventory

- **Status:** Accepted (2026-12-18, Task T-003)
- **Context:** `prepare_next_task()` manually reset a long list of fields but
  omitted `dependency_info`, so `target_file` and stale discovery entries
  leaked into later sub-tasks. CLI initial-state construction duplicated model
  defaults, allowing the two paths to drift.
- **Decision:** `state.py` owns the field inventory. Only documented
  session-scoped fields survive a sub-task boundary: `agent_mode`,
  `permission_mode`, `max_retries`, `session_allowlist`, `change_journal`,
  `change_summary`, and the remaining `pending_tasks` queue. Every other
  `AgentState` field is per-task and resets from fresh model defaults.
  `initial_task_state()` derives the CLI initial dict from those defaults, and
  `reset_task_state()` resets all per-task fields in place; both
  `cli.create_initial_state()` and `nodes.prepare_next_task()` use these
  helpers. `created_files`, `rejected_operations`, and `skipped_operations`
  are per-task current-report fields; session change history stays in
  `change_journal`/`change_summary`.
- **Consequences:** New `AgentState` fields default to per-task reset unless
  explicitly added to the session inventory. Clearing `dependency_info` per
  task removes `target_file` and stale discovery entries while the journal,
  session allowlist, modes, and pending queue persist as intended.
- **Validation update (2026-12-19):** The dynamic runtime now receives the
  existing session `change_journal` from `nodes.agent_loop()` (seeding a fresh
  `AgentSession` when needed) so each subtask run appends to the shared journal
  and combined `change_summary`/rollback instead of replacing prior entries
  (finding F-014).

## ADR-009 — Event log is append-only and attributed by session and run

- **Status:** Accepted (2026-12-18, Task T-004)
- **Context:** All tasks and concurrent processes shared one `events.jsonl`, and
  `reset_events()` truncated it at every task start, wiping prior or concurrent
  events. Logging failures were swallowed silently, leaving observability
  absent with no operator feedback.
- **Decision:** Retain the documented `events.jsonl` path as a shared
  append-only JSONL log. Each full record is appended under a thread and
  cross-process file lock without truncation. `reset_events()` assigns a fresh
  `run_id` and appends a `run_started` marker; every event carries `run_id` and,
  when active, `session_id`. `read_events()` tolerates blank, malformed,
  non-object, and invalid-UTF-8 lines. The first write/serialization failure is
  captured in `last_logging_error()` and printed once to stderr; later failures
  are ignored without raising into the agent loop.
- **Consequences:** Concurrent and sequential tasks remain readable and
  attributable; earlier runs are preserved until an operator archives or
  removes the file. A read-only or unavailable log location does not crash the
  agent, and operators receive one clear warning per process.

## ADR-010 — Retry limits come from config and provider retries emit metadata

- **Status:** Accepted (2026-12-18, Task T-005)
- **Context:** `config.MAX_RETRIES` was unused while `AgentState.max_retries`
  and CLI initial state hardcoded 5, so changing the configured limit had no
  effect. The LLM client also retried transient provider failures silently, so
  the event log could not distinguish a delayed success from a first-try
  success or show why a request exhausted retries.
- **Decision:** `config.MAX_RETRIES` (default 5) is the single source for the
  `AgentState.max_retries` default and `initial_task_state()` unless an
  explicit override is passed. `LLM_MAX_RETRIES` and `LLM_RETRY_BASE_DELAY`
  remain a separate provider-failure retry policy. Before each transient
  backoff, `_create_with_retry()` emits a metadata-only `llm_retry` event
  (`attempt`, `max_retries`, `delay`, `error_type`); before reraising an
  exhausted transient failure it emits `llm_retry_exhausted` (`attempt`,
  `max_retries`, `error_type`). Non-transient errors raise immediately without
  retry events. Event emission is wrapped so logging failures cannot interrupt
  or replace the provider result or exception.
- **Consequences:** Changing `MAX_RETRIES` changes the effective per-task
  validation retry limit. Retry delays, eventual success, and exhaustion are
  observable without recording prompts, responses, or provider error text, and
  event-hook failures never break the LLM call path.

## ADR-011 — Mentions resolve against the resolved project directory

- **Status:** Accepted (2026-12-19, Task T-006)
- **Context:** `inspect_project` resolved natural-language file mentions with
  `extract_mentioned_file(..., Path.cwd())`, while project discovery and
  `resolve_mentions()` used the resolved `project_dir`. Depending on whether a
  target file, directory, or explicit `project_directory` supplied the root,
  the same request could resolve mentions against launch cwd, miss files in an
  external target project, or find a same-named decoy in cwd. The context
  module also shadowed the `project` tools module, so directory mentions were
  broken.
- **Decision:** `inspect_project` determines one resolved project directory
  before mention resolution: an existing `state.project_directory` is
  authoritative; otherwise it derives the root from an explicit target file
  (nearest project marker or file parent) or target directory, falling back to
  the resolved launch directory only when no project target exists. Target-file
  extraction, mention-based file discovery, and `resolve_mentions()` all use
  that root. Mention paths are resolved through `resolve_project_path()`,
  project-escaping traversal/symlink paths and secret files are skipped, target
  files are validated against the same root, and directory listings exclude
  secret entries.
- **Consequences:** Requests launched from a different cwd resolve `@file`
  mentions consistently against the target project, while relative traversal,
  outside absolute paths, and secret-file paths remain excluded from target
  content and mention context.

## ADR-012 — Classic proposal and operation-generation prompts are bounded

- **Status:** Accepted (2026-12-19, Task T-007)
- **Context:** `generate_edit_operations()` and `propose_solution()` manually
  concatenated target content, agent findings, project instructions, task
  summary, proposed solution, and correction evidence into prompt strings
  without enforcing `CONTEXT_TOKEN_BUDGET`. Oversized files or instructions
  could overflow the model context, crowd out fixed safety/schema instructions,
  or duplicate unbounded context from `build_context()`. `investigate_error()`
  also interpolated an arbitrarily large traceback directly.
- **Decision:** Add `assemble_bounded_prompt()` in `context/compaction.py` and
  export it through `context`: it keeps the fixed preamble, allocates the
  remaining character budget across weighted sections using water-filling,
  truncates oversized sections with the explicit
  `... [truncated to fit context budget]` marker, and clamps the final prompt
  strictly to `CONTEXT_TOKEN_BUDGET`. Classic operation generation, solution
  proposals (including a dedicated correction-evidence section), and error
  investigation route their manual prompt assembly through this helper.
  Operation-generation target content receives the highest section weight so
  exact content stays available for replacements when it fits; config budget
  overrides are resolved dynamically by nodes.
- **Consequences:** Oversized target files, instructions, findings, solutions,
  and tracebacks cannot exceed the configured prompt budget. Every truncated
  section carries a visible marker, fixed schema/mode/safety instructions stay
  intact, and scripted JSON operation parsing, approval, verification, and
  mode restrictions are unchanged.
