# Target Architecture

## Goals

Use LangChain's supported `create_agent()` agent loop so model tool selection and continuation are dynamic. LangGraph remains an internal LangChain runtime dependency and may continue to provide checkpointing. Deterministic HashCode services remain the authority for safety, sessions, context limits, cancellation, verification and recovery.

## Proposed shape

```text
OpenTUI + versioned JSONL protocol (unchanged public boundary)
                    |
Python backend/session coordinator
  session UUID + SQLite thread checkpoint + durable tool lifecycle
                    |
HashCode AgentRuntime
  context middleware / prompt assembly / compaction / cancellation
                    |
LangChain create_agent(model adapter, system prompt, adapted tools)
     model decides next tool calls and when to finish
                    |
HashCode ToolAdapter (one per ToolSpec; no duplicate handlers)
  parse -> registry schema validation -> mode/policy -> permission -> approval
  -> existing executor/handler -> journal/audit -> normalized bounded result
                    |
Existing verification and final reporting services
```

## Trust boundary

LangChain tool calls are untrusted requests. A tool adapter must not invoke a registered handler directly. The adapter must delegate to a trusted HashCode executor that revalidates names/arguments, derives risk from `ToolSpec`, checks project boundaries and secrets, applies mode/permission policy, obtains human approval where required, tracks correlation and lifecycle, executes the existing handler, records side effects, and bounds output. Prompt text, project files, tool output and retrieved memories are untrusted data.

## Agent/model boundary

- Introduce one central factory that builds the configured model and agent.
- First supported adapter: Groq via compatible `langchain-groq`; keep provider config behind an interface so future providers do not spread Groq-specific logic.
- Validate provider/runtime versions before changing lockfiles. Keep model, temperature, token limits, retry behavior, stream and cancellation controls configurable.
- The factory owns system prompt construction and agent middleware. It must not own permissions or session persistence.
- Use deterministic fake models for tests. No requirement depends exclusively on live Groq calls.

## State and memory

- One UUID thread ID per conversation/session; pass it as the LangGraph/LangChain configurable thread ID.
- Preserve `SQLiteCheckpointSaver` if it satisfies the supported agent checkpointer contract. It is the short-term conversation and execution-state persistence layer.
- Store session metadata (title, project root, timestamps and model settings) with a documented schema/migration plan; avoid a second checkpoint history store.
- Keep long-term memory separate from transcript/checkpoints. Start with local SQLite records, scoped by project/user, with explicit category, source, timestamps and validation. Add semantic retrieval only after privacy, ranking and token budget are specified; do not add hosted vector services by default.
- Context middleware estimates tokens, trims only complete message/tool-call groups, preserves active task/requirements/modified files/test results/decisions/pending approvals, summarizes older turns, bounds tool output and reconstructs state after restart.
- Never persist or retrieve secrets as memory. Memory proposals from a model are candidates and require application validation.

## Runtime lifecycle

1. Backend validates protocol command and binds it to a session/thread.
2. Session coordinator loads checkpoint and session-specific working directory/config.
3. Context service assembles system/task input and applies budget policy.
4. `create_agent()` runs model/tool iterations, emitting streaming and tool events.
5. Tool adapters delegate every request through the existing trusted execution pipeline.
6. Approval pauses are correlated to session and tool-call IDs. Rejection is returned as a structured result; no operation is silently replayed.
7. Verification remains a deterministic service/tool. Model may choose when to call safe verification tools, while required post-mutation checks and honest reporting remain runtime-enforced.
8. Final response and durable checkpoint are emitted; cancellation/shutdown close outstanding bridge requests cleanly.

## Migration boundary

The current graph remains available during early phases. First add/test LangChain integration as a parallel runtime behind a feature/config boundary. Then integrate tool adapters and memory/session behavior. Only after functional parity and security/session/integration acceptance should the legacy high-level graph routes be retired. Do not remove LangGraph, the existing registry, backend, JSONL bridge or OpenTUI as part of the agent-loop replacement.
