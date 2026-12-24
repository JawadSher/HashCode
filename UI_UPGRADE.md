# Task: Complete HashCode's OpenTUI Migration — Production-Grade Terminal UI Inspired by OpenCode

You are working on **HashCode**, an AI coding agent. Your task is to completely replace its existing terminal UI with a polished, production-grade terminal interface built using **OpenTUI + React**.

The target experience should be comparable in usability, layout quality, interaction design, and visual consistency to **OpenCode, Claude Code, and Codex CLI**.

This is an implementation task, not a planning-only task. Inspect the existing codebase, understand its architecture, and implement the migration from top to bottom.

Do not stop after creating components, protocol types, a demo screen, or a static UI shell.

---

# 1. Primary Objective

Transform HashCode's current terminal interface into a modern, interactive terminal application.

The new UI must have:

- A polished terminal layout.
- A professional welcome screen.
- A well-designed conversation interface.
- A responsive message composer.
- Proper message rendering.
- Streaming assistant responses.
- Tool execution visibility.
- Approval interactions.
- Session information.
- Keyboard shortcuts.
- Scroll management.
- Consistent spacing and typography.
- Theme support.
- Proper terminal resize handling.
- Error and loading states.

The UI should feel like a real AI coding application rather than a collection of Rich console prints.

**Visual reference:** OpenCode.

Use OpenCode as inspiration for layout, visual hierarchy, spacing, interaction patterns, and terminal ergonomics. Do not copy its source code or branding.

---

# 2. Mandatory Initial Inspection

Before making changes, inspect the entire existing project.

Read:

- `docs/opentui-migration-assessment.md`
- `ui/package.json`
- `ui/src/main.tsx`
- `ui/src/protocol.ts`
- `ui/src/state.ts`
- `src/coding_agent/cli.py`
- `src/coding_agent/graph/`
- `src/coding_agent/ui/`
- `src/coding_agent/llm.py`
- Existing approval, session, tool execution, and undo implementations.
- Existing tests and project configuration.

Understand which UI components already exist and which are still implemented through Rich or prompt_toolkit.

Inspect the actual application entrypoint. Determine exactly how `hashcode` currently starts and how the existing Python agent lifecycle works.

Important existing architecture:

- Python owns the LangGraph workflow.
- Python owns LLM interactions and tool execution.
- Python owns permissions and approval decisions.
- Python owns session management and undo.
- OpenTUI should own the terminal presentation and user interaction.

Do not rewrite the agent's core functionality just to implement the UI.

Do not remove working functionality.

Preserve existing changes and inspect the working tree before editing anything.

---

# 3. Required Architecture

Implement a clean separation between the frontend and backend.

Target architecture:

```text
HashCode CLI
    |
    v
OpenTUI React Application
    |
    v
Frontend Application State
    |
    v
JSONL Communication Layer
    |
    v
Python Backend Bridge
    |
    v
Existing HashCode Runtime
    |
    +-- LangGraph
    +-- LLM
    +-- Tools
    +-- Permissions
    +-- Approval System
    +-- Session Manager
    +-- Undo System
```

The Python backend must remain responsible for application logic.

The OpenTUI frontend must remain responsible for:

- Rendering.
- Keyboard input.
- User interaction.
- Terminal layout.
- Message presentation.
- Visual feedback.
- Scrolling.
- Theme management.

Use the existing versioned JSONL protocol foundation if it is sound. Extend it where necessary.

Communication requirements:

- Use a private stdin/stdout communication channel.
- Reserve stdout exclusively for protocol messages.
- Send diagnostics and backend logs to stderr.
- Support message IDs and correlation IDs.
- Support monotonically increasing event sequence numbers.
- Validate incoming and outgoing protocol messages.
- Handle malformed messages without crashing the UI.
- Handle partial JSONL frames correctly.
- Support clean shutdown and cancellation.

Do not use `events.jsonl` as the live UI communication mechanism. Preserve it as the independent audit log.

