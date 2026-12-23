# HashCode Agent Intelligence Implementation Plan

**Phase:** 1 — **implemented.** All tasks in this plan are complete; see Implementation Status below. This plan turns the findings in `ARCHITECTURE_AUDIT.md` into independent, prioritised engineering tasks.

## Implementation Status

| Task | Commit | Status |
| --- | --- | --- |
| TASK-01 | `0bb72dc` | Complete |
| TASK-02 | `91e51d0` | Complete |
| TASK-03 | `191be46` | Complete |
| TASK-04 | `04a5969` | Complete |
| TASK-05 | `ceff1b2` | Complete |
| TASK-06 | `fcac4fc` | Complete |
| TASK-07 | `ca2d7cb` | Complete |
| TASK-08 | `9aabf95` | Complete |
| TASK-09 | `21341d1` | Complete |
| TASK-10 | `f36799e` | Complete |
| TASK-11 | `d0a0381` | Complete |

Verification at completion: full test suite `499 passed, 2 skipped`; working tree clean.

## Ground Rules

- Keep **LangGraph** as the workflow orchestrator and keep the dynamic runtime inside the `agent_loop` node; do not introduce a second workflow engine.
- **No new frameworks or dependencies**; reuse existing registry tools and standard library.
- **No unnecessary new tools**; improve selection, surfacing, and execution of existing tools where the findings call for it.
- Preserve all security boundaries: path/project boundary, secret/protected path handling, dangerous-command checks, Git inspection gate, agent-mode enforcement, permission ordering, and human approval. Never auto-approve writes/destructive actions.
- Do not store or expose private chain-of-thought; completion/status markers described below are user-facing results only.
- Do not trade correctness for token savings: evidence, errors, diffs, and diagnostics may be bounded and reference-addressed, but not silently dropped.
- Existing test names below refer to test files/classes; new tests should live in the closest existing file unless noted.

## Priority Summary

| Order | Task | Priority category | Findings | Depends on |
| --- | --- | --- | --- | --- |
| 1 | TASK-01 — Remove duplicated loop prompt context and hand preloaded evidence to the loop | Decision-loop efficiency / context | F-06, supports F-01/F-04 | None |
| 2 | TASK-02 — Make error research conditional and visible to the loop | Decision-loop efficiency / adaptive execution | F-03 | None (works with TASK-01 context path) |
| 3 | TASK-03 — Metadata-driven per-mode tool surface and runtime offered-set enforcement | Tool selection | F-07 | None |
| 4 | TASK-04 — Versioned, bounded evidence store and read-through cache | Result reuse | F-01, F-04 | None (integrates with TASK-03/05/06/08) |
| 5 | TASK-05 — Evidence-preserving, hard-bounded compaction and structured result truncation | Context optimization | F-08 | TASK-04 |
| 6 | TASK-06 — Result- and version-aware repetition/stagnation control | Repetitive-execution prevention | F-09 | TASK-04 |
| 7 | TASK-07 — Explicit completion and blocked/needs-input outcomes | Adaptive execution / decision-loop efficiency | F-05 | None |
| 8 | TASK-08 — Verification diagnostics back into the bounded agent loop | Adaptive execution | F-02, F-04 | TASK-04, TASK-05 |
| 9 | TASK-09 — Profile-aware, targeted, diagnostic verification | Intelligent verification | F-10, supports F-02 | TASK-08 (consumer), can be built in parallel |
| 10 | TASK-10 — Segmented ordered read-only parallel execution | Decision-loop efficiency / execution | F-11 | TASK-04 |
| 11 | TASK-11 — Approval display metadata normalization and documentation/config alignment | Trust/display cleanup and drift | F-12, F-13 | TASK-02, TASK-03, TASK-07 |

Tasks 1-4 are independently shippable. No task should change permission semantics, approval requirements, or safeguard route contracts unless explicitly stated in its acceptance criteria.

---

## TASK-01 — Remove duplicated loop prompt context and hand preloaded evidence to the loop

- **Priority:** 1
- **Category:** Decision-loop efficiency
- **Objective:** Stop sending duplicate static context to the dynamic loop and make the bounded evidence already gathered by `inspect_project` available to the loop without redundant early tool calls.
- **Relevant files:** `src/coding_agent/runtime/agent_loop.py`; `src/coding_agent/graph/nodes.py`; `src/coding_agent/context/compaction.py` (budget helper usage); `src/coding_agent/tools/registry.py` (catalog guidance); tests in `tests/test_agent_loop.py`, `tests/test_context_engineering.py`, `tests/test_prompt_bounds.py`, `tests/test_runtime.py`, `tests/test_workflow_outcomes.py`.
- **Current problem (F-06):** Project instructions are appended to the loop system prompt (`agent_loop.py:226-236`) and again in `_build_user_message` (`agent_loop.py:110-134,257-271`). Every tool description is in native tool schemas and repeated in a full text catalog injected into the system prompt (`registry.py:392-423`; `agent_loop.py:226-232`). `inspect_project` reads target content and symbol/import retrieval (`graph/nodes.py:815-831`), but `run_agent_loop` receives neither target content nor retrieved snippets (`graph/nodes.py:1020-1041`), so the loop must re-read what preflight already read.
- **Proposed implementation:**
  1. Render `project_instructions` exactly once in the loop prompt (prefer the existing untrusted project-instructions section in the system prompt, or one clearly labeled user-context section; remove the other copy). Keep the existing precedence wording that project instructions never override runtime policy.
  2. Remove the full per-tool text catalog from the loop system prompt; native tool definitions remain authoritative. Retain only a concise category/capability note if tests or tool-selection behavior need it. Do not duplicate tool names/descriptions.
  3. Add an optional, bounded `preloaded_evidence` argument to `run_agent_loop` and pass from `agent_loop` node: resolved target path (already passed), bounded target-file content/line hints from `state.relevant_code_snippets`/current target, and selected retrieved snippets from `state.retrieved_code` (paths, line ranges, snippets). Label it as untrusted project content and cap it using existing prompt-budget helpers with a visible truncation marker. Do not pass secrets or data that failed boundary/mention checks; reuse the already sanitized state fields.
  4. If there is no safe room in the initial prompt, omit evidence with an explicit note instead of exceeding the budget; the model can still use tools.
  5. Keep `context_facts` and compaction inputs consistent (no duplicate instruction blob inside protected facts if already in system prompt).
