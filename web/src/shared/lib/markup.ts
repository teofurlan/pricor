import type { Language } from "../api/types";
import { decimalMark } from "./decimalText";

const PERCENT = /^\d+(?:[.,]\d{1,4})?$/;
const MAX_MARKUP = 1000;
const MAX_VAT = 100;

/** The percentage the user typed as a number, or null when it is empty or out of range. */
function parsePercent(text: string, max: number): number | null {
  const trimmed = text.trim();
  if (!PERCENT.test(trimmed)) return null;
  const value = Number(trimmed.replace(",", "."));
  return value > 0 && value <= max ? value : null;
}

export const parseMarkup = (text: string) => parsePercent(text, MAX_MARKUP);
export const parseVat = (text: string) => parsePercent(text, MAX_VAT);

export function percentText(percent: string | null, language: Language): string {
  return percent === null ? "" : percent.replace(".", decimalMark(language));
}
