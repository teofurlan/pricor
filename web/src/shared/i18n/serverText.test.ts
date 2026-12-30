/// <reference types="node" />
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { en } from "./en";
import { es } from "./es";
import { describeError, describeFailure, describeNotAPriceList, localizeNotice, localizeReason, localizeServerText } from "./serverText";

describe("localizeServerText", () => {
  it.each([
    ["no column was identified as the cost price", "ninguna columna se identificó como el precio de costo"],
    ["2 columns were identified as the product code; exactly one is needed", "2 columnas se identificaron como el código de producto; se necesita exactamente una"],
    ["3 columns were identified as the barcode", "3 columnas se identificaron como el código de barras"],
    ["it is not known whether the cost price includes VAT", "no se sabe si el precio de costo incluye IVA"],
    ["prices include VAT but there is no VAT column or constant rate", "los precios incluyen IVA, pero no hay una columna de IVA ni una alícuota fija"],
    ["a units-per-pack source exists but it is not known whether the price is per pack", "hay un dato de unidades por bulto, pero no se sabe si el precio es por bulto"],
    ["the price is per pack but no units-per-pack source is known", "el precio es por bulto, pero no se sabe cuántas unidades trae cada bulto"],
    ["the currency of the prices is not known", "no se sabe en qué moneda están los precios"],
    ["a currency column exists but its values are not all recognized as currencies", "hay una columna de moneda, pero no todos sus valores se reconocen como monedas"],
    ["a currency column exists; its values were read as 'U$S' -> USD, '$' -> ARS and need the user's confirmation", "hay una columna de moneda; sus valores se leyeron como 'U$S' -> USD, '$' -> ARS y hace falta tu confirmación"],
    ["the confirmed currency map does not cover: 'EUR'", "la tabla de monedas confirmada no cubre: 'EUR'"],
    ["the prices include USD; it is not known whether to convert them to ARS", "los precios incluyen USD; no se sabe si convertirlos a ARS"],
    ["the prices include USD, EUR; one exchange rate cannot convert more than one currency", "los precios incluyen USD, EUR; una sola cotización no puede convertir más de una moneda"],
    ["column 'Precio' does not read as numbers, so its decimal and thousands separators are unknown", "la columna 'Precio' no se lee como números, así que no se conocen sus separadores de decimales y de miles"],
    ["4 value(s) such as '1.250' read as either thousands groups or decimals, and nothing else settles it", "4 valor(es) como '1.250' se pueden leer como miles o como decimales, y nada más lo resuelve"],
    ["conflicting evidence: ',' is decimal in '1,5' but '.' is decimal in '2.5'", "la evidencia se contradice: ',' es decimal en '1,5' pero '.' es decimal en '2.5'"],
    ["no separators in any value", "ningún valor tiene separadores"],
    ["the discount column 'Desc' that plan v2 applies is no longer in the file; assign the discount role to another column or start again as a first import", "la columna de descuento 'Desc' que aplica el plan v2 ya no está en el archivo; asigná el rol de descuento a otra columna o empezá de nuevo como primera importación"],
    ["CODIGO: supplier_code is empty", "CODIGO: el código de producto está vacío"],
    ["DESC: unreadable discount: '10%'", "DESC: descuento ilegible: '10%'"],
    ["DTO: conditional quantity discount '10% x  10 UN' cannot be applied to a unit cost", "DTO: el descuento por cantidad condicional '10% x  10 UN' no se puede aplicar a un costo unitario"],
    ["retail price is not used to compute unit cost", "el precio de venta sugerido no se usa para calcular el costo unitario"],
    ["quantity discount: its values depend on how much is bought, so no stage settles it as a discount", "descuento por cantidad: sus valores dependen de cuánto se compra, así que no se aplica automáticamente"],
    ["no keyword in the header and the values match no role", "el título no coincide con ninguna palabra clave y los valores no corresponden a un rol conocido"],
  ])("translates %j", (english, spanish) => {
    expect(localizeServerText(english, "es")).toBe(spanish);
    expect(localizeServerText(english, "en")).toBe(english);
  });

  it("keeps a text it does not know", () => {
    expect(localizeServerText("steps[2].rate_from: unknown field", "es")).toBe("steps[2].rate_from: unknown field");
  });
});

