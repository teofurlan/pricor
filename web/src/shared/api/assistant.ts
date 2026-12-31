import type { ComparisonRateChoice, MatchProposal } from "./types";

export type AssistantLanguage = "en" | "es";

export interface AssistantHistoryTurn {
  role: "user" | "model";
  text: string;
}

export type AssistantScreen =
  | "home"
  | "upload"
  | "header"
  | "roles"
  | "questions"
  | "fx"
  | "preview"
  | "approved"
  | "memory"
  | "suppliers"
  | "comparison"
  | "output_format"
  | "settings"
  | "other";

export type AssistantCitationKind =
  | "screen_guide"
  | "session_row"
  | "price_record"
  | "comparison"
  | "plan"
  | "memory";

export type AssistantRowStatus = "accepted" | "rejected" | "ignored" | "raw";

export interface AssistantCitation {
  id: string;
  kind: AssistantCitationKind;
  label: string;
  detail: string;
  supplier_name: string | null;
  session_id: string | null;
  file_name: string | null;
  sheet_name: string | null;
  row_number: number | null;
  row_status?: AssistantRowStatus | null;
  supplier_code: string | null;
  plan_version: number | null;
  memory_id: string | null;
}

export interface AskAssistantInput {
  message: string;
  screen: AssistantScreen;
  language: AssistantLanguage;
  session_id?: string | null;
  supplier_name?: string | null;
  history?: AssistantHistoryTurn[];
  /** The rate chosen in the comparison, so the answer agrees with the table on screen. */
  comparison_rate?: ComparisonRateChoice;
}

export interface AssistantReply {
  reply: string;
  citations: AssistantCitation[];
  /** Rows to start a comparison from. Only the user's confirmation saves one. */
  proposal?: MatchProposal | null;
}

/** Read-only in-app assistant (`POST /assistant/ask`). */
export interface AssistantApiClient {
  askAssistant(input: AskAssistantInput): Promise<AssistantReply>;
}

export type JsonRequestCaller = <T>(path: string, init?: RequestInit) => Promise<T>;

export function createAskAssistant(call: JsonRequestCaller): AssistantApiClient["askAssistant"] {
  return ({ message, screen, language, session_id = null, supplier_name = null, history = [], comparison_rate }) =>
    call<AssistantReply>("/assistant/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, screen, language, session_id, supplier_name, history, comparison_rate }),
    });
}
