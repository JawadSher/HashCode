# HashCode Agent Intelligence Architecture Audit (Phase 1)

**Scope:** Decision loop, tool selection/execution, context/evidence management, and execution intelligence.

**Method:** Static review of the actual source in `src/coding_agent/` (primarily `llm.py`, `state.py`, `graph/`, `runtime/`, `tools/`, `context/`, `permissions/`, `verification.py`, `modes.py`, and `config.py`), the README claims that describe those components, and the existing tests that encode behavior contracts. No source code was modified. No runtime tests or linters were run for this audit; test references below are from reading the test files.

**Line references:** Relative to the repository root at the time of this audit. References such as `agent_loop.py:445-460` mean `src/coding_agent/runtime/agent_loop.py` lines 445-460 unless another path is shown.

**External comparison:** Official documentation was read for OpenCode, Claude Code, and Codex. Section 10 separates verified facts from implications/recommendations.

---

## 1. Current Architecture Overview

HashCode is a LangGraph-orchestrated coding agent. LangGraph owns the high-level workflow and shared `AgentState`; a dynamic tool-calling loop lives in one graph node (`agent_loop`), with deterministic graph nodes before and after it for inspection, error analysis, proposal/approval/apply, and verification.

| Layer | Main files | Responsibility |
| --- | --- | --- |
| Workflow/state | `state.py`, `graph/builder.py`, `graph/edges.py`, `graph/nodes.py` | Typed state, node graph, deterministic routing, proposal/approval/apply/verification orchestration |
| Dynamic loop | `runtime/agent_loop.py`, `runtime/session.py` | Bounded LLM/tool loop, prompt construction, safeguards, message history |
| Tool execution | `runtime/tool_executor.py`, `tools/registry.py`, tool modules | Parse/validate/authorize/approve/execute tools, normalize results, parallelize safe reads |
| LLM adapter | `llm.py`, `intent.py`, `tool_calls.py` | Groq chat/tool calls, schema validation of offered tools, retries, normalized replies |
| Context/evidence | `context/__init__.py`, `context/project.py`, `context/retrieval.py`, `context/instructions.py`, `context/compaction.py` | Project discovery, instruction loading, symbol retrieval, bounded prompt assembly, history compaction |
| Policy/security | `permissions/engine.py`, `permissions/rules.py`, `permissions/approval.py`, `modes.py` | Permission classification, hard boundaries, agent-mode capabilities, human approvals |
| Verification | `verification.py`, `tools/terminal.py` | Deterministic post-change verification lifecycle and evidence report |

### Graph topology

```text
user_input
  ├─ conversation -> direct_response -> final_report
  ├─ project      -> analyze_request -> inspect_project
  │                                     ├─ error   -> investigate_error
  │                                     │              ├─ root_cause -> research_problem -> agent_loop
  │                                     │              └─ no root cause -> propose_solution
  │                                     └─ request -> agent_loop
  ├─ exited -> final_report
  └─ /exit  -> final_report

agent_loop
  ├─ completed, Build, changes applied  -> validate_changes
  ├─ completed, Build, no changes, findings -> final_report
  ├─ completed, Build, no changes, no findings -> propose_solution
  ├─ completed, non-Build -> propose_solution
  ├─ skipped/pending -> propose_solution
  ├─ failed (provider/malformed) -> final_report
  └─ limit/doom_loop/cancelled -> validate_changes if changes else final_report

propose_solution -> request_approval -> apply_changes -> validate_changes
validate_changes
  ├─ passed -> prepare_next_task (if pending) else final_report
  ├─ failed, retries left -> propose_solution
  └─ failed, retries exhausted -> final_report
```

### Key architectural invariants

- The model chooses tool names/arguments only where the runtime offers them; runtime validation, permission policy, and approvals are authoritative (`runtime/agent_loop.py:1-6`, `runtime/tool_executor.py:371-745`).
- Security checks run in a fixed order in `PermissionEngine.evaluate` (`permissions/engine.py:126-272`): hard path/command checks, agent-mode capability check, read-only mode, overrides/saved rules, secret policy, destructive/install checks, read allow, safe validation, auto-mode, then ask.
- Agent modes (`build`, `plan`, `explore`, `review`) constrain both offered tools and execution capability, and are re-checked in the runtime (`modes.py:130-175,215-260`; `runtime/tool_executor.py:464-527`).
- The loop is bounded: 8 steps, 6 tool calls per turn, repeated-call threshold 3, 8,000-char tool-message cap, 120-second tool timeout, 24,000-token context budget (`config.py:129-151`).
- Private provider reasoning is not displayed or logged (`llm.py:171-175`); events record tool names, argument keys, previews, and results metadata rather than raw private chain-of-thought.

---

## 2. Actual Execution Flow

### 2.1 Intake and classification

1. `user_input` prompts for a request and handles slash commands or exit (`graph/nodes.py:294-...`). Intent is split between conversation and project requests; conversation goes to `direct_response` and `final_report` (`graph/edges.py:22-28`).
2. `analyze_request` performs deterministic classification without an LLM call: existing directory, existing file, traceback/error pattern, or general request (`graph/nodes.py:512-534`). Result is stored in `dependency_info["input_category"]`.
3. Every project input still flows through `inspect_project` (`graph/builder.py:55-56`).

### 2.2 Preflight inspection (`inspect_project`)

`inspect_project` runs before any model decision inside the loop (`graph/nodes.py:736-889`):

- Resolves target path, traceback file, or `@mention` target.
- Runs `discover_project` (project scan bounded to 3,000 files) and stores profile/languages/frameworks/test commands/config files.
- If a target file is known, reads its entire content into `state.relevant_code_snippets` and marks it inspected.
- Runs `retrieve_relevant_code` (source scan bounded to 1,500 files, up to 5 files plus local imports) and stores `state.retrieved_code`.
- Loads the first matching instruction file (`AGENTS.md`, `CLAUDE.md`, `.cursorrules`, Copilot instructions, `.cursor/rules`, or `README.md`) truncated to 8,000 chars (`context/instructions.py:12-47`).
- Resolves `@mentions` into `relevant_code_snippets`/`mentioned_files`.
- Updates `task_summary` and emits `project_context_loaded`.

### 2.3 Error branch

For `input_category == "error"`, `inspect_project` routes to `investigate_error` instead of directly to the loop (`graph/edges.py:14-19`). `investigate_error` makes an LLM call to identify root cause and stores the text in `state.root_cause` (`graph/nodes.py:892-934`). Then:

- If `root_cause` is truthy, route to `research_problem`.
- Otherwise route to `propose_solution` (`graph/edges.py:31-36`).

`research_problem` unconditionally calls `web.tavily_search` when a query exists (`graph/nodes.py:936-958`), then `route_after_research` always routes to `agent_loop` (`graph/edges.py:38-40`), including when research failed. The research results are stored on state, but the `agent_loop` node invocation does not pass `research_results` into the loop (`graph/nodes.py:1020-1041`); they are only used later in `propose_solution` (`graph/nodes.py:1175-1200`).

### 2.4 Dynamic agent loop (`agent_loop` / `run_agent_loop`)

The graph node (`graph/nodes.py:961-1159`) prepares:

- Offered tool definitions plus a category-grouped text catalog for the active mode.
- A fresh `PermissionPolicy` from state (forced to `readonly` if a prior approval was rejected and policy mode was not already readonly) (`graph/nodes.py:991-997`).
- `context_facts` used as protected compaction facts: user request, agent mode, instruction presence, inspected/modified/deleted lists, pending operations, approval decisions, test results, execution status (`graph/nodes.py:999-1013`).
- Calls `run_agent_loop(...)` with request, task summary, root cause, instructions, target path, project summary, mode, step limit, and change journal.

`run_agent_loop` (`runtime/agent_loop.py:172-576`):

