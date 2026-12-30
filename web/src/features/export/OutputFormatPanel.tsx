import { useEffect, useId, useRef, useState } from "react";
import type { FileStyle, OutputColumnDefinition, OutputFormat, OutputKind } from "../../shared/api/types";
import { useI18n, type TextKey } from "../../shared/i18n";
import { defaultKind, suggestSource } from "./outputKind";
import { Button } from "../../shared/ui/atoms/Button";
import { TapeLoader } from "../../shared/ui/atoms/TapeLoader";
import { usePendingAction } from "../../shared/ui/atoms/usePendingAction";
import { OutputColumnsTable, nameInputId, type Row } from "./OutputColumnsTable";
import { FileStyleControl } from "./FileStyleControl";
import { NO_PRICING, PricingControl, draftFrom, parseMarkup, parseVat, pricingOf, type PricingChange, type PricingDraft } from "./PricingControl";
import { PrivacyNotice } from "../../shared/ui/molecules/PrivacyNotice";

/** The computed selling price, offered as a column source only once a markup is set. */
const SELLING_PRICE_SOURCE = "field:selling_price";

interface Props {
  format: OutputFormat | null;
  loading: boolean;
  busy: boolean;
  error: string | null;
  /** The product file's fields a column can take its value from, in file order. */
  fields: string[];
  onUpload(file: File): void;
  /**
   * Saves what changed: exactly these columns, in this order, become the confirmed format, and the
   * pricing and the file style become the stored ones. A part that did not change is null.
   */
  onSave(changes: { columns: OutputColumnDefinition[] | null; pricing: PricingChange | null; fileStyle: FileStyle | null }): void;
  onRemove(): void;
  /** Removes the store-wide markup on cost at once. */
  onSavePricing(pricing: PricingChange): void;
  /** Whether there are edits that leaving the editor would lose. */
  onDirtyChange?(dirty: boolean): void;
  /** Undoes the changes to the standard columns; absent when there are none. */
  onResetStandard?(): void;
}

/** What the rows are built from; the markup is not part of it. */
function layoutOf(format: OutputFormat | null) {
  return format && { name: format.name, state: format.state, columns: format.columns, fit: format.fit };
}

function rowsFrom(format: OutputFormat | null, nextKey: () => number): Row[] {
  if (!format) return [];
  return format.columns.map((column) => {
    const source = column.source ?? column.proposal.source;
    const constant = source.startsWith("constant:");
    return {
      key: nextKey(),
      name: column.name,
      kind: constant ? "constant" : source,
      type: column.kind ?? defaultKind(source),
      fixed: constant ? source.slice("constant:".length) : "",
      // A hand-made column has no template behind it, even after it is saved.
      template: column.proposal.proposed_by === "user" ? null : column,
    };
  });
}

function definition(row: Row): OutputColumnDefinition {
  return {
    name: row.name.trim(),
    source: row.kind === "constant" ? `constant:${row.fixed.trim()}` : row.kind,
    template_index: row.template ? row.template.index : null,
    kind: row.type,
  };
}

/** Compares percentages by value: the draft shows "30,5" in Spanish while the server stores "30.5". */
function samePercent(typed: string | null, stored: string | null, parse: (text: string) => number | null): boolean {
  return typed === null || stored === null ? typed === stored : parse(typed) === parse(stored);
}

/** What keeps a row from being saved; a repeated name is flagged on the later column only. */
function problem(row: Row, earlier: Row[]): TextKey | null {
  const name = row.name.trim().toLocaleLowerCase();
  if (name === "") return "format.error.name";
  if (earlier.some((other) => other.name.trim().toLocaleLowerCase() === name)) return "format.error.duplicate";
  if (row.kind === "constant" && row.fixed.trim() === "") return "format.error.fixed";
  return null;
}

/**
 * The columns of the products file. The user loads a template (Gemma or a rule proposes where
 * each column comes from), adds columns by hand, or both. The file has exactly these columns,
 * in this order, and only once the user saves them.
 */
