import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";

export interface ActionMenuItem {
  id: string;
  label: string;
  /** Set apart from the others and drawn in red. */
  danger?: boolean;
  onSelect(): void;
}

interface Props {
  /** Names the trigger, which only shows three dots. */
  label: string;
  items: ActionMenuItem[];
  disabled?: boolean;
}

/** Row height plus the menu's own padding, enough to decide which way it opens. */
const ITEM_HEIGHT = 44;
const MENU_CHROME = 28;

/** A "more actions" key: the actions stay out of sight until it is pressed. */
export function ActionMenu({ label, items, disabled = false }: Props) {
  const id = useId();
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const itemRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const [open, setOpen] = useState(false);
  const [upward, setUpward] = useState(false);
  const [active, setActive] = useState(0);

  useEffect(() => {
    if (open) itemRefs.current[active]?.focus();
  }, [open, active]);

  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: PointerEvent) {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [open]);

  function show(index: number) {
    const box = triggerRef.current?.getBoundingClientRect();
    const needed = items.length * ITEM_HEIGHT + MENU_CHROME;
    setUpward(box !== undefined && window.innerHeight - box.bottom < needed && box.top > needed);
    setActive(index);
    setOpen(true);
  }

  function close() {
    setOpen(false);
    triggerRef.current?.focus();
  }

  function onTriggerKeyDown(event: KeyboardEvent) {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    event.preventDefault();
    show(event.key === "ArrowDown" ? 0 : items.length - 1);
  }

  function onMenuKeyDown(event: KeyboardEvent) {
    const last = items.length - 1;
    if (event.key === "Tab") {
      setOpen(false);
      return;
    }
    const moves: Record<string, () => void> = {
      Escape: close,
      ArrowDown: () => setActive(active === last ? 0 : active + 1),
      ArrowUp: () => setActive(active === 0 ? last : active - 1),
      Home: () => setActive(0),
      End: () => setActive(last),
    };
    const move = moves[event.key];
    if (!move) return;
    event.preventDefault();
    event.stopPropagation();
    move();
  }

  return (
    <div className="action-menu" ref={rootRef}>
      <button
        ref={triggerRef}
        type="button"
        className="icon-key action-menu__trigger"
        aria-label={label}
        title={label}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        disabled={disabled}
        onClick={() => (open ? close() : show(0))}
        onKeyDown={onTriggerKeyDown}
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
          <circle cx="5" cy="12" r="1.9" />
          <circle cx="12" cy="12" r="1.9" />
          <circle cx="19" cy="12" r="1.9" />
        </svg>
      </button>
      {open && (
        <div
          id={id}
          role="menu"
          aria-label={label}
          className={`action-menu__list${upward ? " action-menu__list--up" : ""}`}
          onKeyDown={onMenuKeyDown}
        >
          {items.map((item, index) => (
            <button
              key={item.id}
              ref={(node) => { itemRefs.current[index] = node; }}
              type="button"
              role="menuitem"
              tabIndex={-1}
              className={`action-menu__item${item.danger ? " action-menu__item--danger" : ""}`}
              onClick={() => {
                // Focus goes back to the trigger first, so whatever opens next can return to it.
                close();
                item.onSelect();
              }}
            >
              {item.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