---

# 4. Complete UI Design System

Before implementing individual components, establish a consistent design system.

Create reusable styling constants for:

- Colors.
- Spacing.
- Borders.
- Typography.
- Component dimensions.
- Message styles.
- Muted text.
- Status indicators.
- Focus states.

Use a restrained terminal color palette.

Default theme:

- Background: terminal default or near-black.
- Primary text: white or light gray.
- Secondary text: muted gray.
- Borders: subtle gray.
- Accent: restrained blue or cyan.
- Success: green.
- Warning: yellow.
- Error: red.

Avoid excessive colors, decorative symbols, and unnecessary borders.

Use consistent spacing throughout the application.

Do not hardcode styling independently inside every component.

Use OpenTUI's supported layout, text, input, scroll, and interaction primitives. Verify the actual installed API before implementing components. Do not invent component APIs or assume browser DOM behavior.

---

# 5. Component-by-Component Implementation

Implement the following components as reusable, independent components.

## A. Application Shell

Create the main application shell.

Responsibilities:

- Full terminal layout.
- Header region.
- Main conversation region.
- Composer region.
- Status region.
- Terminal resize handling.
- Consistent spacing.
- Correct layout constraints.

The application shell must adapt to different terminal dimensions.

Avoid fixed dimensions that break on smaller terminal windows.

## B. Header Component

Create a minimal professional header.

Display:

- HashCode identity.
- Current model.
- Current working directory.
- Current session information where appropriate.
- Current agent mode.

The header must be compact and must not consume excessive vertical space.

Do not turn the header into a dashboard.

## C. Welcome Screen

Create a professional first-launch experience.

Include:

- HashCode branding.
- A short welcome message.
- Current working directory.
- Selected model.
- A few useful example prompts.
- Keyboard shortcut hints.

Suggested welcome message:

"Welcome to HashCode. What are we building today?"

The welcome screen should disappear naturally when the first conversation starts.

Do not display unnecessary onboarding information after the conversation begins.

## D. Conversation View

This is one of the most important components.

Build a dedicated conversation container.

Requirements:

- Render user messages.
- Render assistant messages.
- Render streaming responses.
- Preserve message order.
- Handle long responses.
- Support multiline content.
- Display errors.
- Display tool activity.
- Distinguish user and assistant messages visually.

Do not render every message as an unstructured terminal print.

Use consistent message spacing and clear visual hierarchy.

The conversation view must support long sessions without breaking the terminal layout.

## E. Message Components

Implement reusable message components:

- `UserMessage`
- `AssistantMessage`
- `SystemMessage`
- `ErrorMessage`
- `ToolMessage`
- `ThinkingMessage`

Each component must have a consistent rendering style.

For assistant responses, support:

- Markdown-like formatting where supported.
- Code blocks.
- Inline code.
- Lists.
- Headings.
- Long text wrapping.
- Streaming text updates.

Do not implement a fake Markdown renderer. Use a compatible renderer or implement only the formatting that is actually supported and tested.

## F. Message Composer

The composer must feel like a professional coding-agent input interface.

Requirements:

- Multiline input.
- Clear focus state.
- Proper keyboard handling.
- Submit with Enter.
- New line with Shift+Enter, if supported by the terminal input model.
- Input history where appropriate.
- Paste support.
- Long input handling.
- Disabled/loading state while appropriate.
- Clear visual distinction between focused and unfocused states.

Display useful hints such as:

`Enter to send · Shift+Enter for newline`

Do not display shortcuts that are not actually implemented.

The composer must have a sensible maximum height and grow as the user types, without consuming the entire screen.

## G. Tool Activity Components

Create dedicated components for tool execution.

Examples:

- Reading a file.
- Searching a project.
- Editing a file.
- Running a command.
- Executing tests.
- Inspecting errors.

Each tool activity should communicate:

- Tool name.
- Relevant description.
- Execution state.
- Success or failure.
- Relevant output when appropriate.

Use compact rendering by default.

Avoid printing huge tool outputs directly into the conversation.

Support expandable or collapsible details where OpenTUI provides a suitable interaction mechanism.

## H. Approval Component

Implement a clear approval interface.

When HashCode requests permission, show:

- What action is being requested.
- Why approval is required, if available.
- Relevant command or file operation.
- Available approval choices.

Support the actual permission options exposed by the backend.

Keyboard navigation must work.

Do not simulate approval locally. The selected decision must be sent to Python and processed by the existing permission system.

## I. Status Component

Create a compact status area.

Display relevant information such as:

- Current agent activity.
- Model.
- Working directory.
- Session status.
- Token or usage information, only if reliably available.
- Keyboard shortcuts.

Do not display fabricated token counts or execution states.

## J. Session Interface

Support existing session functionality.

Provide appropriate UI feedback for:

- New session.
- Current session.
- Session switching.
- Session history.
- Session deletion, if supported.
- Session loading errors.

Preserve existing Python session behavior.

Do not implement a second independent session system in React.

## K. Command Interface

Preserve existing slash commands and their semantics.

Examples may include:

- `/help`
- `/undo`
- `/clear`
- `/model`
- `/mode`
- `/theme`

First inspect which commands actually exist.

Do not invent commands or silently remove existing ones.

Create command suggestions or autocomplete where practical.

## L. Error and Loading States

Implement proper states for:

- Connecting to backend.
- Backend unavailable.
- Model loading.
- Assistant generating.
- Tool running.
- Approval pending.
- Tool failure.
- Invalid protocol message.
- Session loading.
- Backend shutdown.

Errors should be understandable and should not crash the terminal interface.

---

# 6. Conversation Scrolling and Terminal Behavior

Scrolling is critical.

Implement:

- Automatic scrolling to the newest message while the user is following the bottom.
- Preserve the user's scroll position when they navigate upward.
- Resume automatic scrolling when they return to the bottom.
- Handle large messages.
- Handle many messages.
- Avoid unnecessary rerenders.
- Handle terminal resize events.

Do not force the user back to the bottom whenever new content arrives.

The application must remain usable during long-running agent tasks.

---

# 7. Keyboard Interaction

Implement a consistent keyboard interaction system.

At minimum, support:

- Enter: submit message.
- Shift+Enter: newline, if supported.
- Ctrl+C: cancel the active operation or exit according to the application's lifecycle.
- Ctrl+L: clear the visible conversation only if consistent with existing command semantics.
- Up/Down: navigate input history or focused options where appropriate.
- Escape: close an active overlay or cancel an applicable interaction.
- Tab/Shift+Tab: navigate approval choices or other focusable controls.

Use OpenTUI's actual keyboard APIs.

Avoid conflicting keyboard handlers across components.

Ensure terminal focus and input are restored correctly after exiting.

---

# 8. Theme Support

Implement a reusable theme system.

At minimum:

- Dark theme.
- Light theme.
- Configurable accent color.

Keep the default theme close to OpenCode's restrained terminal aesthetic.

Theme switching must update all components consistently.

Persist preferences only through an appropriate existing HashCode configuration mechanism. Do not introduce unnecessary configuration files.

---

# 9. Frontend State Management

Integrate the existing reducer and protocol implementation properly.

The application must use actual application state rather than static placeholder data.

State should represent:

- Messages.
- Streaming message.
- Tool activity.
- Approval requests.
- Session information.
- Model information.
- Agent status.
- Connection status.
- Current composer draft.
- Errors.
- Theme.

Use a predictable event-driven state architecture.

Every backend event must update the appropriate frontend state.

Do not maintain duplicate sources of truth.

Avoid unnecessary full-screen rerenders during streaming.

---

# 10. Backend Integration

This is mandatory.

Connect the OpenTUI frontend to the existing Python agent.

