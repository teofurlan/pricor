import type { Language } from "../api/types";
import { en } from "./en";
import { es } from "./es";

/**
 * The server explains questions, column issues and errors in English. These rules give the
 * Spanish interface the same sentences; a text without a rule is shown as the server wrote it.
 * Keep them in step with `domain/plan_builder.py`, `domain/cells.py` and
 * `importing/application/reuse_supplier_plan.py`.
 */
const ROLE_LABELS: Record<string, string> = {
  "the product code": "el código de producto",
  "supplier_code": "el código de producto",
  "code": "el código de producto",
  "the description": "la descripción",
  "description": "la descripción",
  "the cost price": "el precio de costo",
  "cost_price": "el precio de costo",
  "the unit price": "el precio unitario",
  "unit_price": "el precio unitario",
  "the barcode": "el código de barras",
  "barcode": "el código de barras",
  "the retail price": "el precio de venta sugerido",
  "retail_price": "el precio de venta sugerido",
  "suggested_retail_price": "el precio de venta sugerido",
  "the vat rate": "la alícuota de IVA",
  "vat_rate": "la alícuota de IVA",
  "the units per pack": "las unidades por bulto",
  "units_per_pack": "las unidades por bulto",
  "the discount": "el descuento",
  "discount": "el descuento",
  "the currency": "la moneda",
  "currency": "la moneda",
  "unit_cost_net": "el costo unitario",
};

const role = (label: string) => ROLE_LABELS[label] ?? label;

const RULES: Array<[RegExp, (...groups: string[]) => string]> = [
  [/^no column was identified as (.+)$/, (label) => `ninguna columna se identificó como ${role(label)}`],
  [/^(\d+) columns were identified as (.+); exactly one is needed$/, (count, label) => `${count} columnas se identificaron como ${role(label)}; se necesita exactamente una`],
  [/^(\d+) columns were identified as (.+)$/, (count, label) => `${count} columnas se identificaron como ${role(label)}`],
  [/^it is not known whether the cost price includes VAT$/, () => "no se sabe si el precio de costo incluye IVA"],
  [/^prices include VAT but there is no VAT column or constant rate$/, () => "los precios incluyen IVA, pero no hay una columna de IVA ni una alícuota fija"],
  [/^a units-per-pack source exists but it is not known whether the price is per pack$/, () => "hay un dato de unidades por bulto, pero no se sabe si el precio es por bulto"],
  [/^the price is per pack but no units-per-pack source is known$/, () => "el precio es por bulto, pero no se sabe cuántas unidades trae cada bulto"],
  [/^the currency of the prices is not known$/, () => "no se sabe en qué moneda están los precios"],
  [/^a currency column exists but its values are not all recognized as currencies$/, () => "hay una columna de moneda, pero no todos sus valores se reconocen como monedas"],
  [/^a currency column exists; its values were read as (.+) and need the user's confirmation$/, (map) => `hay una columna de moneda; sus valores se leyeron como ${map} y hace falta tu confirmación`],
  [/^the confirmed currency map does not cover: (.+)$/, (values) => `la tabla de monedas confirmada no cubre: ${values}`],
  [/^the prices include (.+); it is not known whether to convert them to (\w+)$/, (codes, target) => `los precios incluyen ${codes}; no se sabe si convertirlos a ${target}`],
  [/^the prices include (.+); one exchange rate cannot convert more than one currency$/, (codes) => `los precios incluyen ${codes}; una sola cotización no puede convertir más de una moneda`],
  [/^column (.+) does not read as numbers, so its decimal and thousands separators are unknown$/, (name) => `la columna ${name} no se lee como números, así que no se conocen sus separadores de decimales y de miles`],
  [/^(\d+) value\(s\) such as (.+) read as either thousands groups or decimals, and nothing else settles it$/, (count, example) => `${count} valor(es) como ${example} se pueden leer como miles o como decimales, y nada más lo resuelve`],
  [/^conflicting evidence: (.+) is decimal in (.+) but (.+) is decimal in (.+)$/, (a, inA, b, inB) => `la evidencia se contradice: ${a} es decimal en ${inA} pero ${b} es decimal en ${inB}`],
  [/^(.+) is the decimal separator: (\d+) value\(s\) prove it, e\.g\. (.+)$/, (separator, count, example) => `${separator} es el separador decimal: lo prueban ${count} valor(es), por ejemplo ${example}`],
  [/^no separators in any value$/, () => "ningún valor tiene separadores"],
  [/^native numeric cells carry no separators$/, () => "las celdas numéricas nativas no tienen separadores"],
  [/^no values$/, () => "no hay valores"],
  [/^the discount column (.+) that plan v(\d+) applies is no longer in the file; assign the discount role to another column or start again as a first import$/, (name, version) => `la columna de descuento ${name} que aplica el plan v${version} ya no está en el archivo; asigná el rol de descuento a otra columna o empezá de nuevo como primera importación`],
  [/^(.+): (.+) is empty$/, (column, roleName) => `${column}: ${role(roleName)} está vacío`],
  [/^(.+): conditional quantity discount '([^']*)' cannot be applied to a unit cost$/, (column, value) => `${column}: el descuento por cantidad condicional '${value}' no se puede aplicar a un costo unitario`],
  [/^(.+): unreadable discount: '([^']*)'$/, (column, value) => `${column}: descuento ilegible: '${value}'`],
  [/^retail price is not used to compute unit cost$/, () => "el precio de venta sugerido no se usa para calcular el costo unitario"],
  [/^quantity discount: its values depend on how much is bought, so no stage settles it as a discount$/, () => "descuento por cantidad: sus valores dependen de cuánto se compra, así que no se aplica automáticamente"],
  [/^your import note mentions a discount$/, () => "tu nota de importación menciona un descuento"],
  [/^your import note states prices are per pack$/, () => "tu nota de importación indica que el precio es por bulto"],
  [/^no keyword in the header and the values match no role$/, () => "el título no coincide con ninguna palabra clave y los valores no corresponden a un rol conocido"],
];

