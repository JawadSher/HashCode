# Session Handoff

- Date: 2026-12-19
- Completed task: **T-007 — Bound classic proposal and operation-generation prompts**
- Task status: `DONE`
- Next task ID: none (all planned tasks T-001 through T-007 are `DONE`)

## Completed this session

- Implemented only T-007 (finding F-011); T-001 through T-006 remain `DONE`.
- Added `assemble_bounded_prompt()` in `context/compaction.py` (exported from
  `context`):
  - weights prompt sections with water-filling so small sections stay intact
    and large sections share remaining budget;
  - truncates oversized sections individually with the explicit
    `... [truncated to fit context budget]` marker;
  - strictly clamps the complete prompt to `CONTEXT_TOKEN_BUDGET` characters
    (4 chars/token) while preserving the fixed preamble.
- Routed classic manual prompts through the bounded helper:
  - `generate_edit_operations`: fixed schema/safety instructions plus weighted
    task summary, project, target path, target content (highest weight so
    exact edit text stays available), findings, instructions, and proposed
    solution;
  - `propose_solution`: bounded structured context, dedicated
    validation/verification evidence section for correction attempts, and
    bounded assembled context, with mode/safety preamble preserved;
  - `investigate_error`: bounded task summary and traceback sections.
- Nodes resolve the active context budget dynamically so config overrides and
  node-level test overrides are honored.
- Addressed finding F-011 and added ADR-012.
- Updated README, `docs/architecture.md`, `FINDINGS.md`, `PROGRESS.md`,
  `TEST_MATRIX.md`, and `SESSION_HANDOFF.md`.

## Files changed

Modified:
- `src/coding_agent/context/compaction.py`
- `src/coding_agent/context/__init__.py`
- `src/coding_agent/graph/nodes.py`
- `README.md`
- `docs/architecture.md`
- `docs/workflow-reliability/ARCHITECTURE_DECISIONS.md`
- `docs/workflow-reliability/FINDINGS.md`
- `docs/workflow-reliability/PROGRESS.md`
- `docs/workflow-reliability/TEST_MATRIX.md`
- `docs/workflow-reliability/SESSION_HANDOFF.md`

Created:
- `tests/test_prompt_bounds.py` (7 tests)

No earlier task files were reverted.

## Tests executed and actual results

1. `uv run python -m unittest tests.test_prompt_bounds -v`
   - **OK — Ran 7 tests in 0.036s.**
2. Combined targeted run:
   `uv run python -m unittest tests.test_agent_modes tests.test_prompt_bounds tests.test_llm_output tests.test_permission_engine tests.test_validation_loop tests.test_verification tests.test_workflow_outcomes tests.test_context tests.test_context_engineering tests.test_agent_loop tests.test_conversation_routing tests.test_llm_retries tests.test_llm_tools tests.test_task_state_reset tests.test_observability tests.test_cli_loop tests.test_architecture`
   - **OK — Ran 179 tests in 13.910s.**
3. `uv run python -m unittest discover -s tests`
   - **Ran 388 tests in 106.781s — FAILED (failures=5, skipped=2)**;
     381 passed.
   - The 5 failures are only the pre-existing `tests/test_ui.py` baseline
     failures (`test_composer_rows_are_responsive_and_capped`,
     `test_composer_window_stays_content_sized_and_centered`,
     `test_main_composer_frame_and_slash_completion`,
     `test_terminal_enter_submits_and_control_enter_inserts_newline`,
     `test_header_shows_exit_options_and_commands`), also reproduced at
     baseline commit `36ae1a0` in T-001. All non-UI suites pass.

## Remaining issues / follow-ups

- Pre-existing `tests/test_ui.py` console/terminal-width failures (5) in this
  non-console environment; unrelated to T-007, not addressed.
- Existing custom-order global prompt-mode pollution: running CLI/observability
  suites before `test_agent_modes` in a custom order can fail mode tests; full
  discover order is unaffected. Targeted runs place `test_agent_modes` first.
- No open findings or planned tasks remain in the workflow reliability plan.

## Next task

None. `IMPLEMENTATION_PLAN.md` tasks T-001 through T-007 are all `DONE`.
