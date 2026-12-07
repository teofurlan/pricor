import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { useServerConfig } from "../../shared/api/serverConfig";
import type { AskTurn } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { Button } from "../../shared/ui/atoms/Button";
import { ChatMessageText } from "../../components/molecules/ChatMessageText";

interface Props {
  thread: AskTurn[];
  pending: boolean;
  error: string | null;
  onAsk(message: string): void;
}

/** A side conversation about one question. Gemma may explain or suggest; the keys still decide. */
export function AskGemma({ thread, pending, error, onAsk }: Props) {
  const { t } = useI18n();
  const { hosted } = useServerConfig();
  const [message, setMessage] = useState("");
  const messagesRef = useRef<HTMLDivElement>(null);
  const fieldId = useId();
  const text = message.trim();

  useEffect(() => {
    const box = messagesRef.current;
    if (box) box.scrollTop = box.scrollHeight;
  }, [thread.length, pending, error]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (text === "" || pending) return;
    onAsk(text);
    setMessage("");
  }

  return (
    <div className="ask">
      <div className="ask__messages" ref={messagesRef}>
        {thread.length > 0 && (
          <ol className="ask__thread">
            {thread.map((turn, index) => (
              <li key={index} className={`ask__turn ask__turn--${turn.role}`}>
                <span className="ask__speaker">{turn.role === "user" ? t("ask.you") : t("ask.assistant")}</span>
                {turn.role === "model" ? <ChatMessageText text={turn.text} /> : <p className="ask__text">{turn.text}</p>}
              </li>
            ))}
          </ol>
        )}
        {pending && <p className="hint ask__status">{t(hosted ? "ask.waiting.hosted" : "ask.waiting")}</p>}
        {error && <p className="ask__error" role="alert">{error}</p>}
      </div>
      <form className="ask__form" onSubmit={submit}>
        <label htmlFor={fieldId} className="ask__label">{t("ask.label")}</label>
        <div className="ask__row">
          <input id={fieldId} value={message} maxLength={500} placeholder={t("ask.placeholder")} onChange={(event) => setMessage(event.target.value)} />
          <Button type="submit" variant="primary" disabled={text === ""} loading={pending}>{t("ask.send")}</Button>
        </div>
      </form>
    </div>
  );
}
