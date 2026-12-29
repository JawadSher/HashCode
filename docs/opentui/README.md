# HashCode OpenTUI Migration

This directory is the persistent source of truth for migrating HashCode's
interactive terminal interface from Rich/prompt_toolkit to an OpenTUI + React
frontend over a versioned JSONL stdin/stdout bridge.

The migration is governed by `UI_UPGRADE.md` at the repository root. The
existing assessment is in `docs/opentui-migration-assessment.md`; the verified
audit produced by TASK-001 is in `docs/opentui/AUDIT.md`.

## Purpose

- Deliver a polished OpenTUI terminal application while keeping Python
  responsible for LangGraph, LLM calls, tools, permissions, approvals,
  sessions, validation, and undo.
- Keep existing Python agent, permission, session, and noninteractive CLI
  behavior intact. The normal no-command interactive launch uses OpenTUI after
  the TASK-029 Windows validation gate.
- Make progress resumable by any future model or developer without relying on
  prior conversation history.

## Files in this directory

| File | Purpose |
|---|---|
| `README.md` | How this task system works and how to resume. |
| `IMPLEMENTATION_PLAN.md` | Full phased roadmap, task list, and dependencies. |
| `TASK_BOARD.md` | Canonical status of every task (`TODO`, `IN_PROGRESS`, `BLOCKED`, `DONE`). |
| `CURRENT_TASK.md` | The one active task, or the next eligible task when none is active. |
| `PROGRESS_LOG.md` | Chronological record of completed work, tests, and decisions. |
| `ARCHITECTURE.md` | Verified current architecture and clearly labeled target design. |
| `AUDIT.md` | TASK-001 inventory of direct UI coupling and runtime baseline. |
| `tasks/TASK-XXX.md` | Individual task specification, scope, criteria, and results. |

## Task workflow

1. Read `README.md`, `TASK_BOARD.md`, and `CURRENT_TASK.md`.
2. Read the selected task file and the relevant source files.
3. Inspect `git status` and preserve unrelated or untracked user files
   (including `UI_UPGRADE.md`).
4. Work on exactly ONE task. Update its status to `IN_PROGRESS`, record it in
   `CURRENT_TASK.md`, and implement only that task's scope.
5. Run the tests required by the task and record the actual command output.
6. Mark a task `DONE` only when every acceptance criterion is verified. If it
   cannot be finished, keep it `IN_PROGRESS` or mark it `BLOCKED` with facts and
   the exact next action.
7. Update the task file, `TASK_BOARD.md`, `CURRENT_TASK.md`, `PROGRESS_LOG.md`,
   and `ARCHITECTURE.md` (only if architecture changed).
8. Report completion and STOP. Never automatically start the next task.

## How to resume

A new session should:

1. Read this file, `CURRENT_TASK.md`, and `TASK_BOARD.md`.
2. Open the task referenced by `CURRENT_TASK.md` (or the next eligible task
   only after the user asks to start it).
3. Review recent entries in `PROGRESS_LOG.md`.
4. Inspect `git status` and the working tree; verify earlier work actually
   exists instead of trusting documentation alone.
5. Run the task's relevant tests if needed.
6. Continue only the active task or a user-authorized next task.

## How the next task starts

Tasks start only on an explicit user instruction such as
"Start working on the next task" or "Start TASK-XXX". Verify that all
dependencies are `DONE`, set the task to `IN_PROGRESS`, update
`CURRENT_TASK.md`, then implement only that task.

The next eligible task is identified in `CURRENT_TASK.md` (currently TASK-003
while it remains TODO; see `CURRENT_TASK.md` for the authoritative state).

## Non-negotiable constraints

- Do not switch the default `hashcode` entrypoint to OpenTUI until the backend
  bridge, frontend integration, runtime packaging, and Windows validation pass.
- Keep setup, update, uninstall, version, and session CLI flags working.
- Never use `events.jsonl` as the live UI transport; it remains the independent
  redacted audit log.
- Keep stdout in backend mode exclusively for JSONL protocol messages.
- Do not use mock UI or fake backend events to claim real integration.

## Installed OpenTUI launch (TASK-028 and TASK-030)

The default `hashcode` entrypoint launches OpenTUI. The dedicated launcher can
also be run directly:

```powershell
hashcode-opentui
```

The launcher packages frontend source in the Python wheel and provisions pinned
Bun 1.5.0 plus locked npm dependencies in the per-user OpenTUI cache. Set
`HASHCODE_OPENTUI_CACHE` to override the cache location (default:
`%LOCALAPPDATA%\hashcode\opentui`). Downloads are checksum verified. Windows
x64 is the supported/verified target for this task. Windows ARM64 provisioning
metadata exists, but renderer execution is not claimed until genuine Windows
ARM64 verification (TASK-031) passes.

The runtime and frontend cache is owned by HashCode and separate from the
Python tool installation. Updating `hashcode-cli` refreshes staged frontend
files on the next OpenTUI launch; frozen Bun dependency installation reconciles
`node_modules` against the packaged lockfile. Uninstall leaves this cache in
place so it does not remove unrelated per-user data. Users may remove the exact
`opentui` cache directory after uninstall. User configuration under
`%APPDATA%\hashcode` is separate and is never part of this cache policy.

The committed `package-lock.json` works with Bun 1.5.0 and
`bun install --frozen-lockfile`; clean installs reported 63 packages. No
`bun.lock` migration was made because the npm lockfile works with the pinned
runtime and dependencies were unchanged. A user-provided official Bun archive
matched the pinned checksum and was used to exercise launcher provisioning,
reuse, and corrupt-cache recovery. The wheel and all dependencies were
installed from the trusted uv cache and the installed entrypoint launched from
outside the checkout with a connected backend. The installed backend protocol
shutdown/ack test passes; interactive UI graceful exit still needs automated
terminal input verification. See TASK-028 for command evidence.
