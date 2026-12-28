import { useState } from "react";
import type { Question } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { Button } from "../../shared/ui/atoms/Button";

/** True when the user chose exactly what Gemma suggested, the only answer worth remembering. */
export function acceptedModelSuggestion(question: Question, answer: string | undefined): boolean {
  return (
    answer !== undefined &&
    answer === question.suggestion?.option &&
    ["model", "gemma"].includes(question.suggestion.suggested_by) &&
    question.suggestion.cites_note !== true
  );
}

/** "Save as a note" for an accepted Gemma suggestion; nothing is remembered without this press. */
export function RememberSuggestion({ questionId, disabled = false, onRemember }: {
  questionId: string;
  disabled?: boolean;
  onRemember(questionId: string): Promise<string | null>;
}) {
  const { t } = useI18n();
  const [remembering, setRemembering] = useState(false);
  const [remembered, setRemembered] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function remember() {
    setRemembering(true);
    setError(null);
    const message = await onRemember(questionId);
    if (message) setError(message);
    else setRemembered(true);
    setRemembering(false);
  }

  return (
    <div className="question__remember">
      {remembered ? (
        <span className="memory-saved" role="status">{t("memory.saved")}</span>
      ) : (
        <Button className="button--remember" disabled={disabled} loading={remembering} onClick={() => void remember()}>{t("memory.remember")}</Button>
      )}
      {error && <span role="alert">{error}</span>}
    </div>
  );
}

/** "Save this note for <supplier>" after approval; nothing is saved without this press. */
export function SaveNoteOffer({ supplier, onSave }: { supplier: string; onSave(): Promise<string | null> }) {
  const { t } = useI18n();
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    setSaving(true);
    setError(null);
    const message = await onSave();
    if (message) setError(message);
    else setSaved(true);
    setSaving(false);
  }

  return (
    <div className="note-offer">
      {saved ? (
        <span className="memory-saved" role="status">{t("memory.saved")}</span>
      ) : (
        <Button variant="quiet" loading={saving} onClick={() => void save()}>{t("memory.saveNote", { supplier })}</Button>
      )}
      {error && <span role="alert">{error}</span>}
    </div>
  );
}
