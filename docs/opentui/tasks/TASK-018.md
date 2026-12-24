# TASK-018: Implement frontend theme system and remove hardcoded colors

## Status
TODO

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
- [ ] Typed theme token set and registry exist with at least dark/light and
      named variants aligned to backend theme names.
- [ ] Unknown theme names fall back safely; switching updates resolved tokens.
- [ ] UI components (starting with `main.tsx`) contain no hardcoded palette
      values.
- [ ] Theme tests pass; typecheck and Vitest pass.

## Testing Requirements
- [ ] Add theme unit tests.
- [ ] Run `cd ui; npx tsc --noEmit` and `cd ui; npx vitest run`.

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