1. Creates a **new `AgentSession`** when no session is passed (`agent_loop.py:196-199`), initializing a fresh message list. The graph does not pass a prior session.
2. Builds the system prompt: base rules + mode prompt + full text tool catalog + full project instructions if present (`agent_loop.py:226-236`).
3. Takes a Git status snapshot, injects a bounded changed-paths summary, and sets `git_inspected` immediately if clean (`agent_loop.py:238-255`).
4. Builds one user message containing user request, project directory, task summary, root cause, target path, Git context, project summary, and **project instructions again** (`agent_loop.py:110-134,257-271`).
5. For each step up to `AGENT_LOOP_MAX_STEPS` (8):
   - Cancellation check.
   - `compact_messages` over current history with 24,000-token budget (80% trigger) and protected facts (`agent_loop.py:293-302`).
   - Calls `llm.chat_with_tools(...)` with messages and offered tools. The LLM adapter validates every returned call against offered schemas, rejects unknown/unoffered names, and reports malformed JSON/schema errors in-band (`llm.py:52-103,245-329`).
   - Provider exceptions return `LLM_ERROR`.
   - If no tool calls: returns `COMPLETE` with `findings=content.strip()`, even if content is empty (`agent_loop.py:378-389`). `finish_reason` is captured by the LLM adapter but not inspected.
   - Malformed call list with no usable calls returns `INVALID_RESPONSE`.
   - Appends the assistant message with tool calls.
   - Caps calls to 6 per turn; extras get error envelopes (`agent_loop.py:438-470`).
   - For each capped call, `session.note_call` counts exact `name + sorted JSON arguments` signatures. Calls with count greater than 3 are replaced with a repeated-call error envelope; counts 1-3 are executable (`runtime/session.py:63-68`; `agent_loop.py:445-460`).
   - Executes executable calls through `execute_tool_calls` (`runtime/tool_executor.py:776-823`). If every capped call was a repeat and none executed, returns `DOOM_LOOP` (`agent_loop.py:525-546`). Otherwise, if this was step 8, returns `MAX_STEPS`; else continues.
   - Each result is serialized to JSON and truncated to 8,000 characters by raw string slicing, then appended as a `tool` message (`agent_loop.py:164-169,513-521`).
   - Tracks read-only/command/other activity for display/events.

`execute_tool_calls` is parallel only when **every** call in the batch is read-only, schema-valid, and permission-evaluated as `ALLOW`; then up to 4 run in a thread pool. Any write, ASK/approval, deny, or invalid call in the batch makes the entire batch sequential (`runtime/tool_executor.py:748-823`).

Single-call `execute_tool_call` order: client parse errors -> registry lookup -> client validation errors -> inject effective `working_directory` for commands -> registry schema validation -> runtime agent-mode check (policy and session mode) -> permission evaluation -> DENY handling -> Git inspection gate for mutating tools in dirty repos -> ASK approval with preview/diff/confirmation -> tool dispatch with timeout and change journal for mutating tools -> side-effect recording -> result truncation (`runtime/tool_executor.py:371-745`).

### 2.5 Post-loop routing and classic flow

`route_after_agent_loop` (`graph/edges.py:43-84`):

| Loop outcome | State | Route |
| --- | --- | --- |
| `skipped` / `pending` | any | `propose_solution` |
| `failed` (provider error, malformed response) | any | `final_report` (no fallback) |
| `completed` | Build, changes applied (modified or deleted) | `validate_changes` |
| `completed` | Build, no changes, non-empty findings | `final_report` (skips proposal) |
| `completed` | Build, no changes, empty findings | `propose_solution` |
| `completed` | non-Build | `propose_solution` |
| `limit`, `doom_loop`, `cancelled` | changes applied | `validate_changes` |
| `limit`, `doom_loop`, `cancelled` | no changes | `final_report` |
| unknown | any | `final_report` |

`propose_solution` builds context from state (`build_context` in `context/__init__.py:112-173`), including target content currently stored in `relevant_code_snippets` and `retrieved_code` from preflight, research results, project profile, and on retries the last 8,000 chars of verification diff plus validation errors/steps. It asks the LLM for a solution; Build proposals continue to `request_approval`, non-Build proposals go to `final_report` after displaying the response.

`request_approval` calls `generate_edit_operations`, which prompts the LLM for JSON operations and model-supplied `approval_stage`/`approval_reason` (`graph/nodes.py:1303-1528,1581-...`). Each operation is schema-validated, permission-evaluated, previewed for deletion, and may prompt a human. On approval, `apply_changes` rechecks receipts/permissions and applies through the registry, then `validate_changes`.

### 2.6 Verification and correction loop

`validate_changes` calls `verify_changes` (`verification.py:422-445`) which runs, in order:

1. Inspect modified files (missing/deleted/directory handling).
2. Build unified diff from exact bytes recorded in the change journal, capped at 20,000 chars.
3. Syntax checks using `check_source_syntax` (Python via compile; other supported languages via `validate_syntax`; unavailable validators recorded skipped).
4. If no fatal error: find `test_*.py`/`*_test.py` files anywhere under the project; if found run `terminal.run_tests` (pytest if importable, else `python -m unittest discover -s tests -v`); otherwise directly execute modified `.py` files.
5. Run configured Python linters only (`ruff`, `black`, `pylint`, `flake8` based on explicit config files/pyproject).
6. Aggregate errors.

A failing report makes `validation_status="failed"`. If retries remain (default `max_retries=5`), `validate_changes` increments `retry_count` and `route_after_validate` routes back to `propose_solution` (`graph/edges.py:118-126`), not to the dynamic loop. Proposal/edit generation/approval repeat; if retries are exhausted or validation passes with no pending tasks, routing goes to `final_report`.

---

## 3. Decision-Making Mechanism

### 3.1 What the model decides

- In the dynamic loop: whether to call tools, which tool(s), arguments, parallel batches, and when to stop (by emitting no tool calls).
- In `direct_response`: conversational answer text.
- In `investigate_error`: root-cause analysis text.
- In `propose_solution`: solution text.
- In `generate_edit_operations`: exact structured edit operations and approval-stage metadata for the classic proposal flow.
- In `apply_changes` / verification: the model does not choose verification steps or decide whether validation passed.

Everything else is deterministic runtime or graph control: intake intent, project inspection and retrieval, offered tool set per mode/permission mode, argument validation, permissions/approvals, path/command boundary checks, Git inspection gate, execution order/parallelism, truncation, compaction trigger, repeat/limit detection, routing, retry counters, and verification sequence.

### 3.2 Decision-loop questions answered

**Q1. Where does task intake and initial routing happen, before the model can choose tools?**
In `user_input` and `analyze_request` (`graph/nodes.py:294-...,512-534`), with deterministic conversation/project and error/file/directory classification. Every project request is then preprocessed by `inspect_project` before reaching the loop (`graph/builder.py:55-56`), so discovery, retrieval, instruction loading, and target read occur whether or not the model would have chosen them.

**Q2. What can the model actually decide, and what is hardcoded?**
The model chooses tools and arguments inside `agent_loop` and produces text/JSON in the classic nodes. Hardcoded: preflight context gathering; mode tool surfaces; the mandatory error-research path; completion criterion (no tool calls); step/call/repetition limits; permission decisions; execution pipeline; verification lifecycle; retry routing; approval stage mapping in the dynamic runtime. The classic flow permits model-supplied approval-stage strings (`graph/nodes.py:1369-1372`).

**Q3. How are tools selected, offered, validated, and constrained?**
`modes.py` supplies a hardcoded tuple per mode: Build offers the 13-tool `STARTER_TOOL_NAMES` (`registry.py:82-96`); Plan, Explore, and Review offer wider read/static-check sets (`modes.py:32-71`). `tool_executor.py` validates arguments against registry schemas and enforces mode capability independently in both the permission engine and runtime. The LLM adapter rejects any returned tool name not in the offered schemas (`llm.py:79-84`). In Build, `allowed_tools=None` means the runtime mode check itself accepts any registered tool; the offered-schemas check in `llm.py` is what normally prevents unoffered calls.

**Q4. How does execution handle approvals, Git safety, side effects, and parallelism?**
All calls pass through `execute_tool_call`: mode check, permission engine, Git inspection gate before mutations in a Git repo, human approval for ASK decisions, dispatch with timeout, side-effect recording, and truncation. Only all-read-only, valid, pre-allowed batches are parallelized (up to 4 workers); mixed batches are fully sequential (`tool_executor.py:748-823`). Writes are journaled for exact-byte diffing/rollback.

**Q5. How are tool results fed back and bounded?**
Results are normalized envelopes (success/tool/result/error/etc.), truncated to 8,000 chars by slicing the serialized JSON string, and appended as `role="tool"` messages (`agent_loop.py:164-169,513-521`). They remain in the loop's in-memory messages until compaction removes old units. There is no cache and no persistent evidence store; only derived state facts (modified/inspected paths, denials, change journal, findings) survive the loop.

