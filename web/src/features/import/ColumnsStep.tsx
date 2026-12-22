import type { ColumnRole, SessionState } from "../../shared/api/types";
import { Button } from "../../shared/ui/atoms/Button";
import { useI18n } from "../../shared/i18n";
import { ColumnsTable } from "./ColumnsTable";
import { ReuseBanner } from "./ReuseBanner";
import type { SampleData } from "./SamplePreview";

interface Props {
  session: SessionState;
  /** Whether the header step was shown, so it can be reopened from here. */
  headerNeeded: boolean;
  busy: boolean;
  sample: SampleData | null;
  onChangeHeader: () => void;
  onConfirm: (edits: Record<number, ColumnRole>) => void;
  onEditsChange?: (edits: Record<number, ColumnRole>) => void;
}

/** The columns step: what a reused plan changed, and the roles the user can correct. */
export function ColumnsStep({ session, headerNeeded, busy, sample, onChangeHeader, onConfirm, onEditsChange }: Props) {
  const { t } = useI18n();
  return (
    <>
      {session.mode === "reuse" && session.based_on_plan_version !== null && (
        <ReuseBanner
          version={session.based_on_plan_version}
          supplier={session.supplier_name}
          changes={session.changes}
        />
      )}
      {headerNeeded && (
        <div className="actions">
          <Button variant="quiet" disabled={busy} onClick={onChangeHeader}>{t("flow.changeHeader")}</Button>
        </div>
      )}
      <ColumnsTable
        key={session.columns.map((item) => `${item.role}:${item.decided_by}`).join(",")}
        columns={session.columns}
        issues={session.role_issues}
        busy={busy}
        sample={sample}
        onConfirm={onConfirm}
        onEditsChange={onEditsChange}
      />
    </>
  );
}
