import { useEffect, useRef, useState, type FormEvent, type RefObject } from "react";
import { Logo } from "../../shared/ui/atoms/Logo";
import { useI18n } from "../../shared/i18n";
import { PrivacyNotice } from "../../shared/ui/molecules/PrivacyNotice";
import { TermsConsent } from "../../shared/ui/molecules/TermsConsent";

export type AuthViewState =
  | "loading"
  | "local"
  | "signed-in"
  | "sign-in"
  | "sign-up"
  | "reset-request"
  | "reset-sent"
  | "reset-confirm"
  | "reset-done"
  | "link-google-password"
  | "accept-terms"
  | "conflict";

export type AuthField = "email" | "password" | "confirmPassword" | "terms";

export interface AuthViewProps {
  view: AuthViewState;
  email: string;
  password: string;
  confirmPassword: string;
  activeEmail: string;
  termsAccepted: boolean;
  googleEnabled: boolean;
  gisRendered: boolean;
  gisButtonRef: RefObject<HTMLDivElement | null>;
  busy: boolean;
  error: string | null;
  invalidFields: readonly AuthField[];
  notice: string | null;
  resetTokenInvalid: boolean;
  onEmailChange(value: string): void;
  onPasswordChange(value: string): void;
  onConfirmPasswordChange(value: string): void;
  onTermsChange(value: boolean): void;
  onSelectMode(mode: "sign-in" | "sign-up"): void;
  onSubmitSignIn(): void;
  onSubmitSignUp(): void;
  onStartGoogle(): void;
  onOpenResetRequest(): void;
  onSubmitResetRequest(): void;
  onSubmitResetConfirm(): void;
  onSubmitGoogleLinkPassword(): void;
  onSubmitGoogleTerms(): void;
  onResolveConflict(resolution: "use_account" | "link_current"): void;
  onCancelFlow(): void;
  onSignOut(): void;
  onBackToSignIn(): void;
}

function EyeIcon({ open }: { open: boolean }) {
  return open ? (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7Z" />
      <circle cx="12" cy="12" r="3" />
    </svg>
  ) : (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M10.7 5.1A10.6 10.6 0 0 1 12 5c6.4 0 10 7 10 7a17.6 17.6 0 0 1-3.3 4.3" />
      <path d="M6.6 6.6A17.7 17.7 0 0 0 2 12s3.6 7 10 7a10.4 10.4 0 0 0 5.4-1.5" />
      <path d="m2 2 20 20" />
    </svg>
  );
}

function AlertIcon() {
  return (
    <svg className="auth-banner__icon" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <circle cx="12" cy="12" r="9" />
      <line x1="12" y1="8" x2="12" y2="12.5" />
      <circle cx="12" cy="16" r="0.6" fill="currentColor" />
    </svg>
  );
}

function CheckIcon() {
  return (
    <svg className="auth-banner__icon" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <circle cx="12" cy="12" r="9" />
      <path d="m8.5 12.5 2.4 2.4 4.6-5.2" />
    </svg>
  );
}

function GoogleMark() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
      <path fill="#4285F4" d="M23.5 12.3c0-.8-.1-1.6-.2-2.3H12v4.5h6.5a5.6 5.6 0 0 1-2.4 3.6v3h3.9c2.3-2.1 3.5-5.2 3.5-8.8Z" />
      <path fill="#34A853" d="M12 24c3.2 0 6-1.1 8-3l-3.9-3c-1.1.7-2.5 1.2-4.1 1.2-3.2 0-5.9-2.1-6.8-5H1.2v3.1A12 12 0 0 0 12 24Z" />
      <path fill="#FBBC05" d="M5.2 14.2a7.2 7.2 0 0 1 0-4.4V6.7H1.2a12 12 0 0 0 0 10.6l4-3.1Z" />
      <path fill="#EA4335" d="M12 4.8c1.8 0 3.4.6 4.6 1.8l3.5-3.5A12 12 0 0 0 1.2 6.7l4 3.1c.9-2.9 3.6-5 6.8-5Z" />
    </svg>
  );
}

function ArrowLeftIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M19 12H5" />
      <path d="m12 19-7-7 7-7" />
    </svg>
  );
}

