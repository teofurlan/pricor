/** Text for a search that ignores case and accents: "Camión" is found by "camion". */
export function foldText(text: string): string {
  return text.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
}
