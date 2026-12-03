import { render, screen } from "@testing-library/react";
import { Logo } from "./Logo";
import { SYMBOL_STRANDS } from "../../shared/brand";

describe("Logo", () => {
  it("names Pricor next to its symbol", () => {
    const { container } = render(<Logo />);
    expect(screen.getByText("Pricor")).toBeVisible();
    expect(container.querySelectorAll("path")).toHaveLength(SYMBOL_STRANDS.length + 1);
  });

  it("keeps the name for screen readers when only the symbol shows", () => {
    render(<Logo symbolOnly />);
    expect(screen.getByText("Pricor")).toHaveClass("sr-only");
  });

  it("gives each logo on a page its own gradient", () => {
    const { container } = render(<><Logo /><Logo tone="dark" /></>);
    const ids = [...container.querySelectorAll("linearGradient")].map((gradient) => gradient.id);
    expect(new Set(ids).size).toBe(2);
  });
});
