# TASK-003 — Central LangChain model and agent factory

**Status:** DONE

## Objective

Add a provider-independent factory using supported `create_agent()` and a Groq adapter while preserving existing configuration and keeping the legacy runtime callable.

## Dependencies

TASK-002.

## Scope

New agent construction boundary, model configuration, prompt and lifecycle/error handling. No runtime cutover.

## Relevant files

`src/coding_agent/llm.py`, `config.py`, `runtime/`, `graph/`, `pyproject.toml`, new agent adapter/factory modules and tests.

## Implementation steps

1. Define typed provider-independent config and factory API.
2. Implement Groq adapter and deterministic fake-model injection.
3. Implement `create_agent()` invocation and bounded visible streaming.
4. Preserve retry/error redaction and current provider settings.
5. Add tests while retaining existing LLM client.

## Acceptance criteria

- Direct answer and dynamic model/tool decision loop work with fake model.
- Model selection/configuration is not coupled throughout runtime to Groq.
- Streaming/error behavior is observable and secrets/private reasoning are not logged.
- Existing tests continue to pass.

## Required tests

Fake direct response, tool-call request, provider failure/retry, malformed response, streaming and configuration tests.

## Actual results

### Implementation

- Added `langchain~=1.7.1` and `langchain-groq~=1.2.1` to `pyproject.toml` and updated `uv.lock` (resolved 59 packages; the lockfile diff adds only `langchain v1.7.1` and `langchain-groq v1.2.1`, with no upgrades). `uv lock --check` exits 0.
- Added provider-neutral agent construction modules:
  - `src/coding_agent/model_config.py`: immutable `ModelSettings` and `AgentConfig` with validation and safe summaries; `api_key` is excluded from `repr` and `safe_summary()`. Defaults preserve the existing `GROQ_MODEL`, `GROQ_API_KEY`, `LLM_MAX_RETRIES` and `LLM_RETRY_BASE_DELAY` settings. `config.py` adds `LLM_PROVIDER` (env `CODING_AGENT_LLM_PROVIDER`, default `groq`).
  - `src/coding_agent/model_providers.py`: provider registry/API and `GroqModelProvider` using `langchain_groq.ChatGroq` (`max_retries=0` so factory middleware owns retry policy; `reasoning_format="hidden"` when `hide_reasoning` is enabled). Injected models bypass provider construction and credentials, enabling deterministic tests without Groq.
  - `src/coding_agent/agent_prompt.py`: shared base system prompt, mode prompt and untrusted project-instruction framing. Legacy `runtime/agent_loop.py` imports the shared base prompt, preserving its prompt/behavior while avoiding duplication.
  - `src/coding_agent/agent_factory.py`: `AgentFactory`, `build_agent()` and `run_agent()`. `build_agent()` calls the supported `langchain.agents.create_agent(...)` with the configured model, prompt, tools (empty by default; no HashCode registry tools exposed in TASK-003), retry middleware, optional checkpointer, debug flag and name. `run_agent()` supports streaming (`stream_mode=["messages", "values"]`) and non-streaming invoke, forwards bounded visible assistant chunks to callbacks/`StreamingDisplay`, suppresses reasoning blocks/metadata and provider reasoning, emits metadata-only `llm_request`/`llm_response`/`llm_error`/`llm_retry`/`llm_retry_exhausted`/`llm_stream_truncated` events plus agent statuses, returns structured `complete`/`llm_error`/`invalid_response` results, and redacts secrets from error summaries.
  - `RetryObservabilityMiddleware` implements transient-error backoff and metadata-only retry events for both sync and async model-call hooks.
- Existing `LLMClient`, runtime loop, graph orchestration, permissions, approvals, backend/JSONL and OpenTUI code remain callable and unchanged except for sharing the prompt constant and the added provider config setting.
- Added `tests/test_agent_factory.py` with 21 tests covering direct fake response, fake tool-call decision loop, prompt/middleware/create_agent invocation, non-streaming invoke, transient retry success and exhaustion, permanent/malformed errors, redaction and no-content logging, private reasoning suppression, bounded streaming/truncation, presenter/status lifecycle, config validation, Groq adapter mapping, provider registry, fake-model injection and invalid-response handling.

