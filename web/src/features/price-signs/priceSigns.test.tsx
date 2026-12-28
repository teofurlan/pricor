import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithI18n } from "../../test/render";
import { LAYOUTS, MAX_SIGNS, pagesOf } from "./design";
import { PriceSignsContainer } from "./PriceSignsContainer";
import { PriceSignsIsland } from "./PriceSignsIsland";
import { MAX_FILE_BYTES, readList } from "./readList";
import { SignPage } from "./SignPage";
import type { Product } from "./table";

const onEvent = vi.fn();
const start = () => renderWithI18n(<PriceSignsContainer onEvent={onEvent} />, "es");
beforeEach(() => onEvent.mockClear());
const paper = () => document.querySelector<HTMLElement>(".signs-print")!;
const printed = () => [...paper().querySelectorAll(".sign__name")].map((name) => name.textContent);
const paste = async (text: string) => {
  fireEvent.change(screen.getByLabelText(/copie las celdas/), { target: { value: text } });
  await userEvent.click(screen.getByRole("button", { name: "Usar lo que pegué" }));
};
const choose = (file: File) =>
  act(async () => {
    fireEvent.change(document.querySelector('input[type="file"]')!, { target: { files: [file] } });
  });
const product = (id: number, extra: Partial<Product> = {}): Product => ({
  id, name: `Producto ${id}`, price: { amount: 100, currency: "$" }, oldPrice: null, code: "", ...extra,
});

describe("PriceSignsIsland", () => {
  it("counts one visit and keeps working when the count fails", async () => {
    const fetchMock = vi.fn().mockRejectedValue(new Error("offline"));
    vi.stubGlobal("fetch", fetchMock);
    render(<PriceSignsIsland />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledOnce());
    expect(fetchMock.mock.calls[0][0]).toBe("/events");
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ event: "signs_visit", group: null });
    expect(document.querySelector('input[type="file"]')).toBeInTheDocument();
    vi.unstubAllGlobals();
  });
});