export function localizeServerText(text: string, language: Language): string {
  if (language !== "es") return text;
  for (const [pattern, translate] of RULES) {
    const match = pattern.exec(text);
    if (match) return translate(...match.slice(1));
  }
  return text;
}

/**
 * A row's rejection reasons come from `Engine._reject` (`domain/engine.py`) and `CellError`
 * (`domain/parsing.py`), each optionally prefixed with the header of the column it came from.
 * The header and any quoted value (Python's `repr`) are kept as the server wrote them.
 * Keep these in step with those two files, with their Python mirror
 * `src/pricor/export/adapters/reason_text.py` (the rejected-rows exports), and with the shared
 * fixture `tests/fixtures/rejection_reasons_es.json` that both test suites read.
 */
type ReasonRule = [RegExp, (header: string | undefined, ...groups: string[]) => string];

const reasonRule = (body: string, translate: (...groups: string[]) => string): ReasonRule => [
  new RegExp(`^(?:(.+): )?${body}$`),
  (header, ...groups) => (header ? `${header}: ` : "") + translate(...groups),
];

const REASON_RULES: ReasonRule[] = [
  reasonRule("units per pack is empty", () => "las unidades por bulto están vacías"),
  reasonRule("units per pack is not a number: (.+)", (value) => `las unidades por bulto no son un número: ${value}`),
  reasonRule("units per pack is zero", () => "las unidades por bulto son cero"),
  reasonRule("units per pack must be positive: (.+)", (value) => `las unidades por bulto deben ser positivas: ${value}`),
  reasonRule("(\\w+) is empty", (field) => `la celda está vacía y hace falta ${role(field)}`),
  reasonRule("unmapped value (.+)", (value) => `el valor ${value} no está en la tabla de equivalencias`),
  reasonRule("required field (\\w+) is missing", (field) => `falta un dato obligatorio: ${role(field)}`),
  reasonRule("negative unit cost: (.+)", (cost) => `costo unitario negativo: ${cost}`),
  reasonRule("unit cost out of range", () => "el costo unitario está fuera del rango permitido"),
  reasonRule("currency (.+) cannot be converted: the plan converts (.+) to (.+)", (currency, from, to) => `la moneda ${currency} no se puede convertir: el plan convierte de ${from} a ${to}`),
  reasonRule("converted unit cost out of range", () => "el costo unitario convertido está fuera del rango permitido"),
  reasonRule("arithmetic error in (\\w+): ([\\s\\S]*)", (op, error) => `error de cálculo en el paso ${op} (${error})`),
  reasonRule("empty value, expected a number", () => "valor vacío; se esperaba un número"),
  reasonRule("value too long to be a number", () => "el valor es demasiado largo para ser un número"),
  reasonRule("not a number: (.+)", (value) => `no es un número: ${value}`),
  reasonRule("conditional quantity discount (.+) cannot be applied to a unit cost", (value) => `el descuento por cantidad condicional ${value} no se puede aplicar a un costo unitario`),
  reasonRule("unreadable discount: (.+)", (value) => `descuento ilegible: ${value}`),
  reasonRule("discount out of range \\(0-100\\): (.+)", (value) => `descuento fuera de rango (0-100): ${value}`),
  reasonRule("empty value, expected a VAT rate", () => "valor vacío; se esperaba una alícuota de IVA"),
  reasonRule("unreadable VAT rate: (.+)", (value) => `alícuota de IVA ilegible: ${value}`),
  reasonRule("VAT rate out of range \\(0-100\\): (.+)", (value) => `alícuota de IVA fuera de rango (0-100): ${value}`),
  reasonRule("vat_rate is not available", () => "no hay alícuota de IVA disponible"),
];