**Q6. How is context managed and compacted?**
Preflight builds several bounded prompt sections (`assemble_bounded_prompt`, weighted truncation). The loop has a 24,000 estimated-token budget (`chars//4` on JSON-serialized messages) and compacts before an LLM call when above 80% (`compaction.py:440-505`). If there are more than 3 old turn units, older units are replaced by a deterministic, non-LLM summary (max 6,000 chars) that preserves protected facts and truncated previews of old assistant/tool messages; system messages, first user request, and the last 3 units stay. If not (single giant/first turns), only tool messages over 2,000 chars are truncated and the resulting list is not further enforced against the budget.

**Q7. How does the loop decide to continue, complete, or stop?**
Continue while tool calls are returned and safeguards do not fire. Complete immediately when the assistant returns no tool calls, storing `content.strip()` as findings even if empty (`agent_loop.py:378-389`). `MAX_STEPS` stops after step 8, `DOOM_LOOP` when all capped calls in a turn are repeats and none executed, `CANCELLED` on cancellation, `LLM_ERROR` on provider failure, `INVALID_RESPONSE` when returned calls cannot be parsed into usable calls. `finish_reason` is recorded by the adapter but ignored by the loop.

**Q8. How are denials, failures, and repetition handled?**
Tool errors, unknown tools, permission denials, approval rejections, timeouts, and handler exceptions become structured error envelopes returned to the model so it can adapt. Denials are recorded in session state and protected compaction facts. Repeated identical calls are allowed to execute 3 times, then blocked with a repeated-call error; doom-loop stops only if every capped call in a turn is a repeat. There is no result/error-aware stagnation detection and no global tool-call budget beyond steps × per-turn cap.

**Q9. How does control return to validation/proposal/approval, and does verification feed back?**
As in Section 2.5-2.6. Changes applied by the loop go only to deterministic validation; passing goes to final report, failing goes to `propose_solution` (classic LLM proposal and edit generation with approval), not back to the tool loop. Verification diagnostics are stored in state and partly included in the next proposal prompt (`verification_diff` last 8,000 chars, error summary, steps) but full test stdout/stderr and lint output are not included (`graph/nodes.py:1188-1265`; `verification.py:238-274,352-407`).

**Q10. Are execution choices model-directed or hardcoded?**
Hybrid. Local tool choice within one session is model-directed under strict runtime enforcement. The surrounding execution strategy is largely hardcoded: preflight scan/retrieval, mandatory Tavily research on error with root cause, mode tool tuples, fresh session per loop invocation, verification lifecycle, retry routing through the classic proposal flow, and static completion definition. Evidence reuse and adaptive feedback are the main areas where intelligence is absent.

---

## 4. Tool-Selection Architecture

### 4.1 Registry inventory (29 tools)

From `tools/registry.py` (29 specs). Availability keys: **B** = Build starter set (`STARTER_TOOL_NAMES`); **P/E/R** = Plan/Explore/Review offered sets (`modes.py:32-71`); **—** = registered but not offered to the model in any mode.

| Tool | Category | Permission | Read-only | Offered | Notes |
| --- | --- | --- | --- | --- | --- |
| `list_directory` | project | read | yes | B, P, E, R | Starter |
| `find_files` | project | read | yes | P, E, R | Not in Build |
| `get_project_structure` | project | read | yes | B, P, E, R | Starter |
| `get_file_metadata` | project | read | yes | P, E, R | Not in Build |
| `read_file` | files | read | yes | B, P, E, R | Whole file; truncated to 8k chars in loop output |
| `read_file_lines` | files | read | yes | P, E, R | Targeted range; not in Build |
| `search_in_file` | search | read | yes | P, E, R | Targeted in-file search; not in Build |
| `search_project` | search | read | yes | B, P, E, R | Starter |
| `find_function_or_class` | search | read | yes | B, P, E, R | Starter |
| `detect_language` | validation | read | yes | P, E, R | Not in Build |
| `validate_syntax` | validation | read | yes | P, E, R | Not in Build |
| `check_python_syntax` | validation | read | yes | P, E, R | Not in Build |
| `check_source_syntax` | validation | read | yes | P, E, R | Not in Build |
| `get_file_diff` | editing | read | yes | B, P, R | Not in Explore |
| `preview_delete` | deletion | read | yes | — | No model mode offers it |
| `git_status` | git | read | yes | B, P, E, R | Starter; also satisfies Git inspection gate |
| `git_diff` | git | read | yes | B, P, E, R | Starter; also satisfies Git inspection gate |
| `git_log` | git | read | yes | B, P, E, R | Starter |
| `git_restore` | git | destructive | no | — | Approval stage `git_restore`; registered, unoffered |
| `tavily_search` | web | read | yes | — | Registered, unoffered; `research_problem` calls web module directly |
| `run_command` | execution | execute | no | B, R | Review allows only safe validation commands |
| `run_tests` | execution | execute | no | B, R | Review allows |
| `replace_text` | editing | write | no | B | Stage `edit_file`; operation `REPLACE_TEXT` |
| `replace_lines` | editing | write | no | — | Stage `replace_content`; operation `REPLACE_LINES` |
| `insert_lines` | editing | write | no | — | Stage `insert_content`; operation `INSERT_LINES` |
| `create_file` | editing | write | no | B | Stage `create_file`; operation `CREATE_FILE` |
| `delete_file` | deletion | destructive | no | — | Stage `delete_file`; operation `DELETE_FILE` |
| `delete_directory` | deletion | destructive | no | — | Stage `delete_folder` |
| `delete_path` | deletion | destructive | no | — | Stage `delete_folder`; operation `DELETE_PATH` |

### 4.2 How selection is guided

- Native OpenAI-style tool definitions include name, JSON schema, and description prefixed with `[category]` (`registry.py:392-402`).
- A second category-grouped text catalog containing every offered tool name and description is appended to the loop system prompt (`agent_loop.py:226-232`; `registry.py:404-423`).
- Mode prompts describe intended behavior (Build may edit/run; Plan/Explore read-only; Review safe checks only).
- No dynamic tool ranking, relevance filtering, precondition/postcondition metadata, or tool-result-guided surface adaptation exists. The surface is fixed for the whole loop invocation by mode.
- Duplicate/overlapping capabilities exist (`read_file` vs `read_file_lines`; `search_project` vs `search_in_file` vs `find_files`; syntax checks; `get_project_structure` vs `list_directory`), and Build cannot access the more targeted read/search/static-check tools despite them being registered and safe.

### 4.3 Enforcement and execution choices

| Decision | Model-directed? | Deterministic authority |
| --- | --- | --- |
| Tool name and arguments | Yes, within offered schemas | `llm._normalize_tool_call` schema/offered-set check; runtime registry lookup and re-validation (`tool_executor.py:394-454`) |
| Mode eligibility | No | Runtime mode check + permission engine mode check (`tool_executor.py:464-527`) |
| Permission/approval | No | `PermissionEngine.evaluate`; human approval prompts |
| Git dirty-work inspection gate | No | Runtime blocks mutations until successful `git_status`/`git_diff` (`tool_executor.py:575-617`) |
| Batch parallelization | Partially (model groups calls) | All-or-nothing read-only + valid + ALLOW batch check; max 4 workers |
| Output truncation/compaction | No | 8,000-char tool cap; 2,000-char in-place giant-turn compaction; 6,000-char summary cap |

---

## 5. Context and Evidence Management

### 5.1 Evidence sources and where they live