export function OutputFormatPanel({ format, loading, busy, error, fields, onUpload, onSave, onRemove, onSavePricing, onDirtyChange, onResetStandard }: Props) {
  const { t, language } = useI18n();
  const pending = usePendingAction<"upload" | "save" | "remove">(busy);
  const fileId = useId();
  const hintId = useId();
  const titleId = useId();
  const keys = useRef(0);
  const nextKey = () => ++keys.current;
  const [file, setFile] = useState<File | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const [dragOver, setDragOver] = useState(false);
  // The user vouched for a template that did not look like a products file.
  const [vouched, setVouched] = useState(false);
  const [rows, setRows] = useState<Row[]>(() => rowsFrom(format, nextKey));
  // A new or saved format from the server replaces the rows being edited.
  const [shown, setShown] = useState(format);
  if (format !== shown) {
    setShown(format);
    // A pricing change returns the same columns; the edits in progress stay.
    if (JSON.stringify(layoutOf(format)) !== JSON.stringify(layoutOf(shown))) {
      setVouched(false);
      setRows(rowsFrom(format, nextKey));
    }
  }

  // The markup being edited; a pricing change from the server replaces it.
  const [draft, setDraft] = useState<PricingDraft>(() => draftFrom(format?.pricing ?? NO_PRICING, language));
  const [shownPricing, setShownPricing] = useState(format?.pricing);
  if (format?.pricing !== shownPricing) {
    setShownPricing(format?.pricing);
    setDraft(draftFrom(format?.pricing ?? NO_PRICING, language));
  }

  // The file style being edited; a style from the server replaces it.
  const storedStyle: FileStyle = format?.file_style ?? "standard";
  const [fileStyle, setFileStyle] = useState<FileStyle>(storedStyle);
  const [shownStyle, setShownStyle] = useState(storedStyle);
  if (storedStyle !== shownStyle) {
    setShownStyle(storedStyle);
    setFileStyle(storedStyle);
  }

  const available = format?.fields ?? fields;
  // The selling price needs a stored markup; a column that already uses it keeps its option.
  const markupSet = format?.pricing?.markup_percent != null;
  const sellingPrice = format?.selling_price_source ?? SELLING_PRICE_SOURCE;
  const problems = rows.map((row, index) => problem(row, rows.slice(0, index)));
  const definitions = rows.map(definition);
  const saved = format?.state === "confirmed" ? rowsFrom(format, () => 0).map(definition) : null;
  const unchanged = saved !== null && JSON.stringify(saved) === JSON.stringify(definitions);
  const columnsChanged = rows.length > 0 && !unchanged;
  const columnsValid = problems.every((item) => item === null);
  // Before a format is saved there is nowhere to store a markup.
  const draftInvalid = format !== null && draft.markup.trim() !== "" &&
    (parseMarkup(draft.markup) === null || (draft.vat !== null && parseVat(draft.vat) === null));
  const draftPricing = pricingOf(draft);
  const storedPricing = format?.pricing ?? NO_PRICING;
  const pricingChanged = format !== null && !draftInvalid && (
    !samePercent(draftPricing.markup_percent, storedPricing.markup_percent, parseMarkup) ||
    !samePercent(draftPricing.vat_percent, storedPricing.vat_percent, parseVat) ||
    draftPricing.round_up_to !== storedPricing.round_up_to
  );
  const styleChanged = format !== null && fileStyle !== storedStyle;
  const canSave = !busy && columnsValid && !draftInvalid && (columnsChanged || pricingChanged || styleChanged);

  // A proposal the server already holds survives leaving; only what was changed here would be lost.
  const edited = JSON.stringify(rowsFrom(format, () => 0).map(definition)) !== JSON.stringify(definitions);
  const dirty = edited || draftInvalid || pricingChanged || styleChanged;
  useEffect(() => { onDirtyChange?.(dirty); }, [dirty, onDirtyChange]);
  useEffect(() => () => onDirtyChange?.(false), [onDirtyChange]);

  // A column added at the end of a long table is brought into view, ready for its name.
  const addedKey = useRef<number | null>(null);
  useEffect(() => {
    if (addedKey.current === null) return;
    const input = document.getElementById(nameInputId(titleId, addedKey.current));
    addedKey.current = null;
    input?.scrollIntoView?.({ block: "center" });
    input?.focus({ preventScroll: true });
  }, [rows, titleId]);

  /** A chosen or dropped file is read at once; there is no separate "read" step. */
  function chooseFile(chosen: File | null) {
    setFile(chosen);
    if (!chosen) return;
    pending.mark("upload");
    onUpload(chosen);
  }

  function edit(key: number, change: Partial<Row>) {
    setRows((current) => current.map((row) => (row.key === key ? { ...row, ...change } : row)));
  }

  /**
   * A field implies a type. A fixed value or an empty column keeps a type the user chose, but drops
   * one that was only implied by the field it replaces.
   */
  function chooseSource(row: Row, kind: string) {
    if (kind.startsWith("field:")) return edit(row.key, { kind, type: defaultKind(kind) });
    const implied = row.kind.startsWith("field:") && row.type === defaultKind(row.kind);
    edit(row.key, { kind, type: implied ? "text" : row.type });
  }

  /** A type suggests where its value comes from, unless the source already fits or was set by hand. */
  function chooseType(row: Row, type: OutputKind) {
    const suggestion = suggestSource(type, row.kind);
    edit(row.key, suggestion !== null && (suggestion === "empty" || available.includes(suggestion.slice("field:".length))) ? { type, kind: suggestion } : { type });
  }

  function wrongFile() {
    setFile(null);
    if (fileInput.current) fileInput.current.value = "";
    pending.mark("remove");
    onRemove();
  }

  function move(index: number, offset: number) {
    setRows((current) => {
      const next = [...current];
      [next[index], next[index + offset]] = [next[index + offset], next[index]];
      return next;
    });
  }

  function moveTo(key: number, index: number) {
    setRows((current) => {
      const next = current.filter((row) => row.key !== key);
      const moved = current.find((row) => row.key === key);
      if (moved) next.splice(index, 0, moved);
      return next;
    });
  }

  function add() {
    const kind = `field:${available[0]}`;
    const key = nextKey();
    addedKey.current = key;
    setRows((current) => [...current, { key, name: "", kind, type: defaultKind(kind), fixed: "", template: null }]);
  }

  function reset() {
    if (format) {
      pending.mark("remove");
      onRemove();
    } else {
      setRows([]);
    }
  }

  if (loading) return <TapeLoader text={t("common.loading")} />;

  const state = rows.length === 0 ? "standard" : unchanged && !pricingChanged && !styleChanged ? "confirmed" : "proposed";
  const pricingOnly = rows.length > 0 && unchanged && pricingChanged && !styleChanged;
  const styleOnly = rows.length > 0 && unchanged && styleChanged;
  const blocked = format?.fit?.mismatch === true && !vouched;

  return (
    <section className="output-format stack" aria-labelledby={titleId}>
      <header>
        <h2 className="subtitle" id={titleId}>{t("format.title")}</h2>
        <p className="lede">{t("format.lede")}</p>
      </header>

      <div className="field field--file">
        <label className="field__label" htmlFor={fileId}>{t("format.file")}</label>
        <div
          className={`dropzone${dragOver ? " dropzone--active" : ""}`}
          onClick={() => { if (!busy) fileInput.current?.click(); }}
          onDragOver={(event) => { event.preventDefault(); setDragOver(true); }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(event) => {
            event.preventDefault();
            setDragOver(false);
            const dropped = event.dataTransfer.files?.[0];
            if (dropped && !busy) chooseFile(dropped);
          }}
        >
          <input
            id={fileId}
            ref={fileInput}
            type="file"
            className="sr-only"
            accept=".csv,.xls,.xlsx,.xlsm,.pdf"
            aria-describedby={hintId}
            disabled={busy}
            onChange={(event) => chooseFile(event.target.files?.[0] ?? null)}
          />
          {pending.isLoading("upload") ? (
            <TapeLoader size="small" text={t("format.reading")} />
          ) : dragOver ? (
            <p className="dropzone__main dropzone__main--active">{t("upload.dropActive")}</p>
          ) : file ? (
            <div className="dropzone__selected" aria-live="polite">
              <div className="dropzone__fileinfo"><span className="dropzone__filename">{file.name}</span></div>
              <button type="button" className="button button--key button--choose" disabled={busy} onClick={(event) => { event.stopPropagation(); fileInput.current?.click(); }}>
                {t("upload.changeFile")}
              </button>
            </div>
          ) : (
            <div className="dropzone__prompt">
              <p className="dropzone__main">{t("format.drop")}</p>
              <div className="dropzone__sub">
                <span className="dropzone__or">{t("upload.or")}</span>
                <button type="button" className="button button--key button--choose" disabled={busy} onClick={(event) => { event.stopPropagation(); fileInput.current?.click(); }}>
                  {t("upload.choose")}
                </button>
              </div>
            </div>
          )}
        </div>
        <span id={hintId} className="field__hint">{t("format.fileHint")}</span>
        <PrivacyNotice notice="privacy.notice.list" />
      </div>

      {error && <p className="memory-panel__error" role="alert">{error}</p>}

      {format && format.name !== "" && <p className="hint">{t("format.template", { name: format.name })}</p>}

      {blocked && format?.fit && (
        <div className="output-format__mismatch" role="alert">
          <p>{format.fit.unmatched.length > 0
            ? t("format.mismatch", { matched: format.fit.matched, total: format.fit.total, list: format.fit.unmatched.join(", ") })
            : t("format.mismatchNoList", { matched: format.fit.matched, total: format.fit.total })}</p>
          <div className="actions">
            <Button variant="primary" disabled={busy} onClick={() => setVouched(true)}>{t("format.mismatch.yes")}</Button>
            <Button className="button--decline" disabled={busy} loading={pending.isLoading("remove")} onClick={wrongFile}>{t("format.mismatch.no")}</Button>
          </div>
        </div>
      )}

      {!blocked && (
        <div className="output-format__options">
          <PricingControl
            draft={draft}
            onDraft={setDraft}
            stored={format?.pricing?.markup_percent != null}
            busy={busy}
            locked={format === null}
            onClear={() => onSavePricing(NO_PRICING)}
          />
          {format !== null && (
            <FileStyleControl
              value={fileStyle}
              onChange={setFileStyle}
              templateAvailable={format.template_has_style === true}
              busy={busy}
            />
          )}
        </div>
      )}

      {!blocked && rows.length > 0 && (
        <OutputColumnsTable
          rows={rows}
          problems={problems}
          idPrefix={titleId}
          fields={available}
          markupSet={markupSet}
          sellingPrice={sellingPrice}
          busy={busy}
          onName={(row, name) => edit(row.key, { name })}
          onFixed={(row, fixed) => edit(row.key, { fixed })}
          onType={chooseType}
          onSource={chooseSource}
          onMove={move}
          onMoveTo={moveTo}
          onRemove={(row) => setRows((current) => current.filter((item) => item.key !== row.key))}
        />
      )}

      {!blocked && (
        <Button className="output-format__add" disabled={busy || rows.length >= 200} onClick={add}>
          <span aria-hidden="true">+ </span>{t("format.add")}
        </Button>
      )}
      {!blocked && rows.length > 0 && <p className="hint">{t("format.exact")}</p>}

      <div className="output-format__bar">
        <p className={`output-format__state output-format__state--${state}`} role="status">
          {t(state === "standard" ? (onResetStandard ? "format.standardChanged" : "format.standard") : state === "confirmed" ? "format.confirmed" : pricingOnly ? "format.pricingPending" : styleOnly ? "format.stylePending" : "format.proposed")}
        </p>
        {state === "standard" && onResetStandard && (
          <Button disabled={busy} onClick={onResetStandard}>{t("columnPicker.reset")}</Button>
        )}
        {!blocked && (rows.length > 0 || format) && (
          <div className="actions">
            <Button className="button--danger" disabled={busy} loading={pending.isLoading("remove")} onClick={reset}>
              {t("format.remove")}
            </Button>
            <Button
              variant="primary"
              disabled={!canSave}
              loading={pending.isLoading("save")}
              onClick={() => { pending.mark("save"); onSave({ columns: columnsChanged ? definitions : null, pricing: pricingChanged ? draftPricing : null, fileStyle: styleChanged ? fileStyle : null }); }}
            >
              {t("format.confirm")}
            </Button>
          </div>
        )}
      </div>
    </section>
  );
}
