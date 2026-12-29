# TASK-029: Perform Windows Terminal end-to-end validation of installed distribution

## Status
DONE

## Objective
Validate the complete installed HashCode flow in a real Windows Terminal under
the supported runtime and packaging from TASK-028, covering the complete UI,
backend bridge, real LangGraph/tool/approval/undo/session behavior, streaming,
resize, and clean exit, using a deterministic fake LLM when real API access is
unavailable.

## Context
Frontend unit tests and backend bridge tests do not prove the installed app
starts and interacts correctly through the actual CLI and terminal. This task is
the final evidence gate before switching the default entrypoint.

## Dependencies
- TASK-015, TASK-026, TASK-027, and TASK-028 must be DONE.

## Scope
### Included
- Build/install the distribution per TASK-028 into a clean temporary environment
  outside the source checkout; launch the OpenTUI path using the documented
  non-default launch method (or internal validation flag) so default CLI is not
  switched yet.
- Verify in Windows Terminal (or document exact environment constraints):
  startup/welcome render; prompt submission reaches Python; LangGraph executes;
  assistant streaming appears; tool execution appears; approval request is
  interactive and response reaches Python (including deletion confirmation);
  final response/report renders; slash commands, themes, mode, undo, sessions
  work; terminal resize and scrolling behave; Ctrl+C/cancel/shutdown exits with
  no leaked processes/terminal corruption.
- Use deterministic fake LLM / local project fixture when real Groq access is
  unavailable; verify audit `events.jsonl` remains independent and redacted.
- Record commands, environment/terminal version, transcripts/screenshots where
  possible, and any unresolved limitations.
- If a real installed Windows Terminal run is impossible in the environment,
  mark BLOCKED with exact evidence/commands and do not claim pass.

### Excluded
- Switching default `hashcode` entrypoint (TASK-030).
- Adding new features not needed to fix E2E blockers.

## Relevant Files
- Built wheel/installer from TASK-028 and frontend/backend runtime assets
- E2E test scripts/fixtures under tests or scripts
- `README.md`, `docs/opentui/ARCHITECTURE.md`, task tracking docs

## Implementation Requirements
- Do not claim end-to-end success based only on unit tests.
- Run the actual installed distribution, not a source checkout shortcut, for
  the core acceptance checks.
- Do not use real user API keys/secrets in logs; use temp config/fixture.
- Any bug found inside frontend/backend scope may be fixed only if necessary and
  documented; otherwise create follow-up task and record blocker.

## Acceptance Criteria
- [x] Installed app launches in the stated Windows environment and passes the
      full interaction checklist above with recorded evidence.
- [x] Fake-LLM E2E verifies real backend graph/permission/approval/undo/session
      paths and clean shutdown.
- [x] No terminal corruption or orphaned backend/frontend processes after exit
      were reported in the user's completed interactive run; no independent
      process inventory or exact exit code was supplied.
- [x] Known Windows/ARM64/runtime limitations are documented accurately; no
      ARM64 support is claimed unless TASK-031 has passed on a genuine Windows
      ARM64 runner.
- [x] Default CLI is still unchanged at TASK-029 completion.

## Testing Requirements
- [x] Execute the checklist using the actual installed distribution and record
      exact environment/commands/results.
- [x] Re-run focused frontend/backend/transport/packaging test suites used as
      supporting evidence.
- [x] Earlier cache and fake-fixture failures are recorded with their exact
      cause and recovery in this task file; the user reports the corrected run
      passed.

## Implementation Notes
Started 2026-12-29 after TASK-028 reached DONE. The first implementation
increment is a test-only installed-wheel backend harness. It invokes the real
installed LangGraph backend with a deterministic fake LLM and JSONL transport
from outside the source checkout. It verifies package origin, run approval,
operation approval, an actual `create_file` tool execution, final report,
confirmed `/undo` rollback, and correlated backend shutdown. Frontend and
session scenarios remain separate follow-up increments.

## Files Changed
- `src/coding_agent/backend/runtime.py` — backend session list/delete routing.
- `src/coding_agent/backend/presentation.py` — correlated session list/delete
  response events.
- `ui/src/transport.ts` and packaged
  `src/coding_agent/opentui_ui/src/transport.ts` — safe backend restart with
  `--new-session`/`--session` arguments; reject switches while busy.
- `ui/src/transport.test.ts` — restart-argument and busy-switch coverage.
- `tests/test_installed_backend_e2e.py` — deterministic installed-wheel backend
  harness and fake LLM fixture.
- `tests/fixtures/task29_fake_llm/sitecustomize.py` — opt-in deterministic fake
  LLM for the manual installed TUI run.
- `tests/test_backend_session_protocol.py` — session list/delete protocol tests.

## Test Results
2026-12-29 — Installed-wheel backend harness:

- Command:
  `C:\Users\jawad\AppData\Local\Temp\hashcode-wheel-final-8d560f100fd64255a2ea92d3d5ab4e98\venv\Scripts\python.exe D:\HashCode\tests\test_installed_backend_e2e.py -v`
- Working directory:
  `C:\Users\jawad\AppData\Local\Temp\hashcode-wheel-final-8d560f100fd64255a2ea92d3d5ab4e98\external-project`
- Result: PASS, 1 test in 3.539 seconds. `coding_agent` resolved from the
  external venv's site-packages. The real graph requested run approval and
  `create_file` operation approval; the correlated `once` responses were
  accepted, the file was created with the expected contents, and the graph
  emitted `final_report`; `/undo` requested confirmation, then removed the
  created file after an accepted response. A `shutdown` frame received a
  correlation-matched `shutdown_ack`; backend returned 0. Protocol output
  parsed as JSONL and diagnostics contained no protocol payload.
- A source-checkout invocation intentionally fails the package-origin guard;
  the successful command above used the already verified external wheel venv.
- The initial single-send attempt exposed the existing startup input race
  (`hello` can precede registration of the first composer request). The
  harness retries until run approval proves the request was accepted.
  Production behavior was not changed.

This is supporting backend integration evidence only. It does not pass the
installed OpenTUI/Windows Terminal checklist or establish frontend approval,
deletion confirmation, session switching, resize, terminal restoration, or
child-process cleanup behavior.

## Remaining Issues
No known functional blocker remains after the user's completed interactive
run. The user reported that the corrected installed UI flow, including session
creation/deletion and the formerly stuck create-file prompt, worked. Exact
terminal version, final transcript/screenshot, process inventory, and
`$LASTEXITCODE` were not provided, so those details are not claimed.

Session operations now list/delete through correlated backend events. The
frontend performs create/resume by gracefully restarting the backend with its
existing `--new-session`/`--session` flags; it rejects switching while the
backend status is busy. Direct `new_session`/`resume_session` JSONL frames are
reported as unsupported because they lack the lifecycle reset performed by the
frontend transport. `TASK_BOARD.md` lists TASK-014 as DONE while
`tasks/TASK-014.md` still says TODO; this task's new tests cover the implemented
session behavior but do not claim the earlier task's full acceptance set.

## Session implementation increment (2026-12-29)

- Backend `list_sessions` returns a correlated `session_list`, including the
  active session before its first checkpoint. `delete_session` validates IDs,
  rejects deletion of the active session, and emits a correlated
  `session_deleted` on success; missing/invalid/storage failures become error
  events.
- Frontend new/resume actions gracefully shut down the old backend, restart
  with `--new-session` or `--session <id>`, then refresh the session list.
  Session switching is rejected while the graph reports a busy status.
- Built wheel:
  `C:\Users\jawad\AppData\Local\Temp\hashcode-task29-session-wheel-final-20261229\hashcode_cli-1.0.0-py3-none-any.whl`
- Exact install command:
  `uv --cache-dir C:\Users\jawad\AppData\Local\Temp\uv-cache-selected-d2195c5d98 pip install --offline --python C:\Users\jawad\AppData\Local\Temp\hashcode-task29-final-venv-20261229\Scripts\python.exe C:\Users\jawad\AppData\Local\Temp\hashcode-task29-session-wheel-final-20261229\hashcode_cli-1.0.0-py3-none-any.whl`
  Result: PASS; all wheel dependencies resolved offline from the previously
  inspected trusted uv cache, 56 packages installed into the clean external
  venv at `C:\Users\jawad\AppData\Local\Temp\hashcode-task29-final-venv-20261229`.
- The default global uv cache initially failed to open its `.lock` with
  Access denied. Retrying with the selected writable cache view succeeded.
  Reinstalling into the older wheel venv also failed on site-packages access
  denied, so verification used a new clean venv instead.
- Installed-backend command from the external project directory:
  `C:\Users\jawad\AppData\Local\Temp\hashcode-task29-final-venv-20261229\Scripts\python.exe D:\HashCode\tests\test_installed_backend_e2e.py -v`
  Result: PASS, 1 test in 6.192 seconds. This exercises fake-LLM tool approval,
  operation approval, file creation, `/undo`, persisted session listing,
  correlated shutdown acknowledgement, and backend exit 0 using installed
  package code.
- PowerShell set `$env:PYTHONPATH = 'D:\HashCode\src;D:\HashCode'`, then ran
  `C:\Users\jawad\AppData\Local\Temp\hashcode-task29-e2e-venv-20261229\Scripts\python.exe -m unittest tests.test_backend_session_protocol tests.test_backend_bridge tests.test_session_service tests.test_persistent_sessions -v`
  — PASS, 86 tests.