| Evidence | Produced by | Stored in | Used by |
| --- | --- | --- | --- |
| Project profile, languages, frameworks, commands, config snippets | `inspect_project` / `discover_project` | `project_profile`, `dependency_info`, related state fields | Loop summary, proposal prompt, final report |
| Target file content | `inspect_project` reads file | `relevant_code_snippets` | Proposal prompt and edit generation; **not passed to dynamic loop** |
| Mentioned files | `inspect_project` mention resolution | appended to `relevant_code_snippets`, `mentioned_files` | Proposal prompt; not loop |
| Symbol/import retrieval | `retrieve_relevant_code` | `retrieved_code` | Proposal prompt; **not passed to loop** |
| Project instructions | `load_project_instructions` once in inspect | `project_instructions` | Loop system prompt **and** user message; proposal context; edit generation |
| Research results | `research_problem` via Tavily | `research_results` | Proposal prompt; not loop |
| Task summary | rolling `append_task_summary` | `task_summary` | Loop user message, proposal/edit prompts, final report |
| Loop messages | `AgentSession.messages` | In-memory only, discarded after run | Current loop only; no session reuse by graph |
| Loop findings/activity/denials/files/changes | `AgentLoopResult` | copied into `AgentState` (`agent_findings`, `inspected_files`, `modified_files`, etc.) | Routing, display, final report; not raw tool content |
| Change journal | `ChangeJournal` on state | `change_journal` (checkpoint-serialized) | Diff/validation, rollback |
| Verification report | `verify_changes` | `verification_*`, `tests_*`, `lint_*`, `test_results`, `validation_errors` | Final report; correction prompt (partial) |

### 5.2 Context assembly and pressure behavior

- Manual prompts use `assemble_bounded_prompt` with weighted section truncation and visible truncation markers (`context/compaction.py:89-154`).
- The loop has no initial prompt hard cap; `compact_messages` only runs before requests. Project instructions (up to 8,000 chars) are injected twice, native tool schemas plus duplicated text catalog are sent every call, and preflight retrieval/target content are loaded but not handed to the loop.
- Token estimates are rough character counts (`len(json.dumps(message)) // 4`) with no provider tokenizer. Tool envelopes are JSON strings inside JSON messages, which can inflate the estimate and hide actual content size.
- Compaction summary is deterministic and non-LLM: it preserves protected facts and extracts limited facts from tool calls/results, plus the last 40 one-line previews of old messages, capped at 6,000 chars. Exact file content, line numbers, diffs, error excerpts, and test output from removed turns are not preserved beyond these previews. After compaction, the compacted message list is not re-checked against the budget; single-giant-turn handling only truncates tool messages above 2,000 chars.

### 5.3 Evidence reuse/caching: current state

- No tool-result cache, file-content cache, retrieval cache, or evidence store exists in `runtime/`, `tools/`, or `context/`.
- `AgentSession.inspected_files` is recorded but never consulted to avoid re-reads (`runtime/tool_executor.py:348-353`; `runtime/session.py:48`).
- Each `agent_loop` invocation constructs a new session and system/user prompt; the graph never passes an existing session (`graph/nodes.py:1020-1041`; `agent_loop.py:196-199,257-271`).
- Preflight reads the target file and scans retrieval, then the loop must issue `read_file` itself if it needs content.
- Proposal and edit generation re-read from state snapshots (`relevant_code_snippets`, `retrieved_code`) that were captured before the loop and are not refreshed after edits; `build_context` does reload instructions/mentions from disk (`context/__init__.py:129-168`), but target content/retrieved code are passed in from state.
- Existing strengths in this area: no private chain-of-thought stored/exposed; event logging redacts content argument previews to character counts (`agent_loop.py:149-161`); compaction keeps security decisions and user requirements protected.

---

## 6. Execution, Completion, and Verification Logic

### 6.1 Loop termination and outcomes

`AgentLoopStatus` has `complete`, `max_steps`, `doom_loop`, `cancelled`, `llm_error`, `invalid_response` (`agent_loop.py:66-75`). `AgentState.agent_loop_outcome` normalizes to `pending/skipped/completed/limit/doom_loop/cancelled/failed` (`state.py:13-22`; nodes mapping at `graph/nodes.py:1091-1143`).

Important completion facts:

- "Complete" means "the provider returned no tool calls in the latest assistant message." Content is not validated; an empty final answer is accepted as `COMPLETE` and stored as empty findings.
- `finish_reason` (including potential length truncation) is captured in the LLM reply (`llm.py:315-329`) and logged as debug metadata (`agent_loop.py:360-375`) but not used to classify completion.
- There is no explicit `blocked` or `needs_clarification` outcome and no ask-user path inside the loop. If the model needs input, it can only emit text without tool calls (which is treated as complete).
- Build completed with changes always validates, even if findings are empty. Build completed without changes and with non-empty findings goes straight to final report. With empty findings it calls `propose_solution`, spending another LLM call. Non-Build completed always calls `propose_solution` even when findings already contain a final answer (existing test `tests/test_workflow_outcomes.py:436-460` expects one extra `chat` call).
- Safeguard stops (`limit`, `doom_loop`, `cancelled`) never fall back to proposal/edit generation; if changes exist they validate, otherwise they report partial findings. Provider/malformed failures go directly to final report. This is intentionally encoded in `tests/test_workflow_outcomes.py:33-157,436-581`.

### 6.2 Repetition and loop control

- Exact repeated-call detection lives in `AgentSession.note_call`/`is_repeated`: signature is `name + sorted JSON args`; only counts above `AGENT_LOOP_MAX_REPEATED_CALLS` (3) are blocked (`session.py:22-28,63-74`; `config.py:137-140`).
- First three identical calls execute; fourth and later are error envelopes. Doom-loop stop requires every capped call in the turn to be a repeat and nothing executable.
- Alternating failing calls, two-call cycles, and repeated re-reads after no-op results are not detected by signature count alone; conversely a legitimate identical read after a file edit could be blocked on the fourth occurrence if the same call signature was used before.
- Extra calls beyond 6 in a single assistant turn are not executed and receive error envelopes; they still count in the assistant message sent back. Total executed calls are bounded only by 8 steps × 6 calls/turn.

### 6.3 Verification behavior and completion evidence

`verify_changes` is deterministic and conservative about claiming success: unavailable test runner/linter is skipped or fails, never reported as passed (`verification.py:238-274,389-407`). However:

- Test discovery is Python-specific (`test_*.py`, `*_test.py`) and recursively scans the project root with no skip list; `terminal.run_tests` hardcodes `python -m pytest` or unittest (`verification.py:229-235`; `tools/terminal.py:51-68`).
- Project profile detects test/build commands for Python and Node projects (`context/project.py:323-...`; tested in `tests/test_context_engineering.py:33-100`), but verification does not consume `state.test_commands` or other profile commands.
- Direct execution and lint are Python-only; lint detection requires explicit configuration files/tool config.
- Test failure produces a generic error `"Project tests failed with return code N"` (`verification.py:271-274`); full stdout/stderr goes to `state.test_results`, but `propose_solution`'s correction context includes only `validation_errors`, `verification_steps`, and diff tail (`graph/nodes.py:1188-1211,1254-1265`). `lint_results` detail is likewise not in the correction prompt.
- On validation failure, retries go through `propose_solution` -> `request_approval` -> `generate_edit_operations` -> approvals/apply -> validation, not back to the dynamic loop (`graph/edges.py:118-126`).

---

## 7. Existing Strengths

1. **Defense in depth around tool calls.** Client-side schema/offered-tool checks, runtime registry lookup and re-validation, runtime mode enforcement, and permission-engine mode enforcement are separate layers (`llm.py:52-103`; `tool_executor.py:388-527`; `engine.py:152-174`).
2. **Strong hard security boundaries and human approvals.** Path boundary/protected/secret checks and dangerous-command checks run before overrides/session allowlists; model-supplied risk hints are ignored; approvals require human input; deletion confirmation strength (typed `DELETE`, project name) is recomputed from the actual preview (`permissions/engine.py:152-272`; `permissions/approval.py:79-150`).
3. **Git-aware mutation safety.** Dirty Git state blocks mutations until `git_status`/`git_diff` have been inspected; runtime sets a clean snapshot only after checking status (`tool_executor.py:575-617,741-744`; `agent_loop.py:238-255`).
4. **Bounded, structured tool runtime.** Normalized envelopes for every tool, structured errors for unknown tools/malformed arguments/handler exceptions, timeouts, output truncation, cancellation checks, and explicit step/call limits (`tool_executor.py:371-745`; `agent_loop.py:278-576`).
5. **Conservative side-effect handling.** Writes are journaled; exact-byte journals support diffs and safe rollback; backups follow repo safety conventions; only read-only, valid, pre-allowed calls parallelize.
6. **Honest verification contract.** Never claims a missing runner/linter passed; reports executed/skipped/failed statuses; fatal syntax failures stop before tests; configured linters only; recorded change bytes drive diffs (`verification.py`).
7. **Context hygiene.** Manual prompt paths are bounded with explicit truncation markers; compaction preserves user requirements, security decisions, changed files, pending operations, and recent turns; project instructions are labeled untrusted and cannot override runtime policy (`context/compaction.py`; `agent_loop.py:61-62`).
8. **No private chain-of-thought exposure.** Provider reasoning deltas are ignored in visible streaming and not stored; events/redaction avoid copying file contents/arguments wholesale (`llm.py:171-175`; `agent_loop.py:149-161`).
9. **Meaningful test contracts.** Existing tests explicitly cover no-fallback safeguard routing, permission/override precedence, mode enforcement, compaction protected facts, verification honesty, and loop repetition/limits.