describe("localizeReason", () => {
  it.each([
    ["Costo: unit_price is empty", "Costo: la celda está vacía y hace falta el precio unitario"],
    ["Descripción: description is empty", "Descripción: la celda está vacía y hace falta la descripción"],
    ["Moneda: unmapped value 'U$S'", "Moneda: el valor 'U$S' no está en la tabla de equivalencias"],
    ["Moneda: unmapped value \"it's\"", "Moneda: el valor \"it's\" no está en la tabla de equivalencias"],
    ["required field supplier_code is missing", "falta un dato obligatorio: el código de producto"],
    ["negative unit cost: -5.00", "costo unitario negativo: -5.00"],
    ["unit cost out of range", "el costo unitario está fuera del rango permitido"],
    ["currency USD cannot be converted: the plan converts EUR to ARS", "la moneda USD no se puede convertir: el plan convierte de EUR a ARS"],
    ["converted unit cost out of range", "el costo unitario convertido está fuera del rango permitido"],
    ["arithmetic error in strip_vat: [<class 'decimal.Overflow'>]", "error de cálculo en el paso strip_vat ([<class 'decimal.Overflow'>])"],
    ["Costo: empty value, expected a number", "Costo: valor vacío; se esperaba un número"],
    ["Costo: value too long to be a number", "Costo: el valor es demasiado largo para ser un número"],
    ["Costo: not a number: 'abc'", "Costo: no es un número: 'abc'"],
    ["not a number: 'abc'", "no es un número: 'abc'"],
    ["Desc: conditional quantity discount '10% x 10 UN' cannot be applied to a unit cost", "Desc: el descuento por cantidad condicional '10% x 10 UN' no se puede aplicar a un costo unitario"],
    ["Desc: unreadable discount: '10%%'", "Desc: descuento ilegible: '10%%'"],
    ["Desc: discount out of range (0-100): '150'", "Desc: descuento fuera de rango (0-100): '150'"],
    ["IVA: empty value, expected a VAT rate", "IVA: valor vacío; se esperaba una alícuota de IVA"],
    ["IVA: unreadable VAT rate: 'x'", "IVA: alícuota de IVA ilegible: 'x'"],
    ["IVA: VAT rate out of range (0-100): '120'", "IVA: alícuota de IVA fuera de rango (0-100): '120'"],
    ["Bulto: units per pack is empty", "Bulto: las unidades por bulto están vacías"],
    ["Bulto: units per pack is not a number: 'x'", "Bulto: las unidades por bulto no son un número: 'x'"],
    ["Bulto: units per pack is zero", "Bulto: las unidades por bulto son cero"],
    ["Bulto: units per pack must be positive: '-2'", "Bulto: las unidades por bulto deben ser positivas: '-2'"],
    ["vat_rate is not available", "no hay alícuota de IVA disponible"],
    ["Código: Rubro: supplier_code is empty", "Código: Rubro: la celda está vacía y hace falta el código de producto"],
  ])("translates %j", (english, spanish) => {
    expect(localizeReason(english, "es")).toBe(spanish);
    expect(localizeReason(english, "en")).toBe(english);
  });

  it("never shows an unknown reason in English under Spanish", () => {
    const shown = localizeReason("something the engine never said before", "es");
    expect(shown).toBe("Esta fila tiene un problema que no pudimos describir. Revisá sus valores en el archivo original.");
    expect(localizeReason("something the engine never said before", "en")).toBe("something the engine never said before");
  });
});