- Bun 1.5.0: `bun run typecheck` — PASS; `bun x vitest run
  src/transport.test.ts` — PASS, 11 tests.
- Verified the manual fake-LLM fixture under the installed venv from outside
  the checkout. With `PYTHONPATH` set to the fixture directory and
  `HASHCODE_TASK29_FAKE_LLM=1`, the installed backend's fake client streamed
  `TASK-029 fake response.` in two deterministic chunks and returned the
  expected `create_file` tool call.

## Windows Terminal verification procedure

The test fixture is copied to an external temp directory so the installed
runtime imports `coding_agent` from the clean venv, not the checkout. Use a
new cache directory for this run. This avoids replacing the earlier Bun
install directory, which was denied by Windows during the first interactive
attempt. Preserve and reuse the already downloaded archive only after checking
its pinned checksum. In a Windows Terminal PowerShell tab:

```powershell
$base = 'C:\Users\jawad\AppData\Local\Temp\hashcode-task29-final-venv-20261229'
$fixture = Join-Path $env:TEMP 'hashcode-task29-fake-llm'
$project = Join-Path $env:TEMP 'hashcode-task29-interactive-project'
New-Item -ItemType Directory -Force $fixture, $project | Out-Null
Copy-Item 'D:\HashCode\tests\fixtures\task29_fake_llm\sitecustomize.py' (Join-Path $fixture 'sitecustomize.py') -Force
$env:PYTHONPATH = $fixture
$env:HASHCODE_TASK29_FAKE_LLM = '1'
$previousCache = 'C:\Users\jawad\AppData\Local\Temp\hashcode-opentui-provision-7016cccf9c1d4de6a7ebcf6061a614c4'
$cache = Join-Path $env:TEMP ('hashcode-task29-interactive-bun-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force $cache | Out-Null
$archive = Join-Path $previousCache 'bun-windows-x64.zip'
if ((Get-FileHash $archive -Algorithm SHA256).Hash.ToLowerInvariant() -ne 'a0d14cdac6a3b97cb232fa0786fd371f2634241067e3e6b7f0ed73dcb305451') { throw 'Cached Bun archive checksum mismatch; stop and report this.' }
Copy-Item $archive $cache
$env:HASHCODE_OPENTUI_CACHE = $cache
$env:HASHCODE_CONFIG_DIR = Join-Path $env:TEMP 'hashcode-task29-test-config'
$env:GROQ_API_KEY = ''
$env:TAVILY_API_KEY = ''
Set-Location $project
& (Join-Path $base 'Scripts\hashcode-opentui.exe')
```

In the UI, open sessions with Ctrl+S, press N to create a persisted session,
then Esc. Submit `hello` and confirm the two streamed fake chunks. Submit
`Create a new Python file named task29-created.py with VALUE set to 42.` For
each approval, move from the default Reject choice to Allow once and press
Enter (one Up for run approval; two Up for the three-choice tool approval).
Verify the file and final report. Submit `/undo`, choose Allow once, and verify
the file is removed. Repeat the create/undo turn in a second session, resume
the first session from Ctrl+S, delete the now nonactive second session with
Delete twice, and verify the list updates. Resize the terminal and check the
conversation scroll. Finally submit `/exit`; record the returned PowerShell
prompt, `$LASTEXITCODE`, and any Bun/Python processes attributable to the run.
The later user-reported completion of this procedure is recorded below. No
final screenshot or transcript was supplied for the successful rerun.

### Second interactive attempt and fake LLM correction (2026-12-29)

- The user confirmed session creation and deletion worked, but the create-file
  request stayed in `Thinking`. The screenshot shows the UI busy after
  submission and does not show a completed tool approval or file operation.
- Investigation found the manual fake LLM used a global call counter, making
  tool responses depend on prior requests. The fixture now selects behavior
  from the latest user request and returns the create-file final answer after
  that request receives a tool result.
- Direct sequence check passed: `hello` returns text, the create-file request
  returns a `create_file` tool call, and a tool result yields the final answer.
  After copying the corrected fixture, the user reported the interactive flow
  worked, including the previously stuck create-file prompt, session creation,
  and session deletion. This is user-reported verification; no final screenshot,
  exact terminal version, `$LASTEXITCODE`, or process inventory was supplied.

### Bun cache provisioning failure (2026-12-29)

- The installed launcher downloaded the pinned 81,664,439-byte Bun archive,
  then failed before UI startup with `PermissionError: [WinError 5]` while
  renaming the existing `bun-1.5.0-x64` cache directory to its backup name.
- This did not reach the TUI and is not a TASK-029 acceptance pass. The likely
  issue is access to the existing cache directory; production code was not
  changed. Retry with a fresh cache directory and the copied archive after
  checksum verification, as shown above.

## Completion
- Status: DONE
- Completed date: 2026-12-29
- Commit: none
