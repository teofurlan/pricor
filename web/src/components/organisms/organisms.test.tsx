import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../../shared/api/client";
import { renderWithI18n } from "../../test/render";
import { ErrorBanner } from "../../shared/ui/organisms/ErrorBanner";
import { LanguageToggle } from "../../shared/ui/organisms/LanguageToggle";
import { Stepper, type StepItem } from "../../shared/ui/organisms/Stepper";
import { WorkspacePanel } from "./WorkspacePanel";

describe("ErrorBanner", () => {
  it("says what went wrong in Spanish instead of the server's English message", () => {
    renderWithI18n(<ErrorBanner error={new ApiError(404, "session_not_found", "session 's1' does not exist")} />, "es");
    expect(screen.getByRole("alert")).toHaveTextContent("Esta importación ya no existe. Empiece una nueva.");
  });

  it("renders nothing without an error", () => {
    renderWithI18n(<ErrorBanner error={null} />);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("explains no_accepted_rows in plain words", () => {
    renderWithI18n(<ErrorBanner error={new ApiError(409, "no_accepted_rows", "nothing")} />);
    expect(screen.getByRole("alert")).toHaveTextContent("No row passed the checks");
  });

  it("falls back to the server message for an unknown code", () => {
    renderWithI18n(<ErrorBanner error={new ApiError(422, "unreadable_file", "The sheet is password protected")} />);
    expect(screen.getByRole("alert")).toHaveTextContent("The sheet is password protected");
  });

  it("explains an unreachable server", () => {
    renderWithI18n(<ErrorBanner error={new ApiError(0, "network_error", "x")} />);
    expect(screen.getByRole("alert")).toHaveTextContent("cannot be reached");
  });
});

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
    expect(within(nav).getAllByRole("listitem").map((item) => item.textContent)).toEqual(["Choose file", "Answer questions", "Review and sign"]);
    expect(within(nav).getByText("Answer questions").closest("li")).toHaveAttribute("aria-current", "step");
  });

  it("lets the user go back to finished stages only", async () => {
    const onSelect = vi.fn();
    renderWithI18n(<Stepper steps={steps} onSelect={onSelect} />);
    expect(screen.queryByRole("button", { name: "Review and sign" })).toBeNull();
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

describe("LanguageToggle", () => {
  it("switches the interface language", async () => {
    renderWithI18n(<LanguageToggle />);
    expect(screen.getByRole("button", { name: "EN" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(screen.getByRole("button", { name: "ES" }));
    expect(screen.getByRole("button", { name: "ES" })).toHaveAttribute("aria-pressed", "true");
    expect(document.documentElement.lang).toBe("es");
  });

  it("stores the user choice in localStorage", async () => {
    localStorage.clear();
    renderWithI18n(<LanguageToggle />);
    await userEvent.click(screen.getByRole("button", { name: "ES" }));
    expect(localStorage.getItem("pricor.language")).toBe("es");
    await userEvent.click(screen.getByRole("button", { name: "EN" }));
    expect(localStorage.getItem("pricor.language")).toBe("en");
  });
});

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
    expect(screen.getByText(/sus proveedores y formatos se guardan en este navegador/i)).toBeInTheDocument();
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
    expect(screen.getByText("Sus proveedores se guardan en ana@example.com")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Desvincular cuenta" })).toBeInTheDocument();
  });
});
