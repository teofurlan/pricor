import { useId, useRef, useState } from "react";
import { useI18n } from "../../shared/i18n";
import { PrivacyNotice } from "../../shared/ui/molecules/PrivacyNotice";

interface Props {
  file: File | null;
  busy: boolean;
  onFile(file: File): void;
}

/** Where the shop drops or picks the products file it exported from Tiendanube. */
export function StoreFileSlot({ file, busy, onFile }: Props) {
  const { t } = useI18n();
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const [dragOver, setDragOver] = useState(false);

  return (
    <div className="field field--file store-file">
      <label className="field__label" htmlFor={id}>{t("store.file")}</label>
      <div
        className={`dropzone${dragOver ? " dropzone--active" : ""}`}
        onClick={() => { if (!busy) input.current?.click(); }}
        onDragOver={(event) => { event.preventDefault(); setDragOver(true); }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragOver(false);
          const dropped = event.dataTransfer.files?.[0];
          if (dropped && !busy) onFile(dropped);
        }}
      >
        <input
          id={id}
          ref={input}
          type="file"
          className="sr-only"
          accept=".csv"
          aria-describedby={`${id}-hint`}
          disabled={busy}
          onClick={(event) => event.stopPropagation()}
          onChange={(event) => {
            const chosen = event.target.files?.[0];
            // Clearing it lets the same file be chosen again after exporting it once more.
            event.target.value = "";
            if (chosen) onFile(chosen);
          }}
        />
        {dragOver ? (
          <p className="dropzone__main dropzone__main--active">{t("upload.dropActive")}</p>
        ) : (
          <div className={file ? "dropzone__selected" : "dropzone__prompt"} aria-live="polite">
            {file
              ? <div className="dropzone__fileinfo"><span className="dropzone__filename">{file.name}</span></div>
              : <p className="dropzone__main">{t("store.drop")}</p>}
            <button
              type="button"
              className="button button--key button--choose"
              disabled={busy}
              onClick={(event) => { event.stopPropagation(); input.current?.click(); }}
            >
              {t(file ? "upload.changeFile" : "upload.choose")}
            </button>
          </div>
        )}
      </div>
      <span id={`${id}-hint`} className="field__hint">{t("store.fileHint")}</span>
      <PrivacyNotice notice="privacy.notice.store" />
    </div>
  );
}
