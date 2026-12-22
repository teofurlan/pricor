import { useId, useState, type DragEvent } from "react";
import { useI18n } from "../../shared/i18n";
import type { ReadProblem } from "./readList";

interface Props {
  busy: boolean;
  problem: ReadProblem | null;
  onFile(file: File): void;
  onPaste(text: string): void;
  onSample(): void;
}

/** Three ways in: a file, text copied from a spreadsheet, or a made-up example. */
export function SourcePicker({ busy, problem, onFile, onPaste, onSample }: Props) {
  const { t } = useI18n();
  const id = useId();
  const [text, setText] = useState("");
  const [dragging, setDragging] = useState(false);

  const drop = (event: DragEvent) => {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files[0];
    if (file && !busy) onFile(file);
  };

  return (
    <div className="signs-panel signs-source">
      <div
        className="signs-drop"
        data-drag={dragging || undefined}
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={drop}
      >
        <input
          id={`${id}-file`}
          className="sr-only"
          type="file"
          accept=".xlsx,.xlsm,.csv,.txt"
          disabled={busy}
          aria-describedby={`${id}-formats`}
          onChange={(event) => {
            const file = event.target.files?.[0];
            // Cleared so choosing the same corrected file again still counts as a change.
            event.target.value = "";
            if (file) onFile(file);
          }}
        />
        <label className="cta" htmlFor={`${id}-file`}>
          {busy ? t("signs.source.reading") : t("signs.source.file")}
        </label>
        <p id={`${id}-formats`} className="signs-hint">{t("signs.source.formats")}</p>
      </div>
      <form
        className="signs-paste"
        onSubmit={(event) => {
          event.preventDefault();
          onPaste(text);
        }}
      >
        <label className="signs-label" htmlFor={`${id}-paste`}>{t("signs.source.paste")}</label>
        <textarea
          id={`${id}-paste`}
          className="signs-control"
          rows={4}
          value={text}
          placeholder={t("signs.source.placeholder")}
          onChange={(event) => setText(event.target.value)}
        />
        <div className="signs-actions">
          <button type="submit" className="cta cta--secondary cta--small" disabled={busy || !text.trim()}>
            {t("signs.source.usePaste")}
          </button>
          <button type="button" className="signs-link" disabled={busy} onClick={onSample}>
            {t("signs.source.sample")}
          </button>
        </div>
      </form>
      <p className="signs-problem" role="alert">{problem && t(`signs.problem.${problem}`)}</p>
    </div>
  );
}
