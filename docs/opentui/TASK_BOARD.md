# OpenTUI Migration Task Board

Status values: `TODO`, `IN_PROGRESS`, `BLOCKED`, `DONE`.

TASK-001 was started under the initial-session authorization in
`UI_UPGRADE.md` section 17. No other task may start without explicit user
instruction.

| Task ID | Task | Phase | Depends on | Status |
|---|---|---|---|---|
| TASK-001 | Audit UI coupling, architecture, and runtime baseline | A | none | DONE |
| TASK-002 | Establish supported OpenTUI runtime toolchain and renderer smoke test | A | TASK-001 | DONE |
| TASK-003 | Harden JSONL protocol schema, validation, correlation IDs, and framing tests | B | TASK-001 | DONE |
| TASK-004 | Add Python presentation interface and legacy Rich adapter | B | TASK-001 | DONE |
| TASK-005 | Route graph rendering and visible streaming display through presentation | B | TASK-004 | DONE |
| TASK-006 | Route interactive input, approvals, and confirmations through a request broker | B | TASK-004, TASK-005 | DONE |
| TASK-007 | Extract slash command execution service preserving existing commands | B | TASK-005, TASK-006 | DONE |
| TASK-008 | Emit tool lifecycle and agent status events at runtime boundaries | B | TASK-004 | DONE |
| TASK-009 | Extract session operations service shared by CLI and backend bridge | B | TASK-001 | DONE |
| TASK-010 | Implement Python JSONL bridge transport and request correlation | C | TASK-003, TASK-004, TASK-006 | DONE |
| TASK-011 | Integrate backend bridge with LangGraph runtime and slash commands | C | TASK-005, TASK-007, TASK-008, TASK-009, TASK-010 | DONE |
| TASK-012 | Add visible assistant streaming through LLM client, presentation, and bridge | C | TASK-005, TASK-011 | DONE |
| TASK-013 | Add cancellation and clean shutdown to backend bridge | C | TASK-011 | DONE |
| TASK-014 | Expose session operations through backend bridge | C | TASK-009, TASK-011 | DONE |
| TASK-015 | Add deterministic fake-LLM backend bridge integration tests | C | TASK-011, TASK-012, TASK-013, TASK-014 | DONE |
| TASK-016 | Implement frontend transport client with JSONL framing and process lifecycle | D | TASK-003 | DONE |
| TASK-017 | Expand frontend state and reducer for full agent lifecycle | D | TASK-003 | DONE |
| TASK-018 | Implement frontend theme system and remove hardcoded colors | D | TASK-017 | DONE |
| TASK-019 | Build responsive OpenTUI application shell, header, and welcome screen | D | TASK-002, TASK-017, TASK-018 | DONE |
| TASK-020 | Build conversation view and message components | E | TASK-017, TASK-019 | DONE |
| TASK-021 | Build message composer and keyboard interactions | E | TASK-017, TASK-019 | DONE |
| TASK-022 | Build tool activity, status bar, loading, and error components | E | TASK-008, TASK-017, TASK-019 | DONE |
| TASK-023 | Build approval interface with correlated decisions and typed deletion confirmation | E | TASK-017, TASK-019 | DONE |
| TASK-024 | Build session and slash-command UI surfaces | E | TASK-017, TASK-019, TASK-021 | DONE |
| TASK-025 | Harden scrolling, resizing, and narrow-terminal behavior | E | TASK-020, TASK-021, TASK-022, TASK-023 | DONE |
| TASK-026 | Wire frontend application to backend transport and remove static shell data | E | TASK-016, TASK-017, TASK-020, TASK-021, TASK-022, TASK-023, TASK-024, TASK-025 | DONE |
| TASK-027 | Add frontend component and interaction test suite | F | TASK-019, TASK-020, TASK-021, TASK-022, TASK-023, TASK-024, TASK-025, TASK-026 | DONE |
| TASK-028 | Bundle OpenTUI runtime and update packaging/installer for Windows | F | TASK-002, TASK-026 | DONE |
| TASK-029 | Perform Windows Terminal end-to-end validation of installed distribution | F | TASK-015, TASK-026, TASK-027, TASK-028 | DONE |
| TASK-030 | Switch default `hashcode` interactive entrypoint to OpenTUI | F | TASK-029 | DONE |
| TASK-031 | Verify OpenTUI renderer smoke test on genuine Windows ARM64 CI runner | F | TASK-002, TASK-026, TASK-027 | DONE |

Historical status notes below describe earlier checkpoints and are superseded
by the dated completion/transition records that follow. Current canonical
status: TASK-028 DONE; TASK-029 DONE; TASK-030 DONE; TASK-031 DONE.