- **Acceptance criteria:**
  - Loop prompt contains `project_instructions` exactly once; a test with a sentinel instruction string asserts a single occurrence across system + user messages.
  - Tool schemas are not duplicated as a full name+description catalog in the system prompt; tool definitions still list all offered tools in the active mode.
  - When `inspect_project` has a target file or retrieved snippets within cap, the loop's initial messages include bounded evidence with an untrusted label and path/line metadata, and a fake-LLM test can answer from it without a separate `read_file` call.
  - Oversized evidence is truncated with an explicit marker and never exceeds the configured context budget.
  - Untrusted-instruction precedence tests still pass.
- **Required regression tests:**
  - Existing: `tests/test_agent_loop.py`, `tests/test_context_engineering.py`, `tests/test_prompt_bounds.py`, `tests/test_runtime.py`, `tests/test_workflow_outcomes.py`.
  - New: prompt contains instructions once; no duplicate catalog; preloaded target/retrieval handoff with cap/truncation marker; untrusted evidence cannot change permission behavior; fake loop reaches completion with preloaded evidence without re-reading.
- **Dependencies:** None.

---

## TASK-02 — Make error research conditional and visible to the loop

- **Priority:** 2
- **Category:** Decision-loop efficiency / adaptive execution
- **Objective:** Remove the mandatory Tavily call from every error path and ensure any research that does run is bounded, opt-in, failure-tolerant, and actually available to the component that executes the fix.
- **Relevant files:** `src/coding_agent/graph/edges.py`; `src/coding_agent/graph/builder.py`; `src/coding_agent/graph/nodes.py`; `src/coding_agent/runtime/agent_loop.py`; `src/coding_agent/config.py`; `README.md`; tests in `tests/test_workflow_outcomes.py`, `tests/test_agent_loop.py`, and graph/error tests.
- **Current problem (F-03):** `route_after_investigate` sends any truthy `root_cause` to `research_problem` (`edges.py:31-36`); `investigate_error` sets a truthy string even on failure (`nodes.py:915-926`); `research_problem` unconditionally calls `web.tavily_search(query, max_results=5)` (`nodes.py:936-958`); `route_after_research` always goes to `agent_loop` even after failure (`edges.py:38-40`). The agent-loop node passes neither `research_results` nor a research flag into `run_agent_loop` (`nodes.py:1020-1041,999-1013`), so results are only used by `propose_solution` (`nodes.py:1175-1200`) while README line 30 says research is optional.
- **Proposed implementation:**
  1. Default the error branch (`investigate_error`) to route directly to the dynamic agent loop with the root-cause analysis as context. Do not invoke `research_problem` automatically.
  2. Keep research opt-in: either (a) an explicit configuration/user-request switch routes through the existing `research_problem` node, or (b) expose the already registered `tavily_search` tool only under explicit policy/mode configuration for the loop to request when needed. Do not add a new tool. If (a) is used, update the builder edge map for `investigate_error` to include the loop path and maintain a config-gated research path.
  3. When research runs, cap query/results (keep the current 5-result limit and extend bounded per-result/total chars), label results as untrusted external content with source URLs, record failure without blocking subsequent agent execution, and pass the bounded results into `run_agent_loop` via initial evidence/context facts.
  4. Keep `research_results` out of paths where it adds no value; do not duplicate it in both system and user prompts.
  5. Update README line 30 (and related flow diagrams/claims) to match the final optional behavior.
- **Acceptance criteria:**
  - Default error input with a root cause makes **zero** `tavily_search` calls and reaches `agent_loop` with `root_cause` present.
  - With opt-in enabled, a successful search passes bounded source-labeled summaries into the loop's initial context and is visible to a fake LLM test; a failed search does not block the loop and yields no false research claim.
  - No new registry tool is added; if `tavily_search` is surfaced, it is subject to existing registry/permission/mode policy and excluded by default.
  - External research text is explicitly labeled untrusted and does not override safety/permission instructions.
  - Tests never require network access (stub `web.tavily_search`).
- **Required regression tests:**
  - Existing: `tests/test_workflow_outcomes.py` (error/investigate routing), `tests/test_agent_loop.py`, graph/builder tests.
  - New: error route without research by default; opt-in research injection into loop context; research failure non-blocking; untrusted labeling; no network call in default test suite.
- **Dependencies:** None; uses the initial evidence/context path from TASK-01 when both are implemented.

---

## TASK-03 — Metadata-driven per-mode tool surface and runtime offered-set enforcement

