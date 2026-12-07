import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../../shared/api/client";
import { renderWithI18n } from "../../test/render";
import { I18nProvider, useI18n } from "../../shared/i18n";
import { UploadForm } from "./UploadForm";

describe("UploadForm", () => {
  const supplierOf = (name: string) => screen.getByLabelText(`Supplier for ${name}`);

  it("cannot start until there is a file with a supplier name", async () => {
    renderWithI18n(<UploadForm busy={false} onSubmit={vi.fn()} />);
    const start = screen.getByRole("button", { name: "Start import" });
    expect(start).toBeDisabled();

    await userEvent.upload(screen.getByLabelText("Price list file"), new File(["a"], "Ferreteria_lista.csv"));
    expect(supplierOf("Ferreteria_lista.csv")).toHaveValue("Ferreteria");
    expect(start).toBeEnabled();

    await userEvent.clear(supplierOf("Ferreteria_lista.csv"));
    expect(start).toBeDisabled();
  });

  it("submits the supplier, file, optional sheet and language for a multi-sheet file", async () => {
    const onSubmit = vi.fn();
    const onInspectSheets = vi.fn().mockResolvedValue(["Hoja 1", "Hoja 2"]);
    renderWithI18n(<UploadForm busy={false} onSubmit={onSubmit} onInspectSheets={onInspectSheets} />);
    const file = new File(["a"], "catalogo.xlsx");
    await userEvent.upload(screen.getByLabelText("Price list file"), file);
    await userEvent.clear(supplierOf("catalogo.xlsx"));
    await userEvent.type(supplierOf("catalogo.xlsx"), "Acme");

    const sheetSelect = await screen.findByLabelText("Sheet for catalogo.xlsx");
    expect(sheetSelect).toHaveValue("");
    expect(within(sheetSelect).getByRole("option", { name: "First sheet with data" })).toHaveValue("");

    await userEvent.selectOptions(sheetSelect, "Hoja 2");
    await userEvent.selectOptions(screen.getByLabelText("Language of the questions"), "es");
    await userEvent.click(screen.getByRole("button", { name: "Start import" }));

    expect(onSubmit).toHaveBeenCalledWith({ file, supplierName: "Acme", sheet: "Hoja 2", language: "es" });
  });

  it("replaces the file when only one is accepted, and ignores the sheets of the file it replaced", async () => {
    const answers: Record<string, (names: string[]) => void> = {};
    const onInspectSheets = vi.fn((file: File) => new Promise<string[]>((resolve) => { answers[file.name] = resolve; }));
    renderWithI18n(<UploadForm busy={false} onSubmit={vi.fn()} onInspectSheets={onInspectSheets} />);
    await userEvent.upload(screen.getByLabelText("Price list file"), new File(["a"], "primero.xlsx"));
    await userEvent.upload(screen.getByLabelText("Price list file"), new File(["b"], "segundo.xlsx"));
    answers["segundo.xlsx"](["Nueva 1", "Nueva 2"]);
    const sheet = await screen.findByLabelText("Sheet for segundo.xlsx");
    answers["primero.xlsx"](["Vieja 1", "Vieja 2"]);
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.queryByLabelText("Sheet for primero.xlsx")).toBeNull();
    expect(screen.queryByLabelText("Supplier for primero.xlsx")).toBeNull();
    expect(within(sheet).getByRole("option", { name: "Nueva 1" })).toBeInTheDocument();
  });

  it("says so when the sheets of a file cannot be read", async () => {
    const onInspectSheets = vi.fn().mockRejectedValue(new ApiError(415, "unsupported_format", "unsupported file type"));
    renderWithI18n(<UploadForm busy={false} onSubmit={vi.fn()} onInspectSheets={onInspectSheets} />);
    await userEvent.upload(screen.getByLabelText("Price list file"), new File(["a"], "lista.xlsx"));
    expect(await screen.findByText("Could not read this file: unsupported file type")).toBeInTheDocument();
  });

  it("hides the sheet select when the file has only one sheet or is single-sheet csv", async () => {
    const onSubmit = vi.fn();
    const onInspectSheets = vi.fn().mockResolvedValue(["lista_octubre"]);
    renderWithI18n(<UploadForm busy={false} onSubmit={onSubmit} onInspectSheets={onInspectSheets} />);
    const file = new File(["a"], "lista.csv");
    await userEvent.upload(screen.getByLabelText("Price list file"), file);
    await waitFor(() => expect(onInspectSheets).toHaveBeenCalled());
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(screen.queryByLabelText(/Sheet for/)).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Start import" }));
    expect(onSubmit).toHaveBeenCalledWith({ file, supplierName: "lista", sheet: "", language: "en" });
  });

  it("renders drop zone copy, nests the file input for focus rings, and changes text on dragover", () => {
    renderWithI18n(<UploadForm busy={false} onSubmit={vi.fn()} />);
    const dropzone = document.querySelector(".dropzone");
    expect(dropzone).toBeInTheDocument();
    expect(dropzone?.contains(screen.getByLabelText("Price list file"))).toBe(true);
    expect(within(dropzone as HTMLElement).getByText("Drag your price list here")).toBeInTheDocument();
    expect(within(dropzone as HTMLElement).getByText("or")).toBeInTheDocument();
    expect(within(dropzone as HTMLElement).getByText("Choose file")).toBeInTheDocument();
    expect(within(dropzone as HTMLElement).getByText("Excel (.xls, .xlsx), CSV or PDF · up to 20 MB")).toBeInTheDocument();

    const file = new File(["col1,col2"], "test.csv", { type: "text/csv" });
    fireEvent.dragOver(dropzone!, { dataTransfer: { files: [file] } });
    expect(within(dropzone as HTMLElement).getByText("Drop it to read it")).toBeInTheDocument();

    fireEvent.dragLeave(dropzone!);
    expect(within(dropzone as HTMLElement).getByText("Drag your price list here")).toBeInTheDocument();
  });

  it("renders drop zone copy and dragover text in Spanish", () => {
    renderWithI18n(<UploadForm busy={false} onSubmit={vi.fn()} />, "es");
    const dropzone = document.querySelector(".dropzone");
    expect(dropzone).toBeInTheDocument();
    expect(within(dropzone as HTMLElement).getByText("Arrastre su lista de precios aquí")).toBeInTheDocument();
    expect(within(dropzone as HTMLElement).getByText("o")).toBeInTheDocument();
    expect(within(dropzone as HTMLElement).getByText("Seleccionar archivo")).toBeInTheDocument();
    expect(within(dropzone as HTMLElement).getByText("Excel (.xls, .xlsx), CSV o PDF · hasta 20 MB")).toBeInTheDocument();

    const file = new File(["col1,col2"], "test.csv", { type: "text/csv" });
    fireEvent.dragOver(dropzone!, { dataTransfer: { files: [file] } });
    expect(within(dropzone as HTMLElement).getByText("Suéltela para leerla")).toBeInTheDocument();
  });

  it("shows a chosen file as a tile with its type mark, name, extension and size, then the key to change it", async () => {
    renderWithI18n(<UploadForm busy={false} onSubmit={vi.fn()} />);
    const file = new File(["a".repeat(1536)], "precios-semana-42.csv", { type: "text/csv" });
    await userEvent.upload(screen.getByLabelText("Price list file"), file);

    expect(document.querySelector(".dropzone")).toBeNull();
    const tiles = within(screen.getByRole("list", { name: "Chosen files" })).getAllByRole("listitem");
    expect(tiles).toHaveLength(2);
    expect(within(tiles[0]).getByText("CSV")).toBeInTheDocument();
    expect(within(tiles[0]).getByText("precios-semana-42")).toBeInTheDocument();
    expect(within(tiles[0]).getByText(".csv")).toBeInTheDocument();
    expect(within(tiles[0]).getByText("1.5 KB")).toBeInTheDocument();
    expect(within(tiles[0]).getByRole("button", { name: "Remove precios-semana-42.csv" })).toBeInTheDocument();
    expect(within(tiles[1]).getByRole("button", { name: "Change file" })).toBeInTheDocument();
  });

  it("marks each kind of price list with its own type", async () => {
    renderWithI18n(<UploadForm busy={false} onSubmit={vi.fn()} onSubmitMany={vi.fn()} />);
    expect(screen.getByLabelText("Price list file")).toHaveAttribute("accept", expect.stringContaining(".pdf"));
    await userEvent.upload(screen.getByLabelText("Price list file"), [
      new File(["a"], "a.xlsx"), new File(["b"], "b.XLS"), new File(["c"], "c.xlsm"), new File(["d"], "d.csv"), new File(["e"], "e.pdf"),
    ]);
    const tiles = within(screen.getByRole("list", { name: "Chosen files" })).getAllByRole("listitem");
    expect(tiles.slice(0, 5).map((tile) => tile.querySelector(".file-mark")?.getAttribute("data-kind"))).toEqual(["xlsx", "xls", "xlsm", "csv", "pdf"]);
    expect(within(tiles[1]).getByText("XLS")).toBeInTheDocument();
    expect(within(tiles[1]).getByText(".XLS")).toBeInTheDocument();
    expect(within(tiles[4]).getByText("PDF")).toBeInTheDocument();
  });

  it("accepts only one dropped file when the form takes one file", async () => {
    renderWithI18n(<UploadForm busy={false} onSubmit={vi.fn()} />);
    const dropzone = document.querySelector(".dropzone");
    expect(dropzone).not.toHaveClass("dropzone--active");

    const file1 = new File(["1"], "primero.csv", { type: "text/csv" });
    const file2 = new File(["2"], "segundo.csv", { type: "text/csv" });
    fireEvent.dragOver(dropzone!, { dataTransfer: { files: [file1] } });
    expect(dropzone).toHaveClass("dropzone--active");
    fireEvent.dragLeave(dropzone!);
    expect(dropzone).not.toHaveClass("dropzone--active");

    fireEvent.drop(dropzone!, { dataTransfer: { files: [file1, file2] } });

    expect(screen.getByText("primero")).toBeInTheDocument();
    expect(screen.queryByText("segundo")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Change file" })).toBeInTheDocument();
    expect(screen.getByLabelText("Price list file")).toBeInTheDocument();
  });

  it("adds files sideways with the add key always last, and lists one supplier per file below", async () => {
    const onSubmit = vi.fn();
    const onSubmitMany = vi.fn();
    renderWithI18n(<UploadForm busy={false} onSubmit={onSubmit} onSubmitMany={onSubmitMany} />);
    const first = new File(["a"], "Ferreteria_lista.csv");
    const second = new File(["b"], "acme-semana-3.xlsx");
    const third = new File(["c"], "Dipel.xlsx");
    await userEvent.upload(screen.getByLabelText("Price list file"), first);
    await userEvent.upload(screen.getByLabelText("Price list file"), [second, third]);

    const tray = screen.getByRole("list", { name: "Chosen files" });
    const tiles = within(tray).getAllByRole("listitem");
    expect(tiles).toHaveLength(4);
    expect(tiles.slice(0, 3).map((tile) => tile.querySelector(".file-tile__name")?.textContent)).toEqual(["Ferreteria_lista", "acme-semana-3", "Dipel"]);
    expect(within(tiles[3]).getByRole("button", { name: "Add files" })).toBeInTheDocument();
    expect(supplierOf("Ferreteria_lista.csv")).toHaveValue("Ferreteria");
    expect(supplierOf("acme-semana-3.xlsx")).toHaveValue("acme");
    expect(supplierOf("Dipel.xlsx")).toHaveValue("Dipel");

    await userEvent.click(within(tiles[1]).getByRole("button", { name: "Remove acme-semana-3.xlsx" }));
    expect(within(tray).getAllByRole("listitem")).toHaveLength(3);
    expect(screen.queryByLabelText("Supplier for acme-semana-3.xlsx")).toBeNull();

    await userEvent.type(supplierOf("Dipel.xlsx"), " SA");
    await userEvent.click(screen.getByRole("button", { name: "Start import" }));
    expect(onSubmit).not.toHaveBeenCalled();
    expect(onSubmitMany).toHaveBeenCalledWith([
      { file: first, supplierName: "Ferreteria", sheet: "", language: "en", forceFirstImport: false },
      { file: third, supplierName: "Dipel SA", sheet: "", language: "en", forceFirstImport: false },
    ]);
  });

  it("waits until sheet inspection finishes before enabling Start import", async () => {
    let resolveSheets!: (names: string[]) => void;
    const onInspectSheets = vi.fn(() => new Promise<string[]>((resolve) => { resolveSheets = resolve; }));
    renderWithI18n(<UploadForm busy={false} onSubmit={vi.fn()} onInspectSheets={onInspectSheets} />);
    await userEvent.upload(screen.getByLabelText("Price list file"), new File(["a"], "catalogo.xlsx"));

    const start = screen.getByRole("button", { name: "Start import" });
    expect(start).toBeDisabled();

    resolveSheets(["Hoja 1", "Hoja 2"]);
    await screen.findByLabelText("Sheet for catalogo.xlsx");
    expect(start).toBeEnabled();
  });

  it("keeps question language and start-from-scratch available when queuing several files", async () => {
    const onSubmitMany = vi.fn();
    renderWithI18n(<UploadForm busy={false} onSubmit={vi.fn()} onSubmitMany={onSubmitMany} />);
    const first = new File(["a"], "Ferreteria_lista.csv");
    const second = new File(["b"], "acme-semana-3.xlsx");
    await userEvent.upload(screen.getByLabelText("Price list file"), [first, second]);

    await userEvent.selectOptions(screen.getByLabelText("Language of the questions"), "es");
    await userEvent.click(screen.getByLabelText("Start from scratch instead of reusing the saved plan"));
    await userEvent.click(screen.getByRole("button", { name: "Start import" }));

    expect(onSubmitMany).toHaveBeenCalledWith([
      { file: first, supplierName: "Ferreteria", sheet: "", language: "es", forceFirstImport: true },
      { file: second, supplierName: "acme", sheet: "", language: "es", forceFirstImport: true },
    ]);
  });

  it("does not add the same file twice", async () => {
    renderWithI18n(<UploadForm busy={false} onSubmit={vi.fn()} onSubmitMany={vi.fn()} />);
    const file = new File(["a"], "lista.csv", { lastModified: 1 });
    await userEvent.upload(screen.getByLabelText("Price list file"), file);
    await userEvent.upload(screen.getByLabelText("Price list file"), file);
    expect(within(screen.getByRole("list", { name: "Chosen files" })).getAllByRole("listitem")).toHaveLength(2);
  });

  it("returns to the drop zone when the last file is removed", async () => {
    renderWithI18n(<UploadForm busy={false} onSubmit={vi.fn()} onSubmitMany={vi.fn()} />);
    await userEvent.upload(screen.getByLabelText("Price list file"), new File(["a"], "lista.csv"));
    await userEvent.click(screen.getByRole("button", { name: "Remove lista.csv" }));
    expect(document.querySelector(".dropzone")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Chosen files" })).toBeNull();
    expect(screen.getByRole("button", { name: "Start import" })).toBeDisabled();
  });

  it("starts a one-file import as before when only one file was added to a form that takes several", async () => {
    const onSubmit = vi.fn();
    const onSubmitMany = vi.fn();
    renderWithI18n(<UploadForm busy={false} onSubmit={onSubmit} onSubmitMany={onSubmitMany} />);
    const file = new File(["a"], "lista.csv");
    await userEvent.upload(screen.getByLabelText("Price list file"), file);
    await userEvent.click(screen.getByRole("button", { name: "Start import" }));
    expect(onSubmitMany).not.toHaveBeenCalled();
    expect(onSubmit).toHaveBeenCalledWith({ file, supplierName: "lista", sheet: "", language: "en" });
  });

  it("names the tiles and suppliers in Spanish", async () => {
    renderWithI18n(<UploadForm busy={false} onSubmit={vi.fn()} onSubmitMany={vi.fn()} />, "es");
    await userEvent.upload(screen.getByLabelText("Archivo de la lista de precios"), new File(["a"], "lista.csv"));
    expect(screen.getByRole("list", { name: "Archivos elegidos" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Quitar lista.csv" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Agregar archivos" })).toBeInTheDocument();
    expect(screen.getByLabelText("Proveedor de lista.csv")).toHaveValue("lista");
  });

  it("can ask to ignore the saved plan and start from scratch", async () => {
    const onSubmit = vi.fn();
    renderWithI18n(<UploadForm busy={false} onSubmit={onSubmit} />);
    const fresh = "Start from scratch instead of reusing the saved plan";
    await userEvent.upload(screen.getByLabelText("Price list file"), new File(["a"], "lista.csv"));
    await userEvent.clear(supplierOf("lista.csv"));
    await userEvent.type(supplierOf("lista.csv"), "Acme");
    expect(screen.getByLabelText(fresh)).not.toBeChecked();
    await userEvent.click(screen.getByLabelText(fresh));
    await userEvent.click(screen.getByRole("button", { name: "Start import" }));

    expect(onSubmit).toHaveBeenCalledWith(expect.objectContaining({ supplierName: "Acme", forceFirstImport: true }));
  });

  it("defaults the question language to the interface language", () => {
    renderWithI18n(<UploadForm busy={false} onSubmit={vi.fn()} />, "es");
    expect(screen.getByLabelText("Idioma de las preguntas")).toHaveValue("es");
  });

  it("is locked while an upload is running", () => {
    renderWithI18n(<UploadForm busy onSubmit={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Reading the file…" })).toBeDisabled();
  });

  it("renders loader with role='status' and aria-busy while upload is pending", () => {
    const { rerender } = renderWithI18n(<UploadForm busy onSubmit={vi.fn()} />);
    const loader = screen.getByRole("status");
    expect(loader).toHaveAttribute("aria-busy", "true");
    expect(loader).toHaveTextContent("Reading the file…");

    rerender(<UploadForm busy={false} onSubmit={vi.fn()} />);
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("renders smaller loader while onInspectSheets is pending after a file is chosen", async () => {
    let resolveSheets: (names: string[]) => void = () => {};
    const onInspectSheets = vi.fn().mockImplementation(() => new Promise<string[]>((res) => {
      resolveSheets = res;
    }));
    renderWithI18n(<UploadForm busy={false} onSubmit={vi.fn()} onInspectSheets={onInspectSheets} />);

    const file = new File(["a"], "catalogo.xlsx");
    await userEvent.upload(screen.getByLabelText("Price list file"), file);

    const smallLoader = screen.getByRole("status");
    expect(smallLoader).toHaveClass("tape-loader--small");
    expect(smallLoader).toHaveAttribute("aria-busy", "true");
    expect(smallLoader).toHaveTextContent("Reading the file…");

    resolveSheets(["Hoja 1", "Hoja 2"]);
    await screen.findByLabelText("Sheet for catalogo.xlsx");
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("follows the UI language until changed by hand, then keeps the user value", async () => {
    function Harness() {
      const { setLanguage } = useI18n();
      return (
        <div>
          <button onClick={() => setLanguage("es")}>set-es</button>
          <button onClick={() => setLanguage("en")}>set-en</button>
          <UploadForm busy={false} onSubmit={vi.fn()} />
        </div>
      );
    }

    render(
      <I18nProvider initialLanguage="en">
        <Harness />
      </I18nProvider>,
    );

    const getSelect = () => screen.getByRole("combobox", { name: /questions|preguntas/i });
    expect(getSelect()).toHaveValue("en");

    // UI switches to Spanish -> select follows
    await userEvent.click(screen.getByRole("button", { name: "set-es" }));
    expect(getSelect()).toHaveValue("es");

    // UI switches back to English -> select follows
    await userEvent.click(screen.getByRole("button", { name: "set-en" }));
    expect(getSelect()).toHaveValue("en");

    // User changes select manually to Spanish
    await userEvent.selectOptions(getSelect(), "es");
    expect(getSelect()).toHaveValue("es");

    // UI switches to Spanish -> select keeps user's manual choice
    await userEvent.click(screen.getByRole("button", { name: "set-es" }));
    expect(getSelect()).toHaveValue("es");

    // UI really switches to English -> select still keeps user's manual choice
    await userEvent.click(screen.getByRole("button", { name: "set-en" }));
    expect(getSelect()).toHaveValue("es");
  });

  it("suggests saved suppliers accent-insensitively and lets the user pick via click or keyboard without blocking new names", async () => {
    const onSubmit = vi.fn();
    renderWithI18n(
      <UploadForm
        busy={false}
        onSubmit={onSubmit}
        savedSuppliers={["Distribuidora Masiva", "Ferretería Norte", "Mayorista Sur"]}
      />,
    );

    const file = new File(["a"], "lista.csv");
    await userEvent.upload(screen.getByLabelText("Price list file"), file);
    const input = supplierOf("lista.csv");

    // Typing without accent finds "Ferretería Norte", while exact reuse mark stays hidden until accents match.
    await userEvent.clear(input);
    await userEvent.type(input, "Ferreteria");
    const listbox = screen.getByRole("listbox", { name: "Saved suppliers" });
    expect(within(listbox).getByRole("option", { name: /Ferretería Norte/ })).toBeInTheDocument();
    expect(within(listbox).queryByRole("option", { name: /Mayorista Sur/ })).not.toBeInTheDocument();
    expect(screen.queryByText("Saved plan will be reused")).not.toBeInTheDocument();

    // Selecting via ArrowDown + Enter fills the exact saved spelling and does NOT submit the form.
    await userEvent.keyboard("{ArrowDown}{Enter}");
    expect(input).toHaveValue("Ferretería Norte");
    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByText("Saved plan will be reused")).toBeInTheDocument();

    // Submitting sends the selected saved supplier name.
    await userEvent.click(screen.getByRole("button", { name: "Start import" }));
    expect(onSubmit).toHaveBeenCalledWith(expect.objectContaining({ supplierName: "Ferretería Norte" }));

    // Clicking a suggestion works and free-text new supplier entry still works.
    await userEvent.clear(input);
    await userEvent.type(input, "Masiva");
    await userEvent.click(screen.getByRole("option", { name: /Distribuidora Masiva/ }));
    expect(input).toHaveValue("Distribuidora Masiva");

    await userEvent.clear(input);
    await userEvent.type(input, "Proveedor Nuevo");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(screen.queryByText("Saved plan will be reused")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Start import" }));
    expect(onSubmit).toHaveBeenLastCalledWith(expect.objectContaining({ supplierName: "Proveedor Nuevo" }));
  });

  it("keeps supplier autocomplete independent per row in a multi-file queue", async () => {
    const onSubmitMany = vi.fn();
    renderWithI18n(
      <UploadForm
        busy={false}
        onSubmit={vi.fn()}
        onSubmitMany={onSubmitMany}
        savedSuppliers={["Ferretería Norte", "Mayorista Sur"]}
      />,
    );

    const firstFile = new File(["a"], "uno.csv");
    const secondFile = new File(["b"], "dos.csv");
    await userEvent.upload(screen.getByLabelText("Price list file"), [firstFile, secondFile]);

    const firstInput = supplierOf("uno.csv");
    const secondInput = supplierOf("dos.csv");

    await userEvent.clear(firstInput);
    await userEvent.type(firstInput, "Ferreteria");
    await userEvent.click(screen.getByRole("option", { name: /Ferretería Norte/ }));

    await userEvent.clear(secondInput);
    await userEvent.type(secondInput, "Mayorista");
    await userEvent.click(screen.getByRole("option", { name: /Mayorista Sur/ }));

    expect(firstInput).toHaveValue("Ferretería Norte");
    expect(secondInput).toHaveValue("Mayorista Sur");
    await userEvent.click(screen.getByRole("button", { name: "Start import" }));
    expect(onSubmitMany).toHaveBeenCalledWith([
      expect.objectContaining({ file: firstFile, supplierName: "Ferretería Norte" }),
      expect.objectContaining({ file: secondFile, supplierName: "Mayorista Sur" }),
    ]);
  });
});
