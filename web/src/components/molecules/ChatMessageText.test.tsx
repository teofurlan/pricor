import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ChatMessageText } from "./ChatMessageText";

describe("ChatMessageText", () => {
  it("renders bold, italic, inline code, bullet lists, and paragraphs safely", () => {
    const sample = [
      "### Resumen",
      "",
      "Si elige **Sí, incluyen IVA**, se divide por `1,21`.",
      "",
      "- **Responsable Inscripto**: descuenta IVA.",
      "- *Monotributista*: mantiene el precio.",
      "",
      "1. Revise un producto.",
      "2. Confirme la opción.",
    ].join("\n");

    const { container } = render(<ChatMessageText text={sample} />);
    expect(container.querySelector("strong")?.textContent).toBe("Resumen");
    expect(screen.getByText("Sí, incluyen IVA").tagName).toBe("STRONG");
    expect(screen.getByText("1,21").tagName).toBe("CODE");
    expect(screen.getByText("Monotributista").tagName).toBe("EM");
    expect(container.querySelectorAll("ul li")).toHaveLength(2);
    expect(container.querySelectorAll("ol li")).toHaveLength(2);
  });

  it("renders raw HTML tags as plain text without injecting elements", () => {
    const { container } = render(<ChatMessageText text="<img src=x onerror=alert(1)>" />);
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
  });
});
