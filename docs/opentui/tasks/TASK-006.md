# TASK-006: Route interactive input, approvals, and confirmations through a request broker

## Status
DONE

## Objective
Replace direct prompt_toolkit/input approval and confirmation calls in graph,
permission, and undo paths with explicit request/response methods on the
presentation/request broker, preserving legacy prompts and all permission and
typed-deletion safety rules.

## Context
`nodes.user_input`, `nodes.request_approval`, `nodes._undo_session_changes`,
`permissions/approval.py`, and `prompts.py` directly call `prompt_input` or
render Rich approval blocks. A backend adapter must correlate these requests
with frontend responses and keep deletion confirmations exact.

## Dependencies
- TASK-004 and TASK-005 must be DONE.

## Scope
### Included
- Extend presentation/request interface with typed requests and results for:
  composer input, run approval, per-operation approval (stage/tool/preview/diff/
  choices once/session/reject/reason), typed deletion confirmation, and undo
  confirmation.
- Refactor `nodes.user_input` input acquisition, run approval, `request_approval`
  approval calls, `_undo_session_changes`, and `ApprovalManager` to use the
  broker/presentation when no explicit test `input_fn` is supplied.
- Legacy adapter uses existing `render_approval`, `prompt_input`, and
  prompt_toolkit behavior, pausing activities as before.
- Business rules remain in Python: exact `DELETE <project name>`, `DELETE`,
  yes/no parsing, session approval allowance, rejection reasons, EOF handling.
- Stable request IDs in request/result objects to support correlation later.

### Excluded
- Emitting JSONL messages / waiting on a child process (TASK-010+).
- Changing command parsing service (TASK-007).
- Weakening or bypassing any permission/approval checks.

## Relevant Files
- `src/coding_agent/presentation/*`
- `src/coding_agent/graph/nodes.py`
- `src/coding_agent/permissions/approval.py`, `permissions/engine.py`
- `src/coding_agent/ui/prompts.py`, `ui/components.py`, `ui/activity.py`
- Approval, undo, prompt, and node tests

## Implementation Requirements
- Preserve `input_fn` injection compatibility for existing tests and callers.
- Preserve typed deletion confirmation behavior and rejection/session-scope
  semantics exactly.
- Legacy prompt_toolkit remains usable in TTY sessions; non-TTY fallback works.
- No approval path may be auto-approved; model output can never answer a
  request. Denied/rejected calls keep existing denial envelopes/events.
- Request broker must be usable by a worker thread waiting for a response from
  another thread (document synchronization expectations).

## Acceptance Criteria
- [x] All direct prompt/approval/confirmation calls in migrated paths go through
      the request broker interface.
- [x] Legacy prompt behavior and approval/deletion rules are preserved.
- [x] Tests cover composer input, run approval, once/session/reject approval,
      typed deletion stages (`DELETE`, `DELETE <project>`), EOF/cancel, and
      undo confirmation using a fake broker.
- [x] Existing permission/approval/undo tests pass.

## Testing Requirements
- [x] Add fake-broker tests for all request/result paths.
- [x] Run existing approval, permission, undo, prompt, and CLI loop tests.
- [x] Run full Python suite if approval/input plumbing changed broadly.

## Implementation Notes
Implemented the TASK-006 request contract and broker:

- Added `presentation/requests.py` with frozen typed request/result dataclasses
  carrying unique stable `request_id`s: `ComposerInputRequest`/
  `ComposerInputResult`, `RunApprovalRequest`/`RunApprovalResult`,
  `OperationApprovalRequest`/`OperationApprovalResult` (stage/tool/preview/
  diff/reason properties plus `choices=("once","session","reject")`),
  `DeletionConfirmationRequest`/`DeletionConfirmationResult` (preview-
  authoritative `deletion_kind`, exact `prompt` and `expected_text`), and
  `UndoConfirmationRequest`/`UndoConfirmationResult`. Results support raw
  `answer`, structured `choice`, `eof`, and `cancelled` flags.
- Added `presentation/broker.py` `RequestBroker`: thread-safe pending-ID
  registry built on `threading.Condition` with `register`, `resolve`, `cancel`,
  `cancel_all`, `close`, `wait(timeout=...)`, `pending_ids`, and deterministic
  error types (`RequestBrokerClosedError`, `RequestCancelledError`,
  `RequestTimeoutError`). Resolve-before-wait is preserved (no lost wakeup) and
  cancel/close unblock worker waiters. Synchronization expectations are
  documented in the module docstring.
