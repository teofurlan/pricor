import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, type ApiClient, type WorkspaceApiClient } from "../../shared/api/client";
import type { ServerConfig } from "../../shared/api/types";
import { I18nProvider } from "../../shared/i18n";
import { TERMS_VERSION } from "../../shared/terms";
import { AuthContainer } from "./AuthContainer";

type AuthApi = Pick<ApiClient, "config"> & WorkspaceApiClient;

const HOSTED_WITH_GOOGLE: ServerConfig = {
  model_provider: "gemini",
  demo: true,
  workspaces: true,
  google_client_id: "google-client.apps.googleusercontent.com",
};

const HOSTED_NO_GOOGLE: ServerConfig = {
  model_provider: "gemini",
  demo: true,
  workspaces: true,
};

const LOCAL_CONFIG: ServerConfig = {
  model_provider: "ollama",
  demo: false,
  workspaces: false,
};

function makeApi(config: ServerConfig = HOSTED_WITH_GOOGLE, overrides: Partial<AuthApi> = {}): AuthApi {
  return {
    config: vi.fn().mockResolvedValue(config),
    workspace: vi.fn().mockResolvedValue({ link: "https://pricor.test/app#w=tok" }),
    currentWorkspace: vi.fn().mockResolvedValue(null),
    claimWorkspace: vi.fn().mockResolvedValue({ link: "https://pricor.test/app#w=tok" }),
    googleSignIn: vi.fn().mockResolvedValue({
      status: "linked",
      link: "https://pricor.test/app#w=tok",
      account: { email: "ada@example.com" },
    }),
    signUp: vi.fn().mockResolvedValue({
      status: "linked",
      link: "https://pricor.test/app#w=tok",
      account: { email: "ada@example.com" },
    }),
    signIn: vi.fn().mockResolvedValue({
      status: "switched",
      link: "https://pricor.test/app#w=tok",
      account: { email: "ada@example.com" },
    }),
    signOut: vi.fn().mockResolvedValue({ status: "signed_out" }),
    requestPasswordReset: vi.fn().mockResolvedValue({ status: "sent" }),
    confirmPasswordReset: vi.fn().mockResolvedValue({ status: "reset" }),
    ...overrides,
  };
}

function mountAuth(
  api: AuthApi,
  options: { initialResetToken?: string | null; onNavigate?: (path: string) => void } = {},
) {
  const onNavigate = options.onNavigate ?? vi.fn();
  render(
    <I18nProvider initialLanguage="es">
      <AuthContainer
        api={api}
        initialResetToken={options.initialResetToken ?? null}
        onNavigate={onNavigate}
      />
    </I18nProvider>,
  );
  return { onNavigate };
}

function installGooglePrompt(credential: string) {
  (window as Window & { __pricorGooglePrompt?: (cb: (c: string) => void) => void }).__pricorGooglePrompt =
    (cb) => cb(credential);
}

const consent = () => screen.getByRole("checkbox", { name: /Leí y acepto los Términos de uso y la Política de privacidad/ });

