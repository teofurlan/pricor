import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { renderWithI18n } from "../../../test/render";
import { Stepper, type StepItem } from "./Stepper";

describe("Stepper", () => {
  const steps: StepItem[] = [
    { id: "upload", state: "done" },
    { id: "header", state: "done" },
    { id: "columns", state: "done" },
    { id: "questions", state: "current" },
    { id: "preview", state: "upcoming" },
    { id: "approve", state: "upcoming" },
  ];

  it("folds the technical steps into three stages and says which one the user is in", () => {
    renderWithI18n(<Stepper steps={steps} onSelect={vi.fn()} />);
    const nav = screen.getByRole("navigation", { name: "Step 2 of 3" });
    expect(within(nav).getAllByRole("listitem").map((item) => item.textContent)).toEqual(["Choose file", "Answer questions", "Review and approve"]);
    expect(within(nav).getByText("Answer questions").closest("li")).toHaveAttribute("aria-current", "step");
  });

  it("lets the user go back to finished stages only", async () => {
    const onSelect = vi.fn();
    renderWithI18n(<Stepper steps={steps} onSelect={onSelect} />);
    expect(screen.queryByRole("button", { name: "Review and approve" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Answer questions" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Choose file" }));
    expect(onSelect).toHaveBeenCalledWith("upload");
  });

  it("returns a finished middle stage to the questions", async () => {
    const onSelect = vi.fn();
    renderWithI18n(
      <Stepper steps={[{ id: "upload", state: "done" }, { id: "questions", state: "done" }, { id: "preview", state: "current" }]} onSelect={onSelect} />,
    );
    expect(screen.getByRole("navigation", { name: "Step 3 of 3" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Answer questions" }));
    expect(onSelect).toHaveBeenCalledWith("questions");
  });

  it("shows a locked finished stage as read-only instead of a link back", () => {
    renderWithI18n(
      <Stepper
        steps={[
          { id: "upload", state: "done" },
          { id: "columns", state: "done", locked: true },
          { id: "questions", state: "done", locked: true },
          { id: "approve", state: "current" },
        ]}
        onSelect={vi.fn()}
      />,
    );
    expect(screen.queryByRole("button", { name: /Answer questions/ })).toBeNull();
    const locked = screen.getByText("Answer questions").closest("li")!;
    expect(locked).toHaveTextContent("locked");
    expect(locked).toHaveAttribute("title", "The import is approved, so this step can no longer change.");
    expect(screen.getByRole("button", { name: "Choose file" })).toBeEnabled();
  });
});
