import type { AssistantCitation, AssistantCitationKind } from "../../shared/api/types";
import { useI18n, type TextKey } from "../../shared/i18n";

const KIND_KEY: Record<AssistantCitationKind, TextKey> = {
  screen_guide: "assistant.citation.screen_guide",
  session_row: "assistant.citation.session_row",
  price_record: "assistant.citation.price_record",
  comparison: "assistant.citation.comparison",
  plan: "assistant.citation.plan",
  memory: "assistant.citation.memory",
};

interface Props {
  citations: AssistantCitation[];
  canOpen?(citation: AssistantCitation): boolean;
  onOpen?(citation: AssistantCitation): void;
}

function IconArrow() {
  return (
    <svg
      className="assistant-cite__arrow"
      width="14"
      height="14"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M7 17 17 7M9 7h8v8" />
    </svg>
  );
}

/**
 * Verified source list below one assistant answer.
 * Citations that point to an open destination render as keyboard-accessible buttons;
 * historical records from other sessions stay readable without dead clicks.
 */
export function AssistantCitations({ citations, canOpen, onOpen }: Props) {
  const { t } = useI18n();
  if (citations.length === 0) return null;

  return (
    <aside className="assistant-cites" aria-label={t("assistant.sources")}>
      <p className="assistant-cites__title">{t("assistant.sources")}</p>
      <ul className="assistant-cites__list">
        {citations.map((citation) => {
          const navigable = Boolean(onOpen && (canOpen ? canOpen(citation) : true));
          const kindLabel = t(KIND_KEY[citation.kind]);
          const body = (
            <>
              <span className="assistant-cite__top">
                <span className="assistant-cite__id">{citation.id}</span>
                <span className="assistant-cite__kind">{kindLabel}</span>
                <span className="assistant-cite__label">{citation.label}</span>
                {navigable && <IconArrow />}
              </span>
              {citation.detail && (
                <span className="assistant-cite__detail">{citation.detail}</span>
              )}
            </>
          );

          return (
            <li key={citation.id} className="assistant-cites__item">
              {navigable && onOpen ? (
                <button
                  type="button"
                  className="assistant-cite assistant-cite--action"
                  aria-label={t("assistant.citation.open", { label: citation.label })}
                  onClick={() => onOpen(citation)}
                >
                  {body}
                </button>
              ) : (
                <div className="assistant-cite">{body}</div>
              )}
            </li>
          );
        })}
      </ul>
    </aside>
  );
}