---

## 8. Verified Weaknesses

Severity scale used here: **High** = material impact on cost, reliability, or correctness across common tasks; **Medium** = recurring efficiency/behavioral limitation with bounded workarounds; **Low** = localized UX/documentation or defense-in-depth concern. All findings are source-evidence based; no speculative defects are listed.

### F-01: No evidence/result reuse; repeated reads and work are re-executed

- **Severity:** High
- **Affected component:** `runtime/session.py`, `runtime/agent_loop.py`, `runtime/tool_executor.py`, `graph/nodes.py`
- **Source evidence:** Every loop invocation creates a fresh `AgentSession` and message list (`agent_loop.py:196-199,257-271`; graph passes no session at `graph/nodes.py:1020-1041`). `inspected_files` is recorded but never used to skip or reuse reads (`tool_executor.py:348-353`; `session.py:48`). The only repeat handling allows identical signatures to execute 3 times before blocking (`session.py:63-74`; `agent_loop.py:445-460`). Preflight reads the target file (`graph/nodes.py:815-821`) but the loop must read it again if needed; no cache exists in tools/context/runtime.
- **Why it matters:** Repeated file reads, searches, and inspections consume tool calls, context tokens, and LLM turns, trigger compaction sooner, and increase latency/cost. After edits, validation/retry also cannot reuse known content or proven facts, encouraging re-reads or stale assumptions.
- **Recommended improvement:** Add a bounded, versioned read-through evidence store per task/session, with authorization before cache lookup, file fingerprints/version checks, and conservative invalidation on writes/deletes/commands/external changes. See `IMPLEMENTATION_PLAN.md` TASK-04; integrate with compaction TASK-05.
- **Expected benefit:** Fewer duplicate tool executions and turns for unchanged evidence; lower token use and fewer compactions; consistent evidence across loop, validation, and correction.
- **Regression risks:** Stale reads if external processes modify files or commands mutate workspace (mitigate fingerprint checks and conservative invalidation on `run_command`/`run_tests`/mutations); permission leakage if cache bypasses authorization (evaluate permission before lookup and never cache secret/denied content); memory growth (size/count eviction); thread safety during parallel read batches.

### F-02: Verification feedback loop is lossy and bypasses the dynamic tool loop

- **Severity:** High
- **Affected component:** `graph/edges.py`, `graph/nodes.py`, `verification.py`, `runtime/agent_loop.py`
- **Source evidence:** On validation failure with retries remaining, `route_after_validate` returns `propose_solution` (`edges.py:118-126`), causing a new LLM proposal/edit-generation/approval cycle instead of using the loop. Verification records test failure only as a generic error (`verification.py:271-274`), while actual stdout/stderr is kept in `state.test_results`; `propose_solution` includes `validation_errors`, `verification_steps`, and the last 8,000 chars of diff, but omits `test_results` and full `lint_results` (`graph/nodes.py:1188-1211,1257-1265`).
- **Why it matters:** The correcting model lacks the failing test/lint diagnostics needed to make targeted fixes; it pays extra proposal/operation/approval calls and loses the tool loop's ability to inspect files, run a focused test, and iterate. This is a major source of wasted retries and repeated failures.
- **Recommended improvement:** Persist bounded diagnostic excerpts (failing test output, lint diagnostics) in verification state and route Build validation failures back into the bounded dynamic loop with those facts, preserving permission/approval checks and `max_retries`. See TASK-08/TASK-09.
- **Expected benefit:** Higher correction success rate, fewer LLM calls/approvals per retry, better use of the existing tool loop, diagnostic evidence preserved.
- **Regression risks:** Test output may contain sensitive values (bound and sanitize/redact where feasible; treat as untrusted context); changing routes can invalidate workflow-outcome tests and safety assumptions (keep non-Build path, retry cap, safeguard no-fallback rules); new loop cycle must use retry counter to terminate.

### F-03: Mandatory Tavily research on the error route is hardcoded and disconnected from the loop

- **Severity:** High
- **Affected component:** `graph/edges.py`, `graph/nodes.py`, `runtime/agent_loop.py`
- **Source evidence:** `route_after_investigate` routes any truthy `root_cause` to `research_problem` (`edges.py:31-36`). `research_problem` unconditionally calls `web.tavily_search(query, max_results=5)` (`graph/nodes.py:936-958`); `investigate_error` sets `root_cause` even on failure string (`graph/nodes.py:915-926`), so the research branch is effectively always taken for error inputs. `route_after_research` always goes to `agent_loop` even if research failed (`edges.py:38-40`). The `agent_loop` node does not pass `research_results` into `run_agent_loop` (`graph/nodes.py:1020-1041`), and `context_facts` omits it (`graph/nodes.py:999-1013`); research results only appear in `propose_solution` (`graph/nodes.py:1175-1200`). README line 30 says "Optionally performs..." and README line 31 describes safeguard fallback behavior inconsistent with code/tests.
- **Why it matters:** Every error request pays an external network call, latency, cost, and third-party data exposure even when not needed; the result may be invisible to the Build loop that actually acts on the error; network failures add noise; external text is untrusted content when finally shown.
- **Recommended improvement:** Remove the unconditional research gate from the default error route. Make research explicit/opt-in (model-requested via the existing registered tool with policy, or configured/default-off node), pass any retrieved results into loop context as bounded, source-labeled untrusted evidence, and never let research failure block execution. See TASK-02.
- **Expected benefit:** Lower latency/cost and fewer third-party requests; research available when useful and actually visible to the agent; predictable error behavior.
- **Regression risks:** Some error tasks benefit from web context (keep opt-in path/config); prompt-injection risk from web snippets (label untrusted, do not override policy, cap length); existing tests/docs expecting research routing need updates; avoid introducing a new tool by reusing registered `tavily_search`.

### F-04: State snapshots become stale after loop edits/retries

- **Severity:** High
- **Affected component:** `graph/nodes.py`, `context/__init__.py`, `runtime/agent_loop.py`
- **Source evidence:** `inspect_project` reads target content into `relevant_code_snippets` and scans retrieval into `retrieved_code` once (before the loop) (`graph/nodes.py:815-831`). After the loop modifies files, these fields are not refreshed. `propose_solution` passes stored `target_content` and `retrieved_code` into context, and `generate_edit_operations` labels stored target content "Current target file content (use exact text for replacements)" (`graph/nodes.py:1168-1187,1621-1652`). `build_context` reloads instructions/mentions from disk but receives target/retrieved content from state (`context/__init__.py:112-173`).
- **Why it matters:** Correction/operation generation may be based on pre-edit code, broken line ranges, or outdated exact strings, producing failed operations or incorrect fixes. This directly undermines reliable iterative editing and makes validation retries less effective.
- **Recommended improvement:** Refresh target content from disk/evidence store before proposal/correction when files changed; mark any snapshot with file version/fingerprint and treat stale snapshots as invalid; include current diff and fresh line ranges. See TASK-04/TASK-01/TASK-08.
- **Expected benefit:** Exact replacement requests remain valid; fewer failed edit/retry cycles; correction decisions use current code and diff.
- **Regression risks:** Extra disk reads/fingerprint cost (bounded, only on relevant paths); concurrent external modification race (detect and report/retry); tests asserting old stored state content may need updating.

### F-05: Completion semantics are underspecified and ignore truncation/final status