- Extended the Rich-free `Presentation` protocol in `presentation/base.py` with
  `request_composer_input`, `request_run_approval`,
  `request_operation_approval`, `request_deletion_confirmation`, and
  `request_undo_confirmation`, keeping legacy `request_input`/
  `request_approval` hooks for existing callers. Exported request/broker types
  from `presentation/__init__.py` while keeping the legacy adapter lazily
  imported.
- Extended `LegacyRichPresentation` with typed methods that delegate to the
  existing `prompt_input` / `render_approval` helpers, pause activities around
  operation and deletion approvals as before, preserve TTY prompt_toolkit and
  non-TTY fallback behavior, and convert legacy `EOFError` into `eof=True`
  results.
- Refactored `ApprovalManager.prompt` to route through the active presenter's
  typed request methods when `input_fn` is `None`, while retaining the exact
  injected-`input_fn` path (including activity pause and rendering) and all
  existing parsing/business rules: yes/once words, session words only when
  `allow_session_approval` is true, structured choice handling, rejection
  reasons, preview-authoritative typed deletion (`DELETE`, exact
  `DELETE <project name>`, yes/no for files), EOF/cancel denial, and no
  auto-approval. Approval rendering for the injected path now also goes through
  the active presenter's `render_approval`.
- Refactored `nodes.user_input` composer input and run approval,
  `nodes._undo_session_changes` confirmation, and therefore
  `approval_request`/`PermissionPolicy.confirm_approval` confirmations to use
  the typed presentation requests. Kept the module-level `nodes.prompt_input`
  patch seam used by existing tests: when tests replace it, migrated node
  request paths call that injected function; otherwise they use the active
  presenter. `builtins.input` fallback remains intact through the legacy
  adapter; no approval path auto-approves and denial envelopes/events are
  unchanged.
- Added 20 new tests in `tests/test_presentation.py` (52 total) covering the
  thread-safe broker (worker wait/resolve, cancel, close, timeout, duplicate,
  unique IDs), composer input/EOF/cancel, run approval approve/reject/EOF/cancel,
  once/session/reject structured and legacy answers, session allowance,
  policy session allowlist grant, graph `request_approval`, typed deletion
  stages/file/folder/project/forged-stage/EOF/cancel, undo confirmation
  yes/cancel/EOF and `/undo` flow, worker-thread broker-backed approval wait,
  and legacy typed delegation/EOF behavior.

## Files Changed
- `src/coding_agent/presentation/requests.py` (new)
- `src/coding_agent/presentation/broker.py` (new)
- `src/coding_agent/presentation/base.py`
- `src/coding_agent/presentation/legacy.py`
- `src/coding_agent/presentation/__init__.py`
- `src/coding_agent/permissions/approval.py`
- `src/coding_agent/graph/nodes.py`
- `tests/test_presentation.py`
- `docs/opentui/tasks/TASK-006.md`
- `docs/opentui/TASK_BOARD.md`
- `docs/opentui/CURRENT_TASK.md`
- `docs/opentui/PROGRESS_LOG.md`
- `docs/opentui/ARCHITECTURE.md`

## Test Results
- `uv run python -m unittest tests.test_presentation -v` -> Ran 52 tests, OK,
  exit 0.
- `uv run python -m unittest tests.test_presentation tests.test_permissions
  tests.test_permission_engine tests.test_undo_command tests.test_delete_path
  tests.test_conversation_routing tests.test_llm_output
  tests.test_persistent_sessions tests.test_task_state_reset
  tests.test_workflow_outcomes tests.test_ui tests.test_cli_loop
  tests.test_agent_modes tests.test_observability tests.test_validation_loop
  tests.test_verification` -> Ran 284 tests in 26.157s, OK, exit 0.
- `uv run python -m unittest discover -s tests` -> Ran 579 tests in 134.622s,
  OK (skipped=2), exit 0 (baseline 559; +20 new tests, no regressions).

## Remaining Issues
None for TASK-006. JSONL transport/request correlation emission remains
TASK-010+; slash command service extraction remains TASK-007; runtime tool
lifecycle events remain TASK-008; session operations extraction remains
TASK-009. TASK-028/029/030 remain TODO with unmet dependencies; genuine Windows
ARM64 renderer verification remains TASK-031 and no ARM64 support is claimed.

## Completion
- Status: DONE
- Completed date: 2026-12-25
- Commit: none (uncommitted working-tree changes)
