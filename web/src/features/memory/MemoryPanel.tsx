import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Memory } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { Badge } from "../../shared/ui/atoms/Badge";
import { Button } from "../../shared/ui/atoms/Button";
import { TapeLoader } from "../../shared/ui/atoms/TapeLoader";
import { SupplierCombobox } from "../../shared/ui/molecules/SupplierCombobox";

interface Props {
  memories: Memory[];
  savedSuppliers?: string[];
  initialSupplier?: string | null;
  loading: boolean;
  busy: boolean;
  error?: string | null;
  highlightedId?: string | null;
  onAdd(text: string, supplierName?: string): void;
  onEdit(id: string, text: string): void;
  onDelete(id: string): void;
}

type NoteScope = "general" | "supplier";

/** The same comparison the server uses for supplier names: spacing and case do not count. */
const nameKey = (name: string) => name.trim().replace(/\s+/g, " ").toLowerCase();

export function MemoryPanel({
  memories,
  savedSuppliers = [],
  initialSupplier = null,
  loading,
  busy,
  error = null,
  highlightedId = null,
  onAdd,
  onEdit,
  onDelete,
}: Props) {
  const { t, language } = useI18n();
  const [text, setText] = useState("");
  const [scope, setScope] = useState<NoteScope>(initialSupplier ? "supplier" : "general");
  const [supplier, setSupplier] = useState(initialSupplier ?? "");
  const [editing, setEditing] = useState<string | null>(null);
  const [editText, setEditText] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (initialSupplier) {
      setScope("supplier");
      setSupplier(initialSupplier);
    } else {
      setScope("general");
      setSupplier("");
    }
    setShowAll(false);
  }, [initialSupplier]);

  // Opened from one supplier, the drawer starts with the notes that apply to it.
  const relevant = initialSupplier
    ? memories.filter((memory) => !memory.supplier_name || nameKey(memory.supplier_name) === nameKey(initialSupplier))
    : memories;
  const canNarrow = relevant.length < memories.length;
  const highlightHidden = highlightedId !== null && !relevant.some((memory) => memory.id === highlightedId);
  const narrowed = canNarrow && !showAll && !highlightHidden;
  const shown = narrowed ? relevant : memories;

  useEffect(() => {
    if (!highlightedId || loading) return;
    const cards = listRef.current?.querySelectorAll<HTMLElement>("[data-memory-id]");
    const match = cards ? Array.from(cards).find((el) => el.dataset.memoryId === highlightedId) : undefined;
    match?.scrollIntoView?.({ block: "nearest" });
  }, [highlightedId, loading, memories.length]);

  const trimmedNote = text.trim();
  const trimmedSupplier = supplier.trim();
  const canSubmit = trimmedNote !== "" && (scope === "general" || trimmedSupplier !== "");

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!canSubmit) return;
    // A note for another supplier would otherwise vanish right after being added.
    if (initialSupplier && scope === "supplier" && nameKey(trimmedSupplier) !== nameKey(initialSupplier)) setShowAll(true);
    onAdd(trimmedNote, scope === "supplier" ? trimmedSupplier : undefined);
    setText("");
    if (!initialSupplier) {
      setSupplier("");
      setScope("general");
    }
  }

  const date = new Intl.DateTimeFormat(language === "es" ? "es-AR" : "en-US", { dateStyle: "medium" });

  return (
    <section className="memory-panel" aria-labelledby="memory-panel-title">
      <header className="memory-panel__header">
        <div>
          <h2 id="memory-panel-title" className="subtitle">{t("memory.title")}</h2>
          <p className="lede">{t("memory.lede")}</p>
        </div>
      </header>

      <form className="memory-note" onSubmit={submit}>
        <label htmlFor="memory-note-text">{t("memory.note.label")}</label>
        <textarea id="memory-note-text" value={text} onChange={(event) => setText(event.target.value)} rows={3} />
        <fieldset className="memory-scope" disabled={busy}>
          <legend className="memory-scope__legend">{t("memory.scope.label")}</legend>
          <div className="memory-scope__options">
            <label className={`memory-scope__option${scope === "general" ? " memory-scope__option--active" : ""}`}>
              <input
                type="radio"
                name="memory-note-scope"
                value="general"
                checked={scope === "general"}
                onChange={() => setScope("general")}
              />
              <span>{t("memory.scope.general")}</span>
            </label>
            <label className={`memory-scope__option${scope === "supplier" ? " memory-scope__option--active" : ""}`}>
              <input
                type="radio"
                name="memory-note-scope"
                value="supplier"
                checked={scope === "supplier"}
                onChange={() => setScope("supplier")}
              />
              <span>{t("memory.scope.supplier")}</span>
            </label>
          </div>
        </fieldset>
        {scope === "general" ? (
          <p className="memory-scope__hint">{t("memory.scope.generalHint")}</p>
        ) : (
          <>
            <label htmlFor="memory-note-supplier">{t("memory.supplier.label")}</label>
            <SupplierCombobox
              id="memory-note-supplier"
              value={supplier}
              suppliers={savedSuppliers}
              disabled={busy}
              onChange={setSupplier}
            />
          </>
        )}
        <Button variant="primary" type="submit" disabled={busy || !canSubmit} loading={busy && canSubmit}>{t("memory.add")}</Button>
      </form>

      {error && <p className="memory-panel__error" role="alert">{error}</p>}
      {loading ? (
        <TapeLoader text={t("common.loading")} />
      ) : memories.length === 0 ? (
        <p className="memory-panel__empty">{t("memory.empty")}</p>
      ) : (
        <div className="memory-list" ref={listRef}>
          {canNarrow && !highlightHidden && initialSupplier && (
            <div className="memory-filter">
              <p aria-live="polite">
                {narrowed ? t("memory.filter.supplier", { supplier: initialSupplier }) : t("memory.filter.all")}
              </p>
              <Button className="button--action" onClick={() => setShowAll(narrowed)}>
                {narrowed ? t("memory.filter.showAll") : t("memory.filter.showSupplier", { supplier: initialSupplier })}
              </Button>
            </div>
          )}
          {shown.length === 0 && <p className="memory-panel__empty">{t("memory.filter.empty")}</p>}
          {shown.map((memory) => (
            <article
              key={memory.id}
              data-memory-id={memory.id}
              className={`memory-card${highlightedId === memory.id ? " memory-card--highlighted" : ""}`}
              aria-label={memory.text}
            >
              <div className="memory-card__meta">
                <Badge tone={memory.source === "user_note" ? "user" : "gemma"}>
                  {t(memory.source === "user_note" ? "memory.source.note" : "memory.source.suggestion")}
                </Badge>
                {memory.supplier_name ? (
                  <span>{memory.supplier_name}</span>
                ) : (
                  <span className="memory-card__scope">{t("memory.scope.generalBadge")}</span>
                )}
                <time dateTime={memory.updated_at}>{date.format(new Date(memory.updated_at))}</time>
              </div>
              {editing === memory.id ? (
                <div className="memory-card__editor">
                  <label htmlFor={`memory-${memory.id}`}>{t("memory.text.label")}</label>
                  <textarea id={`memory-${memory.id}`} rows={3} value={editText} onChange={(event) => setEditText(event.target.value)} />
                  <div className="actions">
                    <Button variant="primary" disabled={busy || editText.trim() === ""} onClick={() => { onEdit(memory.id, editText.trim()); setEditing(null); }}>{t("memory.save")}</Button>
                    <Button disabled={busy} onClick={() => setEditing(null)}>{t("memory.cancel")}</Button>
                  </div>
                </div>
              ) : (
                <>
                  <p className="memory-card__text">{memory.text}</p>
                  {confirmDeleteId === memory.id ? (
                    <div className="memory-card__confirm" role="group" aria-label={t("memory.delete.confirm")}>
                      <p className="memory-card__confirm-text">{t("memory.delete.confirm")}</p>
                      <div className="actions">
                        <Button
                          className="button--danger"
                          disabled={busy}
                          onClick={() => { setConfirmDeleteId(null); onDelete(memory.id); }}
                        >
                          {t("memory.delete.confirmAction")}
                        </Button>
                        <Button disabled={busy} onClick={() => setConfirmDeleteId(null)}>
                          {t("memory.cancel")}
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <div className="actions">
                      <Button variant="link" disabled={busy} onClick={() => { setConfirmDeleteId(null); setEditing(memory.id); setEditText(memory.text); }}>{t("memory.edit")}</Button>
                      <Button variant="link" className="button--danger" disabled={busy} onClick={() => setConfirmDeleteId(memory.id)}>{t("memory.delete")}</Button>
                    </div>
                  )}
                </>
              )}
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
