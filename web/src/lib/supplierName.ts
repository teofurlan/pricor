/** The supplier a file name suggests: the text before the first `_`, `-` or `.`. */
export function supplierFromFileName(name: string): string {
  const stem = name.split(/[_.-]/, 1)[0].trim();
  return stem || name.replace(/\.[^.]*$/, "").trim();
}
