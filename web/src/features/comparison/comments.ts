import type { CandidateComment, ProductCandidate } from "../../shared/api/types";
import type { Comments } from "./useCandidates";

/** What the model suggests about a row, if it answered and has something to say. */
export function commentOf(comments: Comments, { cost }: ProductCandidate): CandidateComment | undefined {
  if (!Array.isArray(comments)) return undefined;
  return comments.find((item) => item.import_id === cost.import_id && item.row_number === cost.row_number);
}