const UNKNOWN_REASON_ES = "Esta fila tiene un problema que no pudimos describir. Revisá sus valores en el archivo original.";

/**
 * Why a row was rejected, for display. In Spanish a reason the rules do not know becomes a
 * generic sentence rather than the server's English; match and submit the raw reason, not this.
 */
export function localizeReason(text: string, language: Language): string {
  if (language !== "es") return text;
  for (const [pattern, translate] of REASON_RULES) {
    const match = pattern.exec(text);
    if (match) return translate(match[1], ...match.slice(2));
  }
  return UNKNOWN_REASON_ES;
}

/**
 * Session notices name a stage and quote the error behind it. In Spanish the sentence is
 * translated and the error (class and message, which only the library can word) is kept apart
 * as technical detail. Keep them in step with `importing/application/cascade.py` and
 * `importing/application/import_first_time.py`.
 */
const NOTICE_RULES: Array<[RegExp, (...groups: string[]) => { text: string; detail: string }]> = [
  [/^stage '(.+?)' could not classify columns \((\w+)\): ([\s\S]*)$/, (stage, kind, message) => ({ text: "La detección automática no pudo clasificar todas las columnas.", detail: `${stage} (${kind}): ${message}` })],
  [/^stage '(.+?)' was skipped: ([\s\S]*)$/, (stage, reason) => ({ text: "Se omitió un paso automático opcional.", detail: `${stage}: ${reason}` })],
  [/^the plan advisor could not help \((\w+)\): ([\s\S]*)$/, (kind, message) => ({ text: "El asistente no pudo sugerir respuestas para esta lista.", detail: `${kind}: ${message}` })],
  [/^semantic memory could not be retrieved \((\w+)\): ([\s\S]*)$/, (kind, message) => ({ text: "No se pudieron consultar tus notas guardadas.", detail: `${kind}: ${message}` })],
];

/** A session notice: the server's text in English; in Spanish a sentence plus its technical detail. */
export function localizeNotice(message: string, language: Language): { text: string; detail: string | null } {
  if (language === "es") {
    for (const [pattern, translate] of NOTICE_RULES) {
      const match = pattern.exec(message);
      if (match) return translate(...match.slice(1));
    }
  }
  return { text: message, detail: null };
}

const SPANISH_ERRORS: Record<string, string> = {
  invalid_input: "El servidor rechazó ese dato. Revisalo e intentá de nuevo.",
  invalid_request: "El servidor no entendió el pedido. Revisá los datos e intentá de nuevo.",
  invalid_operation: "Ese paso no se puede hacer ahora. Revisá el paso actual de la importación.",
  application_error: "El servidor no pudo completar el pedido con esos datos.",
  workspace_conflict: "Este cambio no se guardó: al mismo tiempo se guardó otro en tu espacio privado. Intentá de nuevo.",
  workspace_busy: "Tu espacio privado se está actualizando. Esperá unos segundos e intentá de nuevo.",
  workspace_unavailable: "No pudimos abrir tu espacio privado. Intentá de nuevo en unos minutos.",
  session_not_found: "Esta importación ya no existe. Empezá una nueva.",
  question_not_found: "Esa pregunta ya no está abierta en esta importación.",
  output_format_not_found: "Todavía no hay columnas propias guardadas.",
  memory_not_found: "Esa nota ya no existe.",
  supplier_not_found: "Ese proveedor ya no existe. Volvé a cargar la lista.",
  compared_product_not_found: "Ese producto comparado ya no existe. Volvé a cargar la página.",
  presentation_not_found: "Ese proveedor ya no está en este producto. Volvé a cargar la página.",
  candidates_changed: "Tus listas cambiaron desde que viste estas filas, así que no se guardó nada. Buscá el producto de nuevo.",
  supplier_already_exists: "Ya existe otro proveedor con ese nombre. Si es un duplicado, usá Fusionar.",
  invalid_memory_text: "La nota no es válida. Revisá el texto e intentá de nuevo.",
  accepted_suggestion_conflict: "Esa sugerencia ya no coincide con tu respuesta, así que no se guardó.",
  model_unavailable: "Los modelos locales no responden ahora. Podés seguir respondiendo vos.",
  memory_unavailable: "La memoria no está disponible ahora.",
  embedder_unavailable: "El modelo que busca en la memoria no está disponible ahora.",
  unsupported_format: "Ese tipo de archivo no se puede leer. Usá Excel (.xls, .xlsx), CSV o PDF.",
  file_too_large: "El archivo es demasiado grande.",
  too_many_rows: "El archivo tiene demasiadas filas.",
  store_review_changed: "Los precios cambiaron desde que los revisaste. Compará de nuevo y revisalos antes de descargar el archivo.",
  unreadable_file: "No se pudo leer el archivo. Revisá que no esté dañado ni vacío.",
  internal_error: "Algo falló dentro de Pricor. Intentá de nuevo.",
};

