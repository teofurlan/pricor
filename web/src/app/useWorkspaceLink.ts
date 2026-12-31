import { useCallback, useEffect, useRef, useState, type MutableRefObject } from "react";
import type { ApiClient, WorkspaceApiClient } from "../shared/api/client";
import { useServerConfig } from "../shared/api/serverConfig";
import type { WorkspaceAccount } from "../shared/api/types";
import { rememberSignedIn, wasSignedIn } from "./signInNudge";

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
  // Set while the last GET /workspace failed: there may be no cookie, so a data call has to ask again first.
  const workspaceFailedRef = useRef(false);
  const openingRef = useRef<Promise<void> | null>(null);
  // The link a retry opened on a page that had none: the same visit, so nothing on screen starts over.
  const reopenedLinkRef = useRef<string | null>(null);
  /** GET /workspace, one request at a time: two without a cookie would create two workspaces. */
  const openWorkspace = useCallback((client: WorkspaceApiClient) => {
    openingRef.current ??= client.workspace()
      .then((result) => {
        if (workspaceFailedRef.current && workspaceLinkRef.current === null) reopenedLinkRef.current = result.link;
        workspaceFailedRef.current = false;
        setWorkspaceLink(result.link);
        setWorkspaceAccount(result.account ?? null);
      })
      .catch((failure: unknown) => {
        workspaceFailedRef.current = true;
        throw failure;
      })
      .finally(() => { openingRef.current = null; });
    return openingRef.current;
  }, []);
  // Any data request asks for a workspace that failed to open again, so no screen stays refused.
  useEffect(() => {
    workspaceApi?.setRequestGate?.(() => (workspaceFailedRef.current ? openWorkspace(workspaceApi) : undefined));
  }, [workspaceApi, openWorkspace]);
  const continueWithWorkspace = useCallback(() => {
    if (!workspaceApi) {
      setWorkspaceSettled(true);
      return;
    }
    openWorkspace(workspaceApi)
      .catch(() => {})
      .finally(() => setWorkspaceSettled(true));
  }, [workspaceApi, openWorkspace]);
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
  // The switch question is only asked in a browser that already has a workspace, so nothing waits for its answer.
  const canSend = dataReady || switchPrompt;
  const canSendRef = useRef(canSend);
  canSendRef.current = canSend;
  const waitingRef = useRef<Array<() => void>>([]);
  useEffect(() => {
    if (canSend) waitingRef.current.splice(0).forEach((resume) => resume());
  }, [canSend]);
  /**
   * Resolves once a request that needs the workspace cookie can be sent. If the workspace could not be
   * opened it asks once more, and rejects with that failure instead of letting the request be refused.
   */
  const whenWorkspaceReady = useCallback(async () => {
    if (!canSendRef.current) await new Promise<void>((resume) => { waitingRef.current.push(resume); });
    if (workspaceFailedRef.current && workspaceApi) await openWorkspace(workspaceApi);
  }, [workspaceApi, openWorkspace]);
  const anonymousHosted = workspaceOn && dataReady && workspaceLink !== null && workspaceAccount === null;
  // The strip is only known to be needed once the workspace opens; its space is held until then, so nothing jumps.
  const [signedInBefore] = useState(wasSignedIn);
  const mayBeAnonymous = !dataReady && !signedInBefore;
  useEffect(() => {
    if (dataReady && workspaceLink !== null) rememberSignedIn(workspaceAccount !== null);
  }, [dataReady, workspaceLink, workspaceAccount]);
  const sameVisit = workspaceLink === null || workspaceLink === reopenedLinkRef.current;
  const workspaceIdentityKey = `${sameVisit ? "local" : workspaceLink}:${workspaceEpoch}`;
  const workspaceIdentityKeyRef = useRef(workspaceIdentityKey);
  workspaceIdentityKeyRef.current = workspaceIdentityKey;
  return {
    workspaceApi, workspaceOn, googleClientId: config?.google_client_id ?? null,
    workspaceLink, setWorkspaceLink, workspaceLinkRef, workspaceAccount, setWorkspaceAccount, setWorkspaceEpoch,
    switchPrompt, setSwitchPrompt, continueWithWorkspace, claimThenContinue,
    dataReady, whenWorkspaceReady, anonymousHosted, mayBeAnonymous, workspaceIdentityKey, workspaceIdentityKeyRef,
  };
}