describe("describeError", () => {
  it("keeps the server's own message in English", () => {
    expect(describeError({ code: "invalid_input", message: "'x' is not an option" }, "en")).toBe("'x' is not an option");
  });

  it.each([
    ["workspace_conflict", "Este cambio no se guardó: al mismo tiempo se guardó otro en tu espacio privado. Intentá de nuevo."],
    ["workspace_busy", "Tu espacio privado se está actualizando. Esperá unos segundos e intentá de nuevo."],
    ["workspace_unavailable", "No pudimos abrir tu espacio privado. Intentá de nuevo en unos minutos."],
  ])("says what to do about %s in Spanish", (code, text) => {
    expect(describeError({ code, message: "the workspace is not ready" }, "es")).toBe(text);
  });

  it("explains password-protected Excel files in plain Spanish", () => {
    const err = {
      code: "unreadable_file",
      message: "LISTA_000.xlsx is encrypted (password-protected); remove the password first",
    };
    expect(describeError(err, "es")).toBe(
      "El archivo «LISTA_000.xlsx» está protegido con contraseña. Abrilo en Excel, quitale la contraseña y volvé a cargarlo.",
    );
    expect(describeError(err, "en")).toBe(err.message);
  });

  it.each([
    ["the file is not a products export of the store; columns missing or repeated: SKU, Precio", "Este archivo no es la exportación de productos de Tiendanube. Faltan o se repiten estas columnas: SKU, Precio."],
    ["the store export must be the .csv file the store produces", "Cargá el archivo .csv que se descarga desde Tiendanube."],
    ["row 2 has a barcode that a spreadsheet program rounded (7,79E+12); export the products again and do not save the file from there", "La fila 2 tiene un código de barras que una planilla redondeó (7,79E+12). Exportá los productos de nuevo y no guardes el archivo desde Excel."],
    ["row 3 has a value in 'Precio' that is not a price such as 15,000.00: '15.000'", "La fila 3 tiene en «Precio» un valor que no se lee como precio: 15.000. Exportá los productos de nuevo y no modifiques el archivo."],
    ["row 4 has no value in 'Identificador de URL'", "La fila 4 no tiene valor en «Identificador de URL». Exportá los productos de nuevo."],
    ["row 5 has 30 cells and the header has 31", "La fila 5 está incompleta. Exportá los productos de nuevo y no modifiques el archivo."],
    ["the file has no products", "El archivo no tiene productos."],
  ])("explains why a store's products file was refused: %s", (message, expected) => {
    expect(describeError({ code: "unreadable_file", message }, "es")).toBe(expected);
    expect(describeError({ code: "unreadable_file", message }, "en")).toBe(message);
  });

  it("says what went wrong in Spanish for every known code", () => {
    expect(describeError({ code: "invalid_input", message: "'x' is not an option" }, "es")).toBe("El servidor rechazó ese dato. Revisalo e intentá de nuevo.");
    expect(describeError({ code: "session_not_found", message: "no session" }, "es")).toBe("Esta importación ya no existe. Empezá una nueva.");
  });

  it("falls back to a generic Spanish sentence, without the English message, for an unknown code", () => {
    expect(describeError({ code: "teapot", message: "short and stout" }, "es")).toBe("Ocurrió un error inesperado. Intentá de nuevo; si sigue pasando, volvé a cargar la página.");
  });
});

describe("localizeNotice", () => {
  it.each([
    [
      "stage 'gemma' could not classify columns (ModelUnavailableError): connection refused",
      "La detección automática no pudo clasificar todas las columnas.",
      "gemma (ModelUnavailableError): connection refused",
    ],
    [
      "stage 'laya' was skipped: the Laya model could not be loaded (ImportError: no module); install it",
      "Se omitió un paso automático opcional.",
      "laya: the Laya model could not be loaded (ImportError: no module); install it",
    ],
    [
      "the plan advisor could not help (ModelTimeoutError): timed out after 30s",
      "El asistente no pudo sugerir respuestas para esta lista.",
      "ModelTimeoutError: timed out after 30s",
    ],
    [
      "semantic memory could not be retrieved (EmbedderUnavailableError): no vector",
      "No se pudieron consultar tus notas guardadas.",
      "EmbedderUnavailableError: no vector",
    ],
  ])("gives a Spanish sentence for %j and keeps the technical detail apart", (english, sentence, detail) => {
    expect(localizeNotice(english, "es")).toEqual({ text: sentence, detail });
    expect(localizeNotice(english, "en")).toEqual({ text: english, detail: null });
  });

  it("keeps a notice it does not know as the server wrote it", () => {
    expect(localizeNotice("something new happened", "es")).toEqual({ text: "something new happened", detail: null });
  });
});

describe("combined export with different output formats", () => {
  it("explains it in Spanish instead of the generic step message", () => {
    const text = describeError({
      code: "invalid_operation",
      message: "these files were approved with different output formats; export them separately or approve them again with the same format",
    }, "es");
    expect(text).toBe("Estos archivos se aprobaron con formatos de salida distintos. Descargalos por separado o volvé a aprobarlos con el mismo formato.");
  });
});

describe("PDF error translations", () => {
  it.each([
    [
      "unsupported_format",
      "unsupported file type",
      "Ese tipo de archivo no se puede leer. Usá Excel (.xls, .xlsx), CSV o PDF.",
    ],
    [
      "unreadable_file",
      "this PDF has no readable table and the visual reader is currently unavailable",
      "Este PDF es escaneado o no tiene una tabla legible, y el lector visual no está disponible ahora. Intentá de nuevo más tarde o cargá un archivo Excel o CSV.",
    ],
    [
      "unreadable_file",
      "the PDF has no readable table and no vision model is configured",
      "Este PDF no tiene una tabla estructurada y no hay un lector visual configurado. Cargá un archivo Excel o CSV.",
    ],
    [
      "unreadable_file",
      "scanned PDF has 25 pages; the limit for visual extraction is 20",
      "Este PDF escaneado tiene 25 páginas; el límite para lectura visual es de 20 páginas.",
    ],
    [
      "unreadable_file",
      "the PDF has 250 pages; the limit is 200",
      "Este PDF tiene 250 páginas; el límite es de 200 páginas.",
    ],
    [
      "unreadable_file",
      "the PDF has no readable price table",
      "No se encontró una tabla de precios legible en este PDF.",
    ],
    [
      "unreadable_file",
      "cannot read the PDF broken.pdf",
      "No se pudo leer el archivo PDF. Revisá que no esté dañado ni protegido con contraseña.",
    ],
  ])("translates %s (%s) in Spanish", (code, message, expected) => {
    expect(describeError({ code, message }, "es")).toBe(expected);
  });
});

