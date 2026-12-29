import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ActionMenu } from "./ActionMenu";

function setup() {
  const onRename = vi.fn();
  const onDelete = vi.fn();
  render(
    <>
      <ActionMenu
        label="Actions for Acero Sur"
        items={[
          { id: "rename", label: "Rename", onSelect: onRename },
          { id: "delete", label: "Delete", danger: true, onSelect: onDelete },
        ]}
      />
      <p>Outside</p>
    </>,
  );
  return { trigger: screen.getByRole("button", { name: "Actions for Acero Sur" }), onRename, onDelete };
}

describe("ActionMenu", () => {
  it("keeps the actions hidden until the trigger is pressed, then runs the chosen one", async () => {
    const { trigger, onRename } = setup();
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(trigger).toHaveAttribute("aria-expanded", "false");

    await userEvent.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    await userEvent.click(screen.getByRole("menuitem", { name: "Rename" }));

    expect(onRename).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("moves with the arrow keys, wraps around and selects with Enter", async () => {
    const { trigger, onDelete } = setup();
    trigger.focus();
    await userEvent.keyboard("{ArrowDown}");
    expect(screen.getByRole("menuitem", { name: "Rename" })).toHaveFocus();
    await userEvent.keyboard("{ArrowUp}");
    expect(screen.getByRole("menuitem", { name: "Delete" })).toHaveFocus();
    await userEvent.keyboard("{Enter}");
    expect(onDelete).toHaveBeenCalledTimes(1);
  });

  it("closes without choosing on Escape and on a press outside", async () => {
    const { trigger, onRename, onDelete } = setup();
    await userEvent.click(trigger);
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();

    await userEvent.click(trigger);
    await userEvent.click(screen.getByText("Outside"));
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(onRename).not.toHaveBeenCalled();
    expect(onDelete).not.toHaveBeenCalled();
  });
});