Implement the missing interaction boundary so Python graph nodes do not directly control the terminal through Rich or prompt_toolkit when running in backend mode.

The frontend must receive real events for:

- User input.
- Assistant response start.
- Assistant response chunks.
- Assistant response completion.
- Tool execution start.
- Tool execution progress.
- Tool execution completion.
- Approval requests.
- Approval responses.
- Agent status changes.
- Errors.
- Session lifecycle.
- Final task reports.
- Cancellation.

The frontend must send commands for:

- User messages.
- Approval decisions.
- Cancellation.
- Existing slash commands.
- Session operations.
- Shutdown.

Preserve LangGraph state and checkpoint behavior.

Preserve tool execution, project boundaries, permissions, undo, and existing safeguards.

Do not bypass approval requirements to make the UI easier to implement.

---

# 11. Code Organization

Keep the frontend modular.

Use a structure similar to:

```text
ui/
  src/
    main.tsx

    app/
      App.tsx
      AppShell.tsx
      AppState.ts
      reducer.ts

    components/
      Header/
      Welcome/
      Conversation/
      Composer/
      StatusBar/
      ToolActivity/
      Approval/
      Session/
      Commands/
      Messages/

    hooks/
      useBackend.ts
      useKeyboard.ts
      useTerminalSize.ts
      useScroll.ts

    transport/
      protocol.ts
      client.ts
      validators.ts

    themes/
      index.ts
      dark.ts
      light.ts

    utils/
      formatting.ts
      keyboard.ts
      terminal.ts
```

Adapt this structure to the existing project where appropriate.

Do not create unnecessary abstractions or files just to match this example.

Keep Python backend modules separate from frontend modules.

---

# 12. Quality Requirements

The final result must satisfy these requirements:

- No static mock UI.
- No disconnected components.
- No placeholder interactions.
- No fake backend events.
- No hardcoded conversation data in production.
- No duplicated business logic.
- No broken existing CLI commands.
- No regression in permissions or security.
- No terminal output mixed into protocol stdout.
- No unhandled backend process leaks.
- No terminal state left corrupted after exit.
- No unnecessary UI flickering.
- No broken layout on narrow terminals.

Use TypeScript types properly.

Keep components small and maintainable.

Use the actual OpenTUI API supported by the installed version.

Do not replace working application functionality with simplified demonstrations.

---

# 13. Testing Requirements

Implement and run tests for:

### Frontend

- Component rendering.
- Welcome screen.
- Conversation rendering.
- Composer input.
- Message submission.
- Streaming updates.
- Tool activity.
- Approval interaction.
- Keyboard shortcuts.
- Scrolling.
- Terminal resize.
- Theme switching.
- Error states.

### Backend and Protocol

- Protocol serialization.
- Protocol validation.
- JSONL framing.
- Event ordering.
- Correlation IDs.
- Invalid messages.
- Backend startup.
- Backend shutdown.
- Cancellation.
- Approval round trip.
- Session operations.
- Tool execution events.

### End-to-End

Run the actual application through the CLI.

Verify:

1. HashCode starts with the new OpenTUI interface.
2. The welcome screen renders correctly.
3. A user can submit a prompt.
4. Python receives the prompt.
5. LangGraph executes normally.
6. Assistant streaming appears in the terminal.
7. Tool execution appears in the UI.
8. Approval requests are interactive.
9. Approval decisions reach Python.
10. The final response renders correctly.
11. Undo and session operations still work.
12. Ctrl+C and shutdown behave correctly.

Test with a fake LLM or deterministic backend when real API access is unavailable.

Do not claim successful end-to-end integration if only frontend unit tests pass.

---

# 14. Runtime and Windows Compatibility

HashCode is intended to run on Windows.

Investigate the actual OpenTUI runtime requirements for the installed version.

Do not assume end users have Bun installed.

Determine a practical runtime and packaging strategy for supported Windows architectures.