const UNEXPECTED_ERROR_ES = "Ocurrió un error inesperado. Intentá de nuevo; si sigue pasando, volvé a cargar la página.";

const SPANISH_NOT_FOUND: Record<string, string> = {
  no_prices: "precios",
  no_codes: "códigos",
};
const ENGLISH_NOT_FOUND: Record<string, string> = {
  no_prices: "prices",
  no_codes: "codes",
};

/** The two parts of the "this is not a price list" message: a headline and what was detected (null when nothing is known). */
export function describeNotAPriceList(
  details: { verdict?: string; reasons?: string[] } | undefined,
  language: Language,
): { headline: string; detected: string | null } {
  const reasons = details?.reasons ?? [];
  const spanish = language === "es";
  const missing = reasons.flatMap((reason) => ((spanish ? SPANISH_NOT_FOUND : ENGLISH_NOT_FOUND)[reason] ?? []));
  const sentences: string[] = [];
  if (missing.length > 0) {
    sentences.push(spanish ? `No encontramos ${missing.join(" ni ")}.` : `We found no ${missing.join(" and no ")}.`);
  }
  if (reasons.includes("mostly_text")) sentences.push(spanish ? "Casi todo el contenido es texto." : "Almost all of the content is text.");
  if (reasons.includes("few_rows")) sentences.push(spanish ? "Tiene muy pocas filas." : "It has very few rows.");
  const unsure = details?.verdict === "unsure";
  const headline = spanish
    ? unsure
      ? "No estamos seguros de que este archivo sea una lista de precios. Pricor solo puede trabajar con listas de productos y precios."
      : "Este archivo no parece una lista de precios (por ejemplo, una presentación o un documento de texto). Pricor solo puede trabajar con listas de productos y precios."
    : unsure
      ? "We are not sure this file is a price list. Pricor can only work with lists of products and prices."
      : "This file does not look like a price list (for example, a presentation or a text document). Pricor can only work with lists of products and prices.";
  return { headline, detected: sentences.length > 0 ? sentences.join(" ") : null };
}

