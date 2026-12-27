export type ScrollPosition = {
  offset: number;
  viewportSize: number;
  contentSize: number;
};

export function isAtBottom(
  position: ScrollPosition,
  threshold = 1,
): boolean {
  const maxOffset = Math.max(0, position.contentSize - position.viewportSize);
  return position.offset >= maxOffset - threshold;
}

export function nextStickState(
  currentlyFollowing: boolean,
  position: ScrollPosition,
  action: "new-content" | "scroll-up" | "scroll-down" | "bottom",
): boolean {
  if (action === "scroll-up") return false;
  if (action === "bottom") return true;
  if (action === "scroll-down") return isAtBottom(position);
  return currentlyFollowing;
}
