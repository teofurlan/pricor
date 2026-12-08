import { useCallback, useEffect, useRef, useState, type MutableRefObject } from "react";
import type { ApiClient, WorkspaceApiClient } from "../shared/api/client";
import { useServerConfig } from "../shared/api/serverConfig";
import type { WorkspaceAccount } from "../shared/api/types";

// React renders a mounting component twice in development; the second pass must still see the token.
let pendingLinkToken: string | null = null;

function takeLinkToken(): string | null {
  if (typeof window === "undefined") return null;
  const match = /^#w=([A-Za-z0-9_-]{43})$/.exec(window.location.hash);
  if (match) {
    pendingLinkToken = match[1];
    window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
  }
  return pendingLinkToken;
}

/** The workspace cookie and its personal link: claimed from `/app#w=<token>` when there is one, then kept in step with the account. */
export function useWorkspaceLink({ api, citationJumpRef }: { api: ApiClient; citationJumpRef: MutableRefObject<number> }) {
  const { config, loaded } = useServerConfig();
  // In workspace mode the cookie from GET /workspace must exist before any other data call.
  const workspaceApi = typeof (api as Partial<WorkspaceApiClient>).workspace === "function" ? (api as ApiClient & WorkspaceApiClient) : null;
  const workspaceOn = config?.workspaces === true;
  const [workspaceLink, setWorkspaceLink] = useState<string | null>(null);
  const workspaceLinkRef = useRef<string | null>(null);
  workspaceLinkRef.current = workspaceLink;
  const [workspaceAccount, setWorkspaceAccount] = useState<WorkspaceAccount | null>(null);
  const [workspaceSettled, setWorkspaceSettled] = useState(false);
  const [workspaceEpoch, setWorkspaceEpoch] = useState(0);
  const workspaceRequested = useRef(false);
  // The token of a personal link (`/app#w=<token>`), read once and removed from the URL at once.
  const [linkToken] = useState(takeLinkToken);
  useEffect(() => { pendingLinkToken = null; }, []);
  const [switchPrompt, setSwitchPrompt] = useState(false);
  const continueWithWorkspace = useCallback(() => {
    if (!workspaceApi) {
      setWorkspaceSettled(true);
      return;
    }
    workspaceApi.workspace()
      .then((result) => {
        setWorkspaceLink(result.link);
        setWorkspaceAccount(result.account ?? null);
      })
      .catch(() => {})
      .finally(() => setWorkspaceSettled(true));
  }, [workspaceApi]);
  const claimThenContinue = useCallback(async () => {
    const token = linkToken;
    if (token && workspaceApi) {
      try {
        const claimed = await workspaceApi.claimWorkspace(token);
        citationJumpRef.current += 1;
        setWorkspaceLink(claimed.link);
        setWorkspaceAccount(claimed.account ?? null);
      } catch {
        // A refused link leaves the cookie untouched; the normal flow below still gives a workspace.
      }
    }
    continueWithWorkspace();
  }, [workspaceApi, continueWithWorkspace, linkToken]);
  useEffect(() => {
    if (!workspaceOn || workspaceRequested.current) return;
    workspaceRequested.current = true;
    const token = linkToken;
    if (!token || !workspaceApi) {
      continueWithWorkspace();
      return;
    }
    workspaceApi.currentWorkspace()
      .then((current) => {
        if (current === null || current.link.endsWith(`#w=${token}`)) return claimThenContinue();
        setSwitchPrompt(true);
      })
      .catch(() => claimThenContinue());
  }, [workspaceOn, workspaceApi, linkToken, continueWithWorkspace, claimThenContinue]);
  const dataReady = loaded && (!workspaceOn || workspaceSettled);
  const anonymousHosted = workspaceOn && dataReady && workspaceLink !== null && workspaceAccount === null;
  const workspaceIdentityKey = `${workspaceLink ?? "local"}:${workspaceEpoch}`;
  const workspaceIdentityKeyRef = useRef(workspaceIdentityKey);
  workspaceIdentityKeyRef.current = workspaceIdentityKey;
  return {
    workspaceApi, workspaceOn, googleClientId: config?.google_client_id ?? null,
    workspaceLink, setWorkspaceLink, workspaceLinkRef, workspaceAccount, setWorkspaceAccount, setWorkspaceEpoch,
    switchPrompt, setSwitchPrompt, continueWithWorkspace, claimThenContinue,
    dataReady, anonymousHosted, workspaceIdentityKey, workspaceIdentityKeyRef,
  };
}
