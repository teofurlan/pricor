import { useEffect, useState } from "react";
import type { WorkspaceApiClient } from "../../shared/api/client";
import type { WorkspaceAccount } from "../../shared/api/types";
import { AccountSettingsView } from "./AccountSettingsView";

interface Props {
  /** Null when the server keeps one database for everybody: only the preferences are left. */
  api: WorkspaceApiClient | null;
  /** The account the shell knows; the server is asked again because another tab may have changed it. */
  account: WorkspaceAccount | null;
  onAccountChange(account: WorkspaceAccount | null): void;
}

/** The account, the preferences and the data of whoever uses this browser. */
export function AccountSettings({ api, account, onAccountChange }: Props) {
  const [unlinking, setUnlinking] = useState(false);
  const [unlinkFailed, setUnlinkFailed] = useState(false);

  useEffect(() => {
    if (!api) return;
    let active = true;
    api.currentWorkspace()
      .then((info) => { if (active && info) onAccountChange(info.account ?? null); })
      .catch(() => {}); // the account the shell already had stays on screen
    return () => { active = false; };
  }, [api, onAccountChange]);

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
      account={account}
      unlinking={unlinking}
      unlinkFailed={unlinkFailed}
      onUnlinkGoogle={api?.unlinkGoogleAccount ? () => void unlinkGoogle() : undefined}
    />
  );
}
