import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { renderWithI18n } from "../../../test/render";
import { SupplierCombobox } from "./SupplierCombobox";

function Harness({
  suppliers = ["Distribuidora Masiva", "Ferretería Norte", "Mayorista Sur"],
  optionTag,
  exactMatchHint,
  disabled = false,
  onParentKeyDown,
}: {
  suppliers?: string[];
  optionTag?: string;
  exactMatchHint?: string;
  disabled?: boolean;
  onParentKeyDown?: (key: string) => void;
}) {
  const [value, setValue] = useState("");
  return (
    <div onKeyDown={(event) => onParentKeyDown?.(event.key)}>
      <label htmlFor="supplier-field">Supplier</label>
      <SupplierCombobox
        id="supplier-field"
        value={value}
        suppliers={suppliers}
        disabled={disabled}
        optionTag={optionTag}
        exactMatchHint={exactMatchHint}
        onChange={setValue}
      />
    </div>
  );
}

describe("SupplierCombobox", () => {
  it("associates with an external label and filters accent-insensitively", async () => {
    renderWithI18n(<Harness />);
    const input = screen.getByLabelText("Supplier");

    await userEvent.type(input, "ferreteria");
    const listbox = screen.getByRole("listbox", { name: "Saved suppliers" });
    expect(within(listbox).getByRole("option", { name: "Ferretería Norte" })).toBeInTheDocument();
    expect(within(listbox).queryByRole("option", { name: "Mayorista Sur" })).not.toBeInTheDocument();
  });

  it("picks an option with ArrowUp/ArrowDown + Enter or mouse click, and keeps free text", async () => {
    renderWithI18n(<Harness />);
    const input = screen.getByLabelText("Supplier");

    await userEvent.click(input);
    await userEvent.keyboard("{ArrowUp}{Enter}");
    expect(input).toHaveValue("Mayorista Sur");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();

    await userEvent.clear(input);
    await userEvent.click(screen.getByRole("option", { name: "Distribuidora Masiva" }));
    expect(input).toHaveValue("Distribuidora Masiva");

    await userEvent.clear(input);
    await userEvent.type(input, "Nuevo Proveedor");
    expect(input).toHaveValue("Nuevo Proveedor");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  });

  it("stops Escape propagation only while the dropdown is open", async () => {
    const onParentKeyDown = vi.fn();
    renderWithI18n(<Harness onParentKeyDown={onParentKeyDown} />);
    const input = screen.getByLabelText("Supplier");

    await userEvent.click(input);
    expect(screen.getByRole("listbox", { name: "Saved suppliers" })).toBeInTheDocument();

    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(onParentKeyDown).not.toHaveBeenCalledWith("Escape");

    await userEvent.keyboard("{Escape}");
    expect(onParentKeyDown).toHaveBeenCalledWith("Escape");
  });

  it("renders option tags and exact match hint only when provided", async () => {
    renderWithI18n(<Harness optionTag="Saved plan" exactMatchHint="Saved plan will be reused" />);
    const input = screen.getByLabelText("Supplier");

    await userEvent.type(input, "Ferreteria");
    expect(screen.getByText("Saved plan")).toBeInTheDocument();
    expect(screen.queryByText("Saved plan will be reused")).not.toBeInTheDocument();

    await userEvent.keyboard("{ArrowDown}{Enter}");
    expect(screen.getByText("Saved plan will be reused")).toBeInTheDocument();
  });

  it("closes the list on unhandled Enter and resets open state across a disabled cycle", async () => {
    const onSubmit = vi.fn((event: React.FormEvent) => event.preventDefault());
    function FormHarness({ disabled }: { disabled: boolean }) {
      const [value, setValue] = useState("");
      return (
        <form onSubmit={(event) => { onSubmit(event); setValue(""); }}>
          <label htmlFor="supplier-enter">Supplier</label>
          <SupplierCombobox
            id="supplier-enter"
            value={value}
            suppliers={["Ferretería Norte", "Mayorista Sur"]}
            disabled={disabled}
            onChange={setValue}
          />
        </form>
      );
    }

    const { rerender } = renderWithI18n(<FormHarness disabled={false} />);
    const input = screen.getByLabelText("Supplier");

    // Typing a brand-new supplier (no matches) and pressing Enter submits and keeps the list closed.
    await userEvent.type(input, "Proveedor Nuevo{Enter}");
    expect(onSubmit).toHaveBeenCalledTimes(1);
    expect(input).toHaveValue("");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();

    // Opening the dropdown, disabling the input (simulating an in-flight submit), then re-enabling does not pop it back open.
    await userEvent.click(input);
    expect(screen.getByRole("listbox", { name: "Saved suppliers" })).toBeInTheDocument();
    rerender(<FormHarness disabled={true} />);
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    rerender(<FormHarness disabled={false} />);
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  });
});
