import { supplierFromFileName } from "./supplierName";

describe("supplierFromFileName", () => {
  it("takes the text before the first underscore, dash or dot", () => {
    expect(supplierFromFileName("Acme_lista_2024.xlsx")).toBe("Acme");
    expect(supplierFromFileName("Acme-precios.csv")).toBe("Acme");
    expect(supplierFromFileName("Acme.pdf")).toBe("Acme");
  });

  it("keeps spaces inside the name and trims the ends", () => {
    expect(supplierFromFileName("Distribuidora Norte _semana 1.xlsx")).toBe("Distribuidora Norte");
  });

  it("falls back to the name without extension when the stem is empty", () => {
    expect(supplierFromFileName("_lista.xlsx")).toBe("_lista");
    expect(supplierFromFileName(".hidden")).toBe("");
  });
});