- **Severity:** Medium
- **Affected component:** `runtime/agent_loop.py`, `graph/edges.py`, `graph/nodes.py`, `state.py`, `llm.py`
- **Source evidence:** No tool calls returns `COMPLETE` with `findings=content.strip()` even when empty (`agent_loop.py:378-389`). `finish_reason` is recorded in the LLM reply but not checked (`llm.py:315-329`; `agent_loop.py:346-389`). `AgentLoopStatus`/`AgentLoopOutcome` have no blocked/needs-input state (`agent_loop.py:66-75`; `state.py:13-22`). Build completed with no changes and empty findings triggers `propose_solution`; non-Build completed always triggers `propose_solution` even with substantive findings (`edges.py:65-74`; `tests/test_workflow_outcomes.py:436-460`).
- **Why it matters:** A truncated provider reply or empty no-call answer can be reported as complete; a non-Build answer already produced by the loop pays an unnecessary extra proposal LLM call; blocked/needs-clarification situations have no explicit status and may look like completion. This weakens correctness and decision-loop efficiency.
- **Recommended improvement:** Check `finish_reason`/content before declaring success; add explicit user-facing completion outcomes (answer vs changes vs blocked/needs-input via a minimal parsed marker, no hidden reasoning). Route completed non-Build answers directly to final report when substantive; keep safeguards and no-fallback contract. See TASK-07.
- **Expected benefit:** Fewer false completions and fewer redundant proposal calls; clearer status reporting; predictable routing.
- **Regression risks:** Existing workflow tests expect one extra call in non-Build (`test_non_write_modes_keep_completed_loop_proposal_behavior`) and must be updated deliberately; marker parsing must remain backward compatible with plain text and never require/store private reasoning; empty/truncated handling must not hide partial work.

### F-06: Prompt context is duplicated and preflight evidence is wasted in the loop

- **Severity:** Medium
- **Affected component:** `runtime/agent_loop.py`, `graph/nodes.py`, `tools/registry.py`, `context/retrieval.py`
- **Source evidence:** Project instructions are appended to the system prompt (`agent_loop.py:226-236`) and again inside `_build_user_message` (`agent_loop.py:110-134,257-271`). Every offered tool is described in native tool schemas (`registry.py:392-402`) and again in the full text catalog injected into the system prompt (`agent_loop.py:226-232`; `registry.py:404-423`). `inspect_project` reads the target and runs retrieval (`graph/nodes.py:815-831`), but `run_agent_loop` receives no retrieved code or target content (`graph/nodes.py:1020-1041`), so the model must read again. Preflight always runs `discover_project`/retrieval for project requests before the model can decide what is relevant.
- **Why it matters:** Duplicate instructions/tool descriptions waste prompt tokens every step, reduce budget for actual evidence, and lower instruction adherence. Work performed during preflight is not available to the component that could use it, causing extra tool calls.
- **Recommended improvement:** Inject project instructions once, remove duplicated full tool catalog (keep concise capability/category guidance or rely on tool schemas), and pass bounded preloaded evidence (target content/excerpts and selected snippets) into the loop with untrusted labels and truncation markers. See TASK-01.
- **Expected benefit:** Smaller prompts, more context budget for evidence, fewer initial read calls, and clearer instruction precedence.
- **Regression risks:** Removing catalog may change first-step tool choices (retain concise guidance and verify with tests); passing more evidence could crowd context (cap with markers/compaction); preloaded evidence must be treated as untrusted and stay stale-aware.

### F-07: Hardcoded, mismatched tool surfaces; runtime does not enforce offered set in Build

- **Severity:** Medium
- **Affected component:** `modes.py`, `tools/registry.py`, `runtime/tool_executor.py`, `llm.py`, `graph/nodes.py`
- **Source evidence:** Build offers only the hardcoded 13-tool starter tuple (`modes.py:130-141`; `registry.py:82-96`), while non-Build modes offer a wider read/static-check set (`modes.py:32-71`). Consequently Build cannot call existing `find_files`, `get_file_metadata`, `read_file_lines`, `search_in_file`, `detect_language`, or syntax-check tools, and cannot call existing precise edit tools `replace_lines`/`insert_lines`; it must rely on whole-file reads/`replace_text`/`create_file`. Several registered tools are never offered (`preview_delete`, `git_restore`, `tavily_search`, deletes). Build has `allowed_tools=None` (`modes.py:131-141`), so `mode_allows_tool` accepts any registered tool; only `llm._normalize_tool_call` enforces the offered-name subset for normal provider calls (`llm.py:79-84`), while runtime `execute_tool_call` revalidates schema/permissions/mode but not the offered subset (`tool_executor.py:394-527`). `tool_executor.py` truncates overlap.
- **Why it matters:** The model cannot select the most precise existing tools (line-range reads, in-file search, line edits, static checks), which causes larger outputs and more calls; overlapping tools are not disambiguated; layer inconsistency means runtime alone is not a complete offered-tool gate if another caller injects a registered tool.
- **Recommended improvement:** Derive per-mode offered/allowed sets from one registry metadata-driven capability policy; offer existing safe read/search/static-check and precise edit tools in Build where policy allows; keep destructive/external tools excluded unless explicitly enabled; enforce the offered set in runtime as well as the LLM adapter; disambiguate overlapping descriptions. See TASK-03.
- **Expected benefit:** Better tool selection and smaller outputs, consistent security boundary at both layers, fewer unnecessary calls.
- **Regression risks:** A larger tool surface can increase tool-definition tokens/choice confusion (group/curate and test); changing starter-set tests and mode expectations; do not accidentally expose destructive/external tools without policy/approval; no new tools should be added.

### F-08: Compaction is heuristic, lossy, and not a hard budget

- **Severity:** High
- **Affected component:** `context/compaction.py`, `runtime/agent_loop.py`
- **Source evidence:** Token estimate is `len(json.dumps(message)) // 4` (`compaction.py:172-174`). Compaction triggers at 80% of 24,000 estimated tokens; older units are replaced by a deterministic summary of protected facts plus limited tool-call/result facts and the last 40 preview bullets, summary capped at 6,000 chars (`compaction.py:335-392,440-505`). Exact code snippets, line numbers, diffs, and diagnostics from old units are dropped. When there are no old units (first three turns or a giant turn), only tool messages over 2,000 chars are truncated in place; the resulting message list is not re-budgeted. System/user/assistant messages are not truncated. On the first messages, no compaction happens if there are no old units.
- **Why it matters:** The model can silently lose evidence needed to construct exact edits or diagnose failures, causing repeated reads/guesses or wrong edits. Conversely, initial prompts or recent units can still exceed the model budget, causing provider truncation/errors. Raw JSON slicing of "tool messages" also produces truncated invalid JSON strings (`agent_loop.py:164-169`).
- **Recommended improvement:** Enforce a hard post-compaction budget check; use field-aware structured truncation that keeps envelope validity and offers pagination/evidence references; preserve unresolved errors, file versions, and action evidence via the evidence store; keep recent turns and protected facts, cap previews safely. See TASK-05/TASK-04.
- **Expected benefit:** Predictable context size, fewer lost-evidence failures, fewer repeated reads, more reliable long-loop behavior.
- **Regression risks:** Over-aggressive truncation could remove exact code needed for edits (keep evidence references/current files and markers); summaries could hide errors (explicitly preserve error/denial/test evidence); changing message formats may affect provider expectations/tests; token heuristics remain approximate unless a provider tokenizer is adopted (new dependency—avoid; use conservative bounds).

### F-09: Repetition guard is count-only and does not detect stagnation cycles

- **Severity:** Medium
- **Affected component:** `runtime/session.py`, `runtime/agent_loop.py`, `runtime/tool_executor.py`
- **Source evidence:** `note_call` increments a counter keyed only by exact name + sorted args; calls with count `<= 3` execute, count `> 3` return repeated error (`session.py:22-28,63-74`; `agent_loop.py:445-460`; `config.py:137-140`). Doom-loop stop requires every capped call in the turn to be repeated and nothing executable (`agent_loop.py:525-546`). Denied/failing results do not affect the count; two-call cycles cannot trigger; legitimate identical reads after edits use the same count and may be blocked on the fourth occurrence.
- **Why it matters:** Models can waste turns oscillating between two failing/denied calls or repeating an unchanged failure only up to the per-step limit; guard is simultaneously too permissive for repeated failures and too blunt for legitimate re-inspection after changes.
- **Recommended improvement:** Outcome- and version-aware stagnation detection: block/collapse repeated denied or unchanged-failure calls earlier, detect short cycles, allow re-reads when file/evidence version changes, rely on evidence cache for duplicate successful reads, keep doom-loop/budget safeguards. See TASK-06.
- **Expected benefit:** Fewer wasted calls and faster escape from unproductive loops; fewer false blocks after file changes.
- **Regression risks:** Over-blocking legitimate retry after an edit or external change (key on version/fingerprint and outcome); test behavior around existing repeated-call thresholds; preserve explicit model denial feedback.

