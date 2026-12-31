import { useEffect, useId, useState } from "react";
import type { ApiClient } from "../../shared/api/client";
import type { CheapestChanges } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { CheapestChangeList } from "./CheapestChangeList";

export interface CheapestNoticeProps {
  api: Pick<ApiClient, "cheapestChanges">;
  sessionId: string;
  /** Changes when the costs of the list under review do. */
  revision?: string;
}

/** The compared products whose cheapest supplier this list changes. Silent when it changes none. */
export function CheapestNotice({ api, sessionId, revision }: CheapestNoticeProps) {
  const { t } = useI18n();
  const headingId = useId();
  const [found, setFound] = useState<CheapestChanges | "failed" | null>(null);

  useEffect(() => {
    if (!api.cheapestChanges) return;
    let active = true;
    setFound(null);
    api.cheapestChanges(sessionId).then(
      (result) => { if (active) setFound(result); },
      () => { if (active) setFound("failed"); },
    );
    return () => { active = false; };
  }, [api, sessionId, revision]);

  if (found === null) return null;
  if (found === "failed") return <p className="hint">{t("comparison.change.failed")}</p>;
  const { changes, exchange_rate: rate } = found;
  const noRate = rate?.error ? <p className="hint">{t("comparison.rate.missing", { from: rate.from })}</p> : null;
  if (changes.length === 0) return noRate;
  return (
    <section className="cheapest-notice" aria-labelledby={headingId}>
      <h2 id={headingId} className="remito__heading">{t("comparison.change.title")}</h2>
      <CheapestChangeList changes={changes} labelledBy={headingId} />
      {noRate}
    </section>
  );
}
