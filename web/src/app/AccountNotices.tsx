import { useState, type RefObject } from "react";
import type { WorkspaceAccount } from "../shared/api/types";
import { useI18n } from "../shared/i18n";
import { Button } from "../shared/ui/atoms/Button";
import { TermsConsent } from "../shared/ui/molecules/TermsConsent";
import { WorkspacePanel } from "./WorkspacePanel";
import type { GoogleConflict } from "./useGoogleAccount";

/** The Google sign-in failures, shown under the stage's errors. */
export function AccountAlerts({ googleError, googlePasswordEmail }: { googleError: boolean; googlePasswordEmail: string | null }) {
  const { t } = useI18n();
  return (
    <>
      {googleError && <div role="alert" className="error">{t("workspace.google.error")}</div>}
      {googlePasswordEmail !== null && (
        <div role="alert" className="error">
          {t("workspace.google.passwordRequired", { email: googlePasswordEmail })}{" "}
          <a href="/ingresar">{t("landing.nav.signIn")}</a>
        </div>
      )}
    </>
  );
}

interface DialogsProps {
  busy: boolean;
  onUpload: boolean;
  switchPrompt: boolean;
  switchDialogRef: RefObject<HTMLDivElement | null>;
  onKeepWorkspace(): void;
  onSwitchWorkspace(): void;
  googleConflict: GoogleConflict | null;
  googleConflictDialogRef: RefObject<HTMLDivElement | null>;
  onResolveConflict(resolution: "use_account" | "link_current"): void;
  onCancelConflict(): void;
  googleTerms: GoogleConflict | null;
  googleTermsDialogRef: RefObject<HTMLDivElement | null>;
  onAcceptTerms(): void;
  onCancelTerms(): void;
  workspaceLink: string | null;
  workspaceAccount: WorkspaceAccount | null;
  googleClientId: string | null;
  onGoogleCredential(credential: string): void;
}

/** Asks a new Google account for the terms; mounted anew each time, so the box starts unticked. */
function GoogleTermsDialog({ busy, email, dialogRef, onAccept, onCancel }: {
  busy: boolean;
  email: string;
  dialogRef: RefObject<HTMLDivElement | null>;
  onAccept(): void;
  onCancel(): void;
}) {
  const { t } = useI18n();
  const [accepted, setAccepted] = useState(false);
  return (
    <div
      ref={dialogRef}
      tabIndex={-1}
      className="workspace-switch"
      role="alertdialog"
      aria-labelledby="workspace-google-terms-body"
      onKeyDown={(event) => { if (event.key === "Escape") onCancel(); }}
    >
      <p id="workspace-google-terms-body">{t("workspace.google.terms.body", { email })}</p>
      <TermsConsent checked={accepted} onChange={setAccepted} disabled={busy} />
      <div className="workspace-switch__actions">
        <Button variant="primary" disabled={busy || !accepted} onClick={onAccept}>{t("auth.signUp.submit")}</Button>
        <Button variant="quiet" disabled={busy} onClick={onCancel}>{t("workspace.google.conflict.cancel")}</Button>
      </div>
    </div>
  );
}

/** The dialogs about the workspace and the Google account, and the offer to sign in on the upload step. */
export function AccountDialogs(props: DialogsProps) {
  const { t } = useI18n();
  const { busy, googleConflict } = props;
  return (
    <>
      {props.switchPrompt && (
        <div
          ref={props.switchDialogRef}
          tabIndex={-1}
          className="workspace-switch"
          role="alertdialog"
          aria-labelledby="workspace-switch-body"
          onKeyDown={(event) => { if (event.key === "Escape") props.onKeepWorkspace(); }}
        >
          <p id="workspace-switch-body">{t("workspace.switch.body")}</p>
          <div className="workspace-switch__actions">
            <Button variant="primary" onClick={props.onSwitchWorkspace}>{t("workspace.switch.confirm")}</Button>
            <Button variant="quiet" onClick={props.onKeepWorkspace}>{t("workspace.switch.keep")}</Button>
          </div>
        </div>
      )}
      {googleConflict && (
        <div
          ref={props.googleConflictDialogRef}
          tabIndex={-1}
          className="workspace-switch"
          role="alertdialog"
          aria-labelledby="workspace-google-conflict-body"
          onKeyDown={(event) => { if (event.key === "Escape") props.onCancelConflict(); }}
        >
          <p id="workspace-google-conflict-body">
            {t("workspace.google.conflict.body", { email: googleConflict.email })}
          </p>
          <div className="workspace-switch__actions">
            <Button variant="primary" disabled={busy} onClick={() => props.onResolveConflict("use_account")}>
              {t("workspace.google.conflict.useAccount")}
            </Button>
            <Button variant="quiet" disabled={busy} onClick={() => props.onResolveConflict("link_current")}>
              {t("workspace.google.conflict.linkCurrent")}
            </Button>
            <Button variant="quiet" disabled={busy} onClick={props.onCancelConflict}>
              {t("workspace.google.conflict.cancel")}
            </Button>
          </div>
        </div>
      )}
      {props.googleTerms && (
        <GoogleTermsDialog
          busy={busy}
          email={props.googleTerms.email}
          dialogRef={props.googleTermsDialogRef}
          onAccept={props.onAcceptTerms}
          onCancel={props.onCancelTerms}
        />
      )}
      {props.onUpload && props.workspaceLink && !props.workspaceAccount && (
        <WorkspacePanel
          googleClientId={props.googleClientId}
          busy={busy}
          onGoogleCredential={props.onGoogleCredential}
        />
      )}
    </>
  );
}
