import { useCallback, useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";
import type { ApiClient, OutputFormatApiClient, WorkspaceApiClient } from "../shared/api/client";
import type { GoogleResolution, OutputFormat, WorkspaceAccount } from "../shared/api/types";
import type { ImportFlowController } from "../features/import";

export interface GoogleConflict {
  credential: string;
  email: string;
}

/** What the Google sign-in left to tell the user; kept apart from the handlers because the import flow resets it. */
export function useGoogleNotices() {
  const [googleConflict, setGoogleConflict] = useState<GoogleConflict | null>(null);
  const googleConflictRef = useRef(googleConflict);
  const updateGoogleConflict = useCallback((next: GoogleConflict | null) => {
    googleConflictRef.current = next;
    setGoogleConflict(next);
  }, []);
  const [googlePasswordEmail, setGooglePasswordEmail] = useState<string | null>(null);
  const [googleError, setGoogleError] = useState(false);
  return { googleConflict, googleConflictRef, updateGoogleConflict, googlePasswordEmail, setGooglePasswordEmail, googleError, setGoogleError };
}

type Notices = ReturnType<typeof useGoogleNotices>;

interface Args {
  workspaceApi: (ApiClient & WorkspaceApiClient) | null;
  formatApi: (ApiClient & OutputFormatApiClient) | null;
  flow: ImportFlowController;
  notices: Notices;
  citationJumpRef: { current: number };
  workspaceLinkRef: { current: string | null };
  setWorkspaceLink: Dispatch<SetStateAction<string | null>>;
  setWorkspaceAccount: Dispatch<SetStateAction<WorkspaceAccount | null>>;
  setWorkspaceEpoch: Dispatch<SetStateAction<number>>;
  setGlobalAssistantOpen: Dispatch<SetStateAction<boolean>>;
  setSavedFormat: Dispatch<SetStateAction<OutputFormat | null>>;
}

/** Signing in with, or unlinking, a Google account; a switch of account starts the import flow over. */
export function useGoogleAccount({
  workspaceApi, formatApi, flow, notices, citationJumpRef, workspaceLinkRef,
  setWorkspaceLink, setWorkspaceAccount, setWorkspaceEpoch, setGlobalAssistantOpen, setSavedFormat,
}: Args) {
  const { updateGoogleConflict, setGoogleError, setGooglePasswordEmail } = notices;

  async function handleGoogleCredential(credential: string, resolution: GoogleResolution = "auto") {
    if (!workspaceApi?.googleSignIn) return;
    flow.busyCountRef.current += 1;
    flow.setBusy(true);
    flow.setError(null);
    setGoogleError(false);
    setGooglePasswordEmail(null);
    try {
      const reply = await workspaceApi.googleSignIn(credential, resolution);
      if (reply.status === "password_required") {
        updateGoogleConflict(null);
        setGooglePasswordEmail(reply.account?.email ?? "");
        return;
      }
      if (reply.status === "conflict") {
        updateGoogleConflict({ credential, email: reply.account?.email ?? "" });
        return;
      }
      updateGoogleConflict(null);
      const workspaceChanged = Boolean(reply.link && reply.link !== workspaceLinkRef.current);
      if (workspaceChanged) {
        citationJumpRef.current += 1;
        setGlobalAssistantOpen(false);
      }
      if (reply.link) setWorkspaceLink(reply.link);
      setWorkspaceAccount(reply.account ?? null);
      if (reply.status === "switched") {
        setGlobalAssistantOpen(false);
        setWorkspaceEpoch((value) => value + 1);
        flow.performResetToUpload();
        formatApi?.getOutputFormat().then(setSavedFormat).catch(() => undefined);
      }
    } catch {
      setGoogleError(true);
    } finally {
      flow.busyCountRef.current = Math.max(0, flow.busyCountRef.current - 1);
      if (flow.busyCountRef.current === 0) flow.setBusy(false);
    }
  }

  async function handleUnlinkGoogle() {
    if (!workspaceApi?.unlinkGoogleAccount) return;
    setGoogleError(false);
    await flow.run(async () => {
      const res = await workspaceApi.unlinkGoogleAccount!();
      citationJumpRef.current += 1;
      setWorkspaceLink(res.link);
      setWorkspaceAccount(res.account ?? null);
    });
  }

  return { handleGoogleCredential, handleUnlinkGoogle };
}

/** Moves focus into the workspace-switch and Google-conflict dialogs when they open. */
export function useAccountDialogFocus(switchPrompt: boolean, googleConflict: GoogleConflict | null) {
  const switchDialogRef = useRef<HTMLDivElement>(null);
  const googleConflictDialogRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (switchPrompt) switchDialogRef.current?.focus();
  }, [switchPrompt]);
  useEffect(() => {
    if (googleConflict) googleConflictDialogRef.current?.focus();
  }, [googleConflict]);
  return { switchDialogRef, googleConflictDialogRef };
}
