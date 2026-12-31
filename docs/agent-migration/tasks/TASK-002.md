# TASK-002 — Validate compatibility and baseline

**Status:** DONE

**Completed:** 2026-12-31  
**Authorization:** TASK-002 only. No dependency installation or dependency-manifest edits were made.

## Objective

Confirm supported LangChain, `langchain-groq`, LangGraph and Python 3.14 compatibility; capture baseline tests and document dependency choices before adding packages.

## Dependencies

TASK-001; explicit implementation authorization. Both satisfied: TASK-001 is `DONE` and TASK-002 authorization was granted.

## Scope

Dependency/API compatibility research, lockfile impact review and baseline tests only. No broad upgrades. No production source, tests, `pyproject.toml` or `uv.lock` changes.

## Relevant files

`pyproject.toml`, `uv.lock`, `src/coding_agent/llm.py`, `graph/builder.py`, `graph/checkpoint_sqlite.py`, relevant tests.

## Implementation steps

1. Reinspected worktree and current package constraints: worktree clean at start; branch `main`; HEAD `0aabe77`; Python runtime `3.14.6`; project `requires-python = ">=3.14"`; `uv 0.13.7`.
2. Checked supported package APIs and Python-floor constraints from PyPI JSON metadata and downloaded wheel contents (no installs into the profile/venv).
3. Chose narrowly scoped versions and reviewed lockfile impact using a temporary copy of the manifest/lockfile and `uv lock --dry-run`.
4. Ran existing focused and regression tests; exact commands/results are recorded below.
5. No dependencies were installed or edited; version selection is documented in `DECISIONS.md` (D-008) and below for TASK-003 to apply.

## Compatibility matrix and version evidence

Checked on 2026-12-31 against PyPI JSON API (`https://pypi.org/pypi/<package>/json`) and installed/locked versions.

| Package | Current lock/venv | Latest on PyPI (date) | `Requires-Python` | Relevant requirements | Decision |
| --- | --- | --- | --- | --- | --- |
| `langchain` | not present | `1.7.1` | `>=3.11,<4` | `langchain-core>=1.9.4,<2`; `langgraph>=1.3.2,<1.4`; `pydantic>=2.7.4` | Add `langchain~=1.7.1` in TASK-003 |
| `langchain-groq` | not present | `1.2.1` | `>=3.11,<4` | `groq>=0.30.0`; `langchain-core>=1.8.2,<2` | Add `langchain-groq~=1.2.1` in TASK-003 |
| `langchain-core` | `1.9.4` | `1.9.8` | `>=3.11,<4` | satisfies both new requirements | Keep locked `1.9.4`; no upgrade needed |
| `langgraph` | `1.3.3` | `1.3.6` | `>=3.11` | satisfies `langchain 1.7.1` `>=1.3.2,<1.4` | Keep locked `1.3.3`; no upgrade needed |
| `langgraph-checkpoint` | `4.3.2` | `4.4.2` | `>=3.11` | `langchain-core>=0.2.38` | Keep locked `4.3.2`; existing saver tests pass |
| `groq` | `1.7.0` | `1.7.0` | `>=3.10` | satisfies `langchain-groq` `>=0.30.0` | Keep locked `1.7.0` |
| Python runtime | `3.14.6` | — | project `>=3.14` | both new wheels are `py3-none-any`; both declare Python 3.14 support | Compatible |

Sources/evidence:
- `langchain 1.7.1`: `requires_python = ">=3.11,<4"`, classifier `Programming Language :: Python :: 3.14`, wheel `langchain-1.7.1-py3-none-any.whl`.
- `langchain-groq 1.2.1`: `requires_python = ">=3.11,<4"`, classifier `Programming Language :: Python :: 3.14`, wheel `langchain_groq-1.2.1-py3-none-any.whl`.
- Current lock: `uv lock --check` succeeded with 57 packages before any changes.
- Lockfile impact reviewed in a temporary copy of `pyproject.toml` + `uv.lock` with `"langchain~=1.7.1"` and `"langchain-groq~=1.2.1"` added: `Resolved 59 packages`; output reported only `Add langchain v1.7.1` and `Add langchain-groq v1.2.1`. No existing package version changed and no unrelated upgrade occurred. `uv.lock` in the repository was not edited.
- Non-invasive runtime smoke check with extracted wheels placed on `PYTHONPATH` (not installed) under the project venv Python `3.14.6`:
  - `import langchain`, `import langchain_groq` -> versions `1.7.1` and `1.2.1`.
  - `ChatGroq(model="openai/gpt-oss-120b", api_key="dummy", temperature=0.2, max_tokens=128, max_retries=1)` constructed successfully.
  - `create_agent(model=FakeMessagesListChatModel(...), system_prompt="test")` imported and invoked successfully (2 messages, final content `hello`).

