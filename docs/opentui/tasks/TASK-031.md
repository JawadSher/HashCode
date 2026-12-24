# TASK-031: Verify OpenTUI renderer smoke test on genuine Windows ARM64 CI runner

## Status
TODO

## Objective
Add and execute CI verification that provisions the pinned Bun runtime and runs
the OpenTUI renderer smoke test on a genuine native Windows ARM64 runner, with
recorded evidence, before any Windows ARM64 renderer support is claimed.

## Context
TASK-002 verified the renderer smoke test on Windows x64 only. The bootstrap
script defines a SHA256-pinned ARM64 Bun asset and Bun 1.5.0 meets the current
OpenTUI guidance for ARM64, but ARM64 execution has never been observed on this
x64 host and cannot be observed here without ARM64 hardware or a genuine ARM64
CI runner. `UI_UPGRADE.md` section 14 requires documenting uncertainty rather
than claiming ARM64 support. This task exists so the verification is tracked
separately from x64 packaging and Windows Terminal validation.

## Dependencies
- TASK-002 (supported runtime toolchain and renderer smoke test) must be DONE.
- TASK-026 and TASK-027 must be DONE so the verification covers the final
  frontend rather than only the initial static shell.

## Scope
### Included
- Add a CI workflow/configuration for a genuine native Windows ARM64 runner
  (hosted Windows ARM64 image if available, or a documented self-hosted
  Windows ARM64 runner; verify the actual runner label/image at implementation
  time rather than guessing).
- In the CI job, verify the runner is native ARM64 (not x64 emulation) using
  OS architecture/process architecture checks.
- Run `ui/scripts/ensure-bun.ps1` on ARM64, verify Bun version `1.5.0` and that
  the ARM64 asset/checksum path was used, install frontend dependencies
  reproducibly from the repository lockfile as appropriate, and run
  `cd ui; bun run smoke`.
- Require the smoke check to render the expected frame and exit 0; retain logs
  or artifacts containing architecture, Bun version, and smoke output.
- Update runtime documentation and task files with the exact run evidence. Only
  after a genuine ARM64 pass may documentation claim ARM64 renderer support.
- If the workflow fails on ARM64, fix in-scope CI/bootstrap/smoke issues and
  rerun. If no genuine ARM64 runner can be obtained, mark this task BLOCKED with
  exact attempted commands/evidence and keep ARM64 documented as unverified.

### Excluded
- Installing/bundling runtime/frontend assets into the Python wheel or
  installer (TASK-028).
- Windows Terminal installed-distribution E2E validation (TASK-029).
- Switching the default `hashcode` entrypoint (TASK-030).
- Weakening smoke assertions, skipping the smoke test, or treating an x64
  emulated run or static inspection as ARM64 verification.
- Full ARM64 interactive E2E beyond the renderer smoke gate unless separately
  authorized.

## Relevant Files
- `ui/scripts/ensure-bun.ps1`
- `ui/scripts/smoke-renderer.tsx`
- `ui/package.json`, `ui/package-lock.json` (or actual lockfile)
- New CI workflow under `.github/workflows/`
- `docs/opentui/ARCHITECTURE.md`, `docs/opentui/AUDIT.md`
- `docs/opentui/tasks/TASK-028.md`, `TASK-029.md`, `TASK-030.md`, `TASK-031.md`
- `docs/opentui/TASK_BOARD.md`, `CURRENT_TASK.md`, `PROGRESS_LOG.md`

## Implementation Requirements
- Use a genuine native Windows ARM64 runner; record runner image/label, OS
  architecture, process architecture, and workflow run ID/URL.
- Do not rely on a globally installed Bun; use the pinned SHA256-verified
  bootstrap path.
- Keep x64 development/test workflow and existing Node 20 typecheck/Vitest
  behavior intact.
- Do not add secrets or unsafe remote execution; use repository-pinned actions
  or appropriately minimal standard CI steps.
- If official hosted ARM64 runners are unavailable for this repository, document
  the exact blocker and the minimal self-hosted runner requirement; do not claim
  a pass without a recorded genuine ARM64 run.
- Do not change TASK-028/029/030 scope or claim ARM64 support outside evidence
  from this task.

## Acceptance Criteria
- [ ] A CI workflow/configuration for genuine native Windows ARM64 verification
      exists and is documented.
- [ ] A recorded run on a genuine Windows ARM64 runner shows OS/process
      architecture as ARM64, Bun `1.5.0` provisioned through the pinned ARM64
      asset path, and `cd ui; bun run smoke` exiting 0 with the expected frame
      and `OpenTUI renderer smoke PASS`.
- [ ] Logs/artifacts or run references are recorded in `PROGRESS_LOG.md` and the
      task file; the run is not simulated or x64-emulated.
- [ ] Existing x64 smoke, typecheck, and frontend tests still pass after any
      changes.
- [ ] Runtime docs state verified ARM64 status only after the genuine run;
      otherwise they accurately state unverified limitations and this task is
      BLOCKED with exact evidence.
- [ ] No premature TASK-028/TASK-029/TASK-030 work or default CLI change is
      included.

## Testing Requirements
- [ ] Run the CI job on a genuine Windows ARM64 runner and record the exact run
      ID/URL, runner image, architecture output, Bun version, and smoke output.
- [ ] Re-run local x64 `cd ui; bun run smoke` to confirm no regression if
      bootstrap/smoke files change.
- [ ] Run `cd ui; npx tsc --noEmit` and `cd ui; npx vitest run` if frontend
      source/config changes; otherwise record that they were unchanged.
- [ ] Record any blocked verification commands/output honestly.

## Implementation Notes
Not started. TASK-002 verified the smoke test only on Windows x64; Windows ARM64
renderer execution remains unverified and no ARM64 support is claimed.

## Files Changed
None yet.

## Test Results
Not run yet.

## Remaining Issues
Pending implementation.

## Completion
- Status: TODO
- Completed date:
- Commit: none
