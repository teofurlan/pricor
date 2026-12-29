import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type SupplierManagementApiClient, type SupplierMarkupApiClient } from "../../shared/api/client";
import type { SuppliersOverview, SupplierSummary } from "../../shared/api/types";
import { renderWithI18n } from "../../test/render";
import { SuppliersContainer } from "./SuppliersContainer";

const norte: SupplierSummary = {
  name: "Ferretería Norte",
  last_import_at: "2026-12-10T15:30:00Z",
  import_count: 3,
  plan_versions: 2,
  markup_percent: "35.5",
  store_links_count: 4,
  sessions_count: 2,
  notes: [
    {
      id: "m1",
      text: "Prices include VAT",
      source: "user_note",
      created_at: "2026-12-01T10:00:00Z",
      updated_at: "2026-12-02T10:00:00Z",
    },
  ],
};

const sur: SupplierSummary = {
  name: "Acero Sur",
  last_import_at: "2026-12-05T10:00:00Z",
  import_count: 1,
  plan_versions: 1,
  markup_percent: null,
  store_links_count: 0,
  sessions_count: 1,
  notes: [],
};

function makeApi(overview: SuppliersOverview): SupplierManagementApiClient & SupplierMarkupApiClient {
  return {
    listSupplierDetails: vi.fn().mockResolvedValue(overview),
    renameSupplier: vi.fn().mockResolvedValue({ ...sur, name: "Acero del Sur" }),
    mergeSuppliers: vi.fn().mockResolvedValue({ ...sur, import_count: 4 }),
    deleteSupplier: vi.fn().mockResolvedValue(undefined),
    getSupplierMarkup: vi.fn(),
    setSupplierMarkup: vi.fn().mockResolvedValue({
      supplier: "Acero Sur",
      markup_percent: "28",
      store_markup_percent: "40",
    }),
  };
}

