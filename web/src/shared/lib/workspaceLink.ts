/** The workspace token a personal link carries, or an empty string without one. */
export function tokenOf(link: string | null): string {
  return link?.split("#w=")[1] ?? "";
}
