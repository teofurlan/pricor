import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import type { ComparisonApiClient } from "../../shared/api/client";
import { useServerConfig } from "../../shared/api/serverConfig";
import type { AssistantCitation, AssistantScreen, MatchProposal, SavedComparedProduct } from "../../shared/api/types";
import { useI18n, type TextKey } from "../../shared/i18n";
import { Button } from "../../shared/ui/atoms/Button";
import { TapeLoader } from "../../shared/ui/atoms/TapeLoader";
import { ChatMessageText } from "../../shared/ui/molecules/ChatMessageText";
import { ProposalCard } from "../comparison";
import { AssistantCitations } from "./AssistantCitations";

export interface AssistantMessage {
  role: "user" | "model";
  text: string;
  citations?: AssistantCitation[];
  proposal?: MatchProposal | null;
  /** What the user confirmed from `proposal`. */
  saved?: SavedComparedProduct;
}

interface Props {
  screen: AssistantScreen;
  supplierName?: string | null;
  fileName?: string | null;
  turns: AssistantMessage[];
  pending: boolean;
  unavailable: boolean;
  error: string | null;
  onAsk(message: string): void;
  onClear(): void;
  onRetryUnavailable(): void;
  canOpenCitation?(citation: AssistantCitation): boolean;
  onOpenCitation?(citation: AssistantCitation): void;
  comparisonApi?: ComparisonApiClient | null;
  onCompared?(proposal: MatchProposal, saved: SavedComparedProduct): void;
  onOpenCompared?(product: SavedComparedProduct): void;
}

const CONTEXT_KEYS: Record<AssistantScreen, TextKey> = {
  home: "assistant.context.home",
  upload: "assistant.context.upload",
  header: "assistant.context.header",
  roles: "assistant.context.roles",
  questions: "assistant.context.questions",
  fx: "assistant.context.fx",
  preview: "assistant.context.preview",
  approved: "assistant.context.approved",
  memory: "assistant.context.memory",
  suppliers: "assistant.context.suppliers",
  comparison: "assistant.context.comparison",
  output_format: "assistant.context.output_format",
  settings: "assistant.context.settings",
  other: "assistant.context.other",
};

function starterPrompts(screen: AssistantScreen): TextKey[] {
  if (screen === "preview" || screen === "approved") {
    return ["assistant.prompt.preview.1", "assistant.prompt.preview.2"];
  }
  if (screen === "header" || screen === "roles" || screen === "questions" || screen === "fx") {
    return ["assistant.prompt.step.1", "assistant.prompt.step.2"];
  }
  return ["assistant.prompt.home.1", "assistant.prompt.home.2"];
}

/**
 * Presentational in-app assistant panel.
 * The assistant is strictly read-only: this renders grounded replies, clickable sources, and a clean
 * unavailable notice when no language model can respond. Rows to compare are saved by the user's own key.
 */