- **Priority:** 3
- **Category:** Tool selection
- **Objective:** Make tool availability consistent, discoverable, and enforced from one policy source so the model can choose the most precise existing tools without being offered unsafe/unintended ones.
- **Relevant files:** `src/coding_agent/modes.py`; `src/coding_agent/tools/registry.py`; `src/coding_agent/runtime/tool_executor.py`; `src/coding_agent/graph/nodes.py`; `src/coding_agent/llm.py`; `src/coding_agent/config.py` (stale comment can ride with TASK-11); tests in `tests/test_agent_modes.py`, `tests/test_registry.py`, `tests/test_runtime.py`, `tests/test_llm_tools.py`, `tests/test_permission_engine.py`, `tests/test_workflow_outcomes.py`.
- **Current problem (F-07):** Build offers only the hardcoded 13-tool `STARTER_TOOL_NAMES` (`modes.py:130-141`; `registry.py:82-96`), while Plan/Explore/Review offer a wider set of read/search/static-check tools (`modes.py:32-71`). Build therefore cannot call existing safe tools such as `find_files`, `get_file_metadata`, `read_file_lines`, `search_in_file`, `detect_language`, `validate_syntax`, `check_python_syntax`, `check_source_syntax`, or precise edit tools `replace_lines`/`insert_lines`. Build has `allowed_tools=None`, so runtime mode checking accepts any registered tool; only `llm._normalize_tool_call` enforces the offered subset for normal provider replies (`llm.py:79-84`; `tool_executor.py:394-527`). Several registered tools are never offered in any mode (`preview_delete`, `git_restore`, `tavily_search`, delete tools). Tool descriptions overlap (`read_file` vs `read_file_lines`, `search_project` vs `search_in_file`, static checks) without disambiguation.
- **Proposed implementation:**
  1. Define per-mode capability policy from registry `ToolSpec` metadata (category, permission, risk/read_only, and a small explicit tool-name policy where metadata alone is insufficient). Derive both `offered_tools` and `allowed_tools` from the same definitions; remove drift between `STARTER_TOOL_NAMES` and mode tuples.
  2. In Build, offer existing safe read/inspection and precise edit tools where policy allows: at minimum `find_files`, `get_file_metadata`, `read_file_lines`, `search_in_file`, `detect_language`, the syntax-check tools, and `replace_lines`/`insert_lines` alongside `replace_text`/`create_file`. Keep destructive/deletion tools, `git_restore`, and external `tavily_search` unoffered by default (they remain policy-gated/opt-in). Keep Plan/Explore/Review strictly read-only with their existing safe-check/execution scopes.
  3. In `tool_executor.execute_tool_call`, explicitly reject any call whose name is not in the active mode's offered/allowed set with a structured mode denial before schema/permission dispatch. Keep the existing LLM schema/offered-name check as the first line; this adds runtime defense-in-depth for direct/future callers.
  4. Disambiguate overlapping tool descriptions (e.g., when to use range read vs whole file, in-file search vs project search, each syntax checker, line replacement vs text replacement). Drop duplicated full text catalog concerns handled in TASK-01.
  5. Do not add new tools; only surface/reuse existing registry tools. Do not change permission classifications or approval requirements.
- **Acceptance criteria:**
  - A single source of truth produces `offered_tools`/`allowed_tools` per mode; no mode offers a tool it cannot execute under policy, and runtime rejects every registered tool not offered in the active mode with a structured denial before handler execution (test direct `execute_tool_call` with an unoffered registered tool).
  - Build can call line-range read/edit and targeted search/static-check tools that are offered; destructive/deletion/`git_restore`/`tavily_search` remain unoffered by default.
  - Plan/Explore cannot write or execute; Review can only execute safe validation commands/tests; all existing permission overrides/readonly-mode behavior is preserved.
  - Tool descriptions clearly distinguish overlapping tools; no duplicated tool-catalog block is required in the loop prompt.
  - Existing mode/registry starter-set tests are updated deliberately, with new mode-matrix coverage.
- **Required regression tests:**
  - Existing: `tests/test_agent_modes.py` (update Build starter expectations), `tests/test_registry.py`, `tests/test_runtime.py`, `tests/test_llm_tools.py`, `tests/test_permission_engine.py`, `tests/test_workflow_outcomes.py`.
  - New: full offered-vs-runtime matrix for Build/Plan/Explore/Review; direct runtime unoffered-tool rejection; destructive/external tools not offered by default; Build line-read/line-edit tool availability; permission/approval behavior unchanged.
- **Dependencies:** None.

---

## TASK-04 — Versioned, bounded evidence store and read-through cache

- **Priority:** 4
- **Category:** Result reuse
- **Objective:** Reuse safe read evidence within and across loop/validation/retry nodes while preventing stale context and preserving authorization boundaries.
- **Relevant files:** `src/coding_agent/runtime/session.py`; new module (e.g., `runtime/evidence.py`) if useful; `src/coding_agent/runtime/tool_executor.py`; `src/coding_agent/runtime/agent_loop.py`; `src/coding_agent/graph/nodes.py`; `src/coding_agent/state.py`; `src/coding_agent/tools/change_tracker.py`; tests in `tests/test_runtime.py`, `tests/test_agent_loop.py`, `tests/test_file_safety.py`, `tests/test_workflow_outcomes.py`.
- **Current problem (F-01, F-04):** No tool-result/evidence cache or store exists. Every loop run creates a fresh `AgentSession` and messages (`agent_loop.py:196-199,257-271`). `inspected_files` is recorded but unused (`tool_executor.py:348-353`; `session.py:48`). Identical calls execute up to 3 times before the signature guard blocks (`session.py:63-74`; `agent_loop.py:445-460`). Preflight reads target/retrieval into state once (`nodes.py:815-831`) and later proposal/edit generation reuse those snapshots as current content (`nodes.py:1168-1187,1621-1652`), even after loop edits, while the loop itself gets no preloaded evidence.
- **Proposed implementation:**
  1. Add a bounded `EvidenceStore` owned by the task/session (attach to `AgentSession`; optionally carry on `AgentState` as an excluded runtime object like `change_journal` so validation/correction nodes can reuse it within the same task; reset for a new user task/request).
  2. Cache only safe, deterministic **read-only inspection results** keyed by canonical tool signature plus target fingerprint (resolved path, version/generation, mtime_ns+size, content hash where appropriate). Start with explicitly allowlisted read tools (file/dir/search/symbol/static-check/diff/git inspection) and exclude anything external-side-effecting or environment-dependent unless refreshed. Store bounded result envelopes, timestamps, and provenance; enforce max entry size/count with LRU/eviction.
  3. **Authorization before lookup:** run parse, schema validation, mode check, and permission evaluation first; a denied/ASK action must never receive cached content, and secret/protected denials must never be cached. Cache hits still return the same structured envelope shape (add non-sensitive metadata such as `cache_hit`/`source_version` for events/diagnostics, not secrets).
  4. **Invalidation/freshness:** before serving a file-based hit, verify fingerprint/version; on mismatch treat as miss and refresh/evict. Increment a workspace generation or invalidate affected entries after mutating tools (`create_file`, `replace_text`, `replace_lines`, `insert_lines`, deletes, `git_restore`) and conservatively after any `run_command`/`run_tests` execution that could modify files. Invalidate directory/search/git entries on relevant path changes; keep it simple and conservative rather than under-invalidating.
  5. **Cross-node freshness:** in `propose_solution`/`generate_edit_operations` and correction paths, refresh target/retrieved snippets from the evidence store or disk before labeling them "current"; stamp version/freshness and omit/replace stale snapshots rather than presenting old content as current. Preflight evidence can populate the store for the loop.
  6. Emit content-free cache events (hit/miss/invalidate) for observability; never log file bodies or private reasoning.
