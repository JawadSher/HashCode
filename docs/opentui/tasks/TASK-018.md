# TASK-018: Implement frontend theme system and remove hardcoded colors

## Status
DONE

## Objective
Create a typed OpenTUI theme token system (dark and light at minimum, aligned
with existing HashCode theme names where practical), connect it to application
state, and eliminate inline hardcoded color values from UI components.

## Context
`ui/src/main.tsx` currently hardcodes a small color object and error color. The
migration requires consistent OpenCode-inspired visual design and working theme
switching through existing backend theme behavior.

## Dependencies
- TASK-017 must be DONE.

## Scope
### Included
- `ui/src/themes/` with semantic token definitions (background, panels, text,
  secondary, muted, accent/primary, border, success, warning, error, tool,
  approval, diff add/remove, user/assistant roles, selection/focus as needed)
  for dark and light themes plus named variants matching existing backend
  themes where reasonable.
- Theme registry with names/descriptions, lookup with default fallback, and
  mapping from backend theme names/theme events.
- Theme state handling in components/context; no hardcoded hex colors in
  component source.
- Tests for token completeness, fallback, theme switching, and no hardcoded
  palette literals in UI components.

### Excluded
- Backend theme manager/protocol changes (already uses TASK-005/007 paths; add
  protocol event fields in TASK-003 if needed).
- Full component markup/layout (TASK-019+), but update existing `main.tsx`
  colors as needed.
- Persisting preferences directly in frontend filesystem (backend owns saved
  theme state).

## Relevant Files
- New `ui/src/themes/*`
- `ui/src/main.tsx`, `ui/src/state.ts` (theme fields from TASK-017)
- `src/coding_agent/ui/theme.py` for reference names/descriptions
- Theme tests

## Implementation Requirements
- Define tokens semantically, not component-specific random colors.
- Ensure readable contrast for dark and light palettes; avoid relying solely on
  color for status (provide symbols/labels in components later).
- Support theme names the backend can emit (existing names: `opencode`,
  `monochrome`, `tokyo-night`, `catppuccin-mocha`, `dracula`, `nord`, and any
  backend additions); fallback safely for unknown names.
- No hardcoded colors in components; only theme token references.

## Acceptance Criteria
- [x] Typed theme token set and registry exist with at least dark/light and
      named variants aligned to backend theme names.
- [x] Unknown theme names fall back safely; switching updates resolved tokens.
- [x] UI components (starting with `main.tsx`) contain no hardcoded palette
      values.
- [x] Theme tests pass; typecheck and Vitest pass.

## Testing Requirements
- [x] Add theme unit tests.
- [x] Run `cd ui; npx tsc --noEmit` and `cd ui; npx vitest run`.

## Implementation Notes
- Added `ui/src/themes/tokens.ts` with the complete semantic `THEME_TOKEN_KEYS`
  set (`background`, `panel`, `panelBorder`, `text`, `primary`, `secondary`,
  `muted`, `accent`, `accentSecondary`, `border`, `success`, `warning`,
  `error`, `info`, `tool`, `approval`, `diffAdd`, `diffRemove`, `user`,
  `assistant`, `selection`, `focus`), `ThemeTokens`, `ThemeDefinition`, and
  `ThemeAppearance`.
- Added `ui/src/themes/registry.ts` with registered `opencode` (default),
  `dark`, `light`, `monochrome`, `tokyo-night`, `catppuccin-mocha`, `dracula`,
  and `nord` palettes, descriptions, default fallback lookup, normalized
  backend-name aliases (`default` -> `opencode`, case/underscore/whitespace
  handling), and filtering of backend theme lists to known unique names.
- Added `ui/src/themes/context.tsx` with `ThemeProvider`, `useTheme`, and
  `createThemeContextValue`, plus `ui/src/themes/index.ts` barrel exports.
- Updated `ui/src/state.ts` with `theme` and `availableThemes`, applying
  `hello` and `theme_updated` events through the theme registry with safe
  fallback; restored the reducer to valid TypeScript and preserved message
  streaming/tool behavior.
- Updated `ui/src/main.tsx` to wrap the application in `ThemeProvider`, consume
  semantic tokens through `useTheme`, and remove the hardcoded palette object
  and error color. Updated `ui/scripts/smoke-renderer.tsx` to use theme tokens.
- Restored `ui/src/transport.ts` to valid protocol-aligned TypeScript (typed
  JSONL decoding, sequenced frontend commands, approval correlation, lifecycle)
  so the frontend typecheck and test suite pass; added `@types/node` dev
  dependency for Node runtime APIs.

## Files Changed
- `ui/src/themes/tokens.ts` (new)
- `ui/src/themes/registry.ts` (new)
- `ui/src/themes/context.tsx` (new)
- `ui/src/themes/index.ts` (new)
- `ui/src/themes/themes.test.ts` (new)
- `ui/src/main.tsx`
- `ui/src/state.ts`
- `ui/src/transport.ts`
- `ui/scripts/smoke-renderer.tsx`
- `ui/package.json`, `ui/package-lock.json`

## Test Results
- `cd ui && npm run typecheck` (`tsc --noEmit`): PASS
- `cd ui && npm test` (`vitest run`): PASS — 3 test files, 26 tests
  - `src/protocol.test.ts`: 14 passed
  - `src/state.test.ts`: 3 passed
  - `src/themes/themes.test.ts`: 9 passed

## Remaining Issues
None for TASK-018. TASK-019+ remain gated by dependencies and require explicit
user authorization before starting.

## Completion
- Status: DONE
- Completed date: 2026-12-27
- Commit: TASK-018 implementation commit
