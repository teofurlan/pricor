import { useEffect, useState } from "react";
import type { WorkspaceApiClient } from "../../shared/api/client";
import type { WorkspaceAccount } from "../../shared/api/types";
import { tokenOf } from "../../shared/lib/workspaceLink";
import { AccountSettingsView, type AccountState } from "./AccountSettingsView";
import { DeleteWorkspace, type Deleted } from "./DeleteWorkspace";

interface Props {
  /** Null when the server keeps one database for everybody: only the preferences are left. */
  api: WorkspaceApiClient | null;
  /** Whether the shell knows yet who uses this browser: nobody is told they are signed out by mistake. */
  state: AccountState;
  /** Opens the workspace again; rejects when it still cannot. */
  onRetry(): Promise<void>;
  /** The link of the workspace on screen: the only one that can be deleted from here. */
  link: string | null;
  /** The account the shell knows; the server is asked again because another tab may have changed it. */
  account: WorkspaceAccount | null;
  onAccountChange(account: WorkspaceAccount | null): void;
  googleClientId: string | null;
  onDeleted(what: Deleted): void;
}

/** The account, the preferences and the data of whoever uses this browser. */
export function AccountSettings({ api, state, onRetry, link, account, onAccountChange, googleClientId, onDeleted }: Props) {
  const [unlinking, setUnlinking] = useState(false);
  const [unlinkFailed, setUnlinkFailed] = useState(false);
  const [askingDelete, setAskingDelete] = useState(false);
  const token = tokenOf(link);

  useEffect(() => {
    if (!api || state !== "ready") return;
    let active = true;
    api.currentWorkspace()
      .then((info) => { if (active && info && tokenOf(info.link) === token) onAccountChange(info.account ?? null); })
      .catch(() => {}); // the account the shell already had stays on screen
    return () => { active = false; };
  }, [api, state, token, onAccountChange]);

  async function unlinkGoogle() {
    setUnlinking(true);
    setUnlinkFailed(false);
    try {
      onAccountChange((await api!.unlinkGoogleAccount!()).account ?? null);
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
      unlinking={unlinking}
      unlinkFailed={unlinkFailed}
      onUnlinkGoogle={api?.unlinkGoogleAccount ? () => void unlinkGoogle() : undefined}
      onAskDelete={api?.deleteWorkspace ? () => setAskingDelete(true) : undefined}
      deleteQuestion={askingDelete && api ? (
        <DeleteWorkspace
          api={api}
          token={token}
          googleClientId={googleClientId}
          shownAccount={account}
          onClose={() => setAskingDelete(false)}
          onDeleted={onDeleted}
        />
      ) : null}
    />
  );
}