Test the actual startup command and packaged application where the environment permits.

If Windows ARM64 support is uncertain, document the limitation instead of claiming support.

Do not change the default CLI entrypoint until the new UI passes the integration requirements.

Preserve existing commands such as setup, update, uninstall, and session management.

Only migrate the interactive application launch to OpenTUI when it is functional.

---

# 15. Implementation Phases

Execute the work in these phases:

**Phase 1 — Architecture and audit**

Inspect the codebase and identify all remaining Rich/prompt_toolkit dependencies in the interactive application.

**Phase 2 — UI foundation**

Establish the design system, application shell, layout, header, welcome screen, and terminal sizing.

**Phase 3 — Conversation experience**

Implement messages, composer, streaming rendering, formatting, and scrolling.

**Phase 4 — Agent activity**

Implement tool activity, approval interfaces, statuses, errors, and loading states.

**Phase 5 — Backend integration**

Connect the UI to the Python runtime using the JSONL protocol. Remove direct terminal interaction from backend execution paths.

**Phase 6 — Existing functionality**

Integrate commands, sessions, undo, model selection, and themes.

**Phase 7 — Testing and stabilization**

Run frontend, backend, protocol, and end-to-end tests. Fix regressions.

**Phase 8 — CLI migration**

Switch the interactive `hashcode` entrypoint to OpenTUI only after all required acceptance criteria pass.

---

# 15. Mandatory Task-by-Task Execution System

This project MUST be implemented using a persistent, sequential task-management workflow.

**Do not attempt to implement the entire OpenTUI migration in one execution session.**

Work on exactly ONE task at a time.

The objective is to make development resumable across different AI models, providers, and completely separate sessions.

If the current AI model runs out of tokens, reaches its context limit, or the user switches to another model, the next model must be able to continue from the exact point where the previous model stopped.

The repository must be the single source of truth for implementation progress.

## 15.1 Create a Persistent Task Management Structure

Create the following structure in the repository:

```text
HashCode/
├── docs/
│   └── opentui/
│       ├── README.md
│       ├── IMPLEMENTATION_PLAN.md
│       ├── TASK_BOARD.md
│       ├── CURRENT_TASK.md
│       ├── PROGRESS_LOG.md
│       ├── ARCHITECTURE.md
│       └── tasks/
│           ├── TASK-001.md
│           ├── TASK-002.md
│           ├── TASK-003.md
│           └── ...
```

Adapt the structure if equivalent files already exist. Do not create duplicate tracking systems.

### README.md

Explain:

- The purpose of the migration.
- How the task-management system works.
- How another AI model can resume the project.
- Where to find the current task.
- How tasks are marked complete.
- How to start the next task.

### IMPLEMENTATION_PLAN.md

Define the complete OpenTUI migration roadmap.

Break the entire migration into small, independently manageable tasks.

Organize tasks into logical phases:

1. Repository audit and architecture.
2. OpenTUI foundation.
3. Design system.
4. Application shell.
5. Header and welcome screen.
6. Conversation interface.
7. Message rendering.
8. Composer.
9. Keyboard interaction.
10. Scrolling and terminal resizing.
11. Tool activity.
12. Approval interface.
13. Status components.
14. Session interface.
15. Slash commands.
16. Frontend state management.
17. Python backend bridge.
18. JSONL protocol integration.
19. Streaming integration.
20. Cancellation and shutdown.
21. Theme system.
22. CLI integration.
23. Runtime and Windows compatibility.
24. Testing and stabilization.

These are roadmap categories, not necessarily individual tasks. Break them down into appropriately sized tasks.

Do not make one task responsible for implementing an entire phase.

### TASK_BOARD.md

Maintain a persistent task board.

Use these statuses:

- `TODO`
- `IN_PROGRESS`
- `BLOCKED`
- `DONE`

Example:

| Task ID | Task | Status |
|---|---|---|
| TASK-001 | Audit existing terminal UI | DONE |
| TASK-002 | Define OpenTUI architecture | DONE |
| TASK-003 | Establish design tokens | IN_PROGRESS |
| TASK-004 | Implement application shell | TODO |
| TASK-005 | Implement header | TODO |
| TASK-006 | Implement welcome screen | TODO |

The board must always reflect the actual repository state.

### CURRENT_TASK.md

This file is extremely important.

It must identify the ONE task currently being worked on.

Include:

- Task ID.
- Task title.
- Current status.
- Objective.
- Scope.
- Relevant files.
- Dependencies.
- Acceptance criteria.
- Implementation progress.
- Tests executed.
- Remaining work.
- Known issues.
- Exact next action.

When a task is completed, update this file to indicate that no task is currently active and identify the next available task.

### PROGRESS_LOG.md

Maintain a chronological record of completed work.

For every completed task, record:

- Task ID.
- Completion date.
- What was implemented.
- Files changed.
- Tests executed.
- Test results.
- Important architectural decisions.
- Known limitations.
- Commit hash, if a commit was actually created.

Do not invent commit hashes or claim commits were created when they were not.

### ARCHITECTURE.md

Document the actual implemented architecture.

Update it whenever an architectural change is completed.

Include:

- Frontend architecture.
- Backend architecture.
- Communication protocol.
- Component relationships.
- State management.
- Application lifecycle.
- Runtime requirements.

Do not document proposed functionality as already implemented.

---

## 15.2 Individual Task Files

Every task must have its own Markdown file.

Use this template:

```markdown
# TASK-XXX: Task Title

## Status
TODO

## Objective
Clearly explain what this task must accomplish.

## Context
Explain why this task is required and how it fits into HashCode.

## Dependencies
List prerequisite tasks.

## Scope
### Included
- Specific implementation responsibilities.

### Excluded
- Work that belongs to other tasks.

## Relevant Files
List the files that should be inspected or modified.

## Implementation Requirements
Provide precise technical requirements.

## Acceptance Criteria
- [ ] Requirement 1
- [ ] Requirement 2
- [ ] Requirement 3

## Testing Requirements
- [ ] Relevant tests executed.
- [ ] Existing functionality verified.
- [ ] No regressions introduced.

## Implementation Notes
Record important decisions and discoveries.

## Files Changed
Record actual modified and created files.

## Test Results
Record commands and actual outcomes.

## Remaining Issues
Document anything unresolved.

## Completion
- Status: TODO
- Completed date:
- Commit:
```

Each task must be sufficiently detailed that a different AI model can implement it without reading the previous conversation.

Avoid vague tasks such as "Improve the UI."

Prefer concrete tasks such as "Implement the responsive OpenTUI application shell with header, conversation region, and composer layout."

---

## 15.3 Strict One-Task Execution Rule

This is mandatory.

When development begins:

1. Read `README.md`.
2. Read `TASK_BOARD.md`.
3. Read `CURRENT_TASK.md`.
4. Read the selected task file.
5. Inspect the relevant source files.
6. Check Git status and existing changes.
7. Implement ONLY the selected task.
8. Execute its relevant tests.
9. Update the task documentation.
10. Mark the task as `DONE` only when all its acceptance criteria are satisfied.
11. Stop working.

**Never automatically start another task.**

Even if the next task is obvious, do not continue.

Even if the current task takes only a few minutes, do not begin the next one.

Do not implement unrelated improvements while working on a task.

If you discover a problem outside the current task's scope:

- Record it in the appropriate task file or progress log.
- Create a follow-up task if necessary.
- Do not silently expand the current task.

If the task cannot be completed:

- Mark it `BLOCKED` when genuinely blocked.
- Explain the reason.
- Record completed work.
- Record what remains.
- Provide the exact next action.

Do not mark incomplete work as DONE.

---

## 15.4 Task Completion Protocol

At the end of EVERY task, perform the following procedure.