2026-12-28 update: Bug A (`command_result.exit` -> idempotent shutdown lifecycle
that shuts down the backend before destroying/awaiting the renderer) and Bug B
(graceful transport shutdown with correlated `shutdown_ack`, child-exit wait,
bounded fallback kill, and cleanup) are implemented in `ui/` and mirrored to
the packaged `src/coding_agent/opentui_ui` snapshot. The blocking interactive
stdin read issue in `JsonlReader.read_stream()` was fixed and regression-tested.
Actual verification: frontend typecheck PASS; Vitest 21 files/153 tests PASS;
Bun renderer/smokes PASS; targeted Python 146 tests PASS; packaging/downloader
15 tests PASS; full Python suite 707 tests PASS (2 skipped); wheel rebuilt and
reinstalled; source and installed-wheel probes completed `/exit` with
correlated `shutdown_ack`, backend exit 0, one renderer teardown, and cleared
handles. At that checkpoint TASK-028 awaited manual Windows Terminal evidence;
the later dated completion record below supersedes that status.

2026-12-29: TASK-028 is DONE. The user performed manual `/exit` verification in a genuine Windows PowerShell / Windows Terminal session; screenshots show the running composer with `/exit` entered and the restored `PS D:\HashCode>` prompt after the UI closed. Child-process cleanup, correlated `shutdown_ack`, graceful backend termination, and exact `$LASTEXITCODE` are not claimed from screenshots alone (automated lifecycle probes verified ack/exit 0/cleanup separately). At this checkpoint Windows ARM64 remained unverified and TASK-031 was TODO; the later TASK-031 completion entry supersedes this status.

2026-12-29: TASK-029 started (IN_PROGRESS) after TASK-028 completion. Initial focus is the deterministic installed-distribution E2E fixture and harness; dynamic Windows Terminal interaction evidence is still required and must not be inferred from automated tests alone.

2026-12-29 update: `tests/test_installed_backend_e2e.py` now exercises the
actual installed LangGraph backend with a deterministic fake LLM from the
external wheel venv and external project directory. One test passed: package
origin verified, run and operation approvals completed, `create_file` executed
with expected contents, `/undo` confirmed and rolled the change back, final
report received, correlated `shutdown_ack` received, backend returned 0. This
is backend-only harness evidence. Session list/delete handlers are now present;
new/resume restart the backend with CLI session arguments, with transport tests
for those restart flows. Backend/bridge/session tests passed (86); Bun typecheck
and transport tests passed (11). TASK-014 is still inconsistent (DONE on board,
TODO in its specification). The user later reported the corrected installed
Windows Terminal flow passed, including the formerly stuck create-file request
and session creation/deletion. Exact terminal version, final transcript,
`$LASTEXITCODE`, and process inventory were not supplied; no such details are
claimed. TASK-029 is complete and TASK-030 is now active.

2026-12-29 TASK-030 started after the user reported TASK-029's corrected
interactive flow passed. First implementation increment routes no-command
`hashcode` launches through the packaged OpenTUI launcher, forwards session
flags to the backend, and preserves CLI commands. Focused CLI/backend/packaging
tests passed (96); frontend typecheck passed and Vitest passed (21 files, 155
tests). A fresh wheel and dependencies installed offline; version/help and
installed dispatch probes passed outside the checkout. Full Python suite ran
723 tests with 2 skipped and one setup error because the isolated uv tool
install could not access PyPI (`black`, WinError 10013). Remaining gate:
genuine Windows Terminal run through installed `hashcode` with no arguments,
including a fake-LLM turn and clean exit.

2026-12-29: The user deferred TASK-030's final default-CLI Windows Terminal
check. TASK-030 is BLOCKED and not marked DONE. TASK-031 was active because its
dependencies TASK-002, TASK-026, and TASK-027 are DONE. Added a native ARM64
renderer-smoke workflow using `windows-11-vs2026-arm`; at this checkpoint its
genuine hosted run was still required. The later TASK-031 completion entry
records that run.

2026-12-29: TASK-031 native Windows ARM64 renderer smoke passed in GitHub
Actions run `52553155035`, job `162600501193`, on commit
`401cbf3cddbdc437d60d74f5b8b82e586b0686c8` (`main`). The workflow's native
architecture, pinned Bun ARM64 checksum/version, frozen install, smoke PASS,
and artifact upload gates all succeeded. TASK-031 is DONE; full interactive
Windows ARM64 E2E is outside this task's renderer smoke acceptance criteria.

2026-12-29: The user reports completing TASK-030's installed default
`hashcode.exe` Windows Terminal flow with a deterministic fake response and
`/exit`, and explicitly requested closure. TASK-030 is marked DONE. The prior
full Python suite had one PyPI-dependent setup error (WinError 10013), and the
exact process inventory and `$LASTEXITCODE` were not supplied; these limits are
recorded in `tasks/TASK-030.md`.