describe("PriceSignsContainer", () => {
  it("prints the pasted products and only the ticked ones", async () => {
    start();
    await paste("Producto\tPrecio\nYerba\t4.390\nArroz\t900");
    expect(screen.getByRole("heading", { name: "Lista pegada" })).toHaveFocus();
    expect(printed()).toEqual(["Yerba", "Arroz"]);
    await userEvent.click(screen.getByRole("checkbox", { name: /Arroz/ }));
    expect(printed()).toEqual(["Yerba"]);
    expect(screen.getByText("Carteles: 1. Hojas A4: 1.")).toBeInTheDocument();
  });

  it("opens the print dialog", async () => {
    const print = vi.spyOn(window, "print").mockImplementation(() => undefined);
    start();
    await userEvent.click(screen.getByRole("button", { name: "Probar con un ejemplo" }));
    await userEvent.click(screen.getByRole("button", { name: "Imprimir o guardar en PDF" }));
    expect(print).toHaveBeenCalledOnce();
    expect(onEvent).not.toHaveBeenCalled();
    print.mockRestore();
  });

  it("counts an own list and its print, with nothing from the list", async () => {
    const print = vi.spyOn(window, "print").mockImplementation(() => undefined);
    start();
    await paste("Producto\tPrecio\nYerba\t4.390");
    await userEvent.click(screen.getByRole("button", { name: "Imprimir o guardar en PDF" }));
    expect(onEvent.mock.calls).toEqual([["signs_list_loaded"], ["signs_printed"]]);
    print.mockRestore();
  });

  it("changes the price when another column is chosen", async () => {
    start();
    await paste("Producto\tPrecio costo\tPrecio venta\nYerba\t3.000\t4.390");
    expect(within(paper()).getByText("$ 4.390")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Precio"), "1");
    expect(within(paper()).getByText("$ 3.000")).toBeInTheDocument();
  });

  it("marks and clears everything from one box, which shows a partial selection", async () => {
    start();
    await paste("Producto\tPrecio\nYerba\t4.390\nArroz\t900");
    const all = () => screen.getByRole<HTMLInputElement>("checkbox", { name: /de la búsqueda/ });
    expect(all()).toBeChecked();
    await userEvent.click(screen.getByRole("checkbox", { name: /Arroz/ }));
    expect(all()).not.toBeChecked();
    expect(all().indeterminate).toBe(true);
    await userEvent.click(all());
    expect(printed()).toEqual([]);
    await userEvent.click(all());
    expect(printed()).toEqual(["Yerba", "Arroz"]);
  });

  it("prints in a colour the store picks, with a readable strip over it", async () => {
    start();
    await paste("Producto\tPrecio\nYerba\t4.390");
    fireEvent.input(screen.getByLabelText("Elegir el color"), { target: { value: "#ffee00" } });
    const sheet = paper().querySelector<HTMLElement>(".sheet-a4")!;
    expect(sheet.style.getPropertyValue("--sign-ink")).toBe("#ffee00");
    expect(sheet.style.getPropertyValue("--band-ink")).toBe("#111");
    expect(screen.getByRole("radio", { name: "Otro" })).toBeChecked();
    await userEvent.click(screen.getByRole("radio", { name: "Rojo" }));
    expect(paper().querySelector<HTMLElement>(".sheet-a4")!.style.getPropertyValue("--sign-ink")).toBe("");
  });

  it("starts a long list unticked, finds products without accents, and stops above the limit", async () => {
    start();
    const rows = Array.from({ length: MAX_SIGNS + 1 }, (_, i) => `${i ? `Caja ${i}` : "Lámpara"}\t100`);
    await paste(["Producto\tPrecio", ...rows].join("\n"));
    expect(printed()).toEqual([]);
    expect(screen.getByRole("button", { name: /Imprimir/ })).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/Buscar/), "lampara");
    await waitFor(() => expect(screen.getAllByRole("checkbox")).toHaveLength(2));
    await userEvent.click(screen.getByRole("checkbox", { name: /Marcar los 1 / }));
    expect(printed()).toEqual(["Lámpara"]);
    await userEvent.clear(screen.getByLabelText(/Buscar/));
    await userEvent.click(await screen.findByRole("checkbox", { name: /Desmarcar los 601 / }));
    await userEvent.click(screen.getByRole("checkbox", { name: /Marcar los 601 / }));
    expect(screen.getByText(/hasta 600 carteles/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Imprimir/ })).toBeDisabled();
  });

  it("explains an old Excel file and then accepts a CSV", async () => {
    start();
    await choose(new File(["x"], "lista.xls"));
    expect(await screen.findByRole("alert")).toHaveTextContent("guárdelo como .xlsx");
    await choose(new File(["Producto;Precio\nYerba;4.390"], "lista.csv"));
    expect(await screen.findByRole("heading", { name: "lista.csv" })).toBeInTheDocument();
    expect(printed()).toEqual(["Yerba"]);
  });
});

describe("readList", () => {
  it("reads the accents of a CSV saved by Excel in Windows-1252", async () => {
    const bytes = Uint8Array.from("Ca\u00f1o;90", (char) => char.charCodeAt(0));
    expect((await readList(new File([bytes], "a.csv")))[0].table).toEqual([["Caño", "90"]]);
  });

  it("names each problem", async () => {
    await expect(readList(new File(["x"], "a.pdf"))).rejects.toMatchObject({ problem: "unsupported" });
    await expect(readList(new File(["not a zip"], "a.xlsx"))).rejects.toMatchObject({ problem: "unreadable" });
    await expect(readList(new File([""], "a.csv"))).rejects.toMatchObject({ problem: "empty" });
    const big = new File(["x"], "a.csv");
    Object.defineProperty(big, "size", { value: MAX_FILE_BYTES + 1 });
    await expect(readList(big)).rejects.toMatchObject({ problem: "tooLarge" });
  });
});

describe("sheets", () => {
  it("fills each sheet before starting another", () => {
    const products = Array.from({ length: 9 }, (_, i) => product(i));
    expect(pagesOf(products, LAYOUTS[2]).map((page) => page.length)).toEqual([8, 1]);
    expect(pagesOf([], LAYOUTS[0])).toEqual([]);
  });

  it("shows the previous price only when it is really higher, in the same currency", () => {
    const products = [
      product(1, { oldPrice: { amount: 150, currency: "$" } }),
      product(2, { oldPrice: { amount: 90, currency: "$" } }),
      product(3, { oldPrice: { amount: 150, currency: "US$" } }),
    ];
    const { container } = renderWithI18n(<SignPage products={products} design={{ layout: LAYOUTS[2], band: "", color: "red" }} />, "es");
    expect([...container.querySelectorAll("s")].map((old) => old.textContent)).toEqual(["$ 150"]);
    expect(container.querySelector(".sign__band")).toBeNull();
  });
});
