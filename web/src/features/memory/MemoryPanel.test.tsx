import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Memory } from "../../shared/api/types";
import { renderWithI18n } from "../../test/render";
import { MemoryPanel } from "./MemoryPanel";

const memories: Memory[] = [
  {
    id: "m1",
    text: "Prices include VAT",
    supplier_name: "Acme",
    source: "user_note",
    created_at: "2026-10-18T10:00:00Z",
    updated_at: "2026-10-18T10:00:00Z",
  },
  {
    id: "m2",
    text: "Use 12 units per pack",
    supplier_name: null,
    source: "accepted_suggestion",
    created_at: "2026-10-17T10:00:00Z",
    updated_at: "2026-10-17T10:00:00Z",
  },
];

function renderPanel(overrides: Partial<React.ComponentProps<typeof MemoryPanel>> = {}) {
  const props: React.ComponentProps<typeof MemoryPanel> = {
    memories,
    loading: false,
    busy: false,
    onAdd: vi.fn(),
    onEdit: vi.fn(),
    onDelete: vi.fn(),
    ...overrides,
  };
  renderWithI18n(<MemoryPanel {...props} />);
  return props;
}

describe("MemoryPanel", () => {
  it("shows the animated loader while the notes load", () => {
    renderPanel({ loading: true, memories: [] });
    expect(screen.getByRole("status")).toHaveClass("tape-loader");
  });

  it("lists text, supplier, general scope badge, source and date", () => {
    renderPanel();
    const first = screen.getByRole("article", { name: /Prices include VAT/ });
    expect(within(first).getByText("Acme")).toBeInTheDocument();
    expect(within(first).getByText("Your note")).toBeInTheDocument();
    expect(within(first).getByText(/Oct 18, 2026/)).toBeInTheDocument();
    const second = screen.getByRole("article", { name: /Use 12 units per pack/ });
    expect(within(second).getByText("General · all suppliers")).toBeInTheDocument();
    expect(screen.getByText("Accepted suggestion")).toBeInTheDocument();
  });

  it("creates a general note applying to all suppliers by default", async () => {
    const props = renderPanel({ memories: [] });
    expect(screen.getByRole("radio", { name: "General (all suppliers)" })).toBeChecked();
    await userEvent.type(screen.getByLabelText("Note"), "Always round up to 100");
    await userEvent.click(screen.getByRole("button", { name: "Add note" }));
    expect(props.onAdd).toHaveBeenCalledWith("Always round up to 100", undefined);
  });

  it("submits a note scoped to one supplier", async () => {
    const props = renderPanel({ memories: [] });
    await userEvent.type(screen.getByLabelText("Note"), "Currency is always USD");
    await userEvent.click(screen.getByRole("radio", { name: "One supplier" }));
    expect(screen.getByRole("button", { name: "Add note" })).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Supplier"), "Acme");
    await userEvent.click(screen.getByRole("button", { name: "Add note" }));
    expect(props.onAdd).toHaveBeenCalledWith("Currency is always USD", "Acme");
  });

  it("offers saved suppliers with mouse and keyboard while still allowing a new name", async () => {
    const props = renderPanel({
      memories: [],
      savedSuppliers: ["Distribuidora Masiva", "Ferretería Norte", "Mayorista Sur"],
    });
    const note = screen.getByLabelText("Note");
    await userEvent.click(screen.getByRole("radio", { name: "One supplier" }));
    const supplier = screen.getByLabelText("Supplier");

    // Pick with keyboard (accent-insensitive filter) without submitting the form early.
    await userEvent.type(note, "Prices are in USD");
    await userEvent.type(supplier, "Ferreteria");
    const listbox = screen.getByRole("listbox", { name: "Saved suppliers" });
    expect(within(listbox).getByRole("option", { name: "Ferretería Norte" })).toBeInTheDocument();
    expect(within(listbox).queryByRole("option", { name: /Mayorista Sur/ })).not.toBeInTheDocument();
    expect(screen.queryByText("Saved plan")).not.toBeInTheDocument();

    await userEvent.keyboard("{ArrowDown}{Enter}");
    expect(supplier).toHaveValue("Ferretería Norte");
    expect(props.onAdd).not.toHaveBeenCalled();
    expect(screen.queryByText("Saved plan will be reused")).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Add note" }));
    expect(props.onAdd).toHaveBeenLastCalledWith("Prices are in USD", "Ferretería Norte");

    // Pick with mouse.
    await userEvent.type(note, "10+5 discount");
    await userEvent.click(screen.getByRole("radio", { name: "One supplier" }));
    await userEvent.type(screen.getByLabelText("Supplier"), "Masiva");
    await userEvent.click(screen.getByRole("option", { name: "Distribuidora Masiva" }));
    expect(screen.getByLabelText("Supplier")).toHaveValue("Distribuidora Masiva");
    await userEvent.click(screen.getByRole("button", { name: "Add note" }));
    expect(props.onAdd).toHaveBeenLastCalledWith("10+5 discount", "Distribuidora Masiva");

    // Type a brand-new supplier name.
    await userEvent.type(note, "Net prices");
    await userEvent.click(screen.getByRole("radio", { name: "One supplier" }));
    await userEvent.type(screen.getByLabelText("Supplier"), "Proveedor Nuevo");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Add note" }));
    expect(props.onAdd).toHaveBeenLastCalledWith("Net prices", "Proveedor Nuevo");
  });

  it("edits a memory in place", async () => {
    const props = renderPanel();
    const first = screen.getByRole("article", { name: /Prices include VAT/ });
    await userEvent.click(within(first).getByRole("button", { name: "Edit" }));
    const editor = within(first).getByLabelText("Note text");
    await userEvent.clear(editor);
    await userEvent.type(editor, "Prices exclude VAT");
    await userEvent.click(within(first).getByRole("button", { name: "Save changes" }));
    expect(props.onEdit).toHaveBeenCalledWith("m1", "Prices exclude VAT");
  });

  it("asks for inline confirmation before deleting and cancels cleanly", async () => {
    const props = renderPanel();
    const first = screen.getByRole("article", { name: /Prices include VAT/ });
    await userEvent.click(within(first).getByRole("button", { name: "Delete" }));
    expect(within(first).getByText("Delete this note? This cannot be undone.")).toBeInTheDocument();
    await userEvent.click(within(first).getByRole("button", { name: "Cancel" }));
    expect(props.onDelete).not.toHaveBeenCalled();

    await userEvent.click(within(first).getByRole("button", { name: "Delete" }));
    await userEvent.click(within(first).getByRole("button", { name: "Confirm delete" }));
    expect(props.onDelete).toHaveBeenCalledWith("m1");
  });

  it("starts with one supplier's notes and the general ones when opened from it, and can show all", async () => {
    const other: Memory = { ...memories[0], id: "m3", text: "Prices in USD", supplier_name: "Other Co" };
    const props = renderPanel({ memories: [...memories, other], initialSupplier: "ACME" });
    expect(screen.getAllByRole("article")).toHaveLength(2);
    expect(screen.queryByRole("article", { name: "Prices in USD" })).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Show all" }));
    expect(screen.getAllByRole("article")).toHaveLength(3);
    await userEvent.click(screen.getByRole("button", { name: 'Show only "ACME"' }));
    expect(screen.getAllByRole("article")).toHaveLength(2);

    // A note added for someone else must not disappear behind the filter
    await userEvent.type(screen.getByLabelText("Note"), "Ask for the PDF");
    await userEvent.clear(screen.getByLabelText("Supplier"));
    await userEvent.type(screen.getByLabelText("Supplier"), "Other Co");
    await userEvent.click(screen.getByRole("button", { name: "Add note" }));
    expect(props.onAdd).toHaveBeenCalledWith("Ask for the PDF", "Other Co");
    expect(screen.getAllByRole("article")).toHaveLength(3);
  });

  it("shows an inviting empty state", () => {
    renderPanel({ memories: [] });
    expect(screen.getByText("No notes yet. Add a general note or a supplier rule so Pricor can apply it on future lists.")).toBeInTheDocument();
  });
});