/** Why the products file of a store was refused. Keep in step with `store_update/adapters/tiendanube_export_reader.py`. */
const STORE_FILE_RULES: Array<[RegExp, (...groups: string[]) => string]> = [
  [/^the file is not a products export of the store; columns missing or repeated: (.+)$/, (columns) => `Este archivo no es la exportación de productos de Tiendanube. Faltan o se repiten estas columnas: ${columns}.`],
  [/^the store export must be the \.csv file the store produces$/, () => "Cargá el archivo .csv que se descarga desde Tiendanube."],
  [/^row (\d+) has a barcode that a spreadsheet program rounded \((.+)\)/, (row, code) => `La fila ${row} tiene un código de barras que una planilla redondeó (${code}). Exportá los productos de nuevo y no guardes el archivo desde Excel.`],
  [/^row (\d+) has a value in '(.+)' that is not a price such as 15,000\.00: ['"](.*)['"]$/, (row, column, value) => `La fila ${row} tiene en «${column}» un valor que no se lee como precio: ${value}. Exportá los productos de nuevo y no modifiques el archivo.`],
  [/^row (\d+) has no value in '(.+)'$/, (row, column) => `La fila ${row} no tiene valor en «${column}». Exportá los productos de nuevo.`],
  [/^row (\d+) has \d+ cells and the header has \d+$/, (row) => `La fila ${row} está incompleta. Exportá los productos de nuevo y no modifiques el archivo.`],
  [/^the update has (\d+) rows and the store takes (\d+) per import$/, (rows, limit) => `El archivo tendría ${rows} filas y Tiendanube acepta ${limit} por importación. Incluí menos productos.`],
  [/^the file has no products$/, () => "El archivo no tiene productos."],
];

/** A failed call for an error banner: the server's message in English, a Spanish sentence in Spanish. */
export function describeError(error: { code: string; message: string; details?: { verdict?: string; reasons?: string[] } }, language: Language): string {
  if (error.code === "not_a_price_list") {
    const { headline, detected } = describeNotAPriceList(error.details, language);
    return detected ? `${headline} ${detected}` : headline;
  }
  // The same words as the error banner, wherever the failure shows.
  if (error.code === "network_error") return (language === "es" ? es : en)["error.network_error"];
  if (language !== "es") return error.message;
  if (error.message.startsWith("these files were approved with different output formats")) {
    return "Estos archivos se aprobaron con formatos de salida distintos. Descargalos por separado o volvé a aprobarlos con el mismo formato.";
  }
  if (error.message === "leave at least one of the columns every list has") {
    return "Dejá visible al menos una de las columnas que tienen todas las listas: código, descripción, costo, moneda o fila original.";
  }
  const repeatedColumn = /^column names must be unique; (['"])(.*)\1 is repeated$/.exec(error.message);
  if (repeatedColumn) {
    return `Ya hay otra columna llamada «${repeatedColumn[2]}», aunque esta lista no la traiga. Elegí otro nombre.`;
  }
  if (error.message.includes("visual reader is currently unavailable")) {
    return "Este PDF es escaneado o no tiene una tabla legible, y el lector visual no está disponible ahora. Intentá de nuevo más tarde o cargá un archivo Excel o CSV.";
  }
  if (error.message.includes("no vision model is configured")) {
    return "Este PDF no tiene una tabla estructurada y no hay un lector visual configurado. Cargá un archivo Excel o CSV.";
  }
  const pageLimitMatch = /^scanned PDF has (\d+) pages; the limit for visual extraction is (\d+)$/.exec(error.message);
  if (pageLimitMatch) {
    return `Este PDF escaneado tiene ${pageLimitMatch[1]} páginas; el límite para lectura visual es de ${pageLimitMatch[2]} páginas.`;
  }
  const digitalLimitMatch = /^the PDF has (\d+) pages; the limit is (\d+)$/.exec(error.message);
  if (digitalLimitMatch) {
    return `Este PDF tiene ${digitalLimitMatch[1]} páginas; el límite es de ${digitalLimitMatch[2]} páginas.`;
  }
  if (error.message === "the PDF has no readable price table" || error.message === "the PDF has no table") {
    return "No se encontró una tabla de precios legible en este PDF.";
  }
  const encryptedMatch = /^(.+) is encrypted \(password-protected\); remove the password first$/i.exec(error.message);
  if (encryptedMatch) {
    return `El archivo «${encryptedMatch[1]}» está protegido con contraseña. Abrilo en Excel, quitale la contraseña y volvé a cargarlo.`;
  }
  if (error.message.startsWith("cannot read the PDF")) {
    return "No se pudo leer el archivo PDF. Revisá que no esté dañado ni protegido con contraseña.";
  }
  for (const [pattern, translate] of STORE_FILE_RULES) {
    const match = pattern.exec(error.message);
    if (match) return translate(...match.slice(1));
  }
  return SPANISH_ERRORS[error.code] ?? UNEXPECTED_ERROR_ES;
}

/** Any thrown value for an error banner: API errors through their code, anything else as a generic Spanish sentence. */
export function describeFailure(failure: unknown, language: Language): string {
  if (typeof failure === "object" && failure !== null && typeof (failure as { code?: unknown }).code === "string" && typeof (failure as { message?: unknown }).message === "string") {
    return describeError(failure as Parameters<typeof describeError>[0], language);
  }
  if (language === "es") return UNEXPECTED_ERROR_ES;
  return failure instanceof Error ? failure.message : String(failure);
}

/** A `constant:` answer as the interface writes numbers: "10,5 %" in Spanish, "10.5%" in English. */
export function formatTypedValue(questionId: string, token: string, language: Language): string {
  const value = token.replace(/^constant:/, "");
  if (questionId === "discounts") {
    const parts = value.split("+").filter(Boolean);
    return parts
      .map((part) => (language === "es" ? `${part.replace(".", ",")}\u00a0%` : `${part}%`))
      .join(" + ");
  }
  const percent = questionId === "vat_rate";
  if (language === "es") return value.replace(".", ",") + (percent ? " %" : "");
  return value + (percent ? "%" : "");
}
