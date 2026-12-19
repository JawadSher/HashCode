# Session Handoff

- Date: 2026-12-19
- Completed task: **T-006 — Resolve `@mentions` against the approved project directory**
- Task status: `DONE`
- Next task ID (not started): **T-007**

## Completed this session

- Implemented only T-006 (finding F-007); T-001 through T-005 remain
  `DONE`, and T-007 remains `PENDING`.
- Unified project-root resolution in `inspect_project`:
  - an existing `state.project_directory` is treated as the approved root;
  - otherwise the root is derived from an explicit target file (nearest
    project marker or parent), an explicit target directory, or resolved cwd
    only when no project target exists;
  - target-file extraction, mention-based file discovery, and
    `resolve_mentions()` all use that resolved project directory instead of
    launch cwd.
- Hardened mention and target extraction:
  - `extract_mentioned_file()` resolves relative paths against the project
    root, rejects traversal/outside paths, and skips secret files;
  - `extract_target_file()` accepts an optional base directory;
  - `resolve_mentions()` uses `resolve_project_path()` for boundary
    enforcement, skips secret files, filters secret entries from directory
    listings, and fixes the shadowed `project` tools module alias;
  - target files outside the resolved root or pointing at secret paths are not
    loaded into project context.
- Updated README, `docs/architecture.md`, and added ADR-011.
- Added `tests/test_mention_resolution.py` (3 tests):
  - project directory outside launch cwd resolves `@file` mentions from the
    target project and ignores launch-cwd decoys, traversal, secret, and
    outside absolute mentions;
  - explicit target file outside cwd resolves its project root and
    `@mentions` from that target project;
  - mention/target resolution preserves boundary and secret skips, including
    directory-listing filtering and secret target-file rejection.

## Files changed

Modified:
- `src/coding_agent/graph/nodes.py`
- `src/coding_agent/context/__init__.py`
- `README.md`
- `docs/architecture.md`
- `docs/workflow-reliability/ARCHITECTURE_DECISIONS.md`
- `docs/workflow-reliability/FINDINGS.md`
- `docs/workflow-reliability/PROGRESS.md`
- `docs/workflow-reliability/TEST_MATRIX.md`
- `docs/workflow-reliability/SESSION_HANDOFF.md`

Created:
- `tests/test_mention_resolution.py`

No earlier task files were reverted; T-007 was not started.

## Tests executed and actual results

1. `uv run python -m unittest tests.test_mention_resolution -v`
   - **OK — Ran 3 tests in 0.393s.**
2. Combined targeted run:
   `uv run python -m unittest tests.test_agent_modes tests.test_mention_resolution tests.test_context tests.test_context_engineering tests.test_target_file_extraction tests.test_task_state_reset tests.test_observability tests.test_workflow_outcomes tests.test_validation_loop tests.test_verification tests.test_cli_loop tests.test_architecture tests.test_event_logging tests.test_conversation_routing tests.test_file_safety -v`
   - **OK — Ran 154 tests in 20.701s (skipped=2).**
3. `uv run python -m unittest discover -s tests`
   - **Ran 381 tests in 191.191s — FAILED (failures=5, skipped=2)**;
     374 passed.
   - The 5 failures are only the pre-existing `tests/test_ui.py` baseline
     failures (`test_composer_rows_are_responsive_and_capped`,
     `test_composer_window_stays_content_sized_and_centered`,
     `test_main_composer_frame_and_slash_completion`,
     `test_terminal_enter_submits_and_control_enter_inserts_newline`,
     `test_header_shows_exit_options_and_commands`), also reproduced at
     baseline commit `36ae1a0` in T-001. All non-UI suites pass.

## Remaining issues / follow-ups

- Pre-existing `tests/test_ui.py` console/terminal-width failures (5) in this
  non-console environment; unrelated to T-006, not addressed.
- Existing custom-order global prompt-mode pollution: running CLI/observability
  suites before `test_agent_modes` in a custom order can fail mode tests; full
  discover order is unaffected. Targeted runs place `test_agent_modes` first.
- Open finding for the next task:
  - F-011 (unbounded classic proposal/operation-generation prompt) → T-007

## Next task

**T-007 — Bound classic proposal and operation-generation prompts**
(`PENDING`). Do not start it in the T-006 session. Review
`IMPLEMENTATION_PLAN.md` and `FINDINGS.md` before beginning in a new session.
