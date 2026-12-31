import type { ReactNode } from "react";
import type { PreviewPage } from "../../shared/api/types";
import { RemitoSummary, type Assumption, type Comparison } from "./RemitoSummary";

interface Props {
  page: PreviewPage | null;
  /** Shown while the preview page is loading. */
  loading: ReactNode;
  supplier: string;
  comparison: Comparison;
  /** What the list changes in the compared products. */
  cheapest?: ReactNode;
  assumptions: Assumption[];
  busy: boolean;
  /** The start of the file to be downloaded. */
  filePreview?: ReactNode;
  formatSummary?: string;
  onOpenFormat?: () => void;
  /** The markup of this supplier, when the file carries a selling price. */
  markup?: ReactNode;
  /** Something on this step is still being edited, so it cannot be signed yet. */
  signBlocked?: boolean;
  onChange: (assumption: Assumption) => void;
  onRows: () => void;
  onBack?: () => void;
  onSign: () => void;
}

/** The approve step before signing: the remito to read, change and sign. */
export function ApproveStep({
  page,
  loading,
  supplier,
  comparison,
  cheapest,
  assumptions,
  busy,
  filePreview,
  formatSummary,
  onOpenFormat,
  markup,
  signBlocked,
  onChange,
  onRows,
  onBack,
  onSign,
}: Props) {
  if (!page) return <>{loading}</>;
  return (
    <RemitoSummary
      totals={page.totals}
      supplier={supplier}
      comparison={comparison}
      cheapest={cheapest}
      assumptions={assumptions}
      signed={false}
      busy={busy}
      filePreview={filePreview}
      formatSummary={formatSummary}
      onOpenFormat={onOpenFormat}
      markup={markup}
      signBlocked={signBlocked}
      onChange={onChange}
      onRows={onRows}
      onBack={onBack}
      onSign={onSign}
    />
  );
}
