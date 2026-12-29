# TASK-031: Verify OpenTUI renderer smoke test on genuine Windows ARM64 CI runner

## Status
IN_PROGRESS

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
- [x] A CI workflow/configuration for genuine native Windows ARM64 verification
      exists and is documented.
- [ ] A recorded run on a genuine Windows ARM64 runner shows OS/process
      architecture as ARM64, Bun `1.5.0` provisioned through the pinned ARM64
      asset path, and `cd ui; bun run smoke` exiting 0 with the expected frame
      and `OpenTUI renderer smoke PASS`.
- [ ] Logs/artifacts or run references are recorded in `PROGRESS_LOG.md` and the
      task file; the run is not simulated or x64-emulated.
- [x] Existing x64 smoke still passes after the bootstrap diagnostics change;
      frontend source/config was unchanged.
- [ ] Runtime docs state verified ARM64 status only after the genuine run;
      otherwise they accurately state unverified limitations and this task is
      BLOCKED with exact evidence.
- [x] TASK-031 implementation is limited to ARM64 workflow/bootstrap evidence;
      no TASK-028/TASK-029/TASK-030 implementation code changed in this task.

## Testing Requirements
- [ ] Run the CI job on a genuine Windows ARM64 runner and record the exact run
      ID/URL, runner image, architecture output, Bun version, and smoke output.
- [x] Re-run local x64 `cd ui; bun run smoke` to confirm no regression if
      bootstrap/smoke files change.
- [x] Frontend source/config was unchanged; typecheck and Vitest passed in
      TASK-030 (21 files, 155 tests).
- [x] Record pending verification honestly: the workflow file has not yet been
      pushed or dispatched, so no native ARM64 run exists yet.

## Implementation Notes
Started 2026-12-29 after confirming TASK-002, TASK-026, and TASK-027 are DONE.
GitHub's current Windows ARM64 hosted runner label is
`windows-11-vs2026-arm` (listed in the official [GitHub-hosted runner
reference](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)
and [Windows ARM64 image GA announcement](https://github.blog/changelog/2026-08-20-windows-11-arm64-vs2026-image-generally-available/)).
Added a workflow that requires runner, OS, and
process architecture to report ARM64; runs the pinned `ensure-bun.ps1` ARM64
asset/checksum path; installs dependencies with the committed lockfile; runs
`bun run smoke`; and uploads the architecture/Bun/smoke log. The bootstrap now
supports opt-in diagnostics without changing its normal path-only output. The
workflow captures PowerShell's diagnostic stream in the uploaded transcript so
the asset and checksum assertions inspect the same evidence that is retained.
Local Windows x64 smoke still passes. A genuine GitHub-hosted ARM64 run has not
yet occurred; ARM64 renderer support remains unverified and unclaimed.

## Files Changed
- `.github/workflows/windows-arm64-smoke.yml` — native hosted ARM64 renderer
  smoke job and evidence artifact.
- `ui/scripts/ensure-bun.ps1` — optional architecture, asset, and checksum
  diagnostics for CI evidence; normal callers retain path-only output.
- `docs/opentui/ARCHITECTURE.md` — current ARM64 verification status and the
  pending native CI run.
- `docs/opentui/tasks/TASK-030.md`, `docs/opentui/tasks/TASK-031.md`,
  `docs/opentui/TASK_BOARD.md`, `docs/opentui/CURRENT_TASK.md`, and
  `docs/opentui/PROGRESS_LOG.md` — blocked/active task transition and evidence.

## Test Results
- Official Windows ARM64 hosted label confirmed: `windows-11-vs2026-arm`.
- Local x64 pinned Bun bootstrap: PASS; path
  `C:\Users\jawad\AppData\Local\hashcode-dev-tools\bun-1.5.0\bun.exe`,
  version `1.5.0`.
- `ui/scripts/ensure-bun.ps1 -Diagnostics` on x64: PASS; reported architecture
  X64, x64 asset, and x64 pinned SHA256. The initial direct script invocation
  was denied by local PowerShell policy; rerunning with
  `powershell -NoProfile -ExecutionPolicy Bypass -File` succeeded.
- `cd ui; bun run smoke`: PASS, expected frame and `OpenTUI renderer smoke
  PASS`, exit 0.
- Frontend source/config was unchanged by TASK-031, so typecheck/Vitest were
  not rerun in this task; the prior TASK-030 run passed typecheck and all 155
  Vitest tests.
- Workflow has not run on GitHub yet. No ARM64 workflow run ID or artifact is
  available, so the genuine ARM64 acceptance criteria remain pending.
- Final workflow YAML parse check: PASS; the `renderer-smoke` job uses the
  `windows-11-vs2026-arm` runner label. `git diff --check` also passes (Git
  reports only existing LF-to-CRLF normalization warnings in the working tree).

## Remaining Issues
The new workflow must run on the genuine GitHub-hosted Windows ARM64 runner
after the workflow is pushed or dispatched from GitHub. Record its run ID,
runner architecture output, Bun asset/checksum/version, smoke frame, and
artifact URL. Do not claim ARM64 support before that run passes.

## Completion
- Status: IN_PROGRESS
- Completed date:
- Commit: none
