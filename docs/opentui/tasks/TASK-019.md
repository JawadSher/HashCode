# TASK-019: Build responsive OpenTUI application shell, header, and welcome screen

## Status
TODO

## Objective
Replace the monolithic static `ui/src/main.tsx` layout with a modular,
theme-driven responsive application shell containing a real header and welcome
screen, ready to host conversation/composer/status components.

## Context
The shell currently has inline colors, a static local `useState` state value
with no updater, and a hardcoded structure. The OpenCode-inspired design needs
a clean shell with responsive sizing before conversation/composer features are
layered in.

## Dependencies
- TASK-002, TASK-017, and TASK-018 must be DONE.

## Scope
### Included
- Inspect installed OpenTUI 0.9.19 layout/component APIs before coding.
- Create modular components under `ui/src/components/` / `ui/src/app/`:
  `AppShell` (root layout, padding, background, regions), `Header` (brand,
  model/provider/mode/session metadata, compact behavior), `Welcome` (brand,
  prompt, project directory/context hints, compact behavior).
- Use state props from the `AppState` model and theme tokens; no inline palette.
- Responsive behavior using `useTerminalDimensions` (thresholds for narrow/short
  terminals; no overflow/cutoff of critical controls).
- Placeholder composition points for conversation/composer/status children from
  later tasks without implementing their full features here.
- Component tests (or renderer smoke tests if available under TASK-002 runtime)
  for normal and compact rendering.

### Excluded
- Conversation messages, scrolling (TASK-020/025).
- Composer, keyboard handling (TASK-021).
- Tool/status/approval/session surfaces (TASK-022+).
- Backend connection (TASK-026).

## Relevant Files
- `ui/src/main.tsx`
- New `ui/src/app/*`, `ui/src/components/*`
- `ui/src/themes/*`, `ui/src/state.ts`
- `@opentui/react` and `@opentui/core` type definitions

## Implementation Requirements
- Keep components small and prop-driven; avoid calling backend/business logic.
- Use JavaScript/TypeScript layout props supported by the installed OpenTUI
  version; inspect types instead of guessing unsupported props.
- Ensure header/welcome render gracefully when loading fields are empty and in
  both wide and narrow terminals (e.g., width < 56, height < 18 as baseline).
- Do not keep a dead/unused `useState` copy of initial state; app state is owned
  by the wiring layer later.

## Acceptance Criteria
- [ ] Application shell, header, and welcome screen are modular and driven by
      real state props and theme tokens.
- [ ] Compact/narrow layout hides nonessential metadata without breaking layout.
- [ ] `main.tsx` composes the shell cleanly with obvious hooks for later regions.
- [ ] Component/smoke tests cover header/welcome normal and compact rendering.
- [ ] Typecheck and Vitest pass.

## Testing Requirements
- [ ] Add tests for header/welcome/app shell render and compact behavior using
      OpenTUI test utilities available in the supported runtime.
- [ ] Run `cd ui; npx tsc --noEmit` and renderer/unit tests under the TASK-002
      runtime.

## Implementation Notes
Not started.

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
