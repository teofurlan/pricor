import type { ExportSheet } from "../../shared/api/client";

/** Rows of an exported file, cell for cell. */
export function SheetTable({ sheet, labelledBy }: { sheet: ExportSheet; labelledBy: string }) {
  return (
    <div className="table-wrap">
      <table className="table table--sheet" aria-labelledby={labelledBy}>
        <thead>
          <tr>{sheet.header.map((name, column) => <th key={column} scope="col">{name}</th>)}</tr>
        </thead>
        <tbody>
          {sheet.rows.map((row, index) => (
            <tr key={index}>{sheet.header.map((_, column) => <td key={column}>{row[column] ?? ""}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