## Chosen API surface (for TASK-003+)

Verified from the downloaded `langchain 1.7.1` and `langchain-groq 1.2.1` wheels and installed `langchain-core 1.9.4` / `langgraph 1.3.3`:

- **Agent factory:** `from langchain.agents import create_agent`.
  - Signature includes `create_agent(model, tools=None, *, system_prompt=None, middleware=(), response_format=None, state_schema=None, context_schema=None, checkpointer=None, store=None, interrupt_before=None, interrupt_after=None, debug=False, name=None, cache=None, transformers=None)` and returns a compiled LangGraph `CompiledStateGraph`.
  - `middleware` accepts `AgentMiddleware` instances; API includes `AgentMiddleware`, `SummarizationMiddleware`, `HumanInTheLoopMiddleware`, `ToolCallLimitMiddleware`, `ModelCallLimitMiddleware`, `ContextEditingMiddleware`, `ModelRetryMiddleware`, and related middleware in `langchain.agents.middleware`.
  - `create_agent` accepts direct chat model instances (required for deterministic fake injection) as well as model strings.
- **Groq adapter:** `from langchain_groq import ChatGroq` (exposes `ChatGroq`, `__version__`).
  - Pydantic fields include `model_name` (alias `model`), `groq_api_key` (`SecretStr`), `temperature`, `max_tokens`, `request_timeout`, `max_retries`, `streaming`, `reasoning_format`, `reasoning_effort`.
  - Supports `bind_tools` and `with_structured_output`.
  - Existing `GROQ_MODEL` default `openai/gpt-oss-120b` is accepted by the model field; `GROQ_API_KEY` maps to `groq_api_key`/`api_key`.
  - Reasoning behavior: `reasoning_format` defaults to provider default; TASK-003 should keep private reasoning out of logs/UI (`hidden` or ignore reasoning fields) per existing `llm.py` behavior.
- **Fake models:** installed `langchain_core.language_models.fake_chat_models` provides `FakeChatModel`, `FakeListChatModel`, `FakeMessagesListChatModel`, `GenericFakeChatModel`, `ParrotFakeChatModel`.
- **Tool adapters:** installed `langchain_core.tools` provides `BaseTool`, `StructuredTool`, `tool`. D-002 still applies: adapters must delegate to the existing HashCode trusted execution pipeline, never directly to tool handlers.
- **Checkpoint compatibility (resolves D-004 pending status):**
  - `langgraph-checkpoint 4.3.2` `BaseCheckpointSaver` signatures match `SQLiteCheckpointSaver` (`get_next_version(current, channel)`, `put`, `put_writes`, `list`, `get_tuple`).
  - `create_agent(..., checkpointer=SQLiteCheckpointSaver(...))` with `_new_checkpoint_serde()` worked in a temporary-profile smoke test: first invoke returned 2 messages, resumed invoke on the same `thread_id` returned 4 messages; `list_thread_ids()` returned the thread; 6 checkpoints were stored. No changes to `SQLiteCheckpointSaver` were required in TASK-002.

## Lockfile impact

- Adding `langchain~=1.7.1` and `langchain-groq~=1.2.1` should add exactly two distributions to `uv.lock` at the verified versions, with no transitive upgrades.
- TASK-003 should run the actual manifest/lock update (e.g. add the two dependencies and `uv lock`) and re-run the focused/full tests recorded here. TASK-002 intentionally left `pyproject.toml` and `uv.lock` untouched because its scope is research/baseline only.

## Required tests

Current LLM/tool-loop, checkpoint/session, permissions, context and backend suites; full suite as appropriate.

## Actual results

### Commands and outcomes

1. `uv lock --check` (repo root, Python 3.14 lock):
   - `Resolved 57 packages in 27ms`; exit code 0; no lockfile changes.

2. Focused baseline:
   ```
   .venv\Scripts\python.exe -m unittest tests.test_agent_loop tests.test_llm_tools tests.test_llm_retries tests.test_llm_output tests.test_runtime tests.test_persistent_sessions tests.test_session_service tests.test_permissions tests.test_permission_engine tests.test_registry tests.test_context tests.test_context_budget tests.test_context_engineering tests.test_backend_bridge tests.test_backend_session_protocol tests.test_integration_fake_llm
   ```
   - Result: `Ran 288 tests in 15.686s` — **OK** (exit 0).

