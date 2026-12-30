# TASK-003 — Central LangChain model and agent factory

**Status:** TODO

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

Not started.

## Remaining blockers

TASK-002 compatibility findings.

## Handoff notes

Do not expose real tools until TASK-004 adapters enforce the trusted execution pipeline.
