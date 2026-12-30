import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import type { SupplierSummary } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { formatDate } from "../../shared/lib/date";
import { formatInteger } from "../../shared/lib/decimalText";
import { parseMarkup, percentText } from "../../shared/lib/markup";
import { Badge } from "../../shared/ui/atoms/Badge";
import { Button } from "../../shared/ui/atoms/Button";
import { ActionMenu, type ActionMenuItem } from "../../shared/ui/molecules/ActionMenu";

export type SupplierPanel = "markup" | "rename" | "merge" | "delete" | null;

/** Notes past these limits wait behind "show more", so one supplier cannot fill the screen. */
const NOTES_SHOWN = 2;
const NOTE_LENGTH = 160;

function shorten(text: string): string {
  return text.length > NOTE_LENGTH ? `${text.slice(0, NOTE_LENGTH).trimEnd()}…` : text;
}

export interface SupplierRowProps {
  supplier: SupplierSummary;
  allSuppliers: SupplierSummary[];
  storeMarkupPercent: string | null;
  activePanel: SupplierPanel;
  busy: boolean;
  canEditMarkup: boolean;
  error: string | null;
  onTogglePanel(panel: SupplierPanel): void;
  onSaveMarkup(supplier: string, markup: string | null): void;
  onRename(supplier: string, newName: string): void;
  onMerge(source: string, target: string): void;
  onDelete(supplier: string): void;
  onOpenNotesForSupplier?: (supplierName: string) => void;
}