3. Regression baseline excluding `test_packaging` (44 modules):
   ```
   .venv\Scripts\python.exe -m unittest tests.test_agent_loop ... tests.test_workflow_outcomes
   ```
   (all `tests/test_*.py` except `tests/test_packaging.py`)
   - Result: `Ran 721 tests in 89.660s` — **FAILED (failures=2, skipped=7)**.
   - Two pre-existing failures, both unrelated to TASK-002 (no source/manifest changes were made):
     - `tests.test_opentui_packaging.OpenTuiPackagingTests.test_packaged_frontend_snapshot_matches_source_ui` for `scripts/ensure-bun.ps1`: `ui/scripts/ensure-bun.ps1` and packaged `src/coding_agent/opentui_ui/scripts/ensure-bun.ps1` differ. This matches audit risk #8 (duplicate frontend trees drifting); not caused by TASK-002.
     - `tests.test_target_file_extraction.TargetFileExtractionTests.test_resolves_filename_mentioned_without_full_path`: expects `D:/HashCode/dummy-project/src/calculator.py`, which is absent after commit `d8b9f9b` removed `dummy-project`. Not caused by TASK-002.

4. Full baseline including `test_packaging` (45 modules):
   - Command was the same 44-module run plus `tests.test_packaging`.
   - Observed a failure in `tests.test_packaging.InstalledToolTests.test_installed_version_help_and_startup_from_any_directory` and the suite then hung past 900s while orphaned real OpenTUI/Bun/backend child processes remained. Root cause: running installed `hashcode` with no arguments launches the real OpenTUI stack (`bun.exe run start`, `bun.exe src/main.tsx`, installed Python `-m coding_agent.backend`), which is an environment/UI integration path outside TASK-002 scope.
   - The run was terminated (not a valid completion); leaked child processes were identified and stopped. Do not treat this test as a baseline signal without isolating/cleaning up its child process tree.
   - Remaining packaging tests were run separately with that one startup test excluded (programmatic `unittest` loader filtering `test_installed_version_help_and_startup_from_any_directory`):
     - Result: `Ran 7 tests in 51.435s` — **OK** (exit 0).
     - Only `test_installed_version_help_and_startup_from_any_directory` remains unverified by design in this task.

5. Non-invasive wheel-based compatibility checks (no installation):
   - `langchain 1.7.1` + `langchain-groq 1.2.1` imported on Python 3.14.6 with locked `langchain-core 1.9.4`/`langgraph 1.3.3`.
   - `create_agent` + fake model + `ChatGroq` construction succeeded.
   - `create_agent` + existing `SQLiteCheckpointSaver` thread resume smoke test succeeded (2 -> 4 messages, 6 checkpoints).

### Files modified

- `docs/agent-migration/tasks/TASK-002.md`
- `docs/agent-migration/TASK_BOARD.md`
- `docs/agent-migration/CURRENT_TASK.md`
- `docs/agent-migration/PROGRESS_LOG.md`
- `docs/agent-migration/DECISIONS.md`

No production source, test, `pyproject.toml` or `uv.lock` files were changed.

## Remaining blockers

None for TASK-002. TASK-003 is awaiting explicit authorization. Existing pre-existing test failures and the startup GUI test hang are recorded above and are not masked or "fixed" in this task.

## Handoff notes

- TASK-003 may now add `langchain~=1.7.1` and `langchain-groq~=1.2.1` to `pyproject.toml`, run `uv lock`, and verify the resulting lockfile only adds those two packages (expected 59 packages total).
- Use supported `create_agent()` and `ChatGroq` APIs documented above; inject deterministic fake models for tests; do not require live Groq calls.
- Keep the existing `LLMClient` and legacy graph callable until later cutover (D-006); keep safety/approval authority in HashCode (D-002).
- Reuse `SQLiteCheckpointSaver` with `_new_checkpoint_serde()` for checkpointer compatibility (D-004 now verified for the tested path); no competing checkpoint store.
- Do not touch existing failing tests (`test_packaged_frontend_snapshot_matches_source_ui`, `test_resolves_filename_mentioned_without_full_path`) as part of TASK-003; they are pre-existing and out of scope. Note the `test_installed_version_help_and_startup_from_any_directory` UI-launch hang when running the full suite.
- TASK-003 must not expose real tools until TASK-004 adapters enforce the trusted execution pipeline; no runtime cutover in TASK-003.