- **Acceptance criteria:**
  - Two identical safe read calls in one session execute the handler once; the second returns a valid cached envelope with hit metadata and no handler invocation.
  - After an edit/create/delete or `run_command`/`run_tests`, affected cached evidence is invalidated or revalidated; an externally modified file is detected via fingerprint and re-read, never served stale.
  - Permission is evaluated before any cache lookup/return; denied/secret/ASK prompts behave identically and cached data never crosses a denial boundary.
  - Cache size is bounded with eviction; concurrent read-only calls (after TASK-10) are thread-safe.
  - Proposal/edit-generation paths no longer present pre-edit target content as current after modifications; fresh content/version or an explicit stale marker is used.
  - No sensitive file contents appear in new events/debug output.
- **Required regression tests:**
  - Existing: `tests/test_runtime.py`, `tests/test_agent_loop.py`, `tests/test_file_safety.py`, `tests/test_workflow_outcomes.py`, `tests/test_verification.py`.
  - New: cache hit avoids handler; invalidation on each mutation/command; external fingerprint change refreshes; denied/secret content not cached/reused; bounded eviction; fresh target content after loop edits and on validation retry; no content leakage in cache events.
- **Dependencies:** None. Coordinate interfaces with TASK-05/TASK-06/TASK-08; best implemented before them.

---

## TASK-05 — Evidence-preserving, hard-bounded compaction and structured result truncation

- **Priority:** 5
- **Category:** Context optimization
- **Objective:** Guarantee every loop request stays within its context budget without silently losing evidence required for correct edits and verification.
- **Relevant files:** `src/coding_agent/context/compaction.py`; `src/coding_agent/runtime/agent_loop.py`; `src/coding_agent/graph/nodes.py` (context facts); tests in `tests/test_context_engineering.py`, `tests/test_prompt_bounds.py`, `tests/test_agent_loop.py`, `tests/test_runtime.py`.
- **Current problem (F-08):** Token accounting uses `len(json.dumps(message)) // 4`; compaction at 80% of 24,000 tokens replaces old units with a deterministic summary of protected facts, limited previews, and last 40 bullets capped at 6,000 chars (`compaction.py:172-174,335-392,440-505`). Exact code, line numbers, diffs, and diagnostic outputs from removed turns are lost. When there are no old units, only tool messages over 2,000 chars are truncated in place, and the result is not rechecked against the budget; system/user/assistant messages remain unbounded. `_serialize_tool_message` truncates serialized JSON by raw slicing at 8,000 chars (`agent_loop.py:164-169`), potentially leaving invalid/truncated JSON tool content.
- **Proposed implementation:**
  1. Replace raw JSON string slicing for model-facing tool messages with field-aware truncation: keep envelope keys/structure valid, preserve `success`, `tool`, `error`/`error_type`, and structured result excerpts with an explicit truncation marker + continuation metadata (e.g., byte/line range or "use targeted read tool/evidence reference"). Respect the per-result cap; keep the full bounded result in the evidence store when available.
  2. Use a conservative char-based budget estimator consistently (count content plus JSON overhead, avoid double-escaping inflation) and enforce a hard post-assembly check: after compaction/truncation, verify estimated tokens `<= max_context_tokens` before calling the LLM; if not, iteratively shrink according to priority order (duplicate/expanded evidence first, old tool summaries/evidence bodies next, large noncritical excerpts), always with visible markers. Never truncate security policy text, original user request, or current unresolved errors silently.
  3. Change compaction summaries to evidence-preserving references: list active evidence IDs/paths/versions and unresolved problems (denials, failures, test/lint errors, pending operations) rather than losing them; preserve user requirements, security decisions, changed/deleted paths, recent turns, and current diagnostics. Keep deterministic non-LLM summary unless a bounded model summary is separately justified; do not store reasoning.
  4. Handle initial/giant-turn prompts explicitly: bound system/user context (e.g., oversized preloaded evidence/instructions) with markers; if recent retained units alone exceed budget, apply structured truncation/compaction to older tool payloads first, preserving current turn's essential results.
  5. Make compaction invariants observable via existing event metadata (no content bodies).
- **Acceptance criteria:**
  - For generated oversized histories (many turns, giant single turn, huge tool output, huge initial evidence), the message list sent to `chat_with_tools` is estimated within `max_context_tokens` and contains explicit truncation/compaction markers.
  - Tool messages remain parseable structured content (not half-sliced JSON envelopes); error/denial fields survive truncation.
  - Protected facts (user request, security/permission decisions, modified/deleted paths, pending operations, denials) and unresolved error/test evidence remain present across compaction; evidence references resolve via TASK-04 store.
  - No private reasoning is stored or summarized.