### Commands and outcomes

1. `uv lock --check`
   - `Resolved 59 packages`; exit code 0.

2. Focused factory tests:
   ```
   .venv\Scripts\python.exe -m unittest tests.test_agent_factory
   ```
   - `Ran 21 tests in 0.378s` — **OK**.

3. Focused regression with architecture and existing LLM/runtime suites:
   ```
   .venv\Scripts\python.exe -m unittest tests.test_architecture tests.test_llm_retries tests.test_llm_output tests.test_llm_tools tests.test_agent_loop tests.test_runtime tests.test_agent_factory
   ```
   - `Ran 122 tests in 10.417s` — **OK**.

4. Regression excluding `test_packaging` (45 modules, all `tests/test_*.py` except `test_packaging.py`):
   - `Ran 742 tests in 85.726s` — **FAILED (failures=2, skipped=7)**.
   - The two failures are the same pre-existing baseline failures recorded in TASK-002, unrelated to TASK-003 (721 baseline tests + 21 new tests = 742):
     - `tests.test_opentui_packaging.OpenTuiPackagingTests.test_packaged_frontend_snapshot_matches_source_ui` (`scripts/ensure-bun.ps1` snapshot drift between `ui/` and packaged frontend tree).
     - `tests.test_target_file_extraction.TargetFileExtractionTests.test_resolves_filename_mentioned_without_full_path` (expects removed `dummy-project` path).
   - They were not modified, masked or "fixed" in this task.

5. Packaging tests excluding the known-hanging installed UI startup test (`test_installed_version_help_and_startup_from_any_directory`):
   - `Ran 7 tests in 37.291s` — **OK**.
   - The installed startup test remains unverified in this environment per the TASK-002 baseline (launches real OpenTUI/Bun/backend children and hangs).

6. Import/version check in `.venv`:
   - `langchain 1.7.1`, `langchain_groq 1.2.1`; importing `coding_agent.agent_factory` and `coding_agent.runtime.agent_loop` succeeds.
   - No live Groq API call was made; Groq adapter construction and all agent behavior were tested deterministically with fake models.

### Files modified

- `pyproject.toml`
- `uv.lock`
- `src/coding_agent/config.py`
- `src/coding_agent/runtime/agent_loop.py`
- `src/coding_agent/model_config.py` (new)
- `src/coding_agent/model_providers.py` (new)
- `src/coding_agent/agent_prompt.py` (new)
- `src/coding_agent/agent_factory.py` (new)
- `tests/test_agent_factory.py` (new)
- `docs/agent-migration/tasks/TASK-003.md`
- `docs/agent-migration/TASK_BOARD.md`
- `docs/agent-migration/CURRENT_TASK.md`
- `docs/agent-migration/PROGRESS_LOG.md`
- `docs/agent-migration/DECISIONS.md`

## Remaining blockers

None for TASK-003. The pre-existing two test failures and installed-UI startup hang remain unchanged baseline issues, not TASK-003 blockers. TASK-004 real tool adapters are intentionally not exposed yet.

## Handoff notes

- TASK-004 may now implement registry-backed LangChain tool adapters and pass them explicitly to `AgentFactory.build_agent(...)`/`AgentFactory.run(...)`; adapters must delegate to the trusted HashCode execution pipeline (D-002), never directly to handlers.
- Keep retry ownership in `RetryObservabilityMiddleware` (`ChatGroq(max_retries=0)`) and keep metadata-only event fields free of prompts, model output, reasoning or exception text. Transient stream failures are retried by restarting the model call; already-forwarded partial chunks are not retracted.
- Prompt assembly and retry/lifecycle/error handling live in the factory boundary; usage of real tools and runtime cutover remain later tasks (no cutover or real tool exposure occurred here).
- Pre-existing failures/hang are documented above; do not treat them as caused by the migration without new evidence.
