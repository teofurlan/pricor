import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, type AssistantApiClient } from "../shared/api/client";
import type { AssistantCitation, AssistantScreen } from "../shared/api/types";
import { AssistantPanel, type AssistantMessage } from "../components/organisms/AssistantPanel";
import { SideDrawer } from "../shared/ui/organisms/SideDrawer";
import { useI18n } from "../shared/i18n";
import { describeError } from "../shared/i18n/serverText";

interface Props {
  api: AssistantApiClient;
  open: boolean;
  onClose(): void;
  screen: AssistantScreen;
  sessionId?: string | null;
  supplierName?: string | null;
  fileName?: string | null;
  canOpenCitation?(citation: AssistantCitation): boolean;
  onOpenCitation?(citation: AssistantCitation): void;
}

/**
 * Owns conversation state and POST /assistant/ask calls for the read-only global assistant.
 * Drops stale responses if the user resets the thread mid-request.
 */
export function AssistantContainer({
  api,
  open,
  onClose,
  screen,
  sessionId = null,
  supplierName = null,
  fileName = null,
  canOpenCitation,
  onOpenCitation,
}: Props) {
  const { t, language } = useI18n();
  const [turns, setTurns] = useState<AssistantMessage[]>([]);
  const [pending, setPending] = useState(false);
  const [unavailable, setUnavailable] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const generationRef = useRef(0);

  useEffect(() => () => {
    generationRef.current += 1;
  }, []);

  const handleClear = useCallback(() => {
    generationRef.current += 1;
    setTurns([]);
    setPending(false);
    setUnavailable(false);
    setError(null);
  }, []);

  const handleRetryUnavailable = useCallback(() => {
    setUnavailable(false);
    setError(null);
  }, []);

  const handleAsk = useCallback(
    async (message: string) => {
      const generation = generationRef.current;
      const history = turns.slice(-6).map((turn) => ({ role: turn.role, text: turn.text }));
      setTurns((prev) => [...prev, { role: "user", text: message }]);
      setPending(true);
      setUnavailable(false);
      setError(null);
      try {
        const result = await api.askAssistant({
          message,
          screen,
          language,
          session_id: sessionId,
          supplier_name: supplierName,
          history,
        });
        if (generation !== generationRef.current) return;
        setTurns((prev) => [
          ...prev,
          { role: "model", text: result.reply, citations: result.citations },
        ]);
      } catch (failure) {
        if (generation !== generationRef.current) return;
        if (failure instanceof ApiError && (failure.status === 503 || failure.code === "model_unavailable")) {
          // Remove the unanswered user turn so retrying starts cleanly once the model returns.
          setTurns((prev) => prev.slice(0, -1));
          setUnavailable(true);
        } else {
          const text =
            failure instanceof ApiError
              ? describeError(failure, language)
              : failure instanceof Error
                ? failure.message
                : String(failure);
          setError(text);
        }
      } finally {
        if (generation === generationRef.current) setPending(false);
      }
    },
    [api, language, screen, sessionId, supplierName, turns],
  );

  return (
    <SideDrawer
      open={open}
      label={t("assistant.title")}
      closeLabel={t("assistant.close")}
      onClose={onClose}
      className="assistant-drawer"
    >
      <AssistantPanel
        screen={screen}
        supplierName={supplierName}
        fileName={fileName}
        turns={turns}
        pending={pending}
        unavailable={unavailable}
        error={error}
        onAsk={(message) => void handleAsk(message)}
        onClear={handleClear}
        onRetryUnavailable={handleRetryUnavailable}
        canOpenCitation={canOpenCitation}
        onOpenCitation={onOpenCitation}
      />
    </SideDrawer>
  );
}
