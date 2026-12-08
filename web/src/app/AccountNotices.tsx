import type { RefObject } from "react";
import type { WorkspaceAccount } from "../shared/api/types";
import { useI18n } from "../shared/i18n";
import { Button } from "../shared/ui/atoms/Button";
import { WorkspacePanel } from "../components/organisms/WorkspacePanel";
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
  workspaceLink: string | null;
  workspaceAccount: WorkspaceAccount | null;
  googleClientId: string | null;
  onGoogleCredential(credential: string): void;
  onUnlinkGoogle(): void;
}

/** The dialogs about the workspace and the Google account, and the workspace panel on the upload step. */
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
      {props.onUpload && props.workspaceLink && (
        <WorkspacePanel
          link={props.workspaceLink}
          account={props.workspaceAccount}
          googleClientId={props.googleClientId}
          busy={busy}
          onGoogleCredential={props.onGoogleCredential}
          onUnlinkGoogle={props.onUnlinkGoogle}
        />
      )}
    </>
  );
}
