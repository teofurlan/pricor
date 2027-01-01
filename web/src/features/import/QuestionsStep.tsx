import type { AskReply, AskTurn, Memory, Question, SessionState } from "../../shared/api/types";
import { Button } from "../../shared/ui/atoms/Button";
import { useI18n } from "../../shared/i18n";
import { FxPanel } from "./FxPanel";
import { QuestionsPanel } from "./QuestionsPanel";
import type { SampleData } from "./SamplePreview";

interface Props {
  session: SessionState;
  questions: Question[];
  answers: Record<string, string>;
  busy: boolean;
  /** An answer is still being saved. */
  answering: boolean;
  /** Whether to show the "saved" confirmation (already false while answers are in flight). */
  saved: boolean;
  memories: Memory[];
  sample: SampleData | null;
  finalCosts: Array<string | null> | undefined;
  reopenId: string | null;
  assistantOpen: boolean;
  onOpenGeneralAssistant?: () => void;
  onAssistantOpenChange: (open: boolean) => void;
  onAnswer: (questionId: string, option: string, confirmed?: boolean) => void;
  onContinue: () => void | Promise<void>;
  onRemember?: (questionId: string) => Promise<string | null>;
  onAsk: (questionId: string, message: string, history: AskTurn[]) => Promise<AskReply>;
  onManualRate: (rate: string) => void;
  onRefreshRate: () => void;
  onShowDetail: () => void;
}

/**
 * The questions step. The exchange-rate panel stays here instead of in its own container:
 * it is one conditional line that only makes sense beside the questions it can block.
 */
export function QuestionsStep({
  session,
  questions,
  answers,
  busy,
  answering,
  saved,
  memories,
  sample,
  finalCosts,
  reopenId,
  assistantOpen,
  onOpenGeneralAssistant,
  onAssistantOpenChange,
  onAnswer,
  onContinue,
  onRemember,
  onAsk,
  onManualRate,
  onRefreshRate,
  onShowDetail,
}: Props) {
  const { t } = useI18n();
  return (
    <>
      <QuestionsPanel
        questions={questions}
        answers={answers}
        busy={busy || answering}
        blocked={session.status === "fx_rate_required"}
        currencyMismatch={session.currency_mismatch}
        onAnswer={onAnswer}
        onContinue={onContinue}
        memories={memories}
        note={session.note}
        onRemember={onRemember}
        onAsk={onAsk}
        sample={sample}
        columns={session.columns}
        finalCosts={finalCosts}
        initialReopened={reopenId}
        assistantOpen={assistantOpen}
        onOpenGeneralAssistant={onOpenGeneralAssistant}
        onAssistantOpenChange={onAssistantOpenChange}
      />
      {session.fx && (
        <FxPanel fx={session.fx} busy={busy} onManual={onManualRate} onRefresh={onRefreshRate} />
      )}
      <div className="stage-tools">
        <Button variant="quiet" onClick={onShowDetail}>{t("flow.detail")}</Button>
        <span className="saved" aria-live="polite">{saved ? t("flow.saved") : ""}</span>
      </div>
    </>
  );
}