- **Required regression tests:**
  - Existing: `tests/test_context_engineering.py` (compaction preservation/threshold), `tests/test_prompt_bounds.py`, `tests/test_agent_loop.py` (long history), `tests/test_runtime.py` (large output truncation).
  - New: hard budget on initial messages/giant turn; structured envelope validity after truncation; error/denial retention; evidence reference retention; oversized single tool result continuation hint; no budget bypass through duplicated instructions.
- **Dependencies:** TASK-04 (evidence references). TASK-01 reduces duplication first.

---

## TASK-06 — Result- and version-aware repetition/stagnation control

- **Priority:** 6
- **Category:** Repetitive-execution prevention
- **Objective:** Stop unproductive repeated/oscillating calls earlier while permitting legitimate re-inspection when evidence has changed.
- **Relevant files:** `src/coding_agent/runtime/session.py`; `src/coding_agent/runtime/agent_loop.py`; `src/coding_agent/runtime/tool_executor.py`; `src/coding_agent/config.py`; tests in `tests/test_agent_loop.py`, `tests/test_runtime.py`, `tests/test_workflow_outcomes.py`.
- **Current problem (F-09):** Repetition uses exact `name + sorted JSON args` counts; first 3 calls execute, 4th+ are replaced by error envelopes; doom-loop only triggers when every capped call in a turn is a repeat and nothing executes (`session.py:63-74`; `agent_loop.py:445-460,525-546`). Alternating failing/denied calls or two-call cycles continue across turns; failed/denied outcomes do not affect counting; a valid re-read after an edit can be blocked by stale signature counts.
- **Proposed implementation:**
  1. Record outcome class and evidence/workspace version per call attempt: success, cached evidence hit, failure/error type, denial rule, no-change result, or side-effect applied. Use existing envelope fields and TASK-04 fingerprints/generation.
  2. Block or collapse identical **denied/failed** calls sooner (e.g., same signature + same outcome + unchanged version is a no-progress repeat; return a concise structured guidance envelope rather than re-executing/prompting repeatedly). Keep at least the first failure visible to the model so it can adapt.
  3. Allow repeated read signatures again when the target/evidence version changed (e.g., after an edit or external change); rely on TASK-04 cache to serve unchanged repeats cheaply instead of re-executing.
  4. Add bounded short-cycle detection for alternating signatures that yield no state change/progress (e.g., A,B,A,B repeats with same failure/denial or unchanged evidence), terminating/redirecting with existing doom-loop/limit safeguards rather than looping to max steps.
  5. Preserve per-turn cap (6), max steps (8), doom-loop status mapping, and safeguard routing; keep all knobs configurable with conservative defaults. Do not auto-approve or silently skip a side effect.
- **Acceptance criteria:**
  - Identical repeated failing/denied calls do not execute indefinitely; repeated failure is blocked earlier than raw count 4, while the first attempt and guidance envelope remain visible.
  - Two distinct calls alternating without progress trigger stagnation stop or a corrective error envelope within a bounded number of turns; unchanged safeguards route to final/validation per existing outcome tests.
  - A read call after a file mutation is permitted (new version) and returns fresh content; an unchanged successful read still reuses cache without handler execution.
  - Existing repeated-call/doom-loop/max-step/cancel tests remain valid or are updated only for intentional threshold/outcome changes.
- **Required regression tests:**
  - Existing: `tests/test_agent_loop.py`, `tests/test_runtime.py` (`test_loop_detects_repeated_tool_calls`, max steps, cancellation, provider error), `tests/test_workflow_outcomes.py` safeguard routes.
  - New: repeated failure blocked early; repeated denial guidance; alternating cycle detection; re-read after edit permitted; unchanged read cached; per-turn cap and doom-loop routing unchanged.
- **Dependencies:** TASK-04 (versions/results); TASK-01 optional.

---

## TASK-07 — Explicit completion and blocked/needs-input outcomes

- **Priority:** 7
- **Category:** Adaptive execution / decision-loop efficiency
- **Objective:** Make "task complete" an explicit, validated decision rather than merely "no tool calls", avoid empty/truncated false completions, and stop wasting a proposal call when the loop already produced a final answer.
- **Relevant files:** `src/coding_agent/runtime/agent_loop.py`; `src/coding_agent/state.py`; `src/coding_agent/graph/edges.py`; `src/coding_agent/graph/nodes.py`; `src/coding_agent/llm.py` (finish_reason already returned); `src/coding_agent/modes.py` (prompt wording if needed); tests in `tests/test_agent_loop.py`, `tests/test_workflow_outcomes.py`, `tests/test_llm_tools.py`.
- **Current problem (F-05):** No tool calls returns `COMPLETE` with `findings=content.strip()` even if empty (`agent_loop.py:378-389`). `finish_reason` is captured but unused (`llm.py:315-329`; `agent_loop.py:346-389`). There is no blocked/needs-input outcome (`state.py:13-22`; `agent_loop.py:66-75`). Non-Build completed loops always route to `propose_solution`, spending an extra LLM call even with substantive findings; existing test encodes it (`test_workflow_outcomes.py:436-460`). Build no-change work with empty findings also pays proposal cost.
- **Proposed implementation:**
  1. Inspect the LLM reply's `finish_reason` (and content presence) on no-tool replies. Treat length/max-token truncation as incomplete (e.g., a typed limit/incomplete outcome with partial findings) rather than successful `COMPLETE`; if provider metadata is missing, use current behavior but require non-empty content for a successful answer outcome.
  2. Add explicit user-facing outcome distinctions without storing hidden reasoning: at minimum `completed_answer` (no changes, substantive answer), `completed_changes` (changes applied; validation still required), and `blocked`/`needs_input` (user input or permission needed). Use a minimal documented prefix marker in the final user-facing response (e.g., `BLOCKED: ...` / `NEEDS_INPUT: ...`) parsed and stripped before display, defaulting unknown/plain text to completed answer for backward compatibility. Do not request chain-of-thought.
  3. Update prompts so the model knows the marker contract and to provide a non-empty concise final summary.
  4. Routing: completed answer with non-empty findings goes directly to `final_report` in all modes (non-Build no longer makes an unnecessary proposal call); completed changes in Build still goes to `validate_changes`; blocked/needs-input goes to `final_report` with clear status; empty/truncated/invalid no-call outcomes do not silently succeed. Preserve safeguard stop behavior: `limit`/`doom_loop`/`cancelled` do not fall into proposal; `failed` returns final report without fallback.
  5. Update tests that intentionally expected the extra non-Build proposal call, documenting the changed contract.
