import { useCallback, useEffect, useState } from "react";
import type { WorkspaceApiClient } from "../../shared/api/client";
import type { WorkspaceAccount, WorkspaceInfo } from "../../shared/api/types";
import type { TextKey } from "../../shared/i18n";
import { tokenOf } from "../../shared/lib/workspaceLink";
import { AccountSettingsView, type AccountForm, type AccountState } from "./AccountSettingsView";
import { DeleteWorkspace, type Deleted } from "./DeleteWorkspace";
import { LinkGoogleForm } from "./LinkGoogleForm";
import { PasswordForm } from "./PasswordForm";

interface Props {
  /** Null when the server keeps one database for everybody: only the preferences are left. */
  api: WorkspaceApiClient | null;
  /** Whether the shell knows yet who uses this browser: nobody is told they are signed out by mistake. */
  state: AccountState;
  /** Opens the workspace again; rejects when it still cannot. */
  onRetry(): Promise<void>;
  /** The link of the workspace on screen; its token goes with every change. */
  link: string | null;
  /** The account the shell knows; the server is asked again because another tab may have changed it. */
  account: WorkspaceAccount | null;
  onAccountChange(account: WorkspaceAccount | null): void;
  /** A new password moved the work to another link. */
  onLinkChange(link: string): void;
  googleClientId: string | null;
  /** Whether the preferences follow the account, and whether the last change could not be saved there. */
  keepsPreferences: boolean;
  preferencesFailed: boolean;
  onDeleted(what: Deleted): void;
}

/** The account, the preferences and the data of whoever uses this browser. */
export function AccountSettings({
  api, state, onRetry, link, account, onAccountChange, onLinkChange, googleClientId, keepsPreferences, preferencesFailed, onDeleted,
}: Props) {
  const [form, setForm] = useState<AccountForm | null>(null);
  const [done, setDone] = useState<TextKey | null>(null);
  const [unlinking, setUnlinking] = useState(false);
  const [unlinkFailed, setUnlinkFailed] = useState(false);
  const token = tokenOf(link);

  useEffect(() => {
    if (!api || state !== "ready") return;
    let active = true;
    api.currentWorkspace()
      .then((info) => { if (active && info && tokenOf(info.link) === token) onAccountChange(info.account ?? null); })
      .catch(() => {}); // the account the shell already had stays on screen
    return () => { active = false; };
  }, [api, state, token, onAccountChange]);

  const open = useCallback((next: AccountForm) => {
    setDone(null);
    setUnlinkFailed(false);
    setForm((now) => (now === next ? null : next));
  }, []);
  const close = useCallback(() => setForm(null), []);

  function finish(info: WorkspaceInfo, message: TextKey) {
    setForm(null);
    setDone(message);
    onLinkChange(info.link);
    onAccountChange(info.account ?? null);
  }

  async function unlinkGoogle() {
    setForm(null);
    setDone(null);
    setUnlinking(true);
    setUnlinkFailed(false);
    try {
      onAccountChange((await api!.unlinkGoogleAccount!()).account ?? null);
      setDone("settings.google.unlinkDone");
    } catch {
      setUnlinkFailed(true);
    } finally {
      setUnlinking(false);
    }
  }

  return (
    <AccountSettingsView
      hosted={api !== null}
      state={state}
      // A failure leaves the same message on screen.
      onRetry={() => { onRetry().catch(() => {}); }}
      account={account}
      form={form}
      onOpenForm={open}
      done={done}
      canSetPassword={api?.setPassword !== undefined}
      canLinkGoogle={api?.linkGoogle !== undefined && googleClientId !== null}
      unlinking={unlinking}
      unlinkFailed={unlinkFailed}
      onUnlinkGoogle={api?.unlinkGoogleAccount ? () => void unlinkGoogle() : undefined}
      keepsPreferences={keepsPreferences && account !== null}
      preferencesFailed={preferencesFailed}
      canDelete={api?.deleteWorkspace !== undefined}
      passwordForm={api && account && (
        <PasswordForm api={api} token={token} account={account} googleClientId={googleClientId} onClose={close} onDone={finish} />
      )}
      googleForm={api && account && googleClientId && (
        <LinkGoogleForm api={api} token={token} account={account} googleClientId={googleClientId} onClose={close} onDone={finish} />
      )}
      deleteForm={api && (
        <DeleteWorkspace api={api} token={token} googleClientId={googleClientId} shownAccount={account} onClose={close} onDeleted={onDeleted} />
      )}
    />
  );
}
