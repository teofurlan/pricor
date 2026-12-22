/** Pure rules that turn a spreadsheet or pasted text into products for price signs. */

export type CellValue = string | number | boolean | Date | null | undefined;
export type Table = readonly (readonly CellValue[])[];

export interface Price {
  amount: number;
  currency: "$" | "US$";
}

export interface Columns {
  name: number;
  price: number;
  /** Optional columns; -1 means "none". */
  oldPrice: number;
  code: number;
}

/** `header` is the index of the title row, or -1 when the list starts straight with products. */
export interface Guess {
  header: number;
  columns: Columns;
  /** A "Moneda" column, or -1. It decides between $ and US$ row by row. */
  currency: number;
}

export interface Product {
  id: number;
  name: string;
  price: Price;
  oldPrice: Price | null;
  code: string;
}

const HEADER_SEARCH_ROWS = 40;
const SAMPLE_ROWS = 60;
const DOLLARS = /usd|u\s?\$\s?[sd]|us\s?\$|d[oó]lar/i;

export function cellText(value: CellValue): string {
  if (value === null || value === undefined) return "";
  if (value instanceof Date) return value.toLocaleDateString("es-AR", { timeZone: "UTC" });
  return String(value).replace(/\s+/g, " ").trim();
}

/**
 * Reads an amount the way Argentine lists write it: "1.234,50", "$ 1.500", also "1,234.50".
 * One separator followed by exactly three digits groups thousands. Anything else that is not
 * plainly one positive amount is null, so a doubtful price is never printed.
 */
export function parseAmount(value: CellValue): number | null {
  if (typeof value === "number") return Number.isFinite(value) && value > 0 ? value : null;
  if (typeof value !== "string") return null;
  const text = value.replace(/ars|usd|u\s?\$\s?[sd]|us\s?\$|\$|\s/gi, "").replace(/,-+$/, "");
  if (!/^\d[\d.,]*$/.test(text) || /[.,]$/.test(text)) return null;
  const amount = Number(normalizeSeparators(text));
  return Number.isFinite(amount) && amount > 0 ? amount : null;
}

function normalizeSeparators(text: string): string {
  const separators = text.replace(/\d/g, "");
  if (!separators) return text;
  const last = separators.at(-1) as string;
  const mixed = new Set(separators).size > 1;
  const parts = text.split(/[.,]/);
  const thousands = parts.slice(1).every((part) => part.length === 3) && /^[1-9]\d{0,2}$/.test(parts[0]);
  if (!mixed && thousands) return parts.join("");
  // Only the last separator may mark decimals, and it appears once.
  if (separators.split(last).length !== 2) return "NaN";
  const [whole, fraction] = text.split(last);
  return /^(\d{1,3}([.,]\d{3})+|\d+)$/.test(whole) ? `${whole.replace(/[.,]/g, "")}.${fraction}` : "NaN";
}

/** `currency` is the row's cell in a "Moneda" column, when the list has one. */
export function parsePrice(value: CellValue, header: CellValue = "", currency: CellValue = ""): Price | null {
  const amount = parseAmount(value);
  if (amount === null) return null;
  const dollars = DOLLARS.test(typeof value === "string" ? value : "") || DOLLARS.test(`${cellText(header)} ${cellText(currency)}`);
  return { amount, currency: dollars ? "US$" : "$" };
}

/** "$ 1.500" or "$ 1.499,90": cents only when there are any. */
export function formatPrice({ amount, currency }: Price): string {
  const cents = Math.round(amount * 100) % 100 !== 0;
  const digits = { minimumFractionDigits: cents ? 2 : 0, maximumFractionDigits: cents ? 2 : 0 };
  return `${currency} ${new Intl.NumberFormat("es-AR", { ...digits, useGrouping: true }).format(amount)}`;
}

/** Splits CSV or text pasted from a spreadsheet; the separator is the one the lines use most. */
export function parseDelimited(source: string): string[][] {
  const text = source.replace(/^\uFEFF/, "");
  const delimiter = detectDelimiter(text);
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  const endRow = () => {
    row.push(cell);
    if (row.some((value) => value.trim())) rows.push(row);
    row = [];
    cell = "";
  };
  for (let i = 0; i < text.length; i += 1) {
    const char = text[i];
    if (quoted) {
      if (char !== '"') cell += char;
      else if (text[i + 1] === '"') {
        cell += '"';
        i += 1;
      } else quoted = false;
    } else if (char === '"' && cell === "" && closesAsCell(text, i, delimiter)) quoted = true;
    else if (char === delimiter) {
      row.push(cell);
      cell = "";
    } else if (char === "\n" || char === "\r") {
      if (char === "\r" && text[i + 1] === "\n") i += 1;
      endRow();
    } else cell += char;
  }
  endRow();
  return rows;
}