- **Acceptance criteria:**
  - Empty no-tool reply does not produce successful completion; truncated (`finish_reason="length"`) reply is not treated as complete and reports partial status.
  - Non-Build loop ending with a substantive answer routes directly to `final_report` with no additional `chat` call; Build complete-with-changes still validates; Build no-change answer still final-reports.
  - Blocked/needs-input marker yields an explicit outcome/status and user-facing message; marker is stripped from displayed answer; plain text remains backward-compatible completed answer.
  - Existing no-fallback safeguard tests (`limit`/`doom_loop`/`cancelled`/`failed`) continue to pass.
- **Required regression tests:**
  - Existing: `tests/test_agent_loop.py`, `tests/test_workflow_outcomes.py` (update `test_non_write_modes_keep_completed_loop_proposal_behavior` to new contract; preserve safeguard tests), `tests/test_llm_tools.py` (`test_plain_assistant_response_is_preserved`, finish_reason propagation).
  - New: empty no-call response; length-truncated response; blocked/needs_input marker parsing/stripping; Build changes still route to validation; non-Build answer no extra proposal call; fallback behaviors unchanged.
- **Dependencies:** None.

---

## TASK-08 — Verification diagnostics back into the bounded agent loop

- **Priority:** 8
- **Category:** Adaptive execution
- **Objective:** Give the corrector the actual failure evidence and let the bounded dynamic loop perform targeted verification/correction instead of escalating every validation failure into a new proposal/edit-generation/approval cycle.
- **Relevant files:** `src/coding_agent/graph/edges.py`; `src/coding_agent/graph/builder.py`; `src/coding_agent/graph/nodes.py`; `src/coding_agent/runtime/agent_loop.py`; `src/coding_agent/verification.py`; `src/coding_agent/state.py`; tests in `tests/test_workflow_outcomes.py`, `tests/test_verification.py`, `tests/test_agent_loop.py`, `tests/test_validation_loop.py`, `tests/test_permission_engine.py`.
- **Current problem (F-02, F-04):** Validation failure with retries routes to `propose_solution` (`edges.py:118-126`), then `generate_edit_operations` and approval/apply, not the tool loop. Verification stores actual test output only in `state.test_results`, while failure errors are generic (`verification.py:238-274`); correction prompt uses `validation_errors`, `verification_steps`, and last 8,000 chars of diff but omits full test results and lint outputs (`nodes.py:1188-1211,1254-1265`). Thus correction is blind and slow, and fresh file evidence/versioning is unavailable in the classic path.
- **Proposed implementation:**
  1. Extend verification/state with bounded, structured diagnostics: failing check name, command/profile, exit code, and capped stdout/stderr/lint excerpt (e.g., first/last N chars, prefer failing lines). Treat as untrusted evidence; avoid logging secrets; never claim skipped checks passed.
  2. In Build mode when validation fails and `retry_count < max_retries`, route to `agent_loop` (add the graph edge target mapping) instead of `propose_solution`. Pass initial correction facts into the loop: validation errors, bounded diagnostics, changed/modified files, current diff excerpt, retry number, and fresh evidence from TASK-04. Initialize the loop prompt with these facts so the first model call can act without re-reading everything. Increment `retry_count` exactly once per failure entry; retain the hard retry cap. Do not auto-approve any write; loop tool calls remain permission/approval-gated.
  3. Ensure fresh snapshot handling: the correction loop reads current content (evidence store/disk), not stale pre-edit `relevant_code_snippets`; include the current diff and version metadata.
  4. Keep non-Build modes and exhausted-retry routing unchanged (proposal for non-Build diagnostic/planning response; final report on exhaustion). Preserve safeguard stop contracts.
  5. After a successful correction loop that applied changes, route back to `validate_changes`; if it made no changes and reports findings, follow TASK-07 completion routing.
- **Acceptance criteria:**
  - A failing Build validation routes to `agent_loop` with bounded failing-test/lint excerpts present in the initial loop context; no `propose_solution`/`generate_edit_operations` call occurs on that retry path.
  - Retry count increases once per failed validation; once `max_retries` is reached, routing terminates via final report and no new correction loop starts.
  - Loop writes during correction still trigger permission/approval prompts and are refused under readonly policy/modes; failed/denied calls are returned to model.
  - Corrected changes are re-validated; successful validation clears the failure flow and honors pending tasks.
  - Non-Build validation routing and existing safeguard no-fallback behavior are unchanged.
- **Required regression tests:**
  - Existing: `tests/test_workflow_outcomes.py` (routing/safeguards), `tests/test_validation_loop.py`, `tests/test_verification.py` (retry context, retry limit), `tests/test_agent_loop.py`, `tests/test_permission_engine.py`.
  - New: failing validation routes to loop with diagnostics stubbed; no proposal calls; retry cap; fresh content after edit; permission/approval enforced during correction; non-Build retry still proposal; successful correction re-validates.
