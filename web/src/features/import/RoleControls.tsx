import { COLUMN_ROLES, type ColumnRole } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { confidenceLevel } from "../../shared/lib/confidence";
import type { ParsedProposal } from "./columnProposals";

export function ConfidenceMeter({
  best,
  allProposals,
}: {
  best: ParsedProposal;
  allProposals: ParsedProposal[];
}) {
  const { t } = useI18n();
  const percentage = Math.round(best.score * 100);
  const ariaLabel = t("columns.confidenceLabel", { level: t(`confidence.${confidenceLevel(best.score)}`), confidence: `${percentage} %` });

  let tooltip = ariaLabel;
  if (allProposals.length > 1) {
    const others = allProposals
      .filter((p) => p !== best)
      .map(
        (p) =>
          `${t(`role.${p.role}`)} (${t(`confidence.${confidenceLevel(p.score)}`)})`,
      )
      .join(", ");
    tooltip += ` · ${t("columns.otherProposals", { list: others })}`;
  }

  // 5 segments: filled = round(score * 5), with at least 1 filled segment when score > 0
  const filledCount = best.score > 0 ? Math.max(1, Math.min(5, Math.round(best.score * 5))) : 0;

  const levelClass =
    filledCount >= 4
      ? "meter--sage"
      : filledCount === 3
        ? "meter--ochre"
        : filledCount >= 1
          ? "meter--brick"
          : "meter--none";

  return (
    <div
      className={`meter ${levelClass} meter--level-${filledCount}`}
      role="meter"
      aria-valuenow={percentage}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-label={ariaLabel}
      title={tooltip}
    >
      {[...Array(5)].map((_, i) => (
        <span
          key={i}
          className={`meter__seg ${i < filledCount ? "meter__seg--filled" : "meter__seg--empty"}`}
          aria-hidden="true"
        />
      ))}
    </div>
  );
}

/**
 * A key that reads "Change ▾" with a transparent native select laid over it.
 * Picking commits at once, so it never replaces the row's other keys and has no
 * mode to escape from. The overlay keeps the key as wide as its label, since a
 * bare select sizes itself to its longest option.
 */
const REQUIRED_ROLES: readonly ColumnRole[] = ["code", "description", "cost_price"];
const OPTIONAL_ROLES: readonly ColumnRole[] = COLUMN_ROLES.filter(
  (role) => !REQUIRED_ROLES.includes(role) && role !== "retail_price",
);

export function RolePicker({
  label,
  current,
  disabled = false,
  onPick,
}: {
  label: string;
  current: ColumnRole | null;
  disabled?: boolean;
  onPick(role: ColumnRole): void;
}) {
  const { t } = useI18n();
  return (
    <span className="button button--key button--action role-picker">
      <span aria-hidden="true">{t("columns.change")}</span>
      <select
        className="role-picker__select"
        aria-label={label}
        disabled={disabled}
        value=""
        onChange={(event) => {
          const value = event.target.value as ColumnRole | "";
          if (value) onPick(value);
        }}
      >
        <option value="" disabled hidden>
          {t("columns.change")}
        </option>
        <optgroup label={t("columns.group.required")}>
          {REQUIRED_ROLES.map((option) => (
            <option key={option} value={option}>
              {option === current ? `✓ ${t(`role.${option}`)}` : t(`role.${option}`)}
            </option>
          ))}
        </optgroup>
        <optgroup label={t("columns.group.optional")}>
          {OPTIONAL_ROLES.map((option) => (
            <option key={option} value={option}>
              {option === current ? `✓ ${t(`role.${option}`)}` : t(`role.${option}`)}
            </option>
          ))}
        </optgroup>
      </select>
    </span>
  );
}