describe("not_a_price_list", () => {
  const message = "the file does not look like a price list";
  const error = (details: { verdict?: string; reasons?: string[] }) => ({ code: "not_a_price_list", message, details });

  it("says what was detected, joined into short sentences", () => {
    expect(describeError(error({ verdict: "not_price_list", reasons: ["no_prices", "no_codes", "mostly_text", "few_rows"] }), "es")).toBe(
      "Este archivo no parece una lista de precios (por ejemplo, una presentación o un documento de texto). Pricor solo puede trabajar con listas de productos y precios. No encontramos precios ni códigos. Casi todo el contenido es texto. Tiene muy pocas filas.",
    );
  });

  it("softens the headline when the server is unsure", () => {
    const { headline, detected } = describeNotAPriceList({ verdict: "unsure", reasons: ["no_codes"] }, "es");
    expect(headline).toMatch(/^No estamos seguros de que este archivo sea una lista de precios/);
    expect(detected).toBe("No encontramos códigos.");
  });

  it("works without details, in both languages", () => {
    expect(describeNotAPriceList(undefined, "es").detected).toBeNull();
    expect(describeError({ code: "not_a_price_list", message }, "en")).toMatch(/^This file does not look like a price list/);
    expect(describeNotAPriceList({ verdict: "not_price_list", reasons: ["no_prices", "no_codes"] }, "en").detected).toBe("We found no prices and no codes.");
  });
});

describe("error fallbacks", () => {
  const generic = "Ocurrió un error inesperado. Intentá de nuevo; si sigue pasando, volvé a cargar la página.";

  it("never leaks the English message of an unknown error in Spanish", () => {
    expect(describeError({ code: "something_new", message: "boom: kaput" }, "es")).toBe(generic);
    expect(describeError({ code: "unexpected_error", message: "Failed to fetch" }, "es")).toBe(generic);
  });

  it("keeps the server's message in English", () => {
    expect(describeError({ code: "something_new", message: "boom: kaput" }, "en")).toBe("boom: kaput");
  });

  it("describes any thrown value: API errors through their code, the rest as a generic message in Spanish", () => {
    expect(describeFailure({ code: "session_not_found", message: "no session" }, "es")).toBe("Esta importación ya no existe. Empezá una nueva.");
    expect(describeFailure(new Error("Network down"), "es")).toBe(generic);
    expect(describeFailure("a string", "es")).toBe(generic);
  });

  it("shows the message of a plain failure in English", () => {
    expect(describeFailure(new Error("Network down"), "en")).toBe("Network down");
    expect(describeFailure("a string", "en")).toBe("a string");
  });
});

describe("localizeReason against the backend fixture", () => {
  // The export adapters translate the same reasons in `src/pricor/export/adapters/reason_text.py`.
  const fixture = resolve(dirname(fileURLToPath(import.meta.url)), "../../../../tests/fixtures/rejection_reasons_es.json");
  const cases: Array<{ raw: string; es: string }> = JSON.parse(readFileSync(fixture, "utf-8"));

  it("has cases to compare", () => {
    expect(cases.length).toBeGreaterThan(0);
  });

  it.each(cases.map((c) => [c.raw, c.es]))("words %j in Spanish as the exports do", (raw, es) => {
    expect(localizeReason(raw, "es")).toBe(es);
  });
});

describe("a server that cannot be reached", () => {
  const failure = { code: "network_error", message: "The Pricor server cannot be reached." };

  it.each([["es", es], ["en", en]] as const)("is named in %s as the error banner names it", (language, texts) => {
    expect(describeError(failure, language)).toBe(texts["error.network_error"]);
    expect(describeFailure(failure, language)).toBe(texts["error.network_error"]);
  });
});

describe("choosing the standard columns", () => {
  it("explains in Spanish a name taken by a column this list does not bring", () => {
    const error = { code: "invalid_input", message: "column names must be unique; 'barcode' is repeated" };
    expect(describeError(error, "es")).toBe("Ya hay otra columna llamada «barcode», aunque esta lista no la traiga. Elegí otro nombre.");
  });
});
