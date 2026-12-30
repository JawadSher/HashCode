# TASK-008 — Session metadata and restart recovery

**Status:** TODO

## Objective

Complete session operations/metadata and safe recovery across process restart while preserving protocol compatibility.

## Dependencies

TASK-005 and TASK-007.

## Scope

Session title/working directory/config metadata and crash-safe transition behavior.

## Relevant files

`session_service.py`, backend protocol/runtime, OpenTUI session component, SQLite checkpoint and new metadata store/migration.

## Implementation steps

1. Specify schema and migration/version behavior.
2. Implement create/list/rename/switch/delete metadata operations if required by current UX contract.
3. Restore session-specific working directory and model settings.
4. Handle corrupt/locked DB and incomplete LLM/tool/approval states explicitly.

## Acceptance criteria

- Metadata and checkpoints stay associated with one UUID thread.
- Deletion removes the intended session's records only.
- Incomplete side effects are not replayed without reconciliation.
- UI protocol remains versioned and backward-compatible or is explicitly versioned.

## Required tests

Restart, interrupted stream/tool/approval, corrupt and locked DB, session deletion and multi-session isolation.

## Actual results

Not started.

## Remaining blockers

TASK-005 and TASK-007.

## Handoff notes

Inspect both frontend trees and packaging source-of-truth before any UI edit.
