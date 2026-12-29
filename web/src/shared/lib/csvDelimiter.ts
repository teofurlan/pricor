import { useCallback, useSyncExternalStore } from "react";

/** The separator of the CSV downloads: `comma` is the API default, `semicolon` is what es-AR spreadsheets expect. */
export type CsvDelimiter = "comma" | "semicolon";

export const CSV_DELIMITER_STORAGE_KEY = "pricor.csvDelimiter";

const PENDING_STORAGE_KEY = "pricor.csvDelimiterPending";

/** Whether this browser has a choice of the account `email` that the account could not save yet. */
export function isCsvDelimiterPending(email: string): boolean {
  try {
    return localStorage.getItem(PENDING_STORAGE_KEY) === email;
  } catch {
    return false;
  }
}

/** Remembers whose choice is still to be saved; null once the account has it. */
export function setCsvDelimiterPending(email: string | null): void {
  try {
    if (email === null) localStorage.removeItem(PENDING_STORAGE_KEY);
    else localStorage.setItem(PENDING_STORAGE_KEY, email);
  } catch {
    // blocked storage never breaks the app
  }
}

/** What the user chose in this browser, or null when they never did (or it cannot be read). */
export function getChosenCsvDelimiter(): CsvDelimiter | null {
  try {
    const stored = localStorage.getItem(CSV_DELIMITER_STORAGE_KEY);
    return stored === "semicolon" || stored === "comma" ? stored : null;
  } catch {
    return null;
  }
}

/** The separator to use: without a choice, the comma. */
export function getStoredCsvDelimiter(): CsvDelimiter {
  return getChosenCsvDelimiter() ?? "comma";
}

const listeners = new Set<() => void>();

export function setStoredCsvDelimiter(delimiter: CsvDelimiter): void {
  try {
    localStorage.setItem(CSV_DELIMITER_STORAGE_KEY, delimiter);
  } catch {
    // blocked storage never breaks the app
  }
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  window.addEventListener("storage", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

/** The saved CSV separator, shared by every download on the page. */
export function useCsvDelimiter(): [CsvDelimiter, (next: CsvDelimiter) => void] {
  const delimiter = useSyncExternalStore(subscribe, getStoredCsvDelimiter, () => "comma" as CsvDelimiter);
  const set = useCallback((next: CsvDelimiter) => setStoredCsvDelimiter(next), []);
  return [delimiter, set];
}
