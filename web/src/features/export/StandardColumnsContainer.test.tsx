import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../../shared/api/client";
import type { PreviewColumn } from "../../shared/api/types";
import { renderWithI18n } from "../../test/render";
import { StandardColumnsContainer } from "./StandardColumnsContainer";

const column = (field: string, name = field, visible = true): PreviewColumn => ({ field, name, standard_name: field, visible });
const PLAIN = [column("supplier_code"), column("description"), column("source_row")];

function setup(columns = PLAIN, language: "en" | "es" = "en") {
  const saved = { customized: true, hidden: [], names: {} };
  const api = {
    getStandardColumns: vi.fn().mockResolvedValue(saved),
    chooseStandardColumns: vi.fn().mockResolvedValue(saved),
    resetStandardColumns: vi.fn().mockResolvedValue(undefined),
  };
  const onEditing = vi.fn();
  const onSaved = vi.fn();
  renderWithI18n(<StandardColumnsContainer api={api} columns={columns} busy={false} onEditing={onEditing} onSaved={onSaved} />, language);
  return { api, onEditing, onSaved };
}

const open = () => userEvent.click(screen.getByRole("button", { name: "Choose columns" }));

describe("StandardColumnsContainer", () => {
  it("hides, renames and moves columns, and saves them in the chosen order", async () => {
    const { api, onEditing, onSaved } = setup();
    await open();
    expect(onEditing).toHaveBeenLastCalledWith(true);
    const save = screen.getByRole("button", { name: "Save columns" });
    expect(save).toBeDisabled();

    await userEvent.click(screen.getByRole("checkbox", { name: "Row in the supplier file" }));
    const name = screen.getByRole("textbox", { name: "Name in the file: Product code" });
    await userEvent.clear(name);
    await userEvent.type(name, "SKU");
    await userEvent.click(screen.getByRole("button", { name: "Move Description up" }));
    await userEvent.click(save);

    expect(api.chooseStandardColumns).toHaveBeenCalledWith([
      { field: "description", visible: true, name: "description" },
      { field: "supplier_code", visible: true, name: "SKU" },
      { field: "source_row", visible: false, name: "source_row" },
    ]);
    await waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1));
    expect(onEditing).toHaveBeenLastCalledWith(false);
    expect(screen.getByRole("button", { name: "Choose columns" })).toHaveFocus();
  });

  it("reorders with the keyboard from the handle", async () => {
    setup();
    await open();
    screen.getByRole("button", { name: "Reorder Product code" }).focus();
    await userEvent.keyboard("{Enter}{ArrowDown}{Enter}");
    const rows = within(screen.getByRole("list", { name: "Columns of your file" })).getAllByRole("checkbox");
    expect(rows.map((box) => box.getAttribute("aria-label") ?? box.closest("label")?.textContent)).toEqual(["Description", "Product code", "Row in the supplier file"]);
  });

  it("a hidden column has no name to edit, and a repeated name cannot be saved", async () => {
    setup([column("supplier_code"), column("description"), column("source_row", "source_row", false)]);
    await open();
    expect(screen.getByRole("textbox", { name: "Name in the file: Row in the supplier file" })).toBeDisabled();
    const name = screen.getByRole("textbox", { name: "Name in the file: Product code" });
    await userEvent.clear(name);
    await userEvent.type(name, "Description");
    expect(name).toBeInvalid();
    expect(name).toHaveAccessibleDescription("Another column already has this name.");
    expect(screen.getByRole("button", { name: "Save columns" })).toBeDisabled();
  });

  it("offers the standard columns back only when something was changed", async () => {
    const { api, onSaved } = setup([column("supplier_code", "SKU"), column("description")]);
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Go back to the standard columns" }));
    expect(api.resetStandardColumns).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1));
  });

  it("does not offer them back when nothing was changed, and cancelling saves nothing", async () => {
    const { api, onEditing } = setup();
    await open();
    expect(screen.queryByRole("button", { name: "Go back to the standard columns" })).toBeNull();
    await userEvent.click(screen.getByRole("checkbox", { name: "Description" }));
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onEditing).toHaveBeenLastCalledWith(false);
    await open();
    expect(screen.getByRole("checkbox", { name: "Description" })).toBeChecked();
    expect(api.chooseStandardColumns).not.toHaveBeenCalled();
  });

  it("keeps the choice and explains it when the server refuses it", async () => {
    const { api, onSaved } = setup(PLAIN, "es");
    api.chooseStandardColumns.mockRejectedValueOnce(new ApiError(422, "invalid_input", "leave at least one of the columns every list has"));
    await userEvent.click(screen.getByRole("button", { name: "Elegir columnas" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Descripción" }));
    await userEvent.click(screen.getByRole("button", { name: "Guardar columnas" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Dejá visible al menos una de las columnas que tienen todas las listas: código, descripción, costo, moneda o fila original.");
    expect(screen.getByRole("checkbox", { name: "Descripción" })).not.toBeChecked();
    expect(onSaved).not.toHaveBeenCalled();
  });
});
