import { parseDelimited, type Table } from "./table";

export interface Sheet {
  name: string;
  table: Table;
}

export type ReadProblem = "oldExcel" | "unsupported" | "unreadable" | "empty" | "tooLarge";

export class ReadError extends Error {
  constructor(readonly problem: ReadProblem) {
    super(problem);
  }
}

export const MAX_FILE_BYTES = 15 * 1024 * 1024;

/** Reads a list inside the browser. The file is never sent anywhere. */
export async function readList(file: File): Promise<Sheet[]> {
  const extension = file.name.split(".").at(-1)?.toLowerCase() ?? "";
  if (extension === "xls") throw new ReadError("oldExcel");
  if (!["xlsx", "xlsm", "csv", "txt"].includes(extension)) throw new ReadError("unsupported");
  if (file.size > MAX_FILE_BYTES) throw new ReadError("tooLarge");
  const sheets = extension.startsWith("xls") ? await readWorkbook(file) : [{ name: file.name, table: await readText(file) }];
  const filled = sheets.filter(({ table }) => table.length > 0);
  if (filled.length === 0) throw new ReadError("empty");
  return filled;
}

async function readWorkbook(file: File): Promise<Sheet[]> {
  try {
    // Loaded on demand: visitors who paste their list never download the Excel reader.
    const { default: readExcelFile } = await import("read-excel-file/browser");
    const sheets = await readExcelFile(file);
    return sheets.map(({ sheet, data }) => ({ name: sheet, table: data as Table }));
  } catch {
    throw new ReadError("unreadable");
  }
}

/** Excel in Argentina saves CSV as Windows-1252; only valid UTF-8 is read as UTF-8. */
async function readText(file: File): Promise<Table> {
  const bytes = await file.arrayBuffer();
  let text: string;
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    text = new TextDecoder("windows-1252").decode(bytes);
  }
  return parseDelimited(text);
}