### F-10: Verification is Python-centric, profile-blind, and not targeted

- **Severity:** Medium
- **Affected component:** `verification.py`, `tools/terminal.py`, `graph/nodes.py`, `context/project.py`
- **Source evidence:** `_test_files` recursively finds only `test_*.py`/`*_test.py` with no skip directories/cap (`verification.py:229-235`). `terminal.run_tests` hardcodes pytest or unittest (`tools/terminal.py:51-68`). `run_direct_execution` executes only modified `.py` files (`verification.py:277-309`); `run_lint` only `.py` and configured Python linters (`verification.py:312-407`). `project.py` already detects Node/Python test and build commands (`context/project.py:323-...`; tests `tests/test_context_engineering.py:33-100`), but verification never reads `state.test_commands`/profile commands. Validation runs full test suite/all configured linters on every retry.
- **Why it matters:** Non-Python projects may receive only syntax/diff checks while detected project tests are ignored; Python projects pay full-project recursive scans and full-suite runs even for small targeted edits; verification cannot focus on changed areas. This weakens execution intelligence and wastes time, while final reports must still be honest about unrun checks.
- **Recommended improvement:** Select verification commands from recognized project-profile configurations under an allowlisted/safe-command policy; use targeted test selection when available with full-suite fallback; bound test scanning/output/time; support language-aware checks where safe; never claim unexecuted checks passed. See TASK-09.
- **Expected benefit:** Faster, more relevant verification, broader project coverage, richer diagnostics for correction.
- **Regression risks:** Running project-configured commands can introduce command execution risk (only allow recognized safe generated commands/policy-approved runners; never arbitrary repo shell without approval); platform/quoting differences; missing runner must remain skipped/failed; test runner timeout/output caps.

### F-11: Parallel execution is all-or-nothing per batch

- **Severity:** Low
- **Affected component:** `runtime/tool_executor.py`, `runtime/agent_loop.py`
- **Source evidence:** `_parallelizable` returns False if any call is not read-only, schema-valid, and policy-`ALLOW`; a batch with one write/ASK call executes all calls sequentially (`tool_executor.py:748-773,776-823`). When parallel, max 4 workers.
- **Why it matters:** Mixed turns (common when the model batches reads with an edit/command) lose read parallelism, increasing latency; sequential ordering may be unnecessary for independent reads.
- **Recommended improvement:** Partition a batch into ordered segments: run contiguous read-only valid pre-allowed calls in parallel with bounded workers, preserve original result order, and execute side-effecting/approval-required calls sequentially as barriers; keep permission checks and journaling untouched. See TASK-10.
- **Expected benefit:** Better latency on mixed batches without changing approval or side-effect semantics.
- **Regression risks:** Reordering side effects is unsafe (use contiguous segments/barriers); thread safety of evidence cache/events; tests expecting sequential execution or call order; disallow parallelizing any call that requires approval or writes.

### F-12: Classic approval stage/reason metadata is model-supplied and untrusted

- **Severity:** Low
- **Affected component:** `graph/nodes.py`, `permissions/approval.py`, `permissions/engine.py`
- **Source evidence:** `request_approval` takes `approval_stage` and `approval_reason` from the LLM-generated operation (`graph/nodes.py:1369-1372`) and passes the stage/reason to permission evaluation and approval prompts (`graph/nodes.py:1411-1418,1465-1484`); only project-root deletions override stage to `delete_project` (`graph/nodes.py:1458-1461`). The LLM can label any operation with any stage; the deletion confirmation code still uses preview directory/root flags for confirmation strength (`permissions/approval.py:87-102,128-150`). Permission classification uses registry permission metadata, not the stage, so no permission bypass was found.
- **Why it matters:** Misleading stage labels (e.g., `edit_file` for a folder delete, or `delete_project` for a harmless edit) can confuse approval prompts, require wrong confirmation input, or present the LLM's `approval_reason` text as if it were trusted justification.
- **Recommended improvement:** Derive display stage and confirmation stage solely from registry operation mapping plus deletion preview; ignore model-supplied stage; clearly separate or omit model-authored rationale in approval UI. See TASK-11.
- **Expected benefit:** Accurate, non-manipulable approval UI; consistent confirmation prompts.
- **Regression risks:** Existing operation-generation prompts/tests may include stages (update schema/docs consistently while keeping legacy fallback mapping); changing prompt labels could affect snapshots/tests; do not weaken deletion confirmation.

### F-13: README/config comments drift from actual behavior

- **Severity:** Low
- **Affected component:** `README.md`, `config.py`
- **Source evidence:** README line 30 says Tavily research is optional while the error flow calls it whenever root cause is truthy. README line 31 and lines 657-663 say stopped/malformed loops fall back to the classic proposal path, while `route_after_agent_loop` routes failed to `final_report` and limit/doom/cancel to validation-if-changed or final report; tests explicitly encode no proposal calls (`tests/test_workflow_outcomes.py:436-581`). `config.py:118` calls the loop "read-only tool use", while Build starter tools include `create_file`, `replace_text`, `run_tests`, `run_command`.
- **Why it matters:** Operators/maintainers may expect fallback recovery or optional network behavior that does not exist, complicating debugging, testing, and future changes.
- **Recommended improvement:** Update README/config comments to match final behavior after TASK-02/TASK-07/TASK-11 decisions; keep tests as executable contract.
- **Expected benefit:** Accurate documentation and reduced false assumptions.
- **Regression risks:** None to runtime; ensure docs changes land with behavior changes so they do not describe interim states.

---

## 9. Architectural Bottlenecks

1. **Evidence discontinuity and rework (F-01, F-04, F-08).** Evidence is gathered in one node, discarded or frozen in state, re-read in another, and heuristically summarized in memory. There is no versioned evidence layer connecting inspection, dynamic execution, compaction, and verification. This drives repeated tool calls, stale contexts, and context bloat—the biggest efficiency and reliability bottleneck.
2. **Broken feedback between execution and adaptation (F-02, F-03, F-05).** Research is forced before the loop yet invisible to it; verification failures lose diagnostics and leave the tool loop for a slower proposal/approval cycle; completion is defined only as "no tool calls", with truncation and blocked/needs-input states unrepresented. The system gathers plenty of model output but feeds too little of the right feedback back into the acting loop.
3. **Rigid deterministic surfaces around a model-directed core (F-06, F-07, F-09, F-10).** The dynamic loop is sensible, but its surrounding context, tool surfaces, repeat rules, and verification lifecycle are hardcoded and partly inconsistent (Build lacks safe existing tools; mandatory research; Python-centric full-suite verification; all-or-nothing parallelism). The model can choose calls, but not the strategy/tools/evidence needed to choose efficiently.

Secondary bottlenecks include prompt duplication (F-06), approval metadata trust (F-12), and documentation drift (F-13).

---

## 10. Comparison with Established Agents

**Evidence basis (verified official documentation, fetched during this audit):**

- **OpenCode:** `https://opencode.ai/docs/agents/`; `/docs/rules/`; `/docs/permissions/`; `/docs/tools/`; `/docs/compaction/`; `/docs/llms.txt`.
- **Claude Code:** `https://code.claude.com/docs/en/how-claude-code-works`; `/context-window`; `/prompt-caching`; `/memory`; `/sub-agents`; `/permissions`; `/hooks-guide`; `/tools-reference`.
- **OpenAI Codex:** `https://learn.chatgpt.com/docs/agent-approvals-security`; `/agent-configuration/agents-md`; `/agent-configuration/rules`; `/agent-configuration/subagents`; Codex README/config fetch from `openai/codex`.

### 10.1 Verified concepts from external documentation

