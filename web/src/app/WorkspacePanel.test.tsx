import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { renderWithI18n } from "../test/render";
import { WorkspacePanel } from "./WorkspacePanel";

describe("WorkspacePanel", () => {
  it("renders nothing when no Google client ID or linked account is provided", () => {
    const { container } = renderWithI18n(<WorkspacePanel link="https://pricor.test/#w=abc" />);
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
          link="https://pricor.test/#w=abc"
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
          link="https://pricor.test/#w=abc"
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

  it("renders linked account email and Unlink account button when account is set", async () => {
    const onUnlinkGoogle = vi.fn();
    renderWithI18n(
      <WorkspacePanel
        link="https://pricor.test/#w=abc"
        account={{ email: "ana@example.com" }}
        googleClientId="client-123"
        onGoogleCredential={vi.fn()}
        onUnlinkGoogle={onUnlinkGoogle}
      />,
    );
    expect(screen.getByText("Your suppliers are saved to ana@example.com")).toBeInTheDocument();
    expect(screen.queryByDisplayValue("https://pricor.test/#w=abc")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Continue with Google" })).not.toBeInTheDocument();
    const unlinkBtn = screen.getByRole("button", { name: "Unlink account" });
    await userEvent.click(unlinkBtn);
    expect(onUnlinkGoogle).toHaveBeenCalledTimes(1);
  });

  it("renders Google Sign-In and linked account labels in Spanish", () => {
    const { rerender } = renderWithI18n(
      <WorkspacePanel
        link="https://pricor.test/#w=abc"
        googleClientId="client-123"
        onGoogleCredential={vi.fn()}
      />,
      "es",
    );
    expect(screen.getByText(/tus proveedores y formatos se guardan en el servidor de Pricor/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Continuar con Google" })).toBeInTheDocument();

    rerender(
      <WorkspacePanel
        link="https://pricor.test/#w=abc"
        account={{ email: "ana@example.com" }}
        googleClientId="client-123"
        onUnlinkGoogle={vi.fn()}
      />,
      "es",
    );
    expect(screen.getByText("Tus proveedores se guardan en ana@example.com")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Desvincular cuenta" })).toBeInTheDocument();
  });
});
