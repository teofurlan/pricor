import { useEffect, useId, useState } from "react";
import type { OutputPreviewSheet, StandardColumnsApiClient } from "../../shared/api/client";
import { useI18n } from "../../shared/i18n";
import { formatInteger } from "../../shared/lib/decimalText";
import { Button } from "../../shared/ui/atoms/Button";
import { TapeLoader } from "../../shared/ui/atoms/TapeLoader";
import { StandardColumnsContainer } from "../export";
import { SheetTable } from "./SheetTable";

const ROWS = 5;

interface Props {
  load(sessionId: string, limit: number): Promise<OutputPreviewSheet>;
  sessionId: string;
  /** Anything that changes the file; a new value reads it again. */
  revision: string;
  /** Absent when the server cannot remember a choice of columns. */
  columnsApi?: StandardColumnsApiClient | null;
  /** The columns are being chosen: the file on screen is still the previous one. */
  onEditing?(editing: boolean): void;
}

const ignore = () => undefined;

/** The start of the products file as it would be downloaded, before the list is signed. */
export function OutputPreview({ load, sessionId, revision, columnsApi, onEditing = ignore }: Props) {
  const { t, language } = useI18n();
  const titleId = useId();
  const [sheet, setSheet] = useState<OutputPreviewSheet | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    setState("loading");
    load(sessionId, ROWS)
      .then((loaded) => { if (active) { setSheet(loaded); setState("ready"); } })
      // An older file is not what would be downloaded now, so it goes.
      .catch(() => { if (active) { setSheet(null); setState("failed"); } });
    return () => { active = false; };
  }, [load, sessionId, revision, attempt]);

  const currencies = sheet?.selling_price_currencies ?? [];

  return (
    <section className="remito__group" aria-labelledby={titleId} aria-busy={state === "loading"}>
      <h2 id={titleId} className="remito__heading">{t("outputPreview.title")}</h2>
      {state === "failed" && (
        <div className="output-preview__failed" role="alert">
          <p>{t("outputPreview.failed")}</p>
          <Button variant="link" onClick={() => setAttempt((value) => value + 1)}>{t("outputPreview.retry")}</Button>
        </div>
      )}
      {!sheet && state === "loading" && <TapeLoader size="small" text={t("common.loading")} />}
      {sheet && (
        <>
          {columnsApi && sheet.columns && (
            <StandardColumnsContainer
              api={columnsApi}
              columns={sheet.columns}
              busy={state === "loading"}
              onEditing={onEditing}
              onSaved={() => setAttempt((value) => value + 1)}
            />
          )}
          <SheetTable sheet={sheet} labelledBy={titleId} />
          {currencies.length > 0 && (
            <p className="output-preview__range">
              {currencies.length === 1
                ? t("outputPreview.priceCurrency", { currency: currencies[0] })
                : t("outputPreview.priceCurrencies", { list: currencies.join(", ") })}
            </p>
          )}
          <p className="output-preview__range">
            {t("approve.sheetRange", { shown: formatInteger(sheet.rows.length, language), total: formatInteger(sheet.total, language) })}
          </p>
        </>
      )}
    </section>
  );
}