describe("AuthContainer (/ingresar)", () => {
  it("opens on account creation when the link asks for it", async () => {
    window.history.replaceState(null, "", "/ingresar#crear-cuenta");
    try {
      mountAuth(makeApi(HOSTED_NO_GOOGLE));
      expect(await screen.findByRole("heading", { name: "Creá tu cuenta" })).toBeInTheDocument();
    } finally {
      window.history.replaceState(null, "", "/");
    }
  });

  afterEach(() => {
    delete (window as Window & { __pricorGooglePrompt?: unknown }).__pricorGooglePrompt;
  });

  it("shows Google and email/password together when google_client_id is configured, and signs in", async () => {
    const api = makeApi(HOSTED_WITH_GOOGLE);
    const { onNavigate } = mountAuth(api);

    expect(await screen.findByRole("heading", { name: "Iniciá sesión" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Continuar con Google" })).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Correo electrónico"), "ada@example.com");
    await userEvent.type(screen.getByLabelText("Contraseña"), "mi-clave-segura");
    await userEvent.click(screen.getByRole("button", { name: "Iniciar sesión" }));

    await waitFor(() => expect(api.signIn).toHaveBeenCalledWith("ada@example.com", "mi-clave-segura", "auto"));
    expect(onNavigate).toHaveBeenCalledWith("/app");
  });

  it("switches to sign-up, validates password length, and creates an account", async () => {
    const api = makeApi(HOSTED_NO_GOOGLE);
    const { onNavigate } = mountAuth(api);

    expect(await screen.findByRole("heading", { name: "Iniciá sesión" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Continuar con Google" })).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: "Crear cuenta" }));
    expect(screen.getByRole("heading", { name: "Creá tu cuenta" })).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Correo electrónico"), "nueva@example.com");
    await userEvent.type(screen.getByLabelText("Contraseña"), "corta");
    await userEvent.click(screen.getByRole("button", { name: "Crear cuenta" }));
    expect(screen.getByRole("alert")).toHaveTextContent("al menos 8 caracteres");
    expect(api.signUp).not.toHaveBeenCalled();

    await userEvent.clear(screen.getByLabelText("Contraseña"));
    await userEvent.type(screen.getByLabelText("Contraseña"), "clave-larga-123");
    await userEvent.click(consent());
    await userEvent.click(screen.getByRole("button", { name: "Crear cuenta" }));

    await waitFor(() => expect(api.signUp).toHaveBeenCalledWith("nueva@example.com", "clave-larga-123", TERMS_VERSION));
    expect(onNavigate).toHaveBeenCalledWith("/app");
  });

  it("creates no account until the unticked terms box is ticked", async () => {
    const api = makeApi(HOSTED_NO_GOOGLE);
    mountAuth(api);
    await screen.findByRole("heading", { name: "Iniciá sesión" });
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: "Crear cuenta" }));
    expect(consent()).not.toBeChecked();
    expect(screen.getByRole("link", { name: "Términos de uso" })).toHaveAttribute("href", "/terminos/");
    expect(screen.getByRole("link", { name: "Política de privacidad" })).toHaveAttribute("href", "/privacidad/");

    await userEvent.type(screen.getByLabelText("Correo electrónico"), "nueva@example.com");
    await userEvent.type(screen.getByLabelText("Contraseña"), "clave-larga-123");
    await userEvent.click(screen.getByRole("button", { name: "Crear cuenta" }));

    expect(screen.getByRole("alert")).toHaveTextContent("marcá la casilla");
    expect(consent()).toHaveAttribute("aria-invalid", "true");
    expect(api.signUp).not.toHaveBeenCalled();
  });

  it("asks to reload when the terms changed while the page was open", async () => {
    const api = makeApi(HOSTED_NO_GOOGLE, {
      signUp: vi.fn().mockRejectedValue(new ApiError(422, "terms_required", "accept the current terms")),
    });
    mountAuth(api);
    await userEvent.click(await screen.findByRole("tab", { name: "Crear cuenta" }));
    await userEvent.type(screen.getByLabelText("Correo electrónico"), "nueva@example.com");
    await userEvent.type(screen.getByLabelText("Contraseña"), "clave-larga-123");
    await userEvent.click(consent());
    await userEvent.click(screen.getByRole("button", { name: "Crear cuenta" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Los términos cambiaron");
  });

  it("asks a new Google account for the terms before creating it", async () => {
    installGooglePrompt("cred-nueva");
    const googleSignIn = vi
      .fn()
      .mockResolvedValueOnce({ status: "terms_required", account: { email: "nueva@example.com" } })
      .mockResolvedValueOnce({ status: "linked", link: "https://pricor.test/app#w=tok", account: { email: "nueva@example.com" } });
    const { onNavigate } = mountAuth(makeApi(HOSTED_WITH_GOOGLE, { googleSignIn }));

    await userEvent.click(await screen.findByRole("button", { name: "Continuar con Google" }));
    expect(await screen.findByRole("heading", { name: "Falta un paso para crear tu cuenta" })).toBeInTheDocument();
    expect(screen.getByText(/nueva@example\.com/)).toBeInTheDocument();
    expect(onNavigate).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: "Crear cuenta" }));
    expect(screen.getByRole("alert")).toHaveTextContent("marcá la casilla");
    expect(googleSignIn).toHaveBeenCalledTimes(1);

    await userEvent.click(consent());
    await userEvent.click(screen.getByRole("button", { name: "Crear cuenta" }));
    await waitFor(() => expect(onNavigate).toHaveBeenCalledWith("/app"));
    expect(googleSignIn).toHaveBeenNthCalledWith(2, "cred-nueva", "auto", undefined, TERMS_VERSION);
  });

  it("does not ask twice when the box was ticked before continuing with Google", async () => {
    installGooglePrompt("cred-nueva");
    const api = makeApi(HOSTED_WITH_GOOGLE);
    mountAuth(api);
    await userEvent.click(await screen.findByRole("tab", { name: "Crear cuenta" }));
    await userEvent.click(consent());
    await userEvent.click(screen.getByRole("button", { name: "Continuar con Google" }));

    await waitFor(() => expect(api.googleSignIn).toHaveBeenCalledWith("cred-nueva", "auto", undefined, TERMS_VERSION));
  });

  it("shows a generic error on invalid_credentials without distinguishing email vs password", async () => {
    const api = makeApi(HOSTED_NO_GOOGLE, {
      signIn: vi.fn().mockRejectedValue(new ApiError(401, "invalid_credentials", "invalid email or password")),
    });
    mountAuth(api);

    await screen.findByRole("heading", { name: "Iniciá sesión" });
    await userEvent.type(screen.getByLabelText("Correo electrónico"), "ada@example.com");
    await userEvent.type(screen.getByLabelText("Contraseña"), "clave-erronea");
    await userEvent.click(screen.getByRole("button", { name: "Iniciar sesión" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "El correo o la contraseña no coinciden. Revisalos o restablecé tu contraseña.",
    );
  });

  it("handles workspace conflict resolution on password sign-in", async () => {
    const signIn = vi
      .fn()
      .mockResolvedValueOnce({
        status: "conflict",
        link: "https://pricor.test/app#w=local",
        account: { email: "ada@example.com" },
      })
      .mockResolvedValueOnce({
        status: "switched",
        link: "https://pricor.test/app#w=account",
        account: { email: "ada@example.com" },
      });
    const api = makeApi(HOSTED_NO_GOOGLE, { signIn });
    const { onNavigate } = mountAuth(api);

    await screen.findByRole("heading", { name: "Iniciá sesión" });
    await userEvent.type(screen.getByLabelText("Correo electrónico"), "ada@example.com");
    await userEvent.type(screen.getByLabelText("Contraseña"), "clave-segura");
    await userEvent.click(screen.getByRole("button", { name: "Iniciar sesión" }));

    expect(await screen.findByRole("heading", { name: "Tenés trabajo guardado en los dos lados" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Usar el espacio de ada@example.com" }));

    await waitFor(() =>
      expect(signIn).toHaveBeenNthCalledWith(2, "ada@example.com", "clave-segura", "use_account"),
    );
    expect(onNavigate).toHaveBeenCalledWith("/app");
  });

  it("prompts for password once when same-email Google sign-in returns password_required", async () => {
    installGooglePrompt("cred-ada");
    const googleSignIn = vi
      .fn()
      .mockResolvedValueOnce({
        status: "password_required",
        account: { email: "ada@example.com" },
      })
      .mockResolvedValueOnce({
        status: "switched",
        link: "https://pricor.test/app#w=account",
        account: { email: "ada@example.com" },
      });
    const api = makeApi(HOSTED_WITH_GOOGLE, { googleSignIn });
    const { onNavigate } = mountAuth(api);

    await userEvent.click(await screen.findByRole("button", { name: "Continuar con Google" }));
    expect(await screen.findByRole("heading", { name: "Confirmá tu contraseña una vez" })).toBeInTheDocument();
    expect(onNavigate).not.toHaveBeenCalled();

    await userEvent.type(screen.getByLabelText("Contraseña"), "mi-clave-real");
    await userEvent.click(screen.getByRole("button", { name: "Confirmar y vincular Google" }));

    await waitFor(() =>
      expect(googleSignIn).toHaveBeenNthCalledWith(2, "cred-ada", "auto", "mi-clave-real", undefined),
    );
    expect(onNavigate).toHaveBeenCalledWith("/app");
  });

  it("runs password reset request and reset confirmation end to end", async () => {
    const api = makeApi(HOSTED_NO_GOOGLE);
    mountAuth(api);

    await screen.findByRole("heading", { name: "Iniciá sesión" });
    await userEvent.click(screen.getByRole("button", { name: "¿Olvidaste tu contraseña?" }));
    expect(screen.getByRole("heading", { name: "Restablecé tu contraseña" })).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Correo electrónico"), "ada@example.com");
    await userEvent.click(screen.getByRole("button", { name: "Enviar enlace" }));

    await waitFor(() => expect(api.requestPasswordReset).toHaveBeenCalledWith("ada@example.com"));
    expect(await screen.findByRole("heading", { name: "Revisá tu correo" })).toBeInTheDocument();
  });

  it("confirms a password reset token and stays on the success state without reverting", async () => {
    const api = makeApi(HOSTED_NO_GOOGLE);
    mountAuth(api, { initialResetToken: "reset-token-abc" });

    expect(await screen.findByRole("heading", { name: "Elegí una contraseña nueva" })).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Nueva contraseña"), "nueva-clave-123");
    await userEvent.type(screen.getByLabelText("Repetí la contraseña"), "otra-distinta");
    await userEvent.click(screen.getByRole("button", { name: "Guardar nueva contraseña" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Las contraseñas no coinciden.");
    expect(api.confirmPasswordReset).not.toHaveBeenCalled();

    await userEvent.clear(screen.getByLabelText("Repetí la contraseña"));
    await userEvent.type(screen.getByLabelText("Repetí la contraseña"), "nueva-clave-123");
    await userEvent.click(screen.getByRole("button", { name: "Guardar nueva contraseña" }));

    await waitFor(() =>
      expect(api.confirmPasswordReset).toHaveBeenCalledWith("reset-token-abc", "nueva-clave-123"),
    );
    expect(await screen.findByRole("heading", { name: "Contraseña actualizada" })).toBeInTheDocument();
  });

  it("shows signed-in view with sign-out when an account is active, and local view in single-DB mode", async () => {
    const signedInApi = makeApi(HOSTED_NO_GOOGLE, {
      currentWorkspace: vi.fn().mockResolvedValue({
        link: "https://pricor.test/app#w=tok",
        account: { email: "ada@example.com" },
      }),
    });
    const { unmount } = render(
      <I18nProvider initialLanguage="es">
        <AuthContainer api={signedInApi} initialResetToken={null} onNavigate={vi.fn()} />
      </I18nProvider>,
    );

    expect(await screen.findByRole("heading", { name: "Sesión iniciada" })).toBeInTheDocument();
    expect(screen.getByText("ada@example.com")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Cerrar sesión" }));

    await waitFor(() => expect(signedInApi.signOut).toHaveBeenCalledTimes(1));
    expect(await screen.findByRole("heading", { name: "Iniciá sesión" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Cerraste sesión en este navegador.");
    unmount();

    const localApi = makeApi(LOCAL_CONFIG);
    mountAuth(localApi);
    expect(await screen.findByRole("heading", { name: "No hace falta iniciar sesión" })).toBeInTheDocument();
  });

  it("reads and scrubs #reset tokens from window.location.hash and surfaces invalid_input cleanly", async () => {
    window.history.replaceState(null, "", "/ingresar#reset=hash-token-xyz");
    const api = makeApi(HOSTED_NO_GOOGLE);
    const { unmount } = render(
      <I18nProvider initialLanguage="es">
        <AuthContainer api={api} onNavigate={vi.fn()} />
      </I18nProvider>,
    );

    expect(await screen.findByRole("heading", { name: "Elegí una contraseña nueva" })).toBeInTheDocument();
    expect(window.location.hash).toBe("");
    await userEvent.type(screen.getByLabelText("Nueva contraseña"), "nueva-clave-segura");
    await userEvent.type(screen.getByLabelText("Repetí la contraseña"), "nueva-clave-segura");
    await userEvent.click(screen.getByRole("button", { name: "Guardar nueva contraseña" }));
    await waitFor(() =>
      expect(api.confirmPasswordReset).toHaveBeenCalledWith("hash-token-xyz", "nueva-clave-segura"),
    );
    unmount();

    const invalidApi = makeApi(HOSTED_NO_GOOGLE, {
      signUp: vi.fn().mockRejectedValue(new ApiError(422, "invalid_input", "valid email is required")),
    });
    mountAuth(invalidApi);
    await screen.findByRole("heading", { name: "Iniciá sesión" });
    await userEvent.click(screen.getByRole("tab", { name: "Crear cuenta" }));
    await userEvent.type(screen.getByLabelText("Correo electrónico"), "a@b..com");
    await userEvent.type(screen.getByLabelText("Contraseña"), "clave-larga-123");
    await userEvent.click(consent());
    await userEvent.click(screen.getByRole("button", { name: "Crear cuenta" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Escribí un correo electrónico válido.");
    const emailInput = screen.getByLabelText("Correo electrónico");
    expect(emailInput).toHaveAttribute("aria-invalid", "true");
    expect(emailInput).toHaveAttribute("aria-describedby", "auth-error");
  });

  it("associates validation errors with aria-invalid and aria-describedby while keeping hints", async () => {
    const api = makeApi(HOSTED_NO_GOOGLE);
    mountAuth(api, { initialResetToken: "tok-123" });

    expect(await screen.findByRole("heading", { name: "Elegí una contraseña nueva" })).toBeInTheDocument();
    const newPwd = screen.getByLabelText("Nueva contraseña");
    const confirmPwd = screen.getByLabelText("Repetí la contraseña");

    await userEvent.type(newPwd, "short");
    await userEvent.click(screen.getByRole("button", { name: "Guardar nueva contraseña" }));
    expect(newPwd).toHaveAttribute("aria-invalid", "true");
    expect(newPwd).toHaveAttribute("aria-describedby", "auth-reset-password-hint auth-error");

    await userEvent.clear(newPwd);
    await userEvent.type(newPwd, "clave-larga-123");
    await userEvent.type(confirmPwd, "clave-diferente");
    await userEvent.click(screen.getByRole("button", { name: "Guardar nueva contraseña" }));
    expect(confirmPwd).toHaveAttribute("aria-invalid", "true");
    expect(confirmPwd).toHaveAttribute("aria-describedby", "auth-error");
  });

  it("prevents a GIS callback from running while a password sign-in request is still pending", async () => {
    let gisCallback: ((response: { credential?: string }) => void) | null = null;
    (window as Window & { google?: unknown }).google = {
      accounts: {
        id: {
          initialize: ({ callback }: { callback: (response: { credential?: string }) => void }) => {
            gisCallback = callback;
          },
          prompt: vi.fn(),
          renderButton: vi.fn(),
        },
      },
    };
    let resolveSignIn: ((value: unknown) => void) | null = null;
    const signIn = vi.fn().mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveSignIn = resolve;
        }),
    );
    const googleSignIn = vi.fn().mockResolvedValue({
      status: "linked",
      link: "https://pricor.test/app#w=tok",
      account: { email: "ada@example.com" },
    });
    const api = makeApi(HOSTED_WITH_GOOGLE, { signIn, googleSignIn });
    const { onNavigate } = mountAuth(api);

    await screen.findByRole("heading", { name: "Iniciá sesión" });
    await userEvent.type(screen.getByLabelText("Correo electrónico"), "ada@example.com");
    await userEvent.type(screen.getByLabelText("Contraseña"), "mi-clave-segura");
    await userEvent.click(screen.getByRole("button", { name: "Iniciar sesión" }));

    expect(signIn).toHaveBeenCalledTimes(1);
    // GIS fires while password sign-in is still in flight -> must be ignored
    gisCallback!({ credential: "cred-during-pending" });
    expect(googleSignIn).not.toHaveBeenCalled();

    resolveSignIn!({
      status: "switched",
      link: "https://pricor.test/app#w=tok",
      account: { email: "ada@example.com" },
    });
    await waitFor(() => expect(onNavigate).toHaveBeenCalledWith("/app"));
    delete (window as Window & { google?: unknown }).google;
  });

  it("removes a failed GIS script, surfaces the error on retry, and keeps password sign-in working", async () => {
    const api = makeApi(HOSTED_WITH_GOOGLE);
    const { onNavigate } = mountAuth(api);

    await screen.findByRole("heading", { name: "Iniciá sesión" });
    const firstScript = await gisScript();
    firstScript.dispatchEvent(new Event("error"));
    await waitFor(() =>
      expect(document.querySelector('script[src="https://accounts.google.com/gsi/client"]')).toBeNull(),
    );

    // Clicking Continue with Google re-inserts a fresh script and surfaces an error if retry fails
    await userEvent.click(screen.getByRole("button", { name: "Continuar con Google" }));
    const retryScript = await waitFor(() => {
      const el = document.querySelector<HTMLScriptElement>(
        'script[src="https://accounts.google.com/gsi/client"]',
      );
      expect(el).not.toBeNull();
      return el!;
    });
    retryScript.dispatchEvent(new Event("error"));
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos verificar tu cuenta de Google.");

    // Email/password sign-in remains completely usable
    await userEvent.type(screen.getByLabelText("Correo electrónico"), "ada@example.com");
    await userEvent.type(screen.getByLabelText("Contraseña"), "mi-clave-segura");
    await userEvent.click(screen.getByRole("button", { name: "Iniciar sesión" }));
    await waitFor(() => expect(onNavigate).toHaveBeenCalledWith("/app"));
  });

  it("ignores late Google callbacks after navigating away to password reset", async () => {
    let gisCallback: ((response: { credential?: string }) => void) | null = null;
    (window as Window & { google?: unknown }).google = {
      accounts: {
        id: {
          initialize: ({ callback }: { callback: (response: { credential?: string }) => void }) => {
            gisCallback = callback;
          },
          prompt: vi.fn(),
          renderButton: vi.fn(),
        },
      },
    };
    try {
      const googleSignIn = vi.fn().mockResolvedValue({
        status: "linked",
        link: "https://pricor.test/app#w=tok",
        account: { email: "ada@example.com" },
      });
      const api = makeApi(HOSTED_WITH_GOOGLE, { googleSignIn });
      const { onNavigate } = mountAuth(api);

      await screen.findByRole("heading", { name: "Iniciá sesión" });
      // The client id arrives with the server config, which can land after the heading renders.
      await waitFor(() => expect(gisCallback).not.toBeNull());
      const staleCallback = gisCallback!;

      await userEvent.click(screen.getByRole("button", { name: "¿Olvidaste tu contraseña?" }));
      expect(await screen.findByRole("heading", { name: "Restablecé tu contraseña" })).toBeInTheDocument();

      // Late callback from the previous sign-in view must be ignored
      staleCallback({ credential: "late-cred-1" });
      expect(googleSignIn).not.toHaveBeenCalled();
      expect(onNavigate).not.toHaveBeenCalled();

      // Even after returning to sign-in, the old attempt's callback stays invalid while the new one works
      await userEvent.click(screen.getByRole("button", { name: "Volver a iniciar sesión" }));
      await screen.findByRole("heading", { name: "Iniciá sesión" });
      staleCallback({ credential: "late-cred-2" });
      expect(googleSignIn).not.toHaveBeenCalled();

      await waitFor(() => expect(gisCallback).not.toBe(staleCallback));
      gisCallback!({ credential: "fresh-cred" });
      await waitFor(() => expect(googleSignIn).toHaveBeenCalledWith("fresh-cred", "auto", undefined, undefined));
    } finally {
      delete (window as Window & { google?: unknown }).google;
    }
  });

  it("cleans up an in-flight GIS script when leaving sign-in so returning reloads cleanly", async () => {
    const api = makeApi(HOSTED_WITH_GOOGLE);
    mountAuth(api);

    await screen.findByRole("heading", { name: "Iniciá sesión" });
    const firstScript = await gisScript();

    // Leave sign-in before the script finishes loading -> pending script is removed
    await userEvent.click(screen.getByRole("button", { name: "¿Olvidaste tu contraseña?" }));
    expect(await screen.findByRole("heading", { name: "Restablecé tu contraseña" })).toBeInTheDocument();
    expect(document.querySelector('script[src="https://accounts.google.com/gsi/client"]')).toBeNull();

    // Returning to sign-in creates a fresh script and succeeds when it loads
    await userEvent.click(screen.getByRole("button", { name: "Volver a iniciar sesión" }));
    await screen.findByRole("heading", { name: "Iniciá sesión" });
    const secondScript = await gisScript();
    expect(secondScript).not.toBe(firstScript);

    const renderButton = vi.fn();
    (window as Window & { google?: unknown }).google = {
      accounts: {
        id: {
          initialize: vi.fn(),
          prompt: vi.fn(),
          renderButton,
        },
      },
    };
    try {
      secondScript.dispatchEvent(new Event("load"));
      await waitFor(() => expect(renderButton).toHaveBeenCalledTimes(1));
      expect(secondScript.dataset.loaded).toBe("true");
    } finally {
      delete (window as Window & { google?: unknown }).google;
    }
  });
});

/** The GIS script is added by an effect after the sign-in view renders, so wait for it instead of assuming it is there. */
async function gisScript(): Promise<HTMLScriptElement> {
  return waitFor(() => {
    const script = document.querySelector<HTMLScriptElement>('script[src="https://accounts.google.com/gsi/client"]');
    expect(script).not.toBeNull();
    return script!;
  });
}
