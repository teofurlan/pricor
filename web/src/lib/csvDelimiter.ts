import { useCallback, useSyncExternalStore } from "react";

/** The separator of the CSV downloads: `comma` is the API default, `semicolon` is what es-AR spreadsheets expect. */
export type CsvDelimiter = "comma" | "semicolon";

export const CSV_DELIMITER_STORAGE_KEY = "pricor.csvDelimiter";

/** The saved choice; anything missing, unknown or unreadable means the comma. */
export function getStoredCsvDelimiter(): CsvDelimiter {
  try {
    return localStorage.getItem(CSV_DELIMITER_STORAGE_KEY) === "semicolon" ? "semicolon" : "comma";
  } catch {
    return "comma";
  }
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
