import type { Dispatch, MutableRefObject, ReactNode, SetStateAction } from "react";
import type { ApiClient, MemoryApiClient, SampleApiClient, StandardColumnsApiClient, StoreUpdateApiClient, SupplierMarkupApiClient, SuppliersApiClient } from "../../shared/api/client";
import type { FunnelEvent, Memory } from "../../shared/api/types";
import type { ShellView } from "../../shared/ui/organisms/Sidebar";

/** What the app shell lends to the import flow: its own state and refs, and the callbacks the flow must call back. */
export interface ImportShellPort {
  dataReady: boolean;
  /** Awaited before any request that starts an import: on a first visit the workspace cookie may not exist yet. */
  whenWorkspaceReady(): Promise<void>;
  workspaceLink: string | null;
  workspaceIdentityKeyRef: MutableRefObject<string>;
  view: ShellView;
  setView: Dispatch<SetStateAction<ShellView>>;
  expectsHandoff: boolean;
  track(event: FunnelEvent): void;
  /** Bumped whenever the screen changes under an assistant citation that is still being followed. */
  citationJumpRef: MutableRefObject<number>;
  /** Ctrl+Enter must not act while the shell shows something that owns the keyboard. */
  suspendShortcuts: boolean;
  exportNudge: {
    scopeRef: MutableRefObject<number>;
    showSignIn: boolean;
    hide(): void;
    trigger(expectedScope?: number): void;
    dismiss(): void;
  };
  account: {
    conflict: unknown;
    conflictRef: MutableRefObject<unknown>;
    /** Clears the sign-in notices that belong to the import being left. */
    resetNotices(): void;
  };
  apis: {
    memory: (ApiClient & MemoryApiClient) | null;
    sample: (ApiClient & SampleApiClient) | null;
    suppliers: (ApiClient & SuppliersApiClient) | null;
    standardColumns: (ApiClient & StandardColumnsApiClient) | null;
    supplierMarkup: (ApiClient & SupplierMarkupApiClient) | null;
    storeUpdate: (ApiClient & StoreUpdateApiClient) | null;
  };
  memories: Memory[];
  setMemories: Dispatch<SetStateAction<Memory[]>>;
  suppliersRefreshVersion?: number;
  drawers: {
    assistantOpen: boolean;
    onAssistantOpenChange(next: boolean): void;
    /** Undefined when the API has no general assistant. */
    openGeneralAssistant: (() => void) | undefined;
    setAssistantOpen: Dispatch<SetStateAction<boolean>>;
    setMemoryOpen: Dispatch<SetStateAction<boolean>>;
    setGlobalAssistantOpen: Dispatch<SetStateAction<boolean>>;
    setHighlightedMemoryId: Dispatch<SetStateAction<string | null>>;
  };
  /** Both undefined when the API has no output format. */
  format: {
    summary: string | undefined;
    open: (() => void) | undefined;
    /** The store-wide markup while a column of the file carries the selling price; null otherwise. */
    pricedMarkup: string | null;
  };
}

/** Where the shell's own elements sit inside the stage, so the DOM order stays what the user always saw. */
export interface ImportFlowSlots {
  /** After the error banner and the hand-off retry. */
  afterErrors?: ReactNode;
  /** Right before the upload step. */
  beforeUpload?: ReactNode;
}
