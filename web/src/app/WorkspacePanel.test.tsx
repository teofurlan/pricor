import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { renderWithI18n } from "../test/render";
import { WorkspacePanel } from "./WorkspacePanel";

describe("WorkspacePanel", () => {
  it("renders nothing without a Google client ID", () => {
    const { container } = renderWithI18n(<WorkspacePanel />);
    expect(container).toBeEmptyDOMElement();
    expect(screen.queryByDisplayValue("https://pricor.test/#w=abc")).not.toBeInTheDocument();
  });

  it("renders Continue with Google without showing the raw personal link and invokes callback via prompt hook", async () => {
    const onGoogleCredential = vi.fn();
    (window as unknown as { __pricorGooglePrompt?: (cb: (cred: string) => void) => void }).__pricorGooglePrompt = (cb) => {
      cb("mock-google-credential");
    };
    try {
      renderWithI18n(
        <WorkspacePanel
         
          googleClientId="client-123"
          onGoogleCredential={onGoogleCredential}
        />,
      );
      expect(screen.queryByDisplayValue("https://pricor.test/#w=abc")).not.toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Copy link" })).not.toBeInTheDocument();
      const signInBtn = screen.getByRole("button", { name: "Continue with Google" });
      await userEvent.click(signInBtn);
      expect(onGoogleCredential).toHaveBeenCalledWith("mock-google-credential");
    } finally {
      delete (window as unknown as { __pricorGooglePrompt?: unknown }).__pricorGooglePrompt;
    }
  });

  it("hides the fallback button once Google Identity Services renders its own button", () => {
    const renderButton = vi.fn((parent: HTMLElement) => {
      const btn = document.createElement("button");
      btn.textContent = "Google GIS Button";
      parent.appendChild(btn);
    });
    (window as unknown as { google?: unknown }).google = {
      accounts: { id: { initialize: vi.fn(), prompt: vi.fn(), renderButton } },
    };
    try {
      renderWithI18n(
        <WorkspacePanel
         
          googleClientId="client-123"
          onGoogleCredential={vi.fn()}
        />,
      );
      expect(renderButton).toHaveBeenCalledTimes(1);
      expect(screen.getByText("Google GIS Button")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Continue with Google" })).not.toBeInTheDocument();
    } finally {
      delete (window as unknown as { google?: unknown }).google;
    }
  });

  it("offers the Google sign-in in Spanish", () => {
    renderWithI18n(
      <WorkspacePanel
        googleClientId="client-123"
        onGoogleCredential={vi.fn()}
      />,
      "es",
    );
    expect(screen.getByText(/tus proveedores y formatos se guardan en el servidor de Pricor/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Continuar con Google" })).toBeInTheDocument();
  });

  it.each([
    ["es", "Creá una cuenta o iniciá sesión", "Creá una cuenta o iniciá sesión para abrirlos desde otra computadora."],
    ["en", "Create an account or sign in", "Create an account or sign in to open them from another computer."],
  ] as const)("covers accounts with a password and links to the sign-in page (%s)", (language, linkName, sentence) => {
    renderWithI18n(<WorkspacePanel googleClientId="client-123" onGoogleCredential={vi.fn()} />, language);
    const link = screen.getByRole("link", { name: linkName });
    expect(link).toHaveAttribute("href", "/ingresar");
    expect(link.closest("p")).toHaveTextContent(sentence);
    expect(link.closest("p")).not.toHaveTextContent("Google");
  });
});
