import { useEffect, useRef, useState } from "react";
import type { SessionStatus, UnfinishedImport } from "../../shared/api/types";
import { useI18n, type TextKey } from "../../shared/i18n";
import { formatDate } from "../../shared/lib/date";
import { Button } from "../../shared/ui/atoms/Button";

export type UnfinishedAction = "resume" | "discard";
export type UnfinishedNotice = "gone" | "approved" | "failed" | "busy";

/** What dropping the upload queue would lose: files not uploaded yet, or the single download of the approved ones. */
export interface QueueLoss {
  files: boolean;
  combined: boolean;
}

export interface UnfinishedListProps {
  items: UnfinishedImport[];
  /** The list itself could not be loaded. */
  loadFailed: boolean;
  /** The request in flight; no other one can start meanwhile. */
  working: { id: string; action: UnfinishedAction } | null;
  discardFailedId: string | null;
  /** Why the last resume or discard did not go as asked; a new object for each occurrence. */
  notice: { code: UnfinishedNotice } | null;
  /** One was just discarded, to be announced. */
  discarded: boolean;
  onRetry(): void;
  onResume(id: string): void;
  onDiscard(id: string): void;
  /** What doing this would also lose from the queue; null when nothing. */
  resumeDropsQueue(id: string): QueueLoss | null;
  discardDropsQueue(id: string): QueueLoss | null;
}

const SHOWN = 5;

/** The step where the import stopped, read from its status. */
const STOPPED_AT: Record<SessionStatus, TextKey> = {
  header_choice_required: "home.unfinished.step.header",
  role_confirmation_required: "home.unfinished.step.columns",
  questions_pending: "home.unfinished.step.questions",
  fx_rate_required: "home.unfinished.step.fx",
  ready_for_preview: "home.unfinished.step.preview",
  approved: "home.unfinished.step.preview",
};

/** Focus the control marked with `data-focus`, or the page title when it is gone. */
function focusOn(mark: string | null) {
  const target = Array.from(document.querySelectorAll<HTMLElement>("[data-focus]")).find((element) => element.dataset.focus === mark);
  (target ?? document.getElementById("home-title"))?.focus();
}