export function AssistantPanel({
  screen,
  supplierName = null,
  fileName = null,
  turns,
  pending,
  unavailable,
  error,
  onAsk,
  onClear,
  onRetryUnavailable,
  canOpenCitation,
  onOpenCitation,
  comparisonApi = null,
  onCompared,
  onOpenCompared,
}: Props) {
  const { t } = useI18n();
  const { hosted } = useServerConfig();
  const [message, setMessage] = useState("");
  const messagesRef = useRef<HTMLDivElement>(null);
  const lastTurnRef = useRef<HTMLLIElement>(null);
  const fieldId = useId();
  const trimmed = message.trim();

  useEffect(() => {
    const box = messagesRef.current;
    if (!box) return;
    // An answer with a card is longer than the panel: it is read from its first line.
    const last = turns.at(-1)?.proposal && !pending && !error ? lastTurnRef.current : null;
    if (last) box.scrollTop += last.getBoundingClientRect().top - box.getBoundingClientRect().top;
    else box.scrollTop = box.scrollHeight;
    // Only when the thread grows: a pair that is saved changes a turn, and must not move the reader.
  }, [turns.length, pending, error, unavailable]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (trimmed === "" || pending) return;
    onAsk(trimmed);
    setMessage("");
  }

  function sendOnEnter(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
    event.preventDefault();
    event.currentTarget.form?.requestSubmit();
  }

  const contextParts = [t(CONTEXT_KEYS[screen]), supplierName, fileName].filter(
    (part): part is string => Boolean(part && part.trim()),
  );
  const prompts = starterPrompts(screen);

  return (
    <section className="assistant-panel assistant-panel--global" aria-labelledby="global-assistant-title">
      <header className="assistant-panel__header">
        <div className="assistant-panel__title-row">
          <h2 id="global-assistant-title" className="subtitle">{t("assistant.title")}</h2>
          {turns.length > 0 && (
            <Button variant="link" className="assistant-panel__clear" disabled={pending} onClick={onClear}>
              {t("assistant.clear")}
            </Button>
          )}
        </div>
        {/* Once there is a conversation, its room is for the answers. */}
        {turns.length === 0 && <p className="assistant-panel__lede">{t("assistant.lede")}</p>}
        <p className="assistant-panel__context">{contextParts.join(" · ")}</p>
      </header>

      {unavailable ? (
        <div className="assistant-unavailable" role="alert">
          <p className="assistant-unavailable__title">{t("assistant.unavailable.title")}</p>
          <p className="assistant-unavailable__body">{t("assistant.unavailable.body")}</p>
          <Button variant="quiet" onClick={onRetryUnavailable}>
            {t("assistant.unavailable.retry")}
          </Button>
        </div>
      ) : (
        <div className="ask">
          <div className="ask__messages" ref={messagesRef}>
            {turns.length === 0 && !pending && (
              <div className="assistant-starters">
                {prompts.map((key) => {
                  const text = t(key);
                  return (
                    <button
                      key={key}
                      type="button"
                      className="assistant-starter"
                      onClick={() => onAsk(text)}
                    >
                      {text}
                    </button>
                  );
                })}
              </div>
            )}
            {turns.length > 0 && (
              <ol className="ask__thread">
                {turns.map((turn, index) => (
                  <li
                    key={index}
                    ref={index === turns.length - 1 ? lastTurnRef : undefined}
                    className={`ask__turn ask__turn--${turn.role}`}
                  >
                    <span className="ask__speaker">
                      {turn.role === "user" ? t("ask.you") : t("ask.assistant")}
                    </span>
                    {turn.role === "model" ? (
                      <>
                        <ChatMessageText text={turn.text} />
                        {turn.citations && turn.citations.length > 0 && (
                          <AssistantCitations
                            citations={turn.citations}
                            canOpen={canOpenCitation}
                            onOpen={onOpenCitation}
                          />
                        )}
                        {turn.proposal && comparisonApi && (
                          <ProposalCard
                            api={comparisonApi}
                            proposal={turn.proposal}
                            saved={turn.saved ?? null}
                            onSaved={(product) => turn.proposal && onCompared?.(turn.proposal, product)}
                            onOpen={onOpenCompared}
                          />
                        )}
                      </>
                    ) : (
                      <p className="ask__text">{turn.text}</p>
                    )}
                  </li>
                ))}
              </ol>
            )}
            {pending && (
              <div className="ask__status" role="status">
                <TapeLoader size="small" text={t(hosted ? "assistant.waiting.hosted" : "assistant.waiting")} />
              </div>
            )}
            {error && <p className="ask__error" role="alert">{error}</p>}
          </div>
          <form className="ask__form" onSubmit={submit}>
            <label htmlFor={fieldId} className="ask__label">{t("assistant.label")}</label>
            <div className="ask__row ask__row--grow">
              {/* The wrapper mirrors the text, so the field takes its height without measuring it. */}
              <div className="ask__grow" data-value={message}>
                <textarea
                  id={fieldId}
                  rows={1}
                  value={message}
                  maxLength={500}
                  placeholder={t("assistant.placeholder")}
                  onChange={(event) => setMessage(event.target.value)}
                  onKeyDown={sendOnEnter}
                />
              </div>
              <Button type="submit" variant="primary" disabled={trimmed === ""} loading={pending}>
                {t("assistant.send")}
              </Button>
            </div>
          </form>
        </div>
      )}
    </section>
  );
}
