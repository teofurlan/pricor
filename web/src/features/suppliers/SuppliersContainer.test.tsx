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
  compared_products_count: 5,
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
  compared_products_count: 0,
  notes: [],
};

function makeApi(overview: SuppliersOverview): SupplierManagementApiClient & SupplierMarkupApiClient {
  return {
    listSupplierDetails: vi.fn().mockResolvedValue(overview),
    renameSupplier: vi.fn().mockResolvedValue({ ...sur, name: "Acero del Sur" }),
    mergeSuppliers: vi.fn().mockResolvedValue({ ...sur, import_count: 4, compared_products_kept: 0 }),
    deleteSupplier: vi.fn().mockResolvedValue(undefined),
    getSupplierMarkup: vi.fn(),
    setSupplierMarkup: vi.fn().mockResolvedValue({
      supplier: "Acero Sur",
      markup_percent: "28",
      store_markup_percent: "40",
    }),
  };
}

async function chooseAction(row: HTMLElement, name: string) {
  await userEvent.click(within(row).getByRole("button", { name: /^Actions for/ }));
  await userEvent.click(within(row).getByRole("menuitem", { name }));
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
    expect(within(surRow).queryByRole("list")).not.toBeInTheDocument();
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
    await chooseAction(surRow, "Change markup");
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
    await chooseAction(surRow, "Rename");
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
    await chooseAction(norteRow, "Merge with another supplier");

    const dialog = within(norteRow).getByRole("group", { name: /Merge "Ferretería Norte"/ });
    // Nothing is chosen in advance, so nothing can be merged by accident
    expect(within(dialog).getByLabelText("Supplier to keep")).toHaveValue("");
    expect(within(dialog).getByRole("button", { name: "Merge" })).toBeDisabled();
    expect(within(dialog).queryByRole("list")).not.toBeInTheDocument();
    await userEvent.selectOptions(within(dialog).getByLabelText("Supplier to keep"), "Acero Sur");

    expect(within(dialog).getByText(/3 lists from price history move to "Acero Sur"/)).toBeInTheDocument();
    expect(within(dialog).getByText(/1 note moves to "Acero Sur"/)).toBeInTheDocument();
    expect(within(dialog).getByText(/Keeps "Acero Sur"'s saved plan/)).toBeInTheDocument();
    expect(within(dialog).getByText(/"Acero Sur" inherits "Ferretería Norte"'s own markup \(35\.5%\)/)).toBeInTheDocument();
    expect(within(dialog).getByText(/4 Tiendanube links from "Ferretería Norte"/)).toBeInTheDocument();

    expect(within(dialog).getByText(/2 saved imports move to "Acero Sur"/)).toBeInTheDocument();
    expect(
      within(dialog).getByText(
        '"Acero Sur" takes the place of "Ferretería Norte" in 5 compared products. Where both already are, what you buy from "Acero Sur" stays.',
      ),
    ).toBeInTheDocument();

    await userEvent.click(within(dialog).getByRole("button", { name: 'Merge into "Acero Sur"' }));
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
    // Only one supplier: there is nothing to merge it with
    await userEvent.click(within(norteRow).getByRole("button", { name: "Actions for Ferretería Norte" }));
    expect(within(norteRow).queryByRole("menuitem", { name: /Merge/ })).not.toBeInTheDocument();

    await userEvent.click(within(norteRow).getByRole("menuitem", { name: "Delete" }));
    const dialog = within(norteRow).getByRole("group", { name: /Delete "Ferretería Norte"/ });
    expect(within(dialog).getByText("2 saved plan versions")).toBeInTheDocument();
    expect(within(dialog).getByText("3 lists in price history")).toBeInTheDocument();
    expect(within(dialog).getByText("Its own markup (35.5%)")).toBeInTheDocument();
    expect(within(dialog).getByText("4 saved Tiendanube links")).toBeInTheDocument();
    expect(within(dialog).getByText("1 supplier note")).toBeInTheDocument();
    expect(within(dialog).getByText("2 saved import sessions")).toBeInTheDocument();
    expect(within(dialog).getByText("Its place in 5 compared products (the products stay)")).toBeInTheDocument();
    expect(within(dialog).getByText(/general notes \(for all suppliers\) are not deleted/i)).toBeInTheDocument();

    await userEvent.click(within(dialog).getByRole("button", { name: "Delete supplier" }));
    expect(api.deleteSupplier).toHaveBeenCalledWith("Ferretería Norte");
    expect(onChanged).toHaveBeenCalledTimes(1);
  });

  it("offers to add or manage notes from the menu and returns focus to it when a panel is cancelled", async () => {
    const api = makeApi({ store_markup_percent: "40", suppliers: [sur, norte] });
    const onOpenNotes = vi.fn();
    renderWithI18n(
      <SuppliersContainer api={api} markupApi={api} dataReady onUpload={vi.fn()} onOpenNotesForSupplier={onOpenNotes} />,
    );

    const surRow = await screen.findByRole("article", { name: "Acero Sur" });
    await chooseAction(surRow, "Add note");
    expect(onOpenNotes).toHaveBeenLastCalledWith("Acero Sur");
    await chooseAction(screen.getByRole("article", { name: "Ferretería Norte" }), "Manage notes");
    expect(onOpenNotes).toHaveBeenLastCalledWith("Ferretería Norte");

    await chooseAction(surRow, "Rename");
    expect(within(surRow).getByLabelText("New name for Acero Sur")).toHaveFocus();
    await userEvent.click(within(surRow).getByRole("button", { name: "Cancel" }));
    expect(within(surRow).getByRole("button", { name: "Actions for Acero Sur" })).toHaveFocus();
  });

  it("says what each change did and lands on the supplier that is left", async () => {
    const api = makeApi({ store_markup_percent: "40", suppliers: [sur, norte] });
    renderWithI18n(<SuppliersContainer api={api} markupApi={api} dataReady onUpload={vi.fn()} />);
    const surRow = await screen.findByRole("article", { name: "Acero Sur" });
    const renamed = { ...sur, name: "Acero del Sur" };
    vi.mocked(api.listSupplierDetails).mockResolvedValue({ store_markup_percent: "40", suppliers: [renamed, norte] });

    await chooseAction(surRow, "Rename");
    const input = within(surRow).getByLabelText("New name for Acero Sur");
    await userEvent.clear(input);
    await userEvent.type(input, "Acero del Sur{Enter}");
    expect(await screen.findByRole("status")).toHaveTextContent('"Acero Sur" is now called "Acero del Sur".');
    expect(screen.getByRole("button", { name: "Actions for Acero del Sur" })).toHaveFocus();

    vi.mocked(api.listSupplierDetails).mockResolvedValue({ store_markup_percent: "40", suppliers: [renamed] });
    const norteRow = screen.getByRole("article", { name: "Ferretería Norte" });
    await chooseAction(norteRow, "Delete");
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
    await userEvent.click(within(norteRow).getByRole("button", { name: "Delete supplier" }));
    expect(await screen.findByText('"Ferretería Norte" was deleted.')).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Suppliers" })).toHaveFocus();
  });

  it.each([
    [0, '"Ferretería Norte" was merged into "Acero Sur".'],
    [
      1,
      '"Ferretería Norte" was merged into "Acero Sur". Both were in 1 compared product: what you buy from "Acero Sur" stayed.',
    ],
    [
      2,
      '"Ferretería Norte" was merged into "Acero Sur". Both were in 2 compared products: what you buy from "Acero Sur" stayed.',
    ],
  ])("says in how many compared products the target's presentation stayed (%i)", async (kept, message) => {
    const api = makeApi({ store_markup_percent: "40", suppliers: [sur, norte] });
    vi.mocked(api.mergeSuppliers).mockResolvedValue({ ...sur, compared_products_kept: kept });
    renderWithI18n(<SuppliersContainer api={api} markupApi={api} dataReady onUpload={vi.fn()} />);

    const norteRow = await screen.findByRole("article", { name: "Ferretería Norte" });
    await chooseAction(norteRow, "Merge with another supplier");
    await userEvent.selectOptions(within(norteRow).getByLabelText("Supplier to keep"), "Acero Sur");
    await userEvent.click(within(norteRow).getByRole("button", { name: 'Merge into "Acero Sur"' }));

    expect((await screen.findByText(/was merged into/)).textContent).toBe(message);
  });

  it("does not mention compared products when the supplier is in none", async () => {
    const api = makeApi({ store_markup_percent: "40", suppliers: [sur, norte] });
    renderWithI18n(<SuppliersContainer api={api} markupApi={api} dataReady onUpload={vi.fn()} />);

    const surRow = await screen.findByRole("article", { name: "Acero Sur" });
    await chooseAction(surRow, "Delete");
    expect(within(surRow).queryByText(/compared product/)).not.toBeInTheDocument();
    await chooseAction(surRow, "Merge with another supplier");
    await userEvent.selectOptions(within(surRow).getByLabelText("Supplier to keep"), "Ferretería Norte");
    expect(within(surRow).queryByText(/compared product/)).not.toBeInTheDocument();
  });

  it("does not report a saved change as failed when only the refresh fails", async () => {
    const api = makeApi({ store_markup_percent: "40", suppliers: [sur, norte] });
    const onChanged = vi.fn();
    renderWithI18n(
      <SuppliersContainer api={api} markupApi={api} dataReady onUpload={vi.fn()} onSuppliersChanged={onChanged} />,
    );
    const norteRow = await screen.findByRole("article", { name: "Ferretería Norte" });
    vi.mocked(api.listSupplierDetails).mockRejectedValueOnce(new Error("offline"));

    await chooseAction(norteRow, "Delete");
    await userEvent.click(within(norteRow).getByRole("button", { name: "Delete supplier" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      '"Ferretería Norte" was deleted. The change was saved, but the list could not be refreshed.',
    );
    expect(onChanged).toHaveBeenCalledTimes(1);
  });

  it("shows two notes per supplier and shortens long ones until asked for more", async () => {
    const long = "x".repeat(200);
    const notes = ["First", long, "Third", "Fourth"].map((text, index) => ({ ...norte.notes[0], id: `n${index}`, text }));
    const api = makeApi({ store_markup_percent: "40", suppliers: [{ ...norte, notes }] });
    renderWithI18n(<SuppliersContainer api={api} markupApi={api} dataReady onUpload={vi.fn()} />);

    const row = await screen.findByRole("article", { name: "Ferretería Norte" });
    expect(within(row).getAllByRole("listitem")).toHaveLength(2);
    expect(within(row).queryByText(long)).not.toBeInTheDocument();

    await userEvent.click(within(row).getByRole("button", { name: "Show 2 more notes" }));
    expect(within(row).getAllByRole("listitem")).toHaveLength(4);
    expect(within(row).getByText(long)).toBeInTheDocument();
    await userEvent.click(within(row).getByRole("button", { name: "Show less" }));
    expect(within(row).getAllByRole("listitem")).toHaveLength(2);
  });

  it("counts, filters and sorts a longer list", async () => {
    const older = { ...sur, name: "Bulonería Oeste", last_import_at: "2026-11-01T10:00:00Z" };
    const never = { ...sur, name: "Casa Este", last_import_at: null, import_count: 0 };
    const api = makeApi({ store_markup_percent: "40", suppliers: [sur, older, never, norte] });
    renderWithI18n(<SuppliersContainer api={api} markupApi={api} dataReady onUpload={vi.fn()} />);
    const names = () => screen.queryAllByRole("article").map((row) => row.getAttribute("aria-label"));

    expect(await screen.findByText("4 suppliers")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Sort by"), "Last list");
    expect(names()).toEqual(["Ferretería Norte", "Acero Sur", "Bulonería Oeste", "Casa Este"]);

    await userEvent.type(screen.getByLabelText("Search supplier"), "ferreteria");
    expect(names()).toEqual(["Ferretería Norte"]);
    expect(screen.getByText("1 of 4")).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Search supplier"), "zzz");
    await userEvent.click(screen.getByRole("button", { name: "Clear filter" }));
    expect(names()).toHaveLength(4);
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