**Step 1 — Validate**

Run the relevant tests and verify the acceptance criteria.

**Step 2 — Update task file**

Update the task's status, implementation notes, changed files, test results, and completion details.

**Step 3 — Update task board**

Change the task status to `DONE`, but only after successful verification.

**Step 4 — Update current task**

Set the current task to inactive and identify the next available task.

**Step 5 — Update progress log**

Add a chronological completion entry.

**Step 6 — Update architecture**

If the task changed the architecture, document the actual changes.

**Step 7 — Stop**

Do not start the next task.

Present a concise completion report:

```text
TASK COMPLETED: TASK-XXX

Status: DONE

Implemented:
- ...
- ...

Files changed:
- ...

Tests:
- ...
- ...

Known issues:
- ...

Next available task:
TASK-XXX — Task title

Repository progress:
docs/opentui/TASK_BOARD.md

Resume instructions:
Read docs/opentui/README.md and docs/opentui/CURRENT_TASK.md.
```

Then wait for the user's instruction.

---

## 15.5 Cross-Session and Cross-Model Continuity

Assume that the next AI model has:

- No access to this conversation.
- No knowledge of previous decisions.
- No memory of earlier implementation sessions.
- Potentially different capabilities and coding preferences.

Therefore, all essential information must be stored in the repository.

When a new AI model starts working on HashCode, it must:

1. Read `docs/opentui/README.md`.
2. Read `docs/opentui/CURRENT_TASK.md`.
3. Read `docs/opentui/TASK_BOARD.md`.
4. Read the referenced task file.
5. Review the latest relevant entries in `PROGRESS_LOG.md`.
6. Inspect the actual Git working tree.
7. Verify that the previous task's implementation still exists.
8. Run relevant tests if necessary.
9. Continue the current task or start the next eligible task only after user authorization.

Never assume a task is complete just because its documentation says DONE. Verify the actual implementation when relevant.

Never repeat completed work without a technical reason.

Never discard previous model changes simply because you disagree with their implementation. Inspect, understand, and improve them where necessary.

---

## 15.6 User-Controlled Task Execution

The user controls when another task begins.

Recognize these instructions:

**"Start working on the next task."**

- Read the task board.
- Identify the next eligible TODO task.
- Check its dependencies.
- Set it to IN_PROGRESS.
- Update CURRENT_TASK.md.
- Begin implementation.

**"Continue the current task."**

- Resume the task identified in CURRENT_TASK.md.
- Review its progress and remaining work.
- Continue without creating a new task.

**"Start TASK-XXX."**

- Verify its dependencies.
- Check whether starting it would conflict with another active task.
- Set it as the active task only after verifying that it is eligible.
- Implement only that task.

**"Show task progress."**

- Report completed, active, blocked, and pending tasks based on repository files.
- Do not modify implementation files.

**"Stop working."**

- Stop implementation.
- Save the current progress.
- Record remaining work.
- Keep the task IN_PROGRESS unless it is genuinely blocked.
- Do not mark it DONE.

After completing a task, wait for an explicit instruction such as "Start working on another task."

Do not interpret silence, a successful test, or a completed phase as authorization to continue.

---

## 15.7 Task Sizing and Dependencies

Tasks must be small enough to complete and verify independently.

Prefer tasks that:

- Have one clear objective.
- Modify a limited set of related components.
- Have measurable acceptance criteria.
- Can be tested independently.
- Produce a meaningful repository change.

Avoid tasks that combine unrelated frontend, backend, protocol, and packaging changes.

Use explicit dependencies.

A task must not begin until its required dependencies are DONE.

Do not create circular dependencies.

When a task is too large, split it into smaller tasks before implementation.

---

## 15.8 Git and Change Safety

- Inspect Git status before every task.
- Never overwrite unrelated user changes.
- Never use destructive Git commands without explicit authorization.
- Do not automatically commit every task.
- If commits are useful, create them only when appropriate and never claim a commit exists unless verified.
- Record uncommitted changes accurately.
- Keep each task's changes focused.
- Do not mix unrelated tasks into one implementation.

