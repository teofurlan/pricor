import { useEffect, useRef, useState } from "react";
import type { PreferencesApiClient } from "../shared/api/client";
import { getChosenCsvDelimiter, isCsvDelimiterPending, setCsvDelimiterPending, setStoredCsvDelimiter, useCsvDelimiter, type CsvDelimiter } from "../shared/lib/csvDelimiter";

interface Args {
  /** Null when the server cannot keep preferences. */
  api: PreferencesApiClient | null;
  dataReady: boolean;
  /** Who is signed in; a visitor's choice stays in the browser. */
  email: string | null;
}

/** Keeps the CSV separator of this browser and the one of the account the same. */
export function useAccountPreferences({ api, dataReady, email }: Args): { preferencesFailed: boolean } {
  const [delimiter] = useCsvDelimiter();
  const [failed, setFailed] = useState(false);
  // What the account has as far as this page knows; undefined while there is no account to write to.
  const savedRef = useRef<CsvDelimiter | null | undefined>(undefined);
  // One request at a time, so the last choice is the one that stays.
  const queueRef = useRef<Promise<void>>(Promise.resolve());

  function save(client: PreferencesApiClient, owner: string, next: CsvDelimiter) {
    savedRef.current = next;
    queueRef.current = queueRef.current
      .then(() => {
        setCsvDelimiterPending(owner);
        return client.setPreferences({ csv_delimiter: next });
      })
      .then(() => { setCsvDelimiterPending(null); setFailed(false); }, () => setFailed(true));
  }

  useEffect(() => {
    if (!api || !dataReady || email === null) return;
    let active = true;
    const before = getChosenCsvDelimiter();
    api.getPreferences()
      .then(({ csv_delimiter: saved }) => {
        if (!active) return;
        savedRef.current = saved;
        const now = getChosenCsvDelimiter();
        // The account has it after all: only the answer was lost.
        if (now === saved && isCsvDelimiterPending(email)) setCsvDelimiterPending(null);
        // A choice made while the answer was on its way, or never saved, is newer than the account's.
        const newer = now !== before || isCsvDelimiterPending(email);
        if (saved !== null && !newer) setStoredCsvDelimiter(saved);
        else if (now !== null && now !== saved) save(api, email, now);
      })
      .catch(() => { if (active) savedRef.current = null; }); // the browser's own choice stays in use
    return () => {
      active = false;
      savedRef.current = undefined;
    };
  }, [api, dataReady, email]);

  useEffect(() => {
    if (api && email !== null && savedRef.current !== undefined && savedRef.current !== delimiter && getChosenCsvDelimiter() !== null) save(api, email, delimiter);
  }, [api, email, delimiter]);

  return { preferencesFailed: failed && email !== null };
}
