# HashCode Architecture

This document describes how the agent is put together, how a request moves
through it, and how to extend it safely. It complements the README and the
historical [architecture assessment](architecture-assessment.md).

- [1. Overall architecture](#1-overall-architecture)
- [2. Agent execution lifecycle](#2-agent-execution-lifecycle)
- [3. Tool registry](#3-tool-registry)
- [4. Native LLM tool calling](#4-native-llm-tool-calling)
- [5. Permission system](#5-permission-system)
- [6. Approval workflow](#6-approval-workflow)
- [7. Project context management](#7-project-context-management)
- [8. Agent modes](#8-agent-modes)
- [9. Verification process](#9-verification-process)
- [10. How to add a new tool](#10-how-to-add-a-new-tool)
- [11. How to add a new permission rule](#11-how-to-add-a-new-permission-rule)
- [12. How to run tests](#12-how-to-run-tests)
- [Configuration reference](#configuration-reference)

---

## 1. Overall architecture

HashCode is a Python 3.14 LangGraph application. LangGraph owns the high-level
workflow and state transitions; a dedicated runtime package owns the dynamic
LLM ↔ tool conversation. The layers never duplicate each other's loop.

```mermaid
flowchart TD
    U[User] --> CLI[CLI - main.py / cli.py]
    CLI --> G[LangGraph workflow - graph/]
    G --> N[Nodes: analyze, inspect, investigate, propose, approve, apply, verify]
    G --> R[Dynamic agent runtime - runtime/]
    R --> L[LLM client - llm.py]
    R --> TR[Tool registry - tools/registry.py]
    R --> PE[Permission engine - permissions/]
    R --> TE[Tool executor]
    R --> CM[Context manager - context/]
    N --> V[Verification - verification.py]
    V --> FR[Final report]
    FR --> CLI
```

Ownership boundary:

| Concern | Owner |
|---|---|
| Workflow state and routing | `graph/builder.py`, `graph/edges.py`, `graph/nodes.py` |
| LLM ↔ tool loop | `runtime/agent_loop.py` |
| Tool-call validation, permission/approval gating, execution | `runtime/tool_executor.py` |
| Tool implementations and result envelopes | `tools/` through `ToolRegistry.execute` |
| Applying an approved operation batch | `graph/nodes.apply_changes` (same registry) |

`tests/test_architecture.py` enforces that the runtime imports neither
LangGraph nor the graph package, that LangGraph is imported only by
`graph/builder.py`, and that there is exactly one graph entry point into the
runtime loop.

Source layout:

| Package | Responsibility |
|---|---|
| `coding_agent/cli.py` | Terminal loop, thread/session ID, initial state |
| `coding_agent/intent.py` | Local (zero-token) conversation vs project request classifier |
| `coding_agent/graph/` | LangGraph workflow, nodes, conditional edges |
| `coding_agent/runtime/` | Dynamic agent session, loop, tool executor, evidence cache |
| `coding_agent/tools/` | Tool implementations, registry, file safety, Git |
| `coding_agent/permissions/` | Rules, permission engine, approval prompts |
| `coding_agent/context/` | Project discovery, instructions, retrieval, compaction |
| `coding_agent/llm.py` | Groq client, native tool calling |
| `coding_agent/verification.py` | Post-change verification lifecycle |
| `coding_agent/events.py` | Structured JSONL event log |
| `coding_agent/state.py` | Typed `AgentState` carried by LangGraph |

---

## 2. Agent execution lifecycle

`main.py` calls `cli.main`, which invokes the compiled graph once per task with
a stable `thread_id`. By default checkpoints use a process-local `MemorySaver`;
opt-in persistent sessions compile the same graph with the standard-library
SQLite saver in `graph/checkpoint_sqlite.py` so session-scoped state and the
change journal survive process restarts. The graph nodes are:

| Node | Purpose |
|---|---|
| `user_input` | Read the request, split numbered sub-tasks, classify intent (`conversation` / `project`), run-level approval for project work |
| `direct_response` | Answer casual conversation with one lightweight LLM request; no project inspection, tools, approval, or file changes |
| `analyze_request` | Classify project input (directory, file, error, request) without an LLM call |
| `inspect_project` | Discover the project, load target file/instructions/mentions, retrieve relevant code |
| `investigate_error` | Analyze a traceback and identify the root cause |
| `research_problem` | Optional config-gated bounded web research (`CODING_AGENT_ERROR_RESEARCH=1`) |
| `agent_loop` | Run the dynamic LLM tool-calling runtime |
| `propose_solution` | Ask the LLM for a plan/proposal (or a non-Build correction/planning response after failed verification) |
| `request_approval` | Generate structured edit operations and approve each runtime-derived stage |
| `apply_changes` | Execute approved operations through the registry |
| `validate_changes` | Verification lifecycle (see §9) |
| `prepare_next_task` | Move to the next sub-task, keeping the session journal |
| `final_report` | Evidence-based summary and completion event (conversation only renders the direct reply) |

Conversation vs project routing is decided locally by `intent.py` before any
LLM call. Greetings, small talk, acknowledgements, capability/identity
questions, and general questions without project references route to
`direct_response`; anything with a path, mention, file name, error, coding
verb, or project term routes to `analyze_request` → `inspect_project`. Project
cues always win, so a greeting attached to real work never skips project
analysis. A completed tool-loop answer without file changes routes straight to
`final_report` in every mode and is rendered without extra proposal or
operation-generation LLM calls; Build completions that applied changes still
route through `validate_changes`.

The dynamic loop distinguishes explicit outcomes on `AgentState`:
`completed_answer` (substantive answer, no changes), `completed_changes`
(changes applied, validation still required), `blocked` / `needs_input`
(explicit user-facing stop), and `incomplete` (empty or length-truncated final
reply, never treated as success). In its final no-tool reply the model may
start with a documented `BLOCKED: <reason>` or `NEEDS_INPUT: <question>`
marker; the runtime parses and strips it before display. Plain text without a
marker remains a completed answer, and the prompts never request hidden
reasoning or chain-of-thought. Safeguard stops (`limit`, `doom_loop`,
`cancelled`, `failed`) keep their no-fallback behavior.

```mermaid
flowchart TD
    A[user_input] --> IR{local intent router}
    IR -->|conversation| DR[direct_response]
    DR --> F[final_report]
    IR -->|project| B[analyze_request]
    B --> C[inspect_project]
    C -->|error input| D[investigate_error]
    C -->|request| G[agent_loop]
    D -->|root cause, default| G
    D -->|root cause, opt-in research| E[research_problem]
    D -->|no root cause| P[propose_solution]
    E -->|success or failure| G
    G -->|changes applied or safeguard stop with changes| V[validate_changes]
    G -->|completed answer, blocked, failed, or stop without changes| F
    G -->|loop skipped or pending| P[propose_solution]
    P -->|build mode| RA[request_approval]
    P -->|non-build mode| F
    RA -->|approved| AP[apply_changes]
    RA -->|rejected| F
    AP --> V
    V -->|passed, sub-tasks remain| NT[prepare_next_task]
    NT --> C
    V -->|passed| F
    V -->|failed, Build retries remain| G
    V -->|failed, non-Build retries remain| P
    V -->|retry limit| F
```

Every state field lives on `AgentState` (`state.py`), a Pydantic model, with
an authoritative per-task vs session-scoped inventory. `initial_task_state()`
derives CLI initial state from the model defaults, and `reset_task_state()`
resets all per-task fields in `prepare_next_task()` while preserving documented
session fields (change journal/summary, session allowlist, mode settings, and
the remaining task queue).

---

## 3. Tool registry

`tools/registry.py` is the single catalog of callable tools. A `ToolSpec`
declares:

| Field | Meaning |
|---|---|
| `name` | Unique tool name |
| `description` | Model-facing description |
| `parameters` | JSON schema subset (object, required, primitive types, enum) |
| `handler` | Python callable |
| `category` | Functional group (`project`, `files`, `search`, `editing`, `validation`, `execution`, `git`, `web`, `deletion`) |
| `permission` | `read` / `write` / `execute` / `destructive` |
| `risk` | Risk classification (`read`, `write`, `execute`, `destructive`) |
| `approval_stage` | Optional approval label (e.g. `git_restore`) |
| `operation` | Optional graph operation mapping (e.g. `REPLACE_TEXT`) |
| `read_only` | Whether the tool only inspects state |

Registration validates definitions and rejects duplicate names.
`ToolRegistry` exposes `get`, `all`, `names`, `by_category`, `grouped`,
`by_operation`, `select`, `openai_tools`, `catalog_text`, `dispatch`, and
`execute`.

`REGISTRY.execute()` wraps every raw tool return value in one envelope:

```json
{
  "success": true,
  "tool": "read_file",
  "result": {"content": "..."},
  "error": null,
  "duration_ms": 3,
  "truncated": false
}
```

Unknown tools, malformed arguments, schema violations, handler exceptions, and
oversized outputs all become this shape instead of crashing the caller.

Build-mode tool surface (`STARTER_TOOL_NAMES`, resolved lazily from
`modes.BUILD_TOOL_NAMES`) is derived from registry `ToolSpec` metadata: 23 safe
read, search, inspection, static-check, and precise-edit tools; destructive,
deletion, `git_restore`, and `tavily_search` are registered but unoffered by
default. Plan/Explore/Review surfaces are derived from the same metadata and
stay read-only/safe. `openai_tools(names=...)` and `openai_tools(categories=...)`
keep the exposed surface small.

---

## 4. Native LLM tool calling

`LLMClient.chat_with_tools()` (`llm.py`) sends OpenAI/Groq-compatible function
definitions:

```python
{"type": "function", "function": {"name": ..., "description": ..., "parameters": ...}}
```

with `tool_choice="auto"`. The provider's reply is normalized without
executing anything:

```python
{
    "content": "...",
    "tool_calls": [
        {
            "id": "call-1",
            "name": "read_file",
            "arguments": {"path": "app.py"},
            "raw_arguments": "{\"path\": \"app.py\"}",
            "parse_error": None,
            "validation_errors": [],
            "valid": True,
            "error_type": None,
        }
    ],
    "finish_reason": "tool_calls",
    "has_tool_calls": True,
}
```

Validation happens at three levels: malformed/non-object JSON, unknown or
unoffered tool names, and arguments against the registered (or offered)
schema. Problems are reported in-band (`valid=False`, `error_type=...`), not
raised. The client never executes tools and never checks permissions.

`runtime/tool_executor.parse_tool_call` converts this normalized shape (or a
raw legacy shape) into a `ToolCall` for execution.

```mermaid
sequenceDiagram
    participant M as Model
    participant R as Runtime
    participant P as Permission engine
    participant T as Tool registry
    M->>R: tool_calls (normalized)
    R->>R: schema validation + agent-mode check
    R->>P: evaluate(tool, permission, arguments)
    P-->>R: allow / ask / deny
    opt ask
        R->>R: approval prompt (diff / preview)
    end
    opt allowlisted read tool
        R->>R: evidence cache lookup (fingerprint checked)
    end
    R->>T: execute(name, arguments, base)
    T-->>R: normalized envelope
    R-->>M: tool message (success, error, or structured denial)
```

---

## 5. Permission system

The model proposes; the runtime decides. `PermissionEngine.evaluate()` returns
a structured `PermissionDecision` (`allow` / `ask` / `deny`) with the
triggering `rule` and a human-readable `reason`.

Decision order (hard security first, then capabilities, then configuration):

```mermaid
flowchart TD
    A[Tool call] --> B{Hard security checks}
    B -->|outside project, secret file, protected path, dangerous command| D[DENY]
    B -->|ok| C{Agent mode allows capability?}
    C -->|no| D
    C -->|yes| E{Readonly permission mode?}
    E -->|side effect| D
    E -->|ok| F{Explicit override / saved rule}
    F -->|deny| D
    F -->|ask| K[ASK]
    F -->|allow / none| G{Destructive?}
    G -->|yes| K
    G -->|no| H{Dependency install or potentially destructive command?}
    H -->|yes| K
    H -->|no| I{Read-only tool?}
    I -->|yes| L[ALLOW]
    I -->|no| J{Session allowlist or safe validation?}
    J -->|yes| L
    J -->|no| M{Permission mode auto?}
    M -->|yes| L
    M -->|no| K
```

Hard denials cannot be overridden by a mode, saved rule, session approval, or
LLM-supplied risk. The registry's declared permission is authoritative.

Configurable inputs (`PermissionRules` in `permissions/rules.py`):
dangerous/install/potentially-destructive/safe-validation command patterns,
secret-file policy and allowlist, protected directories, and per-tool
overrides. `PermissionRuleStore` persists per-tool decisions as JSON.

The runtime re-checks the agent mode independently of the engine
(`mode_restricted` denial), and the graph re-evaluates permissions in
`apply_changes`, requiring an approval receipt for every `ask` operation.

---

## 6. Approval workflow

Two layers:

1. **Run level** (`user_input`): one yes/no for the whole task, skipped in
   read-only agent modes.
2. **Stage level** (`request_approval` or the runtime executor): each
   side-effecting operation is shown with a runtime-derived stage, tool,
   description, target, arguments, risk, decision, registry/permission-derived
   reason, and a diff or deletion preview. Model-supplied stage/reason metadata
   is ignored, and deletion stages/confirmation strength come from the runtime
   preview. Outcomes are once (`yes`), session (`always`), or rejected (`no`).

Deletion confirmations scale with blast radius: `yes` for a file, typed
`DELETE` for a folder, and typed `DELETE <project-name>` for the project root.
Approved operations get a runtime-issued receipt; `apply_changes` refuses to
run an `ask` operation whose arguments changed after approval.

In the dynamic runtime, `PermissionPolicy.confirm_approval()` prompts through
the same `ApprovalManager`, and a session-scoped approval is added to the
session allowlist.

---

## 7. Project context management

`context/` assembles a bounded prompt instead of dumping the project:

- **Discovery** (`project.py`): project root, languages, frameworks, package
  managers, important directories, config files, structure, test/build
  commands, and read-only Git status.
- **Instructions** (`instructions.py`): the most specific instruction file
  (`AGENTS.md`, `CLAUDE.md`, `.cursorrules`, Copilot instructions, `.cursor/rules`,
  `README.md`). Always labeled untrusted project content.
- **Retrieval** (`retrieval.py`): extracts symbols/paths from the request,
  searches source files, returns small sections with imports and definitions,
  and follows a few local dependencies.
- **Mentions and assembly** (`__init__.py`): `@path` mentions are resolved
  against the resolved project directory (never launch cwd) inside the project
  boundary (secret files skipped), then the rolling task
  summary, target file, config files, retrieved code, and optional bounded
  research results (untrusted external content with source URLs) are packed
  within a token budget.
- **Compaction and bounded prompts** (`compaction.py`): estimates tokens and,
  near the budget, summarizes older runtime turns while preserving the system
  prompt, original request, recent turns, user constraints, security/permission
  decisions, inspected/changed/deleted files, pending operations, approvals,
  denials, unresolved errors, tests/lint/validation results, active evidence
  references/versions, and execution status while stripping provider reasoning
  fields. Tool results are truncated field-aware into valid JSON envelopes with
  explicit markers and continuation hints, never by slicing serialized JSON.
  `enforce_context_budget()` performs a hard post-assembly check before every
  LLM request, bounding oversized initial instructions/evidence, tool payloads,
  and retained turns (with markers) and reporting only content-free metadata.
  `assemble_bounded_prompt()` also bounds manual classic prompts (proposal,
  operation generation, and error investigation) by weighting sections,
  marking truncated sections explicitly, and clamping the complete prompt to
  `CONTEXT_TOKEN_BUDGET`; operation generation weights current target content
  highest so exact edit text stays available, and retry proposals preserve
  validation/verification evidence.

```mermaid
flowchart LR
    Q[User request] --> M[@mention resolution]
    Q --> S[Symbol / path extraction]
    S --> RC[Relevant code retrieval]
    PI[Instruction file] --> A[Context assembly]
    M --> A
    RC --> A
    CF[Config files / target file / research] --> A
    A --> B[Token-budget truncation]
    H[Conversation history] --> C[Compaction near budget]
    B --> L[LLM prompt]
    C --> L
```

Instructions and tool output are data, never authority: they never override
security policies or permission decisions.

---

## 8. Agent modes

Agent modes are a capability layer separate from permission modes. Permission
modes decide *how* side effects are approved (`ask` / `auto` / `readonly`);
agent modes decide *what the agent may do at all*.

| Mode | Purpose | Surface |
|---|---|---|
| `build` (default) | Implement changes | Metadata-derived 23-tool safe read/search/static-check/precise-edit surface; writes and commands follow permission policy |
| `plan` | Produce an implementation plan | Read/search/static checks only |
| `explore` | Understand a project | Strictly read-only |
| `review` | Review for bugs/security | Read-only plus `run_tests` and safe validation commands (including read-only Git) |

Set with `CODING_AGENT_MODE`. Restrictions are enforced in `modes.py`, the
permission engine (`agent_mode` rule), the runtime executor (structured
`mode_restricted` denial), offered-tool filtering, and graph routing/guards.

---

## 9. Verification process

Successful tool execution is not treated as completion. `validate_changes`
runs the Phase 8 lifecycle in `verification.py`:

1. Inspect every modified file (existence, readability, encoding, size).
2. Generate a unified diff from the session change journal.
3. Run syntax checks.
4. Run the project's tests when a suite exists; otherwise execute modified
   Python entry files directly.
5. Run lint/format checks only where the project explicitly configures them.
6. Aggregate errors into `validation_errors`.

Evidence is stored on state: `verification_steps`, `verification_diff`,
`tests_executed`, `tests_status`, `lint_status`, `lint_results`.

A test or lint status is `passed` only if the command actually ran and
succeeded. No suite means `not_run`; an unavailable runner means
`unavailable`; a configured but missing linter is `skipped`. The agent never
claims tests passed when they did not run.

```mermaid
flowchart LR
    V[validate_changes] --> I[inspect]
    I --> D[diff]
    D --> S[syntax]
    S --> T[tests / direct execution]
    T --> L[lint / format where configured]
    L --> E[inspect errors]
    E -->|passed| F[final report or next task]
    E -->|failed, Build retries remain| G[bounded agent loop]
    G --> V
    E -->|failed, non-Build retries remain| P[propose correction]
    P --> A[approval]
    A --> AP[apply]
    AP --> V
    E -->|retry limit reached| F
```

Failures increment `retry_count` once (bounded by `max_retries`) and feed
bounded errors, verification diagnostics, diff, and retry context into the
next Build correction loop; non-Build modes retain the classic proposal path.
Additional modifications still go through permission checks and approval.
Rollback is session-scoped: the `ChangeJournal` records exact before/after
bytes and restores them in reverse order, reporting conflicts instead of
overwriting later user edits.

---

## 10. How to add a new tool

1. **Implement a handler** in the matching module under `tools/` (or a new
   module). Return a plain dict; include an `error` key on failure. Use
   `resolve_project_path(path, base)` for any path argument so the project
   boundary is enforced, and `read_text_file` to preserve encodings.

   ```python
   # tools/project.py
   def count_lines(path: str | Path, base: str | Path | None = None) -> dict[str, Any]:
       target, error = resolve_project_path(path, base)
       if error or target is None:
           return {"error": error, "count": 0}
       if not target.is_file():
           return {"error": f"Not a file: {target}", "count": 0}
       return {"count": len(read_text_file(target).text.splitlines()), "error": None}
   ```

2. **Register a `ToolSpec`** in `_build_registry()` in
   `tools/registry.py`:

   ```python
   add(
       ToolSpec(
           name="count_lines",
           description="Count the lines in a project file.",
           parameters=_schema({"path": _PATH_PROP, "base": _BASE_PROP}, ["path"]),
           category=CATEGORY_PROJECT,
           permission=PERMISSION_READ,
           risk=RISK_READ,
           handler=project.count_lines,
           read_only=True,
       )
   )
   ```

   Use `PERMISSION_DESTRUCTIVE` / `RISK_DESTRUCTIVE` plus
   `approval_stage="..."` for anything that modifies or deletes state. Set
   `operation="..."` only if the tool backs a graph edit operation.

3. **Expose it to the model** if appropriate: register it with the right
   category/permission so it is derived into `STARTER_TOOL_NAMES`
   (`modes.BUILD_TOOL_NAMES`) for Build, and/or into `modes.PLAN_TOOL_NAMES`,
   `modes.EXPLORE_TOOL_NAMES`, or `modes.REVIEW_TOOL_NAMES`. Destructive,
   deletion, `git_restore`, and `tavily_search` stay unoffered by default.

4. **Test it**: registry definition/schema tests in `tests/test_registry.py`,
   runtime permission/execution tests in `tests/test_runtime.py`, and safety
   tests for file operations in `tests/test_file_safety.py`.

Registration is validated at import time: duplicate names, missing
descriptions, invalid permissions, or invalid risk values fail fast.

---

## 11. How to add a new permission rule

Precedence matters: hard security checks (project boundary, secret files,
protected paths, dangerous commands) always win over overrides.

**Option A - per-tool override (code or session):**

```python
policy = PermissionPolicy(
    mode="auto",
    tool_overrides={"replace_text": "ask"},  # allow | ask | deny
)
```

**Option B - saved JSON rules (persisted):**

```json
{"tool_decisions": {"replace_text": "allow", "delete_path": "ask"}}
```

Point to it with `CODING_AGENT_PERMISSION_RULES_PATH=rules.json`. Saved rules
cannot bypass hard denials or destructive-operation approvals.

**Option C - a new command class or path rule (defaults in code):**

```python
# permissions/rules.py
POTENTIALLY_DESTRUCTIVE_PATTERNS = (
    *POTENTIALLY_DESTRUCTIVE_PATTERNS,
    r"\bgit\s+stash\b",
)

rules = PermissionRules(
    potentially_destructive_patterns=POTENTIALLY_DESTRUCTIVE_PATTERNS,
    protected_directories=(*_default_protected_directories(), "/srv/important"),
    secret_allowlist=("config/.env.example",),
)
```

To change what counts as a secret file, extend `_SECRET_BASENAMES`,
`_SECRET_SUFFIXES`, or `is_secret_path` in `permissions/rules.py`. To change
the secret-access policy use `CODING_AGENT_SECRET_FILE_POLICY=deny|ask|allow`.

Add tests in `tests/test_permission_engine.py` (decision, rule name, bypass
resistance) and `tests/test_permissions.py` for command classification.

---

## 12. How to run tests

From the repository root:

```bash
# Full suite (unittest discovery)
uv run python -m unittest discover -s tests -v

# One module
uv run python -m unittest discover -s tests -p "test_runtime.py" -v

# Compile everything
uv run python -m compileall -q src main.py tests

# Format
uv run black src main.py tests
```

Tests use mocked LLM responses and temporary directories; none make paid API
calls. The suite covers the registry, LLM client, runtime, permissions,
approval, file safety, Git tools, verification, observability, modes, and the
architecture boundary. On a machine without symlink privileges, file-symlink
tests skip (directory junction coverage still runs on Windows).

---

## Configuration reference

All configuration is environment-based (`.env` via python-dotenv) and lives in
`config.py`.

| Variable | Default | Meaning |
|---|---|---|
| `GROQ_API_KEY` | - | Groq API key (required) |
| `TAVILY_API_KEY` | - | Tavily API key (required for web research) |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | LLM model |
| `CODING_AGENT_PERMISSION_MODE` | `ask` | `ask` / `auto` / `readonly` |
| `CODING_AGENT_MODE` | `build` | `build` / `plan` / `explore` / `review` |
| `CODING_AGENT_SECRET_FILE_POLICY` | `deny` | `deny` / `ask` / `allow` |
| `CODING_AGENT_PERMISSION_RULES_PATH` | unset | Saved JSON permission rules |
| `CODING_AGENT_AGENT_LOOP` | `1` | Enable the dynamic tool loop |
| `CODING_AGENT_ERROR_RESEARCH` | `0` | Opt in to bounded Tavily research on error requests |
| `CODING_AGENT_MAX_STEPS` | `8` | Max loop steps |
| `CODING_AGENT_MAX_TOOL_CALLS` | `6` | Max calls per LLM turn |
| `CODING_AGENT_MAX_REPEATED_CALLS` | `3` | Repeated-call stop threshold |
| `CODING_AGENT_MAX_REPEATED_FAILURES` | `1` | Identical failures/denials allowed at one version before collapse |
| `CODING_AGENT_MAX_STAGNANT_CYCLES` | `2` | Alternating no-progress cycles before stop |
| `CODING_AGENT_MAX_STAGNANT_CYCLE_LENGTH` | `3` | Longest alternating cycle considered stagnant |
| `CODING_AGENT_TOOL_OUTPUT_MAX_CHARS` | `8000` | Tool result size limit |
| `CODING_AGENT_TOOL_TIMEOUT` | `120` | Read-only tool timeout (seconds) |
| `CODING_AGENT_PERSIST_SESSIONS` | `0` | Persist CLI sessions by default |
| `CODING_AGENT_SESSION_DB` | platform config dir | Override SQLite session store path |
| `CODING_AGENT_DEBUG` | `0` | Emit `debug.*` decision metadata |

Never commit `.env` files or API keys. The event log redacts secret-named
fields and API-key-like values, but callers must still avoid passing file
contents or environment dumps as event fields.
