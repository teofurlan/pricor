import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type MouseEvent, type PointerEvent } from "react";
import { useI18n } from "../../shared/i18n";

interface Row {
  key: number;
  name: string;
}

/** How close to an edge a dragged row starts scrolling the page; the bottom one clears the save bar. */
const EDGE_TOP = 80;
const EDGE_BOTTOM = 160;
const SCROLL_STEP = 12;

/**
 * Reordering by the row's handle. A pointer drags it, moving the row as it passes the others; a
 * keyboard picks it up, moves it with the arrow keys and drops it. Escape puts it back.
 */
export function useColumnReorder<Body extends HTMLElement>(rows: Row[], onMoveTo: (key: number, index: number) => void) {
  const { t } = useI18n();
  const bodyRef = useRef<Body>(null);
  const [active, setActive] = useState<{ key: number; from: number; by: "pointer" | "keyboard" } | null>(null);
  const [announcement, setAnnouncement] = useState("");
  // Moving a row can blur its handle; that blur is not the user leaving it.
  const moving = useRef(false);
  const latest = useRef({ rows, onMoveTo });
  latest.current = { rows, onMoveTo };

  const position = (key: number) => latest.current.rows.findIndex((row) => row.key === key);

  function announce(id: "picked" | "moved" | "dropped" | "cancelled", key: number, index: number) {
    const name = latest.current.rows[position(key)]?.name.trim() || t("format.unnamed", { n: index + 1 });
    setAnnouncement(t(`format.reorder.${id}`, { name, n: index + 1, total: latest.current.rows.length }));
  }

  function moveTo(key: number, index: number) {
    if (index < 0 || index >= latest.current.rows.length || index === position(key)) return;
    moving.current = true;
    announce("moved", key, index);
    latest.current.onMoveTo(key, index);
  }

  function drop(key: number) {
    announce("dropped", key, position(key));
    setActive(null);
  }

  function cancel(key: number, from: number) {
    announce("cancelled", key, from);
    if (position(key) !== from) {
      moving.current = true;
      latest.current.onMoveTo(key, from);
    }
    setActive(null);
  }

  useLayoutEffect(() => {
    if (!moving.current) return;
    moving.current = false;
    if (active?.by === "keyboard") bodyRef.current?.querySelector<HTMLElement>(`[data-handle="${active.key}"]`)?.focus();
  }, [rows, active]);

  const dragging = active?.by === "pointer" ? active : null;
  useEffect(() => {
    if (!dragging) return;
    const { key, from } = dragging;
    let pointerY: number | null = null;
    let frame = 0;

    // The row goes after every other row whose middle the pointer has passed.
    const place = () => {
      if (pointerY === null) return;
      const others = [...(bodyRef.current?.querySelectorAll<HTMLElement>("[data-column-key]") ?? [])]
        .filter((element) => element.dataset.columnKey !== String(key));
      const index = others.filter((element) => {
        const box = element.getBoundingClientRect();
        return box.top + box.height / 2 < pointerY!;
      }).length;
      moveTo(key, index);
    };
    const scroll = () => {
      if (pointerY !== null) {
        const offset = pointerY < EDGE_TOP ? -SCROLL_STEP : pointerY > window.innerHeight - EDGE_BOTTOM ? SCROLL_STEP : 0;
        if (offset !== 0) {
          window.scrollBy(0, offset);
          place();
        }
      }
      frame = requestAnimationFrame(scroll);
    };
    const onMove = (event: globalThis.PointerEvent) => { pointerY = event.clientY; place(); };
    const onUp = () => drop(key);
    const onCancel = () => cancel(key, from);
    const onKey = (event: globalThis.KeyboardEvent) => { if (event.key === "Escape") cancel(key, from); };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onCancel);
    window.addEventListener("keydown", onKey);
    frame = requestAnimationFrame(scroll);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onCancel);
      window.removeEventListener("keydown", onKey);
    };
    // The helpers read the rows through `latest`; the listeners live as long as the drag.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dragging]);

  const handleProps = (row: Row, index: number) => ({
    "data-handle": row.key,
    "aria-pressed": active?.key === row.key,
    onPointerDown(event: PointerEvent<HTMLButtonElement>) {
      if (event.button !== 0) return;
      // Keeps the drag from selecting text on its way.
      event.preventDefault();
      setActive({ key: row.key, from: index, by: "pointer" });
      announce("picked", row.key, index);
    },
    // A click with no pointer behind it comes from Enter, Space or a screen reader.
    onClick(event: MouseEvent<HTMLButtonElement>) {
      if (event.detail !== 0) return;
      if (active?.key === row.key) return drop(row.key);
      setActive({ key: row.key, from: index, by: "keyboard" });
      announce("picked", row.key, index);
    },
    onKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
      if (active?.key !== row.key || active.by !== "keyboard") return;
      if (event.key === "Escape") {
        event.preventDefault();
        cancel(row.key, active.from);
      } else if (event.key === "ArrowUp" || event.key === "ArrowDown") {
        event.preventDefault();
        moveTo(row.key, index + (event.key === "ArrowUp" ? -1 : 1));
      }
    },
    onBlur() {
      if (!moving.current && active?.key === row.key && active.by === "keyboard") drop(row.key);
    },
  });

  return { bodyRef, activeKey: active?.key ?? null, announcement, handleProps };
}