describe("SuppliersContainer", () => {
  it("lists saved suppliers with last list, markup, and notes", async () => {
    const api = makeApi({ store_markup_percent: "40", suppliers: [sur, norte] });
    renderWithI18n(
      <SuppliersContainer api={api} markupApi={api} dataReady onUpload={vi.fn()} />,
    );

    const norteRow = await screen.findByRole("article", { name: "Ferretería Norte" });
    expect(within(norteRow).getByText(/3 lists/)).toBeInTheDocument();
    expect(within(norteRow).getByText("Own markup: 35.5%")).toBeInTheDocument();
    expect(within(norteRow).getByText("Prices include VAT")).toBeInTheDocument();

    const surRow = screen.getByRole("article", { name: "Acero Sur" });
    expect(within(surRow).getByText("Store markup (40%)")).toBeInTheDocument();
    expect(within(surRow).getByText("No supplier notes.")).toBeInTheDocument();
  });

  it("edits a supplier markup inline and refreshes", async () => {
    const api = makeApi({ store_markup_percent: "40", suppliers: [sur, norte] });
    const onChanged = vi.fn();
    renderWithI18n(
      <SuppliersContainer
        api={api}
        markupApi={api}
        dataReady
        onUpload={vi.fn()}
        onSuppliersChanged={onChanged}
      />,
    );

    const surRow = await screen.findByRole("article", { name: "Acero Sur" });
    await userEvent.click(within(surRow).getByRole("button", { name: "Markup" }));
    await userEvent.type(within(surRow).getByLabelText("Markup on cost for Acero Sur (%)"), "28");
    await userEvent.click(within(surRow).getByRole("button", { name: "Save markup" }));

    expect(api.setSupplierMarkup).toHaveBeenCalledWith("Acero Sur", "28");
    expect(onChanged).toHaveBeenCalledTimes(1);
  });

  it("renames a supplier and surfaces server conflict errors", async () => {
    const api = makeApi({ store_markup_percent: "40", suppliers: [sur, norte] });
    (api.renameSupplier as ReturnType<typeof vi.fn>)
      .mockRejectedValueOnce(new ApiError(409, "supplier_already_exists", "Already exists"))
      .mockResolvedValueOnce({ ...sur, name: "Acero del Sur" });
    const onChanged = vi.fn();

    renderWithI18n(
      <SuppliersContainer
        api={api}
        markupApi={api}
        dataReady
        onUpload={vi.fn()}
        onSuppliersChanged={onChanged}
      />,
    );

    const surRow = await screen.findByRole("article", { name: "Acero Sur" });
    await userEvent.click(within(surRow).getByRole("button", { name: "Rename" }));
    const input = within(surRow).getByLabelText("New name for Acero Sur");
    await userEvent.clear(input);
    await userEvent.type(input, "Ferretería Norte");
    await userEvent.click(within(surRow).getByRole("button", { name: "Save name" }));

    expect(await within(surRow).findByRole("alert")).toHaveTextContent("Already exists");

    await userEvent.clear(input);
    await userEvent.type(input, "Acero del Sur");
    await userEvent.click(within(surRow).getByRole("button", { name: "Save name" }));
    expect(api.renameSupplier).toHaveBeenLastCalledWith("Acero Sur", "Acero del Sur");
    expect(onChanged).toHaveBeenCalledTimes(1);
  });

  it("shows exact affected data before merging duplicates and confirms merge", async () => {
    const api = makeApi({ store_markup_percent: "40", suppliers: [sur, norte] });
    const onChanged = vi.fn();
    renderWithI18n(
      <SuppliersContainer
        api={api}
        markupApi={api}
        dataReady
        onUpload={vi.fn()}
        onSuppliersChanged={onChanged}
      />,
    );

    const norteRow = await screen.findByRole("article", { name: "Ferretería Norte" });
    await userEvent.click(within(norteRow).getByRole("button", { name: "Merge" }));

    const dialog = within(norteRow).getByRole("alertdialog");
    expect(within(dialog).getByText(/3 lists from price history move to "Acero Sur"/)).toBeInTheDocument();
    expect(within(dialog).getByText(/1 note moves to "Acero Sur"/)).toBeInTheDocument();
    expect(within(dialog).getByText(/Keeps "Acero Sur"'s saved plan/)).toBeInTheDocument();
    expect(within(dialog).getByText(/"Acero Sur" inherits "Ferretería Norte"'s own markup \(35\.5%\)/)).toBeInTheDocument();
    expect(within(dialog).getByText(/4 Tiendanube links from "Ferretería Norte"/)).toBeInTheDocument();

    await userEvent.click(within(dialog).getByRole("button", { name: "Confirm merge" }));
    expect(api.mergeSuppliers).toHaveBeenCalledWith("Ferretería Norte", "Acero Sur");
    expect(onChanged).toHaveBeenCalledTimes(1);
  });

  it("shows exact affected data before deleting and confirms general notes stay safe", async () => {
    const api = makeApi({ store_markup_percent: "40", suppliers: [norte] });
    const onChanged = vi.fn();
    renderWithI18n(
      <SuppliersContainer
        api={api}
        markupApi={api}
        dataReady
        onUpload={vi.fn()}
        onSuppliersChanged={onChanged}
      />,
    );

    const norteRow = await screen.findByRole("article", { name: "Ferretería Norte" });
    // Only one supplier: Merge button is hidden
    expect(within(norteRow).queryByRole("button", { name: "Merge" })).not.toBeInTheDocument();

    await userEvent.click(within(norteRow).getByRole("button", { name: "Delete" }));
    const dialog = within(norteRow).getByRole("alertdialog");
    expect(within(dialog).getByText("2 saved plan versions")).toBeInTheDocument();
    expect(within(dialog).getByText("3 lists in price history")).toBeInTheDocument();
    expect(within(dialog).getByText("Its own markup (35.5%)")).toBeInTheDocument();
    expect(within(dialog).getByText("4 saved Tiendanube links")).toBeInTheDocument();
    expect(within(dialog).getByText("1 supplier note")).toBeInTheDocument();
    expect(within(dialog).getByText("2 saved import sessions")).toBeInTheDocument();
    expect(within(dialog).getByText(/general notes \(for all suppliers\) are not deleted/i)).toBeInTheDocument();

    await userEvent.click(within(dialog).getByRole("button", { name: "Delete supplier" }));
    expect(api.deleteSupplier).toHaveBeenCalledWith("Ferretería Norte");
    expect(onChanged).toHaveBeenCalledTimes(1);
  });

  it("shows an empty state with an upload call to action when no suppliers exist", async () => {
    const api = makeApi({ store_markup_percent: null, suppliers: [] });
    const onUpload = vi.fn();
    renderWithI18n(
      <SuppliersContainer api={api} markupApi={api} dataReady onUpload={onUpload} />,
    );

    expect(await screen.findByText("No saved suppliers yet.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Upload a list" }));
    expect(onUpload).toHaveBeenCalledTimes(1);
  });
});