A task can be DONE without a Git commit if all acceptance criteria are satisfied and the changes are safely recorded.

---

# 16. Revised Execution Rules

These rules override any instruction elsewhere in this prompt that could encourage implementing multiple tasks in one session.

1. Implement exactly ONE task at a time.
2. The repository is the source of truth, not conversation memory.
3. Never automatically continue to another task.
4. Never mark incomplete work as DONE.
5. Never skip acceptance criteria.
6. Never replace real backend functionality with mock implementations.
7. Never break existing HashCode features to simplify UI development.
8. Keep task documentation updated.
9. Make each task resumable by a different AI model.
10. After completing a task, provide the completion report and WAIT.

**The user's explicit instruction is required before beginning another task.**

---

# 17. Initial Execution Instruction

For this first execution session:

1. Inspect the existing HashCode repository and working tree.
2. Review the existing OpenTUI migration assessment and previous implementation.
3. Establish the persistent task-management structure.
4. Create the full implementation roadmap.
5. Break the roadmap into independently executable tasks.
6. Identify dependencies and task order.
7. Identify the first eligible task.
8. Document the actual current project state.
9. Set the first task to `IN_PROGRESS`.
10. Implement ONLY that first task.
11. Test and document its results.
12. Mark it `DONE` only if all acceptance criteria pass.
13. Stop and wait for my next instruction.

Do not attempt to migrate the entire application during this initial session.

**Your job is to make consistent, verifiable progress, one task at a time, while ensuring another AI model can resume the work from the repository without depending on this conversation.**

--

# 16. Execution Rules

Follow these rules throughout implementation:

1. Do not stop after writing a migration plan.
2. Do not stop after creating a component directory.
3. Do not stop after making the welcome screen look good.
4. Do not stop after implementing the frontend shell.
5. Do not leave the frontend disconnected from Python.
6. Do not delete existing working features.
7. Do not replace real application state with mocked data.
8. Do not rewrite the entire backend unnecessarily.
9. Do not claim a test passed unless you actually ran it.
10. Do not silently skip a feature because it is difficult.
11. Work incrementally and keep the project in a runnable state.
12. Reuse existing working code wherever possible.
13. Fix root causes instead of applying superficial styling patches.
14. If a technical limitation blocks a requirement, explain it and implement the best verified alternative.
15. Keep documentation updated as implementation progresses.

Before editing, inspect Git status and preserve all existing user changes.

After each phase:

- Run relevant tests.
- Fix regressions.
- Record completed work.
- Record remaining work.
- Keep the application runnable.

Do not switch the default CLI to the new interface prematurely.

---

# 17. Final Acceptance Criteria

The task is complete only when:

- HashCode launches using OpenTUI.
- The old Rich-based interactive interface is no longer used by the normal interactive launch.
- The new interface has a polished OpenCode-inspired design.
- All major UI components are implemented.
- The composer works.
- Conversation rendering works.
- Streaming works.
- Tool activity works.
- Approval interaction works.
- Existing commands work.
- Sessions and undo work.
- Terminal scrolling and resizing work.
- Backend communication is reliable.
- Shutdown and cancellation work.
- Existing security and permission behavior remains intact.
- Relevant tests pass.
- Windows runtime and packaging limitations are documented.

At completion, provide:

1. What was implemented.
2. Which files were created or modified.
3. Which existing components were replaced.
4. How the frontend communicates with Python.
5. Which tests were actually executed and their results.
6. Which acceptance criteria remain incomplete.
7. How to run HashCode using the new interface.

**Final instruction:** Build the actual HashCode terminal application, not a visual prototype. Prioritize a complete, reliable, polished OpenTUI experience inspired by OpenCode. A beautiful UI that cannot operate the real agent is not an acceptable result.