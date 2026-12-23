import { useEffect, useRef, type ReactNode } from "react";
import { useI18n } from "../shared/i18n";
import { Button } from "../shared/ui/atoms/Button";

interface Props {
  /** Set while a way out of the view waits for the user to answer. */
  leaving: { onDiscard(): void; onStay(): void } | null;
  /** Back to the store price review; absent when the view was opened from anywhere else. */
  onBack?: () => void;
  children: ReactNode;
}

/** The output format editor as a place of its own in the main area. */
export function FormatView({ leaving, onBack, children }: Props) {
  const { t } = useI18n();
  const titleRef = useRef<HTMLHeadingElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const asking = leaving !== null;
  useEffect(() => { titleRef.current?.focus(); }, []);
  useEffect(() => { if (asking) dialogRef.current?.focus(); }, [asking]);

  function stay() {
    leaving?.onStay();
    titleRef.current?.focus();
  }

  return (
    <main className="stage">
      <h1 ref={titleRef} tabIndex={-1} className="stage__title">{t("nav.format")}</h1>
      {onBack && <div className="actions"><Button onClick={onBack}>{t("format.backToStore")}</Button></div>}
      {leaving && (
        <div
          ref={dialogRef}
          tabIndex={-1}
          className="workspace-switch"
          role="alertdialog"
          aria-labelledby="format-unsaved-body"
          onKeyDown={(event) => { if (event.key === "Escape") stay(); }}
        >
          <p id="format-unsaved-body">{t("format.unsaved.body")}</p>
          <div className="workspace-switch__actions">
            <Button className="button--danger" onClick={leaving.onDiscard}>{t("format.unsaved.discard")}</Button>
            <Button variant="quiet" onClick={stay}>{t("format.unsaved.stay")}</Button>
          </div>
        </div>
      )}
      {children}
    </main>
  );
}
