import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { SignsEvent } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { formatInteger } from "../../shared/lib/decimalText";
import { ColumnPicker } from "./ColumnPicker";
import { LAYOUTS, MAX_SIGNS, pagesOf, type Design } from "./design";
import { DesignPicker } from "./DesignPicker";
import { ProductPicker } from "./ProductPicker";
import { ReadError, readList, type ReadProblem, type Sheet } from "./readList";
import { SAMPLE } from "./sample";
import { SignPage } from "./SignPage";
import { SourcePicker } from "./SourcePicker";
import { extractProducts, guessColumns, parseDelimited, type Guess } from "./table";

/** Up to here every product starts ticked; in a longer list the shop picks what it needs. */
const SELECT_ALL_LIMIT = 60;

interface List {
  label: string;
  /** The built-in example is not counted as use. */
  example: boolean;
  sheets: Sheet[];
  sheet: number;
  guess: Guess;
}

const idsToStartWith = ({ sheets, sheet, guess }: List): ReadonlySet<number> => {
  const { products } = extractProducts(sheets[sheet].table, guess);
  return new Set(products.length <= SELECT_ALL_LIMIT ? products.map(({ id }) => id) : []);
};

export function PriceSignsContainer({ onEvent }: { onEvent: (event: SignsEvent) => void }) {
  const { t, language } = useI18n();
  const [list, setList] = useState<List | null>(null);
  const [selected, setSelected] = useState<ReadonlySet<number>>(new Set());
  const [design, setDesign] = useState<Design>({ layout: LAYOUTS[2], band: "", color: "red" });
  const [page, setPage] = useState(0);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ReadProblem | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  const extraction = useMemo(
    () => (list ? extractProducts(list.sheets[list.sheet].table, list.guess) : { products: [], skipped: [] }),
    [list],
  );
  const chosen = useMemo(() => extraction.products.filter(({ id }) => selected.has(id)), [extraction, selected]);
  const pages = useMemo(() => pagesOf(chosen, design.layout), [chosen, design.layout]);
  const shown = Math.min(page, Math.max(pages.length - 1, 0));
  const tooMany = chosen.length > MAX_SIGNS;

  // The new list replaces the controls that had focus, so focus follows it.
  const label = list?.label;
  useEffect(() => {
    if (label) heading.current?.focus();
  }, [label]);

  const show = (next: List) => {
    setList(next);
    setSelected(idsToStartWith(next));
    setPage(0);
  };

  const open = (name: string, sheets: Sheet[], example = false) => {
    // The first sheet with a readable price wins over a cover sheet.
    const guesses = sheets.map(({ table }) => guessColumns(table));
    const sheet = Math.max(guesses.findIndex(({ columns }) => columns.price >= 0), 0);
    setProblem(null);
    setDesign((current) => ({ ...current, band: guesses[sheet].columns.oldPrice >= 0 ? t("signs.design.offer") : "" }));
    show({ label: name, example, sheets, sheet, guess: guesses[sheet] });
    if (!example) onEvent("signs_list_loaded");
  };

  const openFile = async (file: File) => {
    setBusy(true);
    setProblem(null);
    try {
      open(file.name, await readList(file));
    } catch (error) {
      setProblem(error instanceof ReadError ? error.problem : "unreadable");
    } finally {
      setBusy(false);
    }
  };

  const openText = (name: string, text: string, example = false) => {
    const table = parseDelimited(text);
    if (table.length === 0) setProblem("empty");
    else open(name, [{ name, table }], example);
  };

  const print = () => {
    if (list && !list.example) onEvent("signs_printed");
    window.print();
  };

  if (!list) {
    return (
      <SourcePicker
        busy={busy}
        problem={problem}
        onFile={openFile}
        onPaste={(text) => openText(t("signs.list.pasted"), text)}
        onSample={() => openText(t("signs.list.sample"), SAMPLE, true)}
      />
    );
  }

  const { table } = list.sheets[list.sheet];
  return (
    <div className="signs-work">
      <div className="signs-panel signs-settings">
        <div className="signs-head">
          <h2 ref={heading} tabIndex={-1} className="signs-file">{list.label}</h2>
          <button type="button" className="signs-link" onClick={() => setList(null)}>{t("signs.list.change")}</button>
        </div>
        {list.sheets.length > 1 && (
          <label className="signs-field">
            <span className="signs-label">{t("signs.list.sheet")}</span>
            <select
              className="signs-control"
              value={list.sheet}
              onChange={(event) => {
                const sheet = Number(event.target.value);
                show({ ...list, sheet, guess: guessColumns(list.sheets[sheet].table) });
              }}
            >
              {list.sheets.map(({ name }, i) => <option key={name} value={i}>{name}</option>)}
            </select>
          </label>
        )}
        <section>
          <h3 className="signs-title">{t("signs.columns.title")}</h3>
          <ColumnPicker table={table} guess={list.guess} onChange={(columns) => show({ ...list, guess: { ...list.guess, columns } })} />
          <p className="signs-hint">{t("signs.columns.costHint")}</p>
        </section>
        <section>
          <h3 className="signs-title">{t("signs.products.title")}</h3>
          <ProductPicker
            key={`${list.label}-${list.sheet}`}
            extraction={extraction}
            selected={selected}
            onSelect={setSelected}
          />
        </section>
        <section>
          <h3 className="signs-title">{t("signs.design.title")}</h3>
          <DesignPicker design={design} onChange={setDesign} />
        </section>
      </div>
      <section className="signs-preview" aria-label={t("signs.preview.title")}>
        <button type="button" className="cta signs-print-button" disabled={chosen.length === 0 || tooMany} onClick={print}>
          {t("signs.preview.print")}
        </button>
        <p className="signs-hint" role="status">
          {tooMany
            ? t("signs.preview.tooMany", { max: formatInteger(MAX_SIGNS, language) })
            : chosen.length > 0
              ? t("signs.preview.count", { signs: formatInteger(chosen.length, language), pages: formatInteger(pages.length, language) })
              : t("signs.preview.empty")}
        </p>
        <div className="signs-paper"><SignPage products={pages[shown] ?? []} design={design} /></div>
        {pages.length > 1 && (
          <div className="signs-pager">
            <button type="button" className="cta cta--secondary cta--small" disabled={shown === 0} onClick={() => setPage(shown - 1)}>{t("signs.preview.previous")}</button>
            <span>{t("signs.preview.page", { page: shown + 1, pages: formatInteger(pages.length, language) })}</span>
            <button type="button" className="cta cta--secondary cta--small" disabled={shown === pages.length - 1} onClick={() => setPage(shown + 1)}>{t("signs.preview.next")}</button>
          </div>
        )}
      </section>
      {!tooMany && createPortal(
        <div className="signs-print" aria-hidden="true">
          {pages.map((products, i) => <SignPage key={i} products={products} design={design} />)}
        </div>,
        document.body,
      )}
    </div>
  );
}
