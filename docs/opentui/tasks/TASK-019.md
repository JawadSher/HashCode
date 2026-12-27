# TASK-019: Build responsive OpenTUI application shell, header, and welcome screen

## Status
DONE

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
- [x] Application shell, header, and welcome screen are modular and driven by
      real state props and theme tokens.
- [x] Compact/narrow layout hides nonessential metadata without breaking layout.
- [x] `main.tsx` composes the shell cleanly with obvious hooks for later regions.
- [x] Component/smoke tests cover header/welcome normal and compact rendering.
- [x] Typecheck and Vitest pass.

## Testing Requirements
- [x] Add tests for header/welcome/app shell render and compact behavior using
      OpenTUI test utilities available in the supported runtime.
- [x] Run `cd ui; npx tsc --noEmit` and renderer/unit tests under the TASK-002
      runtime.

## Implementation Notes
- Inspected installed `@opentui/core` 0.9.19 and `@opentui/react` 0.9.19 types
  before coding. Used supported props: `flexDirection`, `justifyContent`,
  `alignItems`, `flexGrow`, `flexShrink`, `overflow="hidden"`, `width`/`height`,
  `padding*`, `margin*`, `border={["bottom"]}`, `borderStyle`, `borderColor`,
  `backgroundColor`, `fg`, `wrapMode`, `truncate`, and `id`.
- Added `ui/src/app/layout.ts` with pure `resolveResponsiveLayout(width, height)`
  implementing the 56x18 compact baseline, narrow/short flags, reduced padding,
  and visibility decisions for header metadata/session and welcome context/hints.
- Added `ui/src/components/Header.tsx`:
  - `Header` connects `useTheme()` and `useTerminalDimensions()`.
  - `HeaderView` renders brand/subtitle and model/provider/mode/session metadata
    with loading fallbacks (`Model loading`, `Provider loading`,
    `session loading`).
  - Compact layouts hide subtitle/metadata/session and bottom border.
- Added `ui/src/components/Welcome.tsx`:
  - `Welcome` connects theme and terminal dimensions.
  - `WelcomeView` renders brand, prompt, project directory/mode context, and
    `/help` hints; compact layouts hide nonessential hints/context.
- Added `ui/src/app/AppShell.tsx`:
  - `AppShellView` composes `HeaderView`, primary content (`conversation`
    override or default `WelcomeView`), optional `composer` slot, and optional
    `statusBar` slot with stable region IDs (`app-shell`, `app-header`,
    `content-region`, `composer-region`, `status-region`).
  - `AppShell` connects theme and terminal dimensions.
- Added `ui/src/app/App.tsx` as the hook-free app composition root with optional
  `state` prop defaulting to `initialState`; wraps `AppShell` in `ThemeProvider`
  and passes `Welcome` as the current conversation body. No `useState` state
  copy remains.
- Simplified `ui/src/main.tsx` to renderer bootstrap only.
- Added `ui/src/app/app-shell.test.ts` with responsive layout, pure view-tree
  rendering, empty-state fallback, compact behavior, theme-token surface, and
  composition-slot coverage.
- Added `ui/scripts/smoke-shell.tsx` and `npm run smoke:shell` to render the real
  `App` through the OpenTUI test renderer at wide and compact terminal sizes,
  asserting visible and hidden content in actual captured frames.
- Updated the TASK-018 UI color-hygiene test to follow the shell composition
  root after moving theme usage out of `main.tsx`.

## Files Changed
- `ui/src/app/layout.ts` (new)
- `ui/src/app/AppShell.tsx` (new)
- `ui/src/app/App.tsx` (new)
- `ui/src/app/index.ts` (new)
- `ui/src/app/app-shell.test.ts` (new)
- `ui/src/components/Header.tsx` (new)
- `ui/src/components/Welcome.tsx` (new)
- `ui/src/components/index.ts` (new)
- `ui/scripts/smoke-shell.tsx` (new)
- `ui/src/main.tsx`
- `ui/src/themes/themes.test.ts`
- `ui/package.json`
- `docs/opentui/tasks/TASK-019.md`
- `docs/opentui/TASK_BOARD.md`
- `docs/opentui/CURRENT_TASK.md`

## Test Results
- `cd ui && npm run typecheck` (`tsc --noEmit`): PASS
- `cd ui && npm test` (`vitest run`): PASS — 4 test files, 37 tests
  - `src/protocol.test.ts`: 14 passed
  - `src/state.test.ts`: 3 passed
  - `src/themes/themes.test.ts`: 9 passed
  - `src/app/app-shell.test.ts`: 11 passed
- `cd ui && npx bun@1.5.0 scripts/smoke-shell.tsx` (OpenTUI test renderer,
  wide and compact): PASS — `OpenTUI shell smoke PASS`
- `cd ui && npx bun@1.5.0 scripts/smoke-renderer.tsx`: PASS — `OpenTUI renderer
  smoke PASS`
- Existing backend regression suite remains green (72 tests).

## Remaining Issues
None for TASK-019. TASK-020+ require separate authorization.

## Completion
- Status: DONE
- Completed date: 2026-12-27
- Commit: TASK-019 implementation commit
