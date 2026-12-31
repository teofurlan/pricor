import type { ReactNode } from "react";
import type { ProductCandidate } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { Button } from "../../shared/ui/atoms/Button";
import { TapeLoader } from "../../shared/ui/atoms/TapeLoader";
import { Candidates } from "./Candidates";
import { CommentsStatus } from "./CommentsStatus";
import type { Comments } from "./useCandidates";

interface Props {
  /** Null until they arrive. */
  candidates: ProductCandidate[] | null;
  comments: Comments;
  error: string | null;
  /** Whose row they were looked for with. */
  reference: string;
  /** What to say when no list has a similar row. */
  none: string;
  renderKeys(row: ProductCandidate, describedBy: string): ReactNode;
  onRetry(): void;
}

/** The rows of other suppliers to judge, or why there are none yet. */
export function CandidateChoices({ candidates, comments, error, reference, none, renderKeys, onRetry }: Props) {
  const { t } = useI18n();
  if (error) {
    return (
      <div role="alert" className="compared-retry">
        <p className="output-format__issue">{error}</p>
        <Button className="button--action" onClick={onRetry}>{t("admin.retry")}</Button>
      </div>
    );
  }
  if (candidates === null) return <TapeLoader text={t("comparison.add.looking")} />;
  if (candidates.length === 0) return <p>{none}</p>;
  return (
    <>
      <CommentsStatus comments={comments} offered={candidates} />
      <Candidates candidates={candidates} comments={comments} reference={reference} renderKeys={renderKeys} />
    </>
  );
}