/** The imports left halfway, each to be resumed or discarded. */
export function UnfinishedList({
  items, loadFailed, working, discardFailedId, notice, discarded,
  onRetry, onResume, onDiscard, resumeDropsQueue, discardDropsQueue,
}: UnfinishedListProps) {
  const { t } = useI18n();
  const [showAll, setShowAll] = useState(false);
  const [confirming, setConfirming] = useState<{ id: string; action: UnfinishedAction } | null>(null);
  const noticeRef = useRef<HTMLParagraphElement>(null);
  const focusNextRef = useRef<string | null>(null);
  const discardingRef = useRef<{ id: string; index: number } | null>(null);
  const visible = showAll ? items : items.slice(0, SHOWN);

  // Focus follows the confirmation: onto Cancel when it opens, back to its button when cancelled.
  useEffect(() => {
    if (!focusNextRef.current) return;
    focusOn(focusNextRef.current);
    focusNextRef.current = null;
  }, [confirming]);

  useEffect(() => {
    if (discardFailedId) focusOn(`${discardFailedId}:cancel`);
  }, [discardFailedId]);

  // The discarded row is gone: go to the one that took its place.
  useEffect(() => {
    const gone = discardingRef.current;
    if (!gone || items.some((item) => item.id === gone.id)) return;
    discardingRef.current = null;
    setConfirming(null);
    if (notice) return;
    const next = visible[gone.index] ?? visible[gone.index - 1];
    focusOn(next ? `${next.id}:resume` : null);
  }, [items]);

  useEffect(() => {
    if (notice) noticeRef.current?.focus();
  }, [notice]);

  const ask = (id: string, action: UnfinishedAction) => {
    focusNextRef.current = `${id}:cancel`;
    setConfirming({ id, action });
  };
  const cancel = () => {
    if (!confirming) return;
    focusNextRef.current = `${confirming.id}:${confirming.action}`;
    setConfirming(null);
  };

  return (
    <>
      <p className="sr-only" role="status">{discarded ? t("home.unfinished.discarded") : ""}</p>
      {notice && (
        <p ref={noticeRef} tabIndex={-1} role="alert" className="home-alert">{t(`home.unfinished.${notice.code}`)}</p>
      )}
      {(loadFailed || items.length > 0) && (
        <section className="home-card home-unfinished" aria-labelledby="home-unfinished">
          <h2 id="home-unfinished">{t("home.unfinished.title")}</h2>
          {loadFailed && (
            <div className="home-unfinished__error" role="alert">
              <span>{t("home.unfinished.error")}</span>
              <button type="button" className="home-card__action" onClick={onRetry}>{t("home.retry")}</button>
            </div>
          )}
          {items.length > 0 && (
            <ul className="home-rows">
              {visible.map((item, index) => {
                const name = { supplier: item.supplier_name, file: item.file_name };
                const asked = confirming?.id === item.id ? confirming.action : null;
                const busy = working !== null;
                const loss = asked === null ? null : asked === "discard" ? discardDropsQueue(item.id) : resumeDropsQueue(item.id);
                const onlyCombined = asked === "resume" && loss !== null && !loss.files;
                const warning = t(
                  asked === "discard" ? "home.unfinished.discard.confirm" : onlyCombined ? "home.unfinished.combined" : "home.unfinished.resume.queue",
                );
                return (
                  <li key={item.id}>
                    <div className="home-unfinished__what">
                      <span>{item.supplier_name}</span>
                      <small>{item.file_name}</small>
                      <small>
                        {t("home.unfinished.step", { step: t(STOPPED_AT[item.status]) })}
                        {" · "}
                        {t("home.unfinished.changed", { date: formatDate(item.updated_at) })}
                      </small>
                    </div>
                    {asked === null ? (
                      <div className="home-unfinished__actions">
                        <Button
                          data-focus={`${item.id}:resume`}
                          aria-label={t("home.unfinished.resume.label", name)}
                          disabled={busy}
                          loading={working?.id === item.id && working.action === "resume"}
                          onClick={() => (resumeDropsQueue(item.id) ? ask(item.id, "resume") : onResume(item.id))}
                        >
                          {t("home.unfinished.resume")}
                        </Button>
                        <Button
                          variant="link"
                          className="button--danger"
                          data-focus={`${item.id}:discard`}
                          aria-label={t("home.unfinished.discard.label", name)}
                          disabled={busy}
                          onClick={() => ask(item.id, "discard")}
                        >
                          {t("home.unfinished.discard")}
                        </Button>
                      </div>
                    ) : (
                      <div
                        className="memory-card__confirm home-unfinished__confirm"
                        role="group"
                        aria-label={warning}
                        onKeyDown={(event) => { if (event.key === "Escape" && !busy) cancel(); }}
                      >
                        <p className="memory-card__confirm-text">{warning}</p>
                        {asked === "discard" && loss?.files && <p className="hint">{t("home.unfinished.discard.queue")}</p>}
                        {loss?.combined && !onlyCombined && <p className="hint">{t("home.unfinished.combined")}</p>}
                        {discardFailedId === item.id && <p className="memory-card__confirm-text" role="alert">{t("home.unfinished.discardFailed")}</p>}
                        <div className="actions">
                          <Button
                            className={asked === "discard" ? "button--danger" : ""}
                            disabled={busy}
                            onClick={() => {
                              if (asked === "resume") {
                                setConfirming(null);
                                onResume(item.id);
                                return;
                              }
                              discardingRef.current = { id: item.id, index };
                              onDiscard(item.id);
                            }}
                          >
                            {t(asked === "discard" ? "home.unfinished.discard.yes" : "home.unfinished.resume.yes")}
                          </Button>
                          <Button data-focus={`${item.id}:cancel`} disabled={busy} onClick={cancel}>
                            {t("home.unfinished.cancel")}
                          </Button>
                        </div>
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
          {items.length > SHOWN && (
            <button type="button" className="home-card__action home-unfinished__more" aria-expanded={showAll} onClick={() => setShowAll((open) => !open)}>
              {showAll ? t("home.unfinished.showFewer") : t("home.unfinished.showAll", { count: items.length })}
            </button>
          )}
        </section>
      )}
    </>
  );
}