export function SupplierRow({
  supplier,
  allSuppliers,
  storeMarkupPercent,
  activePanel,
  busy,
  canEditMarkup,
  error,
  onTogglePanel,
  onSaveMarkup,
  onRename,
  onMerge,
  onDelete,
  onOpenNotesForSupplier,
}: SupplierRowProps) {
  const { t, language } = useI18n();
  const id = useId();
  const others = allSuppliers.filter((item) => item.name !== supplier.name);

  const ownMarkup = percentText(supplier.markup_percent, language);
  const storeMarkup = percentText(storeMarkupPercent, language);

  const [markupDraft, setMarkupDraft] = useState(ownMarkup);
  const [renameDraft, setRenameDraft] = useState(supplier.name);
  const [mergeTargetName, setMergeTargetName] = useState("");
  const [clearing, setClearing] = useState(false);
  const [allNotes, setAllNotes] = useState(false);
  const mergeDialogRef = useRef<HTMLFormElement>(null);
  const deleteDialogRef = useRef<HTMLDivElement>(null);
  const rowRef = useRef<HTMLElement>(null);
  const hadPanel = useRef(false);

  // Closing a panel removes the focused control; keep the keyboard on this supplier.
  useEffect(() => {
    if (hadPanel.current && activePanel === null && document.activeElement === document.body) {
      rowRef.current?.querySelector<HTMLElement>("[aria-haspopup='menu']")?.focus();
    }
    hadPanel.current = activePanel !== null;
  }, [activePanel]);

  useEffect(() => {
    if (activePanel === "markup") setMarkupDraft(ownMarkup);
    if (activePanel === "rename") setRenameDraft(supplier.name);
    if (activePanel === "merge") {
      // Which supplier survives is the user's decision: nothing is chosen in advance.
      setMergeTargetName("");
      mergeDialogRef.current?.focus();
    }
    if (activePanel === "delete") {
      deleteDialogRef.current?.focus();
    }
    // Reset drafts and focus alert dialogs when switching panels or supplier data changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activePanel, supplier.name, ownMarkup]);

  const mergeTarget = others.find((item) => item.name === mergeTargetName) ?? null;
  // Choosing who stays adds the list of consequences: keep the confirm button in view.
  useEffect(() => {
    if (mergeTargetName) mergeDialogRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [mergeTargetName]);
  const markupInvalid = markupDraft.trim() !== "" && parseMarkup(markupDraft) === null;
  const trimmedRename = renameDraft.trim();
  const renameUnchanged = trimmedRename === "" || trimmedRename === supplier.name;

  function onPanelKeyDown(event: KeyboardEvent<HTMLElement>) {
    if (event.key === "Escape" && !busy) {
      event.preventDefault();
      onTogglePanel(null);
    }
  }

  function submitMarkup(event: FormEvent) {
    event.preventDefault();
    if (parseMarkup(markupDraft) !== null) {
      setClearing(false);
      onSaveMarkup(supplier.name, markupDraft.trim());
    }
  }

  function submitRename(event: FormEvent) {
    event.preventDefault();
    if (!renameUnchanged) {
      onRename(supplier.name, trimmedRename);
    }
  }

  function submitMerge(event: FormEvent) {
    event.preventDefault();
    if (mergeTarget) {
      onMerge(supplier.name, mergeTarget.name);
    }
  }

  const deleteItems: string[] = [];
  if (supplier.plan_versions > 0) {
    deleteItems.push(
      t(supplier.plan_versions === 1 ? "suppliers.delete.item.plans.one" : "suppliers.delete.item.plans.other", {
        count: formatInteger(supplier.plan_versions, language),
      }),
    );
  }
  if (supplier.import_count > 0) {
    deleteItems.push(
      t(supplier.import_count === 1 ? "suppliers.delete.item.lists.one" : "suppliers.delete.item.lists.other", {
        count: formatInteger(supplier.import_count, language),
      }),
    );
  }
  if (ownMarkup) {
    deleteItems.push(t("suppliers.delete.item.markup", { pct: ownMarkup }));
  }
  if (supplier.store_links_count > 0) {
    deleteItems.push(
      t(
        supplier.store_links_count === 1 ? "suppliers.delete.item.links.one" : "suppliers.delete.item.links.other",
        { count: formatInteger(supplier.store_links_count, language) },
      ),
    );
  }
  if (supplier.notes.length > 0) {
    deleteItems.push(
      t(supplier.notes.length === 1 ? "suppliers.delete.item.notes.one" : "suppliers.delete.item.notes.other", {
        count: formatInteger(supplier.notes.length, language),
      }),
    );
  }
  if (supplier.sessions_count > 0) {
    deleteItems.push(
      t(
        supplier.sessions_count === 1 ? "suppliers.delete.item.sessions.one" : "suppliers.delete.item.sessions.other",
        { count: formatInteger(supplier.sessions_count, language) },
      ),
    );
  }
  if (supplier.compared_products_count > 0) {
    deleteItems.push(
      t(
        supplier.compared_products_count === 1
          ? "suppliers.delete.item.compared.one"
          : "suppliers.delete.item.compared.other",
        { count: formatInteger(supplier.compared_products_count, language) },
      ),
    );
  }

  const mergeImpacts: string[] = [];
  if (mergeTarget) {
    if (supplier.import_count > 0) {
      mergeImpacts.push(
        t(
          supplier.import_count === 1 ? "suppliers.merge.impactHistory.one" : "suppliers.merge.impactHistory.other",
          { count: formatInteger(supplier.import_count, language), target: mergeTarget.name },
        ),
      );
    }
    if (supplier.notes.length > 0) {
      mergeImpacts.push(
        t(supplier.notes.length === 1 ? "suppliers.merge.impactNotes.one" : "suppliers.merge.impactNotes.other", {
          count: formatInteger(supplier.notes.length, language),
          target: mergeTarget.name,
        }),
      );
    }
    if (supplier.plan_versions > 0 && mergeTarget.plan_versions > 0) {
      mergeImpacts.push(
        t("suppliers.merge.impactPlanKeep", { source: supplier.name, target: mergeTarget.name }),
      );
    }
    if (ownMarkup) {
      const targetOwnMarkup = percentText(mergeTarget.markup_percent, language);
      if (targetOwnMarkup) {
        mergeImpacts.push(
          t("suppliers.merge.impactMarkupKeep", {
            source: supplier.name,
            target: mergeTarget.name,
            sourcePct: ownMarkup,
            targetPct: targetOwnMarkup,
          }),
        );
      } else {
        mergeImpacts.push(
          t("suppliers.merge.impactMarkupInherit", {
            source: supplier.name,
            target: mergeTarget.name,
            sourcePct: ownMarkup,
          }),
        );
      }
    }
    if (supplier.sessions_count > 0) {
      mergeImpacts.push(
        t(
          supplier.sessions_count === 1 ? "suppliers.merge.impactSessions.one" : "suppliers.merge.impactSessions.other",
          { count: formatInteger(supplier.sessions_count, language), target: mergeTarget.name },
        ),
      );
    }
    if (supplier.store_links_count > 0) {
      mergeImpacts.push(
        t(
          supplier.store_links_count === 1 ? "suppliers.merge.impactLinks.one" : "suppliers.merge.impactLinks.other",
          {
            count: formatInteger(supplier.store_links_count, language),
            source: supplier.name,
            target: mergeTarget.name,
          },
        ),
      );
    }
    if (supplier.compared_products_count > 0) {
      mergeImpacts.push(
        t(
          supplier.compared_products_count === 1
            ? "suppliers.merge.impactCompared.one"
            : "suppliers.merge.impactCompared.other",
          {
            count: formatInteger(supplier.compared_products_count, language),
            source: supplier.name,
            target: mergeTarget.name,
          },
        ),
      );
    }
  }

  const actions: ActionMenuItem[] = [];
  if (canEditMarkup) {
    actions.push({ id: "markup", label: t("suppliers.action.markup"), onSelect: () => onTogglePanel("markup") });
  }
  if (onOpenNotesForSupplier) {
    actions.push({
      id: "notes",
      label: t(supplier.notes.length > 0 ? "suppliers.notes.manage" : "suppliers.notes.add"),
      onSelect: () => onOpenNotesForSupplier(supplier.name),
    });
  }
  actions.push({ id: "rename", label: t("suppliers.action.rename"), onSelect: () => onTogglePanel("rename") });
  if (others.length > 0) {
    actions.push({ id: "merge", label: t("suppliers.action.merge"), onSelect: () => onTogglePanel("merge") });
  }
  actions.push({
    id: "delete",
    label: t("suppliers.action.delete"),
    danger: true,
    onSelect: () => onTogglePanel("delete"),
  });

  const notes = allNotes ? supplier.notes : supplier.notes.slice(0, NOTES_SHOWN);
  const hiddenNotes = supplier.notes.length - NOTES_SHOWN;
  const notesAreCut = hiddenNotes > 0 || supplier.notes.some((note) => note.text.length > NOTE_LENGTH);
  const showMoreLabel =
    hiddenNotes > 1
      ? t("suppliers.notes.more.other", { count: formatInteger(hiddenNotes, language) })
      : t(hiddenNotes === 1 ? "suppliers.notes.more.one" : "suppliers.notes.full");

  return (
    <article ref={rowRef} data-supplier={supplier.name} className="supplier-row" aria-label={supplier.name}>
      <div className="supplier-row__head">
        <div className="supplier-row__identity">
          <h2 className="supplier-row__name">{supplier.name}</h2>
          <p className="supplier-row__meta">
            <span>
              {supplier.last_import_at
                ? t("suppliers.lastList", { date: formatDate(supplier.last_import_at) })
                : t("suppliers.noLists")}
            </span>
            {supplier.import_count > 0 && (
              <>
                <span aria-hidden="true">·</span>
                <span>
                  {t(supplier.import_count === 1 ? "suppliers.lists.one" : "suppliers.lists.other", {
                    count: formatInteger(supplier.import_count, language),
                  })}
                </span>
              </>
            )}
            <span aria-hidden="true" className="supplier-row__markup-sep">·</span>
            <span className={`supplier-row__markup${ownMarkup ? " supplier-row__markup--own" : ""}`}>
              {ownMarkup
                ? t("suppliers.markup.own", { pct: ownMarkup })
                : storeMarkup
                  ? t("suppliers.markup.store", { pct: storeMarkup })
                  : t("suppliers.markup.none")}
            </span>
          </p>
        </div>
        <ActionMenu
          label={t("suppliers.actions", { supplier: supplier.name })}
          items={actions}
          disabled={busy}
        />
      </div>

      {supplier.notes.length > 0 && (
        <ul className="supplier-notes" id={`${id}-notes`}>
          {notes.map((note) => (
            <li key={note.id} className="supplier-notes__item">
              <Badge tone={note.source === "user_note" ? "user" : "gemma"}>
                {t(note.source === "user_note" ? "memory.source.note" : "memory.source.suggestion")}
              </Badge>
              <span className="supplier-notes__text">{allNotes ? note.text : shorten(note.text)}</span>
            </li>
          ))}
        </ul>
      )}
      {notesAreCut && (
        <Button
          className="button--action supplier-row__more"
          aria-expanded={allNotes}
          aria-controls={`${id}-notes`}
          onClick={() => setAllNotes((shown) => !shown)}
        >
          {allNotes ? t("suppliers.notes.less") : showMoreLabel}
        </Button>
      )}

      {activePanel === "markup" && (
        <form className="supplier-panel" aria-label={t("suppliers.action.markup")} onSubmit={submitMarkup} onKeyDown={onPanelKeyDown}>
          <label htmlFor={`${id}-markup`}>{t("supplierMarkup.label", { supplier: supplier.name })}</label>
          <div className="supplier-panel__controls supplier-panel__controls--short">
            <input
              id={`${id}-markup`}
              inputMode="decimal"
              autoComplete="off"
              autoFocus
              maxLength={9}
              value={markupDraft}
              aria-invalid={markupInvalid}
              aria-describedby={markupInvalid ? `${id}-markup-err` : `${id}-markup-hint`}
              onChange={(event) => setMarkupDraft(event.target.value)}
            />
            <Button variant="primary" type="submit" loading={busy && !clearing} disabled={busy || parseMarkup(markupDraft) === null}>
              {t("supplierMarkup.save")}
            </Button>
            {ownMarkup && (
              <Button
                loading={busy && clearing}
                disabled={busy}
                onClick={() => {
                  setClearing(true);
                  onSaveMarkup(supplier.name, null);
                }}
              >
                {storeMarkup ? t("suppliers.markup.useStore", { pct: storeMarkup }) : t("supplierMarkup.remove")}
              </Button>
            )}
            <Button disabled={busy} onClick={() => onTogglePanel(null)}>
              {t("supplierMarkup.cancel")}
            </Button>
          </div>
          {markupInvalid ? (
            <p id={`${id}-markup-err`} className="output-format__issue">{t("pricing.error.markup")}</p>
          ) : (
            <p id={`${id}-markup-hint`} className="field__hint">{t("suppliers.markup.hint")}</p>
          )}
          {error && <p role="alert" className="output-format__issue">{error}</p>}
        </form>
      )}

      {activePanel === "rename" && (
        <form className="supplier-panel" aria-label={t("suppliers.action.rename")} onSubmit={submitRename} onKeyDown={onPanelKeyDown}>
          <label htmlFor={`${id}-rename`}>{t("suppliers.rename.label", { supplier: supplier.name })}</label>
          <div className="supplier-panel__controls">
            <input
              id={`${id}-rename`}
              autoComplete="off"
              autoFocus
              value={renameDraft}
              aria-describedby={`${id}-rename-hint`}
              onChange={(event) => setRenameDraft(event.target.value)}
            />
            <Button variant="primary" type="submit" loading={busy} disabled={busy || renameUnchanged}>
              {t("suppliers.rename.save")}
            </Button>
            <Button disabled={busy} onClick={() => onTogglePanel(null)}>
              {t("memory.cancel")}
            </Button>
          </div>
          <p id={`${id}-rename-hint`} className="field__hint">{t("suppliers.rename.hint")}</p>
          {error && <p role="alert" className="output-format__issue">{error}</p>}
        </form>
      )}

      {activePanel === "merge" && others.length > 0 && (
        <form
          ref={mergeDialogRef}
          tabIndex={-1}
          className="supplier-panel supplier-panel--warn"
          role="group"
          aria-labelledby={`${id}-merge-title`}
          onSubmit={submitMerge}
          onKeyDown={onPanelKeyDown}
        >
          <h3 id={`${id}-merge-title`} className="supplier-panel__title">
            {t("suppliers.merge.title", { supplier: supplier.name })}
          </h3>
          <div className="supplier-panel__field">
            <label htmlFor={`${id}-merge-target`}>{t("suppliers.merge.targetLabel")}</label>
            <select
              id={`${id}-merge-target`}
              value={mergeTarget?.name ?? ""}
              disabled={busy}
              onChange={(event) => setMergeTargetName(event.target.value)}
            >
              <option value="" disabled>{t("suppliers.merge.choose")}</option>
              {others.map((candidate) => (
                <option key={candidate.name} value={candidate.name}>
                  {candidate.name}
                </option>
              ))}
            </select>
          </div>
          {mergeTarget && (
            <>
              <p className="supplier-panel__intro">{t("suppliers.merge.impactHeading")}</p>
              <ul className="supplier-panel__impact">
                {mergeImpacts.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
              <p className="supplier-panel__warning">
                {t("suppliers.merge.warning", { source: supplier.name })}
              </p>
            </>
          )}
          {error && <p role="alert" className="output-format__issue">{error}</p>}
          <div className="actions">
            <Button type="submit" className="button--danger" loading={busy} disabled={busy || !mergeTarget}>
              {mergeTarget ? t("suppliers.merge.confirm", { target: mergeTarget.name }) : t("suppliers.merge.confirmEmpty")}
            </Button>
            <Button disabled={busy} onClick={() => onTogglePanel(null)}>
              {t("memory.cancel")}
            </Button>
          </div>
        </form>
      )}

      {activePanel === "delete" && (
        <div
          ref={deleteDialogRef}
          tabIndex={-1}
          className="supplier-panel supplier-panel--danger"
          role="group"
          aria-labelledby={`${id}-delete-title`}
          onKeyDown={onPanelKeyDown}
        >
          <h3 id={`${id}-delete-title`} className="supplier-panel__title supplier-panel__title--danger">
            {t("suppliers.delete.title", { supplier: supplier.name })}
          </h3>
          <p className="supplier-panel__intro">{t("suppliers.delete.intro")}</p>
          <ul className="supplier-panel__impact">
            {deleteItems.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <p className="supplier-panel__note">{t("suppliers.delete.generalSafe")}</p>
          {error && <p role="alert" className="output-format__issue">{error}</p>}
          <div className="actions">
            <Button
              className="button--danger"
              loading={busy}
              disabled={busy}
              onClick={() => onDelete(supplier.name)}
            >
              {t("suppliers.delete.confirm")}
            </Button>
            <Button disabled={busy} onClick={() => onTogglePanel(null)}>
              {t("memory.cancel")}
            </Button>
          </div>
        </div>
      )}
    </article>
  );
}