/** A quote opens a quoted cell only if a matching quote ends that cell (so `"L" bracket` stays text). */
function closesAsCell(text: string, start: number, delimiter: string): boolean {
  for (let i = start + 1; i < text.length; i += 1) {
    if (text[i] !== '"') continue;
    if (text[i + 1] === '"') i += 1;
    else return i + 1 === text.length || [delimiter, "\n", "\r"].includes(text[i + 1]);
  }
  return false;
}

function detectDelimiter(text: string): string {
  const lines = text.split(/\r?\n/, SAMPLE_ROWS).filter((line) => line.trim());
  // Tabs first, then semicolons: a comma is also the decimal mark in es-AR lists.
  return ["\t", ";", ","].find((mark) => lines.filter((line) => line.includes(mark)).length * 2 > lines.length) ?? "\t";
}

const plain = (value: CellValue) =>
  cellText(value).toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");

const NAME = [/^descrip|descripcion|detalle/, /producto|articulo|nombre/];
const OLD_PRICE = [/(precio|valor).*(anterior|antes|viejo)|^antes$/];
const PRICE = [/publico|pvp|(precio|valor).*(venta|final|oferta)|^(oferta|ahora)$/, /precio|^p\.? ?unit|^pcio/, /importe|valor|costo|lista/];
const CODE = [/^cod|codigo|sku|^ref/];
const CURRENCY = [/^(moneda|divisa)/];

function findColumn(row: readonly CellValue[], patterns: readonly RegExp[], taken: readonly number[] = []): number {
  for (const pattern of patterns) {
    const index = Array.from(row).findIndex(
      (cell, i) => !taken.includes(i) && typeof cell === "string" && pattern.test(plain(cell)),
    );
    if (index >= 0) return index;
  }
  return -1;
}

export function columnCount(table: Table): number {
  return table.reduce((most, row) => Math.max(most, row.length), 0);
}

/** Proposes the title row and the columns. The user always sees them and can change them. */
export function guessColumns(table: Table): Guess {
  for (let header = 0; header < Math.min(table.length, HEADER_SEARCH_ROWS); header += 1) {
    const row = table[header];
    const oldPrice = findColumn(row, OLD_PRICE);
    const code = findColumn(row, CODE);
    const price = findColumn(row, PRICE, [oldPrice, code]);
    const name = findColumn(row, NAME, [oldPrice, code, price]);
    const sample = table.slice(header + 1, header + 1 + SAMPLE_ROWS);
    if (name >= 0 && price >= 0 && sample.some((next) => parseAmount(next[price]) !== null)) {
      return { header, columns: { name, price, oldPrice, code }, currency: findColumn(row, CURRENCY) };
    }
  }
  return { header: -1, columns: guessFromContent(table), currency: -1 };
}

/** Without titles: the name is the wordiest column and the price the last one that is mostly amounts. */
function guessFromContent(table: Table): Columns {
  const sample = table.slice(0, SAMPLE_ROWS);
  const indexes = Array.from({ length: columnCount(sample) }, (_, i) => i);
  const letters = (column: number) =>
    sample.reduce((sum, row) => sum + cellText(row[column]).replace(/[^\p{L}]/gu, "").length, 0);
  const name = indexes.reduce((best, column) => (letters(column) > letters(best) ? column : best), 0);
  const amounts = (column: number) => sample.filter((row) => parseAmount(row[column]) !== null).length;
  const price = indexes.filter((c) => c !== name && amounts(c) > 0 && amounts(c) * 2 >= sample.length).at(-1) ?? -1;
  return { name, price, oldPrice: -1, code: -1 };
}

export interface Extraction {
  products: Product[];
  /** Rows with a name whose price could not be read: section titles, "consultar", typos. */
  skipped: string[];
}

export function extractProducts(table: Table, { header, columns, currency }: Guess): Extraction {
  const products: Product[] = [];
  const skipped: string[] = [];
  const titles = header >= 0 ? table[header] : [];
  table.forEach((row, id) => {
    if (id <= header) return;
    const name = cellText(row[columns.name]);
    const read = (column: number) =>
      column < 0 ? null : parsePrice(row[column], titles[column], currency < 0 ? "" : row[currency]);
    const price = read(columns.price);
    if (!name && !price) return;
    if (!name || !price) {
      skipped.push(name || `${cellText(row[columns.price])}`);
      return;
    }
    products.push({
      id,
      name,
      price,
      oldPrice: read(columns.oldPrice),
      code: columns.code < 0 ? "" : cellText(row[columns.code]),
    });
  });
  return { products, skipped };
}
