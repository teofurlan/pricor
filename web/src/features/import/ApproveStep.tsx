import type { ReactNode } from "react";
import type { PreviewPage } from "../../shared/api/types";
import { RemitoSummary, type Assumption, type Comparison } from "./RemitoSummary";

interface Props {
  page: PreviewPage | null;
  /** Shown while the preview page is loading. */
  loading: ReactNode;
  supplier: string;
  comparison: Comparison;
  assumptions: Assumption[];
  busy: boolean;
  formatSummary?: string;
  onOpenFormat?: () => void;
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
  assumptions,
  busy,
  formatSummary,
  onOpenFormat,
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
      assumptions={assumptions}
      signed={false}
      busy={busy}
      formatSummary={formatSummary}
      onOpenFormat={onOpenFormat}
      onChange={onChange}
      onRows={onRows}
      onBack={onBack}
      onSign={onSign}
    />
  );
}