- **Dependencies:** TASK-04 (fresh evidence), TASK-05 (bounded diagnostics/compaction). TASK-09 supplies richer diagnostics; either task can land first with generic diagnostics and integrate.

---

## TASK-09 — Profile-aware, targeted, diagnostic verification

- **Priority:** 9
- **Category:** Intelligent verification
- **Objective:** Make deterministic verification use detected project commands and changed-file scope safely, produce actionable diagnostics, and support non-Python projects without compromising the "never claim unrun checks passed" contract.
- **Relevant files:** `src/coding_agent/verification.py`; `src/coding_agent/tools/terminal.py`; `src/coding_agent/context/project.py`; `src/coding_agent/graph/nodes.py`; `src/coding_agent/state.py`; tests in `tests/test_verification.py`, `tests/test_context_engineering.py`, `tests/test_agent_loop.py` (if verification facts change).
- **Current problem (F-10):** `_test_files` only finds `test_*.py`/`*_test.py` recursively without skip dirs/cap (`verification.py:229-235`); `terminal.run_tests` only runs pytest/unittest (`terminal.py:51-68`); direct execution and lint only handle Python (`verification.py:277-407`). `project.py` detects Python/Node test/build commands (`context/project.py:323-...`; tested in `tests/test_context_engineering.py:33-100`), but verification ignores `state.test_commands`/profile commands and always runs full test suites/all configured linters on every retry. Failure output is not included in structured report diagnostics (sent to `test_results` only as raw string).
- **Proposed implementation:**
  1. Build a verification plan from recognized project profile commands/runners (Python pytest/unittest and recognized package-manager test commands), constrained to safe, allowlisted commands generated from project manifests/profile; treat repository config as untrusted input. Never run arbitrary shell text from config or install dependencies in verification. If a command is not recognized/safe or runner is unavailable, record skipped/failed and never pass.
  2. Prefer targeted checks where safe and practical: when test files exist for changed Python files, run affected tests or scoped node ids first with full-suite fallback; cap recursive discovery, skip standard heavy/hidden directories, and record scope. If no suite applies, retain direct execution for modified Python files and record unavailable/non-applicable checks honestly.
  3. Extend structured `VerificationReport` diagnostics with bounded stdout/stderr/lint excerpts, command/runner identity, exit code, and failing-test hints (cap per stream and total) for TASK-08 correction context and final report; avoid dumping unbounded raw output. Treat diagnostics as untrusted; avoid including secrets where existing redaction is available.
  4. Add language-aware safe checks where existing functions support them (e.g., `check_source_syntax`/`validate_syntax` for supported non-Python sources); do not add new frameworks or install tools. Keep configured-linter-only rule for Python and equivalent explicit config for other languages if already supported; otherwise record skipped.
  5. Preserve verification order/fatal semantics (inspection/diff/syntax -> tests/direct execution -> lint -> aggregate errors), timeout handling, retry handling, and honest statuses.
- **Acceptance criteria:**
  - Python projects run existing pytest/unittest behavior; test failure report includes bounded diagnostic excerpt (failing test/command) in addition to generic status; no output > configured caps.
  - A recognized Node/npm project with detected test command runs the safe generated test command when available; unavailable runner is skipped/failed, never passed. Unrecognized/unsafe configured commands are not executed by verification.
  - Project discovery scan for tests is bounded/skips standard generated/churn dirs; targeted selection runs relevant tests when determinable and falls back full suite otherwise; direct execution only for Python files where applicable.
  - No test claims pass unless executed and successful; missing test/lint remains skipped/failed; verification result fields remain compatible with final report; no new framework/tool introduced.
- **Required regression tests:**
  - Existing: `tests/test_verification.py` (syntax fatal, passing/failing tests, no tests, unavailable runner, linter config/missing, diff bytes, retry limit/context, report wording), `tests/test_context_engineering.py` (profile command detection).
  - New: bounded failure diagnostics; Node/recognized runner path with stubbed terminal; unsafe/unrecognized command not executed; skipped/unavailable never passed; targeted test selection with fallback; scan bounds; timeout output handling.
- **Dependencies:** TASK-08 for consuming diagnostic output (can be developed independently; integration acceptance with TASK-08).

---

## TASK-10 — Segmented ordered read-only parallel execution

- **Priority:** 10
- **Category:** Decision-loop efficiency / tool execution
- **Objective:** Preserve parallelism for independent read-only calls even when a turn also contains writes, commands, denials, or approvals, without weakening ordering or safety.
- **Relevant files:** `src/coding_agent/runtime/tool_executor.py`; `src/coding_agent/runtime/agent_loop.py`; tests in `tests/test_runtime.py`, `tests/test_permission_engine.py`, `tests/test_git_ops.py`.
- **Current problem (F-11):** `_parallelizable` requires every call in a batch to be read-only, schema-valid, and permission-`ALLOW`; if any call is write/ASK/deny/invalid, the entire batch runs sequentially (`tool_executor.py:748-773,776-823`). Mixed turns lose read parallelism; when parallel, up to 4 workers are used.
- **Proposed implementation:**
  1. Replace all-or-nothing check with batch segmentation: scan calls in original order and group consecutive calls that are safe, schema-valid, read-only registry tools whose permission decision is `ALLOW` (using a pre-evaluation pass that does not consume approvals) into parallel segments; non-read-only/ASK/denied/invalid calls are single sequential barriers executed in original order.
  2. Execute each read-only segment with `ThreadPoolExecutor(max_workers=min(4, segment_len))` while preserving result order; wait for the segment before any subsequent side-effecting/ASK call so reads never observe partial side effects from a later call; keep original per-call envelope order for messages.
  3. Do not call approval prompts or execute writes in parallel; keep permission/mode/git gate evaluation per call and unchanged. Ensure TASK-04 evidence store operations are thread-safe/locked, and event emission remains safe for parallel reads (existing parallel path already handles this; verify no shared mutable state races in session recording).
  4. Keep 4-worker bound/configurable; no new dependencies.
