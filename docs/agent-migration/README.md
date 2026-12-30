# LangChain Agent Migration

This directory tracks the proposed migration from HashCode's manually assembled high-level LangGraph `StateGraph` to LangChain's supported `create_agent()` API. LangChain agents use LangGraph internally; the goal is to remove HashCode-owned workflow routing after replacement acceptance, not remove LangGraph as a dependency.

## Local checkout baseline

This checkout is the Python/OpenTUI project described by the request (Python 3.14+, Groq, LangGraph, SQLite checkpointing, and JSONL bridge). It is not the separate TypeScript monorepo referenced in an earlier conversation. The checkout was clean before these docs were written.

The first pass is documentation-only. No production source, tests, dependency manifests, or lockfiles are changed. Read [ARCHITECTURE_AUDIT.md](ARCHITECTURE_AUDIT.md) before taking a task.

## Handoff order

1. Read [CURRENT_TASK.md](CURRENT_TASK.md), then the corresponding task file.
2. Confirm the worktree and source still match the audit; refresh findings if they drifted.
3. Complete one task at a time and update task results, [TASK_BOARD.md](TASK_BOARD.md), [CURRENT_TASK.md](CURRENT_TASK.md), and [PROGRESS_LOG.md](PROGRESS_LOG.md).
4. Preserve the old runtime until replacement acceptance criteria pass.

## Documents

- [Architecture audit](ARCHITECTURE_AUDIT.md)
- [Target architecture](TARGET_ARCHITECTURE.md)
- [Implementation plan](IMPLEMENTATION_PLAN.md)
- [Task board](TASK_BOARD.md)
- [Current task](CURRENT_TASK.md)
- [Progress log](PROGRESS_LOG.md)
- [Decisions](DECISIONS.md)

The task documents are under `tasks/`. Every task states dependencies, scope, files, steps, acceptance, tests, results, blockers, and handoff notes.