| Product | Verified facts from official docs |
| --- | --- |
| **OpenCode** | Agents are Markdown profiles combining a prompt, model preference, permissions, and role (primary/subagent); project agents live under `.opencode/agents/`; permissions can grant/deny tool actions per agent (example denies edit/shell to a read-only reviewer). Instructions are provided through `AGENTS.md` files with global/project hierarchy. Permissions support per-action, per-resource rules with allow/ask/deny effects. Built-in tools (file read/search/edit, shell, etc.) check permissions before execution. Compaction summarizes older conversation when approaching the model context limit, keeps a recent token window (15k tokens by default in docs), and preserves pending work so sessions can continue. |
| **Claude Code** | Works as an agentic loop of gathering context, taking action, and verifying results, adapting to the task. Project instructions load from a hierarchy (`CLAUDE.md`/`AGENTS.md`, path-scoped rules, auto memory); file reads add to context; subagents run in separate context windows with custom prompts/tool access and return summaries so large reads stay out of the main context. `/compact` replaces conversation history with a structured summary while startup content reloads. Prompt caching reuses a stable request prefix; changing the system prompt invalidates the cached prefix. Permissions combine allow/deny/ask rules, modes, and managed policies; hooks run deterministic shell commands at lifecycle points independent of model choice. |
| **OpenAI Codex** | By default runs with network off under an OS-enforced sandbox limiting files/network access; approval settings determine when permission is needed. Project instructions come from layered `AGENTS.md` files (global from Codex home, then project root down to working directory, with size limits documented). Rules govern commands outside the sandbox; when multiple rules match, the most restrictive decision wins (`forbidden` > `prompt` > `allow`). Subagent workflows spawn specialized agents in parallel and collect results; hooks provide lifecycle automation. |

### 10.2 Conceptual comparison (not implementation copying)

| Concern | HashCode today | External concept observed | Implication for HashCode (recommendation, not a claim of parity) |
| --- | --- | --- | --- |
| Instructions/context | Single first matching instruction file, injected twice into loop prompts; no path-scoped/on-demand loading; no auto-memory | Hierarchical/on-demand instruction loading (OpenCode/Claude/Codex), path-scoped rules, memory in Claude; Codex bounded layered AGENTS.md | Keep lightweight; deduplicate first; consider path-scoped/lazy loading later only if evidence shows need (no framework import). |
| Permissions/approval | Strong local permission engine with hard boundaries, modes, human approval; agent-mode surface is hardcoded tuple | Rules with allow/ask/deny per action/resource (OpenCode/Claude); sandbox + approval + rules (Codex); hooks for deterministic enforcement (Claude/Codex) | HashCode already aligns on hard policy + human approvals; consolidate agent tool surface with metadata; no need for new sandbox/framework for this phase. |
| Tool selection | Fixed curated tuple per mode; model sees schemas + duplicated catalog; some existing tools unavailable in Build | Agents define tool permissions/profiles; built-in tool families with resource-scoped permissions; subagent tool limitations | Expose existing precise read/edit tools safely via metadata policy; improve descriptions/selection; avoid adding unnecessary tools. |
| Evidence reuse/caching | None beyond state fields and in-memory loop messages; fresh session per invocation | Claude separates subagent contexts to keep large evidence out of main context and returns summaries; prompt caching reuses stable prefix; OpenCode compaction preserves recent window/pending work | Add bounded task-scoped evidence store with versioning and invalidation; keep stable prompt prefix where possible; do not copy implementation. |
| Compaction | Heuristic, non-LLM summary; exact evidence can be lost; hard budget not enforced | OpenCode summarizes older turns with recent window preservation; Claude structured summary + startup reload; prompt-cache disruption noted on system prompt changes | Preserve artifacts via evidence references/structured facts; enforce budget; avoid unnecessary prefix changes. |
| Adaptive execution/verification | Verification fixed lifecycle, Python-centric; failures go to classic proposal flow; loop is model-driven only inside its node | Agentic gather/action/verify loop; deterministic hooks for fixed lifecycle checks; subagents for isolated work | Feed bounded diagnostics back into bounded tool loop; make verification profile-aware while preserving deterministic honesty and approvals. |
| Parallelism | All-or-nothing batch read-only parallelism (up to 4) | Subagents/parallel workflows advertised; tool implementations differ; no claim about internal scheduler | Low-risk local improvement: segmented read-only parallelism with side-effect barriers; avoid large orchestration changes. |

**Boundary note:** These external docs describe product concepts and documented behavior, not necessarily full internals. Items such as subagents, auto-memory, MCP, sandboxes, or hooks are outside HashCode's current scope and are not asserted as defects by their absence; recommendations above only address verified HashCode findings and reuse existing HashCode primitives.

---

## 11. Recommended Improvements (Architecture View)

Ordered by expected decision-loop impact and dependency safety (detailed tasks in `IMPLEMENTATION_PLAN.md`):

1. **TASK-01 — De-duplicate loop prompt context and hand preloaded evidence into the loop** (F-06; supports F-01/F-04). Immediate token/step savings with low blast radius.
2. **TASK-02 — Make error research conditional and visible to the loop** (F-03; improves efficiency and adaptive error handling).
3. **TASK-03 — Consolidate tool surfaces into a metadata-driven per-mode policy and enforce offered tools in runtime** (F-07).
4. **TASK-04 — Add a versioned, bounded evidence store with read-through caching and invalidation** (F-01, F-04).
5. **TASK-05 — Replace lossy heuristic compaction with evidence-preserving, hard-bounded compaction and structured tool-result truncation** (F-08; depends on TASK-04).
6. **TASK-06 — Result/version-aware stagnation and repetition control** (F-09; depends on TASK-04).
7. **TASK-07 — Explicit completion and blocked/needs-input contract; handle finish_reason and non-Build answers efficiently** (F-05).
8. **TASK-08 — Feedback loop from verification back to the bounded agent loop with bounded diagnostics** (F-02; depends on TASK-04/05).
9. **TASK-09 — Profile-aware, targeted, diagnostic verification** (F-10; integrates with TASK-08).
10. **TASK-10 — Segmented ordered read-only parallel execution** (F-11; depends on TASK-04 for thread-safe cache).
11. **TASK-11 — Normalize approval display metadata and align documentation/config comments** (F-12, F-13).

Cross-cutting constraints for every improvement: keep LangGraph, no new frameworks, no unnecessary new tools, preserve permission/approval/security boundaries, do not store/expose private chain-of-thought, do not trade correctness for token savings.

---

## 12. Risks, Trade-offs, and Phase Boundary

| Risk/trade-off | Where it appears | Mitigation / decision rule |
| --- | --- | --- |
| Context savings vs correctness | TASK-01, 04, 05 | Never discard evidence silently; use explicit truncation markers, evidence IDs/references, current file freshness checks; preserve user constraints, denials, errors, diffs, and unresolved verification evidence. |
| Cache staleness | TASK-04 | Verify fingerprints/versions on read; invalidate conservatively on writes, deletes, and any `run_command`/`run_tests` (which may mutate files); treat mtime/size plus content hash where practical; never serve cached content across a permission denial or secret boundary. |
| Security/privacy regression | TASK-02, 08, 09, 11 | Keep permission engine ordering and human approvals untouched; treat web/test/lint/project content as untrusted; bound and sanitize diagnostics; only run allowlisted/policy-safe verification commands; never let model-supplied stage or risk alter enforcement. |
| Parallel execution correctness | TASK-10 | Only parallelize contiguous pre-allowed read-only calls; side-effecting/ASK calls remain ordered barriers; preserve result order; add cache locking and tests. |
| Behavior/model-compliance change | TASK-03, 07, 08 | Update prompts and tests deliberately; maintain plain-text backward compatibility for completion; keep safeguards and no-fallback contracts; avoid opaque/private reasoning requirements. |
| Scope creep into new frameworks/tools | All tasks | Reuse existing registry tools (`read_file_lines`, `find_files`, `replace_lines`, `tavily_search`, etc.), existing LangGraph nodes/edges, standard library; no new framework; defer subagents/memory/sandbox/MCP. |
| Test-contract churn | TASK-07, 08, 11 | Existing tests intentionally encode current routing (e.g., non-Build extra proposal call, approval metadata). Treat test updates as explicit acceptance work with regression coverage for unchanged safety contracts. |
| Performance overhead of evidence bookkeeping | TASK-04, 06, 10 | Bound cache size, hash target files only when needed, avoid deep-copying large payloads in events/logs; keep event metadata content-free. |

**Phase boundary:** This document is the Phase 1 audit only. The follow-up implementation plan (`IMPLEMENTATION_PLAN.md`) has since been fully implemented and verified across TASK-01 through TASK-11; see the plan’s Implementation Status table for commit references. This audit text remains the historical pre-implementation snapshot.
