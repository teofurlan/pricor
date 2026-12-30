import type { ProductCandidate } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { TapeLoader } from "../../shared/ui/atoms/TapeLoader";
import { commentOf } from "./comments";
import type { Comments } from "./useCandidates";

/** Who suggests the differences, where the descriptions go, and how it went. */
export function CommentsStatus({ comments, offered }: { comments: Comments; offered: ProductCandidate[] }) {
  const { t } = useI18n();
  const count = offered.filter((row) => commentOf(comments, row)).length;
  return (
    <div className="add-product__hint">
      <p>{t("comparison.add.model.reads")}</p>
      <div role="status" aria-busy={comments === "loading"}>
        {comments === "loading"
          ? <TapeLoader size="small" announce={false} text={t("comparison.add.model.loading")} />
          : comments === "failed"
            ? t("comparison.add.model.failed")
            : count === 0
              ? t("comparison.add.model.none")
              : t(count === 1 ? "comparison.add.model.one" : "comparison.add.model.other", { count })}
      </div>
    </div>
  );
}
