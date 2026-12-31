import { useEffect, useId, useRef, useState } from "react";
import type { ComparisonApiClient } from "../../shared/api/client";
import type { FoundProduct, Presentation } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { Button } from "../../shared/ui/atoms/Button";
import { CandidateChoices } from "./CandidateChoices";
import { ConfirmPicks, NAME_LENGTH } from "./ConfirmPicks";
import { PickKeys } from "./PickKeys";
import { ProductSearch } from "./ProductSearch";
import {
  missingSuppliers, pickRow, referenceOf, sameSupplier, withAnswer, withCoverage, type AddTarget, type Pick,
} from "./picks";
import { useCandidates } from "./useCandidates";

interface Props {
  api: ComparisonApiClient;
  target: AddTarget;
  /** Every supplier with an approved list. */
  suppliers: string[];
  busy: boolean;
  error: string | null;
  onSave(name: string, presentations: Presentation[]): void;
  onCancel(): void;
}

/**
 * Chooses the rows of the lists that are one product. Nothing is chosen beforehand: the user says which
 * rows are the product, how much each cost covers, and only then it is saved.
 */
export function AddProduct({ api, target, suppliers, busy, error, onSave, onCancel }: Props) {
  const { t, language } = useI18n();
  const id = useId();
  const isNew = target.kind === "product";
  const [picks, setPicks] = useState<Pick[]>([]);
  const [name, setName] = useState("");
  const [byHand, setByHand] = useState("");
  const titleRef = useRef<HTMLHeadingElement>(null);
  const othersRef = useRef<HTMLHeadingElement>(null);

  const reference = referenceOf(target, picks[0]);
  const referenceSupplier = reference?.supplier;
  const referenceCode = reference?.supplier_code;
  const { candidates, comments, error: candidatesError, retry } = useCandidates(api, referenceSupplier, referenceCode);
  const choosingFirst = isNew && picks.length === 0;
  const open = target.kind === "row"
    ? [target.supplier]
    : target.kind === "supplier"
      ? missingSuppliers(target.product, suppliers)
      : suppliers.filter((supplier) => !referenceSupplier || !sameSupplier(supplier, referenceSupplier));
  const handSupplier = open.includes(byHand) ? byHand : open[0];
  const offered = candidates?.filter(({ supplier }) => open.some((item) => sameSupplier(item, supplier))) ?? null;

  // Each step takes the place of the control that had the focus.
  useEffect(() => {
    if (!isNew) titleRef.current?.focus();
  }, [isNew]);
  useEffect(() => {
    if (isNew && !choosingFirst) othersRef.current?.focus();
  }, [isNew, choosingFirst]);

  function chooseFirst(row: FoundProduct) {
    setPicks([pickRow(row, false, language)]);
    setName(row.cost.description.slice(0, NAME_LENGTH));
  }

  const keys = (row: FoundProduct, describedBy: string) => (
    <PickKeys
      row={row}
      picks={picks}
      busy={busy}
      describedBy={describedBy}
      onPick={(answered, equivalent) => setPicks((current) => withAnswer(current, answered, equivalent, language, isNew))}
    />
  );
  const cancel = <Button disabled={busy} onClick={onCancel}>{t("memory.cancel")}</Button>;

  return (
    <section className="home-card add-product" aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`} ref={titleRef} tabIndex={-1}>
        {target.kind === "product"
          ? t("comparison.add.title")
          : target.kind === "supplier"
            ? t("comparison.add.supplierTitle", { product: target.product.name })
            : t("comparison.add.rowTitle", { supplier: target.supplier, product: target.product.name })}
      </h2>

      {choosingFirst ? (
        <>
          <ProductSearch
            api={api}
            autoFocus
            label={t("comparison.add.searchAll")}
            renderKeys={(row, describedBy) => (
              <div className="found-row__keys">
                <Button className="button--action" aria-describedby={describedBy} onClick={() => chooseFirst(row)}>
                  {t("comparison.add.choose")}
                </Button>
              </div>
            )}
          />
          <div className="actions">{cancel}</div>
        </>
      ) : (
        <>
          <section className="add-product__step" aria-labelledby={`${id}-others`}>
            <h3 id={`${id}-others`} ref={othersRef} tabIndex={-1}>{t("comparison.add.others")}</h3>
            <p className="add-product__hint">
              {reference
                ? t("comparison.add.judge", { description: reference.description, supplier: reference.supplier })
                : t("comparison.add.noReference")}
            </p>
            {isNew && (
              <Button className="button--action" disabled={busy} onClick={() => setPicks([])}>{t("comparison.add.chooseOther")}</Button>
            )}
            {reference && (
              <CandidateChoices
                candidates={offered}
                comments={comments}
                error={candidatesError}
                reference={reference.supplier}
                none={t("comparison.add.noCandidates")}
                renderKeys={keys}
                onRetry={() => void retry()}
              />
            )}
          </section>

          {handSupplier !== undefined && (
            <section className="add-product__step" aria-labelledby={`${id}-hand`}>
              <h3 id={`${id}-hand`}>{t("comparison.add.byHand")}</h3>
              {open.length > 1 && (
                <div className="compared-field add-product__supplier">
                  <label htmlFor={`${id}-supplier`}>{t("comparison.add.supplier")}</label>
                  <select id={`${id}-supplier`} value={handSupplier} onChange={(event) => setByHand(event.target.value)}>
                    {open.map((supplier) => <option key={supplier}>{supplier}</option>)}
                  </select>
                </div>
              )}
              <ProductSearch
                api={api}
                supplier={handSupplier}
                label={t("comparison.add.searchOne", { supplier: handSupplier })}
                renderKeys={keys}
              />
            </section>
          )}

          <ConfirmPicks
            picks={picks}
            isNew={isNew}
            name={name}
            busy={busy}
            error={error}
            saveLabel={t(isNew ? "comparison.add.save" : "comparison.add.saveSupplier")}
            onName={setName}
            onCoverage={(pick, coverage) => setPicks((current) => withCoverage(current, pick, coverage))}
            onSave={onSave}
          >
            {cancel}
          </ConfirmPicks>
        </>
      )}
    </section>
  );
}
