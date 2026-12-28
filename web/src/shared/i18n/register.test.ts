import { describe, expect, it } from "vitest";
import { es } from "./es";
import serverTextSource from "./serverText.ts?raw";

/**
 * All Spanish copy addresses the reader as "vos" (#181). These are the "usted" and "tú" forms
 * that copy tends to slip into; words that are also ordinary third person ("puede", "su") are
 * left out, because "el correo puede tardar" is correct.
 */
const FORMAL_IMPERATIVES =
  "abra|active|agregue|apruebe|arme|arrastre|cancele|cargue|compare|complete|compruebe|configure|confirme|consulte|copie|corrija|defina|descargue|desmarque|elija|escriba|espere|exporte|haga(?! falta)|importe|imprima|incluya|indique|ingrese|inicie|intente|marque|mire|pegue|ponga|presione|pregunte|pruebe|recargue|responda|revise|seleccione|suba|suelte|use|verifique|vincule|vuelva";
const NOT_VOSEO = new RegExp(
  `(?<![\\p{L}])(?:usted|ustedes|tú|puedes|quieres|tienes|necesitas|${FORMAL_IMPERATIVES}|\\p{L}*[áéíóú]\\p{L}+[ae](?:lo|la|los|las|le|les))(?![\\p{L}])`,
  "iu",
);

describe("Spanish register", () => {
  it("addresses the reader as vos in every interface text", () => {
    const wrong = Object.entries(es).filter(([, text]) => NOT_VOSEO.test(text));
    expect(wrong).toEqual([]);
  });

  it("addresses the reader as vos in the translated server messages", () => {
    const texts = serverTextSource.match(/"[^"\n]*"|`[^`]*`/g) ?? [];
    expect(texts.length).toBeGreaterThan(50);
    expect(texts.filter((text) => NOT_VOSEO.test(text))).toEqual([]);
  });
});
