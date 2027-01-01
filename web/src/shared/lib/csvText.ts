import type { CsvDelimiter } from "./csvDelimiter";

const FORMULA_START = /^[=+\-@\t\r]/;
const PLAIN_NUMBER = /^[+-]?\d+([.,]\d+)?$/;

/** A decimal the server sent (`3387.84`), with the mark that goes with the separator: a comma with `;`. */
export function csvDecimal(value: string, delimiter: CsvDelimiter): string {
  return delimiter === "semicolon" ? value.replace(".", ",") : value;
}

/**
 * A table as the CSV files of the server are written (`shared/adapters/csv_writing.py`): a
 * byte-order mark so Excel reads the accents, CRLF line ends, and an apostrophe before text that a
 * spreadsheet program would run as a formula.
 */
export function csvBlob(rows: string[][], delimiter: CsvDelimiter): Blob {
  const mark = delimiter === "semicolon" ? ";" : ",";
  const cell = (value: string) => {
    const text = FORMULA_START.test(value) && !PLAIN_NUMBER.test(value) ? `'${value}` : value;
    return /["\r\n]/.test(text) || text.includes(mark) ? `"${text.replaceAll('"', '""')}"` : text;
  };
  const text = rows.map((row) => `${row.map(cell).join(mark)}\r\n`).join("");
  return new Blob([`\ufeff${text}`], { type: "text/csv;charset=utf-8" });
}
