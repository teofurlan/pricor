import { extractProducts, formatPrice, guessColumns, parseAmount, parseDelimited, parsePrice } from "./table";

describe("parseAmount", () => {
  it.each([
    ["1.234,50", 1234.5], ["$ 1.500", 1500], ["1,234.50", 1234.5], ["1,500", 1500], ["12,5", 12.5], ["12.50", 12.5],
    ["1.234.567", 1234567], ["1.234.567,89", 1234567.89], ["$1500,-", 1500], ["0,125", 0.125], ["ARS 900", 900], [4390, 4390],
  ])("reads %s", (text, amount) => expect(parseAmount(text)).toBe(amount));

  it.each(["", "consultar", "0", "-50", "2 x 1500 c/u", "1.23.4", "1,2,3", "1,234,5", "10%", 0, -3, null, true, new Date(0)])(
    "refuses %s instead of guessing", (value) => expect(parseAmount(value)).toBeNull(),
  );
});

describe("prices", () => {
  it("keeps dollars as dollars, from the cell or the column title", () => {
    expect(parsePrice("U$S 12,50")).toEqual({ amount: 12.5, currency: "US$" });
    expect(parsePrice(12.5, "Precio USD")).toEqual({ amount: 12.5, currency: "US$" });
    expect(parsePrice("$ 1.250", "Precio")).toEqual({ amount: 1250, currency: "$" });
  });

  it("prints cents only when there are any", () => {
    expect(formatPrice({ amount: 4390, currency: "$" })).toBe("$ 4.390");
    expect(formatPrice({ amount: 3999.9, currency: "$" })).toBe("$ 3.999,90");
    expect(formatPrice({ amount: 99.999, currency: "US$" })).toBe("US$ 100");
  });
});

describe("parseDelimited", () => {
  it("reads pasted cells, semicolon CSV and comma CSV", () => {
    expect(parseDelimited("Yerba\t4.390,50\r\nArroz\t900\r\n")).toEqual([["Yerba", "4.390,50"], ["Arroz", "900"]]);
    expect(parseDelimited("\uFEFFYerba;4.390,50\nArroz;900")).toEqual([["Yerba", "4.390,50"], ["Arroz", "900"]]);
    expect(parseDelimited('Yerba,"4.390,50"\nArroz,900')).toEqual([["Yerba", "4.390,50"], ["Arroz", "900"]]);
  });

  it("keeps separators, line breaks and quotes inside a quoted cell", () => {
    expect(parseDelimited('"Caño ""L""; 1/2\nnegro";500')).toEqual([['Caño "L"; 1/2\nnegro', "500"]]);
  });

  it("does not swallow rows after an inch mark at the start of a cell", () => {
    expect(parseDelimited('"L" metálica\t500\nTornillo 2"\t90')).toEqual([['"L" metálica', "500"], ['Tornillo 2"', "90"]]);
  });
});

describe("guessColumns", () => {
  it("skips the letterhead and finds the titles", () => {
    const table = [["Distribuidora", null], ["Lista de precios diciembre"], ["Código", "Descripción", "Precio lista", "Precio de venta"], ["A1", "Yerba", 3000, 4390]];
    expect(guessColumns(table)).toEqual({ header: 2, columns: { code: 0, name: 1, price: 3, oldPrice: -1 }, currency: -1 });
  });

  it("finds the previous price", () => {
    const table = [["Producto", "Precio anterior", "Precio"], ["Yerba", 5200, 4390]];
    expect(guessColumns(table).columns).toEqual({ name: 0, oldPrice: 1, price: 2, code: -1 });
  });

  it("works from the content when there are no titles", () => {
    expect(guessColumns([["101", "Yerba mate", "4.390"], ["102", "Arroz", "900"]])).toEqual({
      header: -1, columns: { name: 1, price: 2, oldPrice: -1, code: -1 }, currency: -1,
    });
  });

  it("leaves the price open when no column has amounts", () => {
    expect(guessColumns([["Yerba", "consultar"]]).columns.price).toBe(-1);
  });
});

it("extractProducts reports every row it leaves out", () => {
  const table = [["Producto", "Precio"], ["ALMACÉN", null], ["Yerba", "4.390"], [null, null], ["Arroz", "consultar"], [null, 50]];
  const { products, skipped } = extractProducts(table, guessColumns(table));
  expect(products.map(({ name, price }) => [name, price.amount])).toEqual([["Yerba", 4390]]);
  expect(skipped).toEqual(["ALMACÉN", "Arroz", "50"]);
});

it("takes dollars from the currency column, row by row", () => {
  const table = [["CODIGO", "DESCRIP", "MONEDA", "PRECIO"], ["1", "Cable", "$", 1846], ["2", "Antena", "U$S", 12]];
  const { products } = extractProducts(table, guessColumns(table));
  expect(products.map(({ price }) => formatPrice(price))).toEqual(["$ 1.846", "US$ 12"]);
});