- **Acceptance criteria:**
  - A mixed batch `[read, read, write, read, read]` runs the first two reads in parallel, the write sequentially, then the last two reads in parallel after the write completes, with results in original order.
  - ASK/denied/invalid calls never parallelize and prompt/record exactly once per call; a write is never executed concurrently with any other call.
  - All-read-only batch behavior and result envelopes remain compatible with existing tests.
  - Concurrent read calls do not corrupt evidence cache/session lists; tests use deterministic barriers/fake handlers, not timing assumptions.
- **Required regression tests:**
  - Existing: `tests/test_runtime.py` (`test_multiple_read_calls_execute_in_parallel_path`, permission/write loop tests), `tests/test_permission_engine.py` (approval prompt/count), `tests/test_git_ops.py` if git inspection gate touched.
  - New: mixed-batch segmentation/order; parallel reads around side-effect barrier; ASK/denied/invalid sequential; concurrency thread-safety with evidence store; max worker bound.
- **Dependencies:** TASK-04 (thread-safe cache/version invalidation). Works best after TASK-03 tool surface.

---

## TASK-11 — Approval display metadata normalization and documentation/config alignment

- **Priority:** 11
- **Category:** Trust/display cleanup and drift
- **Objective:** Remove model-controlled approval-stage display mismatch and make README/config comments describe actual behavior.
- **Relevant files:** `src/coding_agent/graph/nodes.py`; `src/coding_agent/graph/edges.py` (docs cross-check); `src/coding_agent/permissions/approval.py`; `src/coding_agent/config.py`; `README.md`; tests in `tests/test_permission_engine.py`, `tests/test_delete_path.py`, `tests/test_agent_modes.py`.
- **Current problem (F-12, F-13):** Classic approval uses LLM-supplied `approval_stage` and `approval_reason` as stage/display metadata (`nodes.py:1369-1372,1465-1484`), overriding to `delete_project` only for project roots (`nodes.py:1458-1461`). Permission classification remains registry-driven and deletion confirmation still checks preview directory/root flags (`approval.py:87-102,128-150`), so no bypass was found, but labels/reasons are untrusted. README line 30 says Tavily research optional; lines 31 and 657-663 say safeguard/malformed loops fall back to classic proposal; `config.py:118` calls the loop read-only, all contrary to code/tests.
- **Proposed implementation:**
  1. In `request_approval`, derive the display/confirmation stage from the registry `ToolSpec.operation`/registry mapping and deletion preview, not from the model's `approval_stage`. Validate/ignore unknown/conflicting model stage values; keep backward compatibility by mapping operations (`CREATE_FILE`→`create_file`, `REPLACE_TEXT`→`edit_file`, etc.). Ensure `DELETE_PATH`/folders/root derive from preview (root→`delete_project`, directory→`delete_folder`, file→`delete_file`).
  2. Do not present raw model `approval_reason` as verified justification; omit it from prompts or keep it clearly labeled as untrusted model note with strict length/content bounds (prefer deriving reason from registry description/permission engine, as runtime loop does). Ensure displayed tool, path, operation, diff/preview, permission reason come from runtime facts.
  3. Reconcile documentation/config comments with final decisions from TASK-02/TASK-03/TASK-07/TASK-08: README lines 30-31 and 657-663, flow diagram/claims, and `config.py:118`; describe actual no-fallback safeguard routing, optional research behavior, and loop tool capabilities accurately.
- **Acceptance criteria:**
  - An operation with a forged/incorrect LLM `approval_stage` displays and prompts using the stage derived from the operation/preview; deletion confirmation strength remains preview-based (root requires typed `DELETE <project>`, directory requires `DELETE`, file yes/no); text-edit op cannot force project-delete confirmation or vice versa.
  - Approval prompt no longer relies on unverified model rationale as trusted reason; registry/permission facts remain visible; existing approval fields still shown.
  - README/config claims match tested behavior (optional research, no safeguard fallback, Build writes/commands); docs review passes.
- **Required regression tests:**
  - Existing: `tests/test_permission_engine.py` (prompt/shows approval fields, deletion confirms, request approval), `tests/test_delete_path.py`, `tests/test_workflow_outcomes.py` (no-fallback routing), `tests/test_agent_modes.py` (mode routing).
  - New: forged/incorrect model `approval_stage` normalized per operation/preview; folder/root/file deletion stage and confirmation preserved; approval prompt does not trust model reason; docs check/comment alignment is manually reviewed (no test for README wording unless existing docs tests exist).
- **Dependencies:** TASK-02 (research behavior), TASK-03 (tool surface docs), TASK-07 (completion/routing docs). Can start with stage normalization independently once TASK-02/07 contracts are settled.

---

## Suggested Execution Order and Verification Gate

1. **First:** TASK-01 (safe prompt de-duplication and evidence handoff) — immediate efficiency win, low blast radius.
2. Then TASK-03 and TASK-02 in parallel (tool surface and research routing), then TASK-04 (evidence store) as the foundation for TASK-05/06/08/10.
3. Then TASK-07 (completion contract), TASK-08/TASK-09 (adaptive correction and verification diagnostics), and TASK-10 (ordered read-only parallelism).
4. Finish with TASK-11 (display cleanup and documentation alignment).

Every task should land with its listed regression tests green and a final review that the security invariants in the Ground Rules remain unchanged. No task in this plan is started in Phase 1.
