/**
 * Calls `close` when the reader leaves an open menu: Escape, or a press or the focus outside `root`.
 * `byKey` tells Escape apart, because only then the focus goes back to what opened the menu.
 */
export function onDismiss(root: HTMLElement, close: (byKey: boolean) => void): () => void {
  const leave = (event: Event) => {
    if (event.target instanceof Node && !root.contains(event.target)) close(false);
  };
  const escape = (event: KeyboardEvent) => {
    if (event.key === "Escape") close(true);
  };
  document.addEventListener("pointerdown", leave);
  document.addEventListener("focusin", leave);
  document.addEventListener("keydown", escape);
  return () => {
    document.removeEventListener("pointerdown", leave);
    document.removeEventListener("focusin", leave);
    document.removeEventListener("keydown", escape);
  };
}
