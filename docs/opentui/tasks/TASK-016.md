# TASK-016: Implement frontend transport client with JSONL framing and process lifecycle

## Status
TODO

## Objective
Create a typed TypeScript transport client that launches/connects to the Python backend child process, parses its JSONL stdout with partial-frame handling, validates messages, writes sequenced frontend commands, and manages child lifecycle/errors/shutdown.

## Context
The OpenTUI app host owns the terminal and must spawn the Python backend with private stdin/stdout pipes. The backend process speaks the versioned JSONL protocol over these pipes. The transport client must:

1. Launch the backend process with redirected stdin/stdout/stderr
2. Read JSONL protocol frames from the backend's stdout
3. Handle partial frames, re-framing, and recovery
4. Validate message structure (version, sequence, messageId, payload)
5. Write sequenced frontend commands (send_message, approval responses, commands, shutdown)
6. Manage the child process lifecycle (start, restart on crash, graceful shutdown)
7. Handle errors and timeouts appropriately
8. Never write non-protocol data to the protocol stdout stream

## Dependencies
- TASK-003: Harden JSONL protocol schema, validation, correlation IDs, and framing tests
- TASK-010: Implement Python JSONL bridge transport and request correlation (provides the protocol)
- TASK-011: Integrate backend bridge with LangGraph runtime and slash commands (provides the running backend)
- TASK-015: Add deterministic fake-LLM backend bridge integration tests (provides test infrastructure)

## Scope
### Included
- TypeScript transport client implementation
- Child process lifecycle management (spawn, monitor, restart, terminate)
- JSONL protocol parsing with partial frame handling
- Message validation (version, sequence, messageId, payload structure)
- Frontend command serialization and sending
- Approval request/response correlation
- Session management messages (list, create, resume, delete)
- Shutdown and EOF handling
- Error reporting and diagnostics
- Integration with existing OpenTUI state management

### Excluded
- Frontend UI components (TASK-024, TASK-020, TASK-021, TASK-022)
- Redux/store implementation (TASK-017)
- Theme system (TASK-018)
- Conversation view and message components (TASK-020)
- Message composer and keyboard interactions (TASK-021)
- Tool activity and status bar components (TASK-022)
- Approval interface (TASK-023)
- Frontend test suite (TASK-027)
- Windows installed-distribution validation (TASK-029)

## Relevant Files
- TypeScript transport client (new file to be created)
- Python backend JSONL protocol specification (already implemented in TASK-010)
- `src/coding_agent/backend/transport.py` - JsonlWriter, JsonlReader, protocol framing
- `src/coding_agent/backend/runtime.py` - run_backend(), BackendRuntime
- `src/coding_agent/backend/presentation.py` - JsonlPresentation adapter
- `src/coding_agent/runtime/commands.py` - CommandService for slash commands
- `tests/test_integration_fake_llm.py` - TASK-015 integration test suite
- `tests/test_backend_bridge.py` - TASK-010 backend bridge tests

## Acceptance Criteria
- [ ] TypeScript transport client can launch the Python backend process
- [ ] Client can parse JSONL protocol frames from backend stdout, including partial frames
- [ ] Client validates all protocol messages (version, sequence, messageId, payload)
- [ ] Client can send frontend commands: send_message, /help, /mode, /status, /undo, /exit, approval responses
- [ ] Client handles shutdown/EOF and terminates the backend process gracefully
- [ ] Client recovers from backend process crashes and can restart
- [ ] All protocol events are correctly correlated (messageId, correlationId)
- [ ] Stdout contains only valid protocol JSONL (no Rich/prompt_toolkit output)
- [ ] Diagnostics go to stderr only
- [ ] Integration tests (TASK-015) pass with the transport client

## Testing Requirements
- Unit tests for JSONL framing/parsing
- Unit tests for message validation
- Unit tests for command serialization
- Integration tests using the TASK-015 fake LLM test suite
- e2e tests launching real backend process with fake LLM
- Test crash recovery and restart capability
- Test timeout and EOF handling

## Implementation Notes
- The Python backend already handles: isolated_process_stdout, JSONL framing, protocol validation, command service, session service, approval management
- The TypeScript client must respect the same protocol constraints:
  - Stdout is reserved for protocol frames only
  - Diagnostics go to stderr only
  - events.jsonl is an independent audit log
  - Correlation IDs must match protocol requirements
- The client should use the same JSONL line format as the existing tests
- Partial frame handling should buffer incomplete lines and complete them on the next read cycle