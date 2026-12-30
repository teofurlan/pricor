import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import type { ComparisonApiClient } from "../../shared/api/client";
import type { FoundProduct, Presentation, ProductCandidate } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { describeFailure } from "../../shared/i18n/serverText";
import { Badge } from "../../shared/ui/atoms/Badge";
import { Button } from "../../shared/ui/atoms/Button";
import { TapeLoader } from "../../shared/ui/atoms/TapeLoader";
import { Candidates } from "./Candidates";
import { CoverageFields } from "./CoverageFields";
import { FoundRow } from "./FoundRow";
import { PickKeys } from "./PickKeys";
import { ProductSearch } from "./ProductSearch";
import {
  isCovered, missingSuppliers, pickRow, referenceOf, sameRow, sameSupplier, toPresentation, type AddTarget, type Pick,
} from "./picks";

const NAME_LENGTH = 200;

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
  const [candidates, setCandidates] = useState<ProductCandidate[] | null>(null);
  const [candidatesError, setCandidatesError] = useState<string | null>(null);
  const [byHand, setByHand] = useState("");
  const turn = useRef(0);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const othersRef = useRef<HTMLHeadingElement>(null);

  const reference = referenceOf(target, picks[0]);
  const referenceSupplier = reference?.supplier;
  const referenceCode = reference?.supplier_code;
  const choosingFirst = isNew && picks.length === 0;
  const open = target.kind === "row"
    ? [target.supplier]
    : target.kind === "supplier"
      ? missingSuppliers(target.product, suppliers)
      : suppliers.filter((supplier) => !referenceSupplier || !sameSupplier(supplier, referenceSupplier));
  const handSupplier = open.includes(byHand) ? byHand : open[0];
  const offered = candidates?.filter(({ supplier }) => open.some((item) => sameSupplier(item, supplier))) ?? [];

  const suggest = useCallback(async () => {
    if (referenceSupplier === undefined || referenceCode === undefined) return;
    const current = ++turn.current;
    setCandidates(null);
    setCandidatesError(null);
    try {
      const found = await api.suggestCandidates(referenceSupplier, referenceCode);
      if (current === turn.current) setCandidates(found.candidates);
    } catch (failure) {
      if (current === turn.current) setCandidatesError(describeFailure(failure, language));
    }
  }, [api, language, referenceSupplier, referenceCode]);

  useEffect(() => {
    void suggest();
    return () => {
      turn.current += 1;
    };
  }, [suggest]);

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

  /** One row per supplier, and only one supplier when the product already exists. */
  function pick(row: FoundProduct, equivalent: boolean | null) {
    setPicks((current) => {
      const before = current.find((item) => sameRow(item.row, row));
      if (equivalent !== null && before) {
        return current.map((item) => (item === before ? { ...item, equivalent } : item)); // keeps the typed units
      }
      const others = isNew ? current.filter((item) => !sameSupplier(item.row.supplier, row.supplier)) : [];
      return equivalent === null ? others : [...others, pickRow(row, equivalent, language)];
    });
  }

  const uncovered = picks.find((item) => !isCovered(item));
  const missing = picks.length < (isNew ? 2 : 1)
    ? t(isNew ? "comparison.add.missing.supplier" : "comparison.add.missing.row")
    : uncovered
      ? t("comparison.add.missing.units", { supplier: uncovered.row.supplier })
      : isNew && name.trim() === ""
        ? t("comparison.add.missing.name")
        : null;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (missing === null && !busy) onSave(name.trim(), picks.map(toPresentation));
  }

  const keys = (row: FoundProduct, describedBy: string) => (
    <PickKeys row={row} picks={picks} busy={busy} describedBy={describedBy} onPick={pick} />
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
            {candidatesError ? (
              <div role="alert" className="compared-retry">
                <p className="output-format__issue">{candidatesError}</p>
                <Button className="button--action" onClick={() => void suggest()}>{t("admin.retry")}</Button>
              </div>
            ) : reference && (candidates === null ? (
              <TapeLoader text={t("comparison.add.looking")} />
            ) : offered.length === 0 ? (
              <p>{t("comparison.add.noCandidates")}</p>
            ) : (
              <Candidates candidates={offered} reference={reference.supplier} renderKeys={keys} />
            ))}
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

          <form className="add-product__step" aria-labelledby={`${id}-confirm`} onSubmit={submit}>
            <h3 id={`${id}-confirm`}>{t("comparison.add.confirm")}</h3>
            {picks.length > 0 && <p className="add-product__hint">{t("comparison.add.confirmHint")}</p>}
            {picks.map((item) => (
              <div key={item.row.supplier} className="picked-row" role="group" aria-label={item.row.supplier}>
                <h4 className="picked-row__supplier">
                  {item.row.supplier} {item.equivalent && <Badge>{t("comparison.label.equivalent")}</Badge>}
                </h4>
                <FoundRow row={item.row} supplierNamed />
                <div className="picked-row__units">
                  <CoverageFields
                    value={{ quantity: item.quantity, unit: item.unit }}
                    onChange={(coverage) =>
                      setPicks((current) => current.map((other) => (sameRow(other.row, item.row) ? { ...other, ...coverage } : other)))}
                  />
                </div>
              </div>
            ))}
            {isNew && (
              <div className="compared-field add-product__name">
                <label htmlFor={`${id}-name`}>{t("comparison.add.name")}</label>
                <input
                  id={`${id}-name`}
                  autoComplete="off"
                  maxLength={NAME_LENGTH}
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                />
              </div>
            )}
            {error && <p role="alert" className="output-format__issue">{error}</p>}
            {missing && <p id={`${id}-missing`} className="add-product__hint">{missing}</p>}
            <div className="actions">
              <Button
                variant="primary"
                type="submit"
                loading={busy}
                disabled={busy || missing !== null}
                aria-describedby={missing ? `${id}-missing` : undefined}
              >
                {t(isNew ? "comparison.add.save" : "comparison.add.saveSupplier")}
              </Button>
              {cancel}
            </div>
          </form>
        </>
      )}
    </section>
  );
}