/** Pure presentational view for `/ingresar`: receives all state and callbacks from AuthContainer. */
export function AuthView(props: AuthViewProps) {
  const { t } = useI18n();
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const prevViewRef = useRef<AuthViewState>(props.view);

  useEffect(() => {
    if (prevViewRef.current !== props.view && props.view !== "loading") {
      setShowPassword(false);
      setShowConfirm(false);
      if (prevViewRef.current !== "loading") {
        headingRef.current?.focus();
      }
    }
    prevViewRef.current = props.view;
  }, [props.view]);

  function handleSubmit(event: FormEvent, action: () => void) {
    event.preventDefault();
    if (!props.busy) action();
  }

  const isAuthForm = props.view === "sign-in" || props.view === "sign-up";
  const hasError = Boolean(props.error);
  const isInvalid = (field: AuthField) => hasError && props.invalidFields.includes(field);
  const describedBy = (field: AuthField, hintId?: string) => {
    const ids = [hintId, isInvalid(field) ? "auth-error" : undefined].filter(Boolean);
    return ids.length > 0 ? ids.join(" ") : undefined;
  };

  return (
    <div className="auth-page">
      <header className="auth-topbar">
        <div className="auth-topbar__inner">
          <a className="auth-topbar__brand" href="/" aria-label={t("landing.nav.home")}>
            <Logo />
          </a>
          <a className="auth-topbar__back" href="/app">
            <ArrowLeftIcon />
            <span>{t("auth.nav.backToApp")}</span>
          </a>
        </div>
      </header>

      <main className="auth-main">
        <div className="auth-shell">
          <section className="auth-card" aria-live="polite">
            {props.view === "loading" && (
              <div className="auth-skeleton" aria-busy="true">
                <span className="auth-skeleton__bar auth-skeleton__bar--title" />
                <span className="auth-skeleton__bar" />
                <span className="auth-skeleton__bar auth-skeleton__bar--field" />
                <span className="auth-skeleton__bar auth-skeleton__bar--field" />
              </div>
            )}

            {props.view === "local" && (
              <>
                <div className="auth-head">
                  <h1 ref={headingRef} tabIndex={-1} className="auth-title">
                    {t("auth.local.title")}
                  </h1>
                  <p className="auth-lead">{t("auth.local.lead")}</p>
                </div>
                <div className="auth-actions">
                  <a className="auth-btn auth-btn--primary" href="/app">
                    {t("auth.local.openApp")}
                  </a>
                </div>
              </>
            )}

            {props.view === "signed-in" && (
              <>
                <div className="auth-head">
                  <h1 ref={headingRef} tabIndex={-1} className="auth-title">
                    {t("auth.signedIn.title")}
                  </h1>
                  <p className="auth-lead">{t("auth.signedIn.lead", { email: props.activeEmail })}</p>
                </div>
                <div className="auth-account-pill">{props.activeEmail}</div>
                {props.error && (
                  <div role="alert" className="auth-banner auth-banner--error">
                    <AlertIcon />
                    <span>{props.error}</span>
                  </div>
                )}
                <div className="auth-actions">
                  <a className="auth-btn auth-btn--primary" href="/app">
                    {t("auth.signedIn.openApp")}
                  </a>
                  <button
                    type="button"
                    className="auth-btn auth-btn--secondary"
                    disabled={props.busy}
                    onClick={props.onSignOut}
                  >
                    {props.busy ? t("auth.signedIn.signingOut") : t("auth.signedIn.signOut")}
                  </button>
                </div>
              </>
            )}

            {isAuthForm && (
              <>
                <div className="auth-tabs" role="tablist" aria-label={t("auth.tab.signIn")}>
                  <button
                    type="button"
                    role="tab"
                    className="auth-tab"
                    aria-selected={props.view === "sign-in"}
                    disabled={props.busy}
                    onClick={() => props.onSelectMode("sign-in")}
                  >
                    {t("auth.tab.signIn")}
                  </button>
                  <button
                    type="button"
                    role="tab"
                    className="auth-tab"
                    aria-selected={props.view === "sign-up"}
                    disabled={props.busy}
                    onClick={() => props.onSelectMode("sign-up")}
                  >
                    {t("auth.tab.signUp")}
                  </button>
                </div>

                <div className="auth-head">
                  <h1 ref={headingRef} tabIndex={-1} className="auth-title">
                    {props.view === "sign-in" ? t("auth.signIn.title") : t("auth.signUp.title")}
                  </h1>
                  <p className="auth-lead">
                    {props.view === "sign-in" ? t("auth.signIn.lead") : t("auth.signUp.lead")}
                  </p>
                </div>

                {props.notice && (
                  <div role="status" className="auth-banner auth-banner--success">
                    <CheckIcon />
                    <span>{props.notice}</span>
                  </div>
                )}

                {props.error && (
                  <div id="auth-error" role="alert" className="auth-banner auth-banner--error">
                    <AlertIcon />
                    <span>{props.error}</span>
                  </div>
                )}

                {props.view === "sign-in" && (
                  <PrivacyNotice notice="privacy.notice.account" className="auth-hint" />
                )}

                {props.googleEnabled && (
                  <div className="auth-google">
                    <div
                      ref={props.gisButtonRef}
                      className={props.busy ? "auth-gis-slot auth-gis-slot--busy" : "auth-gis-slot"}
                      aria-disabled={props.busy || undefined}
                    />
                    {!props.gisRendered && (
                      <button
                        type="button"
                        className="auth-btn auth-btn--secondary"
                        disabled={props.busy}
                        onClick={props.onStartGoogle}
                      >
                        <GoogleMark />
                        <span>{t("auth.google.continue")}</span>
                      </button>
                    )}
                    <div className="auth-divider">{t("auth.divider")}</div>
                  </div>
                )}

                <form
                  className="auth-form"
                  noValidate
                  onSubmit={(event) =>
                    handleSubmit(
                      event,
                      props.view === "sign-in" ? props.onSubmitSignIn : props.onSubmitSignUp,
                    )
                  }
                >
                  <div className="auth-field">
                    <label className="auth-label" htmlFor="auth-email">
                      {t("auth.field.email")}
                    </label>
                    <input
                      id="auth-email"
                      name="email"
                      type="email"
                      className="auth-input"
                      autoComplete="email"
                      inputMode="email"
                      placeholder={t("auth.field.emailPlaceholder")}
                      aria-invalid={isInvalid("email") || undefined}
                      aria-describedby={describedBy("email")}
                      value={props.email}
                      disabled={props.busy}
                      onChange={(event) => props.onEmailChange(event.target.value)}
                      required
                    />
                  </div>

                  <div className="auth-field">
                    <div className="auth-field__row">
                      <label className="auth-label" htmlFor="auth-password">
                        {t("auth.field.password")}
                      </label>
                      {props.view === "sign-in" && (
                        <button
                          type="button"
                          className="auth-link-btn"
                          disabled={props.busy}
                          onClick={props.onOpenResetRequest}
                        >
                          {t("auth.signIn.forgot")}
                        </button>
                      )}
                    </div>
                    <div className="auth-password-wrap">
                      <input
                        id="auth-password"
                        name="password"
                        type={showPassword ? "text" : "password"}
                        className="auth-input"
                        autoComplete={props.view === "sign-in" ? "current-password" : "new-password"}
                        aria-invalid={isInvalid("password") || undefined}
                        aria-describedby={describedBy(
                          "password",
                          props.view === "sign-up" ? "auth-password-hint" : undefined,
                        )}
                        value={props.password}
                        disabled={props.busy}
                        onChange={(event) => props.onPasswordChange(event.target.value)}
                        required
                      />
                      <button
                        type="button"
                        className="auth-password-toggle"
                        aria-label={
                          showPassword ? t("auth.field.hidePassword") : t("auth.field.showPassword")
                        }
                        aria-pressed={showPassword}
                        disabled={props.busy}
                        onClick={() => setShowPassword((value) => !value)}
                      >
                        <EyeIcon open={showPassword} />
                      </button>
                    </div>
                    {props.view === "sign-up" && (
                      <p id="auth-password-hint" className="auth-hint">
                        {t("auth.field.passwordHint")}
                      </p>
                    )}
                  </div>

                  {props.view === "sign-up" && (
                    <TermsConsent
                      checked={props.termsAccepted}
                      onChange={props.onTermsChange}
                      disabled={props.busy}
                      invalid={isInvalid("terms")}
                      describedBy={describedBy("terms")}
                    />
                  )}

                  <button type="submit" className="auth-btn auth-btn--primary" disabled={props.busy}>
                    {props.view === "sign-in"
                      ? props.busy
                        ? t("auth.signIn.submitting")
                        : t("auth.signIn.submit")
                      : props.busy
                        ? t("auth.signUp.submitting")
                        : t("auth.signUp.submit")}
                  </button>
                </form>
              </>
            )}

            {props.view === "reset-request" && (
              <>
                <div className="auth-head">
                  <h1 ref={headingRef} tabIndex={-1} className="auth-title">
                    {t("auth.reset.title")}
                  </h1>
                  <p className="auth-lead">{t("auth.reset.lead")}</p>
                </div>
                {props.error && (
                  <div id="auth-error" role="alert" className="auth-banner auth-banner--error">
                    <AlertIcon />
                    <span>{props.error}</span>
                  </div>
                )}
                <form
                  className="auth-form"
                  noValidate
                  onSubmit={(event) => handleSubmit(event, props.onSubmitResetRequest)}
                >
                  <div className="auth-field">
                    <label className="auth-label" htmlFor="auth-reset-email">
                      {t("auth.field.email")}
                    </label>
                    <input
                      id="auth-reset-email"
                      name="email"
                      type="email"
                      className="auth-input"
                      autoComplete="email"
                      inputMode="email"
                      placeholder={t("auth.field.emailPlaceholder")}
                      aria-invalid={isInvalid("email") || undefined}
                      aria-describedby={describedBy("email")}
                      value={props.email}
                      disabled={props.busy}
                      onChange={(event) => props.onEmailChange(event.target.value)}
                      required
                    />
                  </div>
                  <div className="auth-actions">
                    <button type="submit" className="auth-btn auth-btn--primary" disabled={props.busy}>
                      {props.busy ? t("auth.reset.submitting") : t("auth.reset.submit")}
                    </button>
                    <button
                      type="button"
                      className="auth-btn auth-btn--secondary"
                      disabled={props.busy}
                      onClick={props.onBackToSignIn}
                    >
                      {t("auth.reset.back")}
                    </button>
                  </div>
                </form>
              </>
            )}

            {props.view === "reset-sent" && (
              <>
                <div className="auth-head">
                  <h1 ref={headingRef} tabIndex={-1} className="auth-title">
                    {t("auth.reset.sentTitle")}
                  </h1>
                </div>
                <div role="status" className="auth-banner auth-banner--success">
                  <CheckIcon />
                  <span>{t("auth.reset.sentBody", { email: props.activeEmail })}</span>
                </div>
                <div className="auth-actions">
                  <button
                    type="button"
                    className="auth-btn auth-btn--primary"
                    onClick={props.onBackToSignIn}
                  >
                    {t("auth.reset.back")}
                  </button>
                </div>
              </>
            )}

            {props.view === "reset-confirm" && (
              <>
                <div className="auth-head">
                  <h1 ref={headingRef} tabIndex={-1} className="auth-title">
                    {t("auth.resetConfirm.title")}
                  </h1>
                  <p className="auth-lead">{t("auth.resetConfirm.lead")}</p>
                </div>
                {props.error && (
                  <div id="auth-error" role="alert" className="auth-banner auth-banner--error">
                    <AlertIcon />
                    <span>{props.error}</span>
                  </div>
                )}
                <form
                  className="auth-form"
                  noValidate
                  onSubmit={(event) => handleSubmit(event, props.onSubmitResetConfirm)}
                >
                  <div className="auth-field">
                    <label className="auth-label" htmlFor="auth-new-password">
                      {t("auth.field.newPassword")}
                    </label>
                    <div className="auth-password-wrap">
                      <input
                        id="auth-new-password"
                        name="new-password"
                        type={showPassword ? "text" : "password"}
                        className="auth-input"
                        autoComplete="new-password"
                        aria-invalid={isInvalid("password") || undefined}
                        aria-describedby={describedBy("password", "auth-reset-password-hint")}
                        value={props.password}
                        disabled={props.busy}
                        onChange={(event) => props.onPasswordChange(event.target.value)}
                        required
                      />
                      <button
                        type="button"
                        className="auth-password-toggle"
                        aria-label={
                          showPassword ? t("auth.field.hidePassword") : t("auth.field.showPassword")
                        }
                        aria-pressed={showPassword}
                        disabled={props.busy}
                        onClick={() => setShowPassword((value) => !value)}
                      >
                        <EyeIcon open={showPassword} />
                      </button>
                    </div>
                    <p id="auth-reset-password-hint" className="auth-hint">
                      {t("auth.field.passwordHint")}
                    </p>
                  </div>

                  <div className="auth-field">
                    <label className="auth-label" htmlFor="auth-confirm-password">
                      {t("auth.field.confirmPassword")}
                    </label>
                    <div className="auth-password-wrap">
                      <input
                        id="auth-confirm-password"
                        name="confirm-password"
                        type={showConfirm ? "text" : "password"}
                        className="auth-input"
                        autoComplete="new-password"
                        aria-invalid={isInvalid("confirmPassword") || undefined}
                        aria-describedby={describedBy("confirmPassword")}
                        value={props.confirmPassword}
                        disabled={props.busy}
                        onChange={(event) => props.onConfirmPasswordChange(event.target.value)}
                        required
                      />
                      <button
                        type="button"
                        className="auth-password-toggle"
                        aria-label={
                          showConfirm ? t("auth.field.hidePassword") : t("auth.field.showPassword")
                        }
                        aria-pressed={showConfirm}
                        disabled={props.busy}
                        onClick={() => setShowConfirm((value) => !value)}
                      >
                        <EyeIcon open={showConfirm} />
                      </button>
                    </div>
                  </div>

                  <div className="auth-actions">
                    <button type="submit" className="auth-btn auth-btn--primary" disabled={props.busy}>
                      {props.busy
                        ? t("auth.resetConfirm.submitting")
                        : t("auth.resetConfirm.submit")}
                    </button>
                    {props.resetTokenInvalid && (
                      <button
                        type="button"
                        className="auth-btn auth-btn--secondary"
                        disabled={props.busy}
                        onClick={props.onOpenResetRequest}
                      >
                        {t("auth.resetConfirm.requestNew")}
                      </button>
                    )}
                  </div>
                </form>
              </>
            )}

            {props.view === "reset-done" && (
              <>
                <div className="auth-head">
                  <h1 ref={headingRef} tabIndex={-1} className="auth-title">
                    {t("auth.resetConfirm.doneTitle")}
                  </h1>
                </div>
                <div role="status" className="auth-banner auth-banner--success">
                  <CheckIcon />
                  <span>{t("auth.resetConfirm.doneBody")}</span>
                </div>
                <div className="auth-actions">
                  <button
                    type="button"
                    className="auth-btn auth-btn--primary"
                    onClick={props.onBackToSignIn}
                  >
                    {t("auth.tab.signIn")}
                  </button>
                </div>
              </>
            )}

            {props.view === "accept-terms" && (
              <>
                <div className="auth-head">
                  <h1 ref={headingRef} tabIndex={-1} className="auth-title">
                    {t("auth.terms.title")}
                  </h1>
                  <p className="auth-lead">{t("auth.terms.lead", { email: props.activeEmail })}</p>
                </div>
                {props.error && (
                  <div id="auth-error" role="alert" className="auth-banner auth-banner--error">
                    <AlertIcon />
                    <span>{props.error}</span>
                  </div>
                )}
                <form
                  className="auth-form"
                  noValidate
                  onSubmit={(event) => handleSubmit(event, props.onSubmitGoogleTerms)}
                >
                  <TermsConsent
                    checked={props.termsAccepted}
                    onChange={props.onTermsChange}
                    disabled={props.busy}
                    invalid={isInvalid("terms")}
                    describedBy={describedBy("terms")}
                  />
                  <div className="auth-actions">
                    <button type="submit" className="auth-btn auth-btn--primary" disabled={props.busy}>
                      {props.busy ? t("auth.signUp.submitting") : t("auth.signUp.submit")}
                    </button>
                    <button
                      type="button"
                      className="auth-btn auth-btn--secondary"
                      disabled={props.busy}
                      onClick={props.onCancelFlow}
                    >
                      {t("auth.conflict.cancel")}
                    </button>
                  </div>
                </form>
              </>
            )}

            {props.view === "link-google-password" && (
              <>
                <div className="auth-head">
                  <h1 ref={headingRef} tabIndex={-1} className="auth-title">
                    {t("auth.linkGoogle.title")}
                  </h1>
                  <p className="auth-lead">
                    {t("auth.linkGoogle.lead", { email: props.activeEmail })}
                  </p>
                </div>
                {props.error && (
                  <div id="auth-error" role="alert" className="auth-banner auth-banner--error">
                    <AlertIcon />
                    <span>{props.error}</span>
                  </div>
                )}
                <form
                  className="auth-form"
                  noValidate
                  onSubmit={(event) => handleSubmit(event, props.onSubmitGoogleLinkPassword)}
                >
                  <div className="auth-field">
                    <label className="auth-label" htmlFor="auth-link-password">
                      {t("auth.field.password")}
                    </label>
                    <div className="auth-password-wrap">
                      <input
                        id="auth-link-password"
                        name="password"
                        type={showPassword ? "text" : "password"}
                        className="auth-input"
                        autoComplete="current-password"
                        aria-invalid={isInvalid("password") || undefined}
                        aria-describedby={describedBy("password")}
                        value={props.password}
                        disabled={props.busy}
                        onChange={(event) => props.onPasswordChange(event.target.value)}
                        required
                      />
                      <button
                        type="button"
                        className="auth-password-toggle"
                        aria-label={
                          showPassword ? t("auth.field.hidePassword") : t("auth.field.showPassword")
                        }
                        aria-pressed={showPassword}
                        disabled={props.busy}
                        onClick={() => setShowPassword((value) => !value)}
                      >
                        <EyeIcon open={showPassword} />
                      </button>
                    </div>
                  </div>
                  <div className="auth-actions">
                    <button type="submit" className="auth-btn auth-btn--primary" disabled={props.busy}>
                      {props.busy ? t("auth.linkGoogle.submitting") : t("auth.linkGoogle.submit")}
                    </button>
                    <button
                      type="button"
                      className="auth-btn auth-btn--secondary"
                      disabled={props.busy}
                      onClick={props.onCancelFlow}
                    >
                      {t("auth.conflict.cancel")}
                    </button>
                  </div>
                </form>
              </>
            )}

            {props.view === "conflict" && (
              <>
                <div className="auth-head">
                  <h1 ref={headingRef} tabIndex={-1} className="auth-title">
                    {t("auth.conflict.title")}
                  </h1>
                  <p className="auth-lead">
                    {t("auth.conflict.lead", { email: props.activeEmail })}
                  </p>
                </div>
                {props.error && (
                  <div role="alert" className="auth-banner auth-banner--error">
                    <AlertIcon />
                    <span>{props.error}</span>
                  </div>
                )}
                <div className="auth-actions">
                  <button
                    type="button"
                    className="auth-btn auth-btn--primary"
                    disabled={props.busy}
                    onClick={() => props.onResolveConflict("use_account")}
                  >
                    {t("auth.conflict.useAccount", { email: props.activeEmail })}
                  </button>
                  <button
                    type="button"
                    className="auth-btn auth-btn--secondary"
                    disabled={props.busy}
                    onClick={() => props.onResolveConflict("link_current")}
                  >
                    {t("auth.conflict.linkCurrent", { email: props.activeEmail })}
                  </button>
                  <button
                    type="button"
                    className="auth-link-btn"
                    disabled={props.busy}
                    onClick={props.onCancelFlow}
                  >
                    {t("auth.conflict.cancel")}
                  </button>
                </div>
              </>
            )}
          </section>

          {(isAuthForm || props.view === "reset-request") && (
            <p className="auth-foot">
              {t("auth.footer.prompt")} <a href="/app">{t("auth.footer.openApp")}</a>
            </p>
          )}
        </div>
      </main>
    </div>
  );
}
