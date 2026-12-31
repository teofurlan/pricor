import { useEffect, useId, useRef, useState } from "react";
import { ApiError, type ComparisonApiClient } from "../../shared/api/client";
import type { FoundProduct, MatchProposal, Presentation, SavedComparedProduct } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";
import { describeFailure } from "../../shared/i18n/serverText";
import { formatInteger } from "../../shared/lib/decimalText";
import { Button } from "../../shared/ui/atoms/Button";
import { CandidateChoices } from "./CandidateChoices";
import { ConfirmPicks, NAME_LENGTH } from "./ConfirmPicks";
import { FoundRows } from "./FoundRows";
import { PickKeys } from "./PickKeys";
import { pickRow, withAnswer, withCoverage, type Pick } from "./picks";
import { useCandidates } from "./useCandidates";

export interface ProposalCardProps {
  api: ComparisonApiClient;
  proposal: MatchProposal;
  /** What this card already saved. It cannot save twice. */
  saved: SavedComparedProduct | null;
  onSaved(product: SavedComparedProduct): void;
  /** Goes to the saved product, unless its screen is already the one behind. */
  onOpen?(product: SavedComparedProduct): void;
}

/** Puts the reader at the start of a step: the card is longer than the chat it is in. */
function goToStep(heading: HTMLElement | null) {
  heading?.focus({ preventScroll: true });
  heading?.scrollIntoView?.({ block: "start" });
}

/**
 * Rows that the assistant found for a product that is not compared yet. The user chooses the one to start
 * from, says which rows of other suppliers are the same, and only the Confirm key saves.
 */
export function ProposalCard({ api, proposal, saved, onSaved, onOpen }: ProposalCardProps) {
  const { t, language } = useI18n();
  const id = useId();
  const [first, setFirst] = useState<FoundProduct | null>(null);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const doneRef = useRef<HTMLParagraphElement>(null);
  const moved = useRef(false);

  // Each step takes the place of the key that had the focus. A card that has just appeared takes nothing.
  useEffect(() => {
    if (!moved.current) return;
    if (saved) doneRef.current?.focus();
    else if (!first) goToStep(titleRef.current);
  }, [saved, first]);

  function start(row: FoundProduct | null) {
    moved.current = true;
    setFirst(row);
  }

  if (saved) {
    return (
      <div className="proposal-card">
        <p ref={doneRef} tabIndex={-1} className="proposal-card__done">{t("comparison.done.add", { product: saved.name })}</p>
        {onOpen && <Button className="button--action" onClick={() => onOpen(saved)}>{t("comparison.card.open")}</Button>}
      </div>
    );
  }

  if (first) {
    return (
      <div className="add-product proposal-card">
        <ProposalMatch api={api} first={first} onBack={() => start(null)} onSaved={onSaved} />
      </div>
    );
  }

  return (
    <section className="add-product proposal-card" aria-labelledby={`${id}-title`}>
      <div className="add-product__step">
        <h3 id={`${id}-title`} ref={titleRef} tabIndex={-1}>{t("comparison.card.title")}</h3>
        <p className="add-product__hint">{t("comparison.card.hint")}</p>
        <FoundRows
          rows={proposal.products}
          renderKeys={(row, describedBy) => (
            <div className="found-row__keys">
              <Button className="button--action" aria-describedby={describedBy} onClick={() => start(row)}>
                {t("comparison.add.choose")}
              </Button>
            </div>
          )}
        />
        {proposal.total > proposal.products.length && (
          <p className="add-product__hint">
            {t("comparison.card.more", {
              count: formatInteger(proposal.products.length, language),
              total: formatInteger(proposal.total, language),
            })}
          </p>
        )}
      </div>
    </section>
  );
}

interface MatchProps {
  api: ComparisonApiClient;
  first: FoundProduct;
  onBack(): void;
  onSaved(product: SavedComparedProduct): void;
}

function ProposalMatch({ api, first, onBack, onSaved }: MatchProps) {
  const { t, language } = useI18n();
  const id = useId();
  const { found, candidates, comments, error: searchError, retry } = useCandidates(api, first.supplier, first.supplier_code);
  const [picks, setPicks] = useState<Pick[]>([]);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  /** The rows on screen are not the ones the lists give now: confirming them again cannot work. */
  const [changed, setChanged] = useState(false);
  const othersRef = useRef<HTMLHeadingElement>(null);
  // The latest row of that code: the list may be newer than the answer in the chat.
  const reference = found?.product ?? first;

  useEffect(() => {
    goToStep(othersRef.current);
  }, []);

  useEffect(() => {
    setPicks(found ? [pickRow(found.product, false, language)] : []);
    setName(found ? found.product.cost.description.slice(0, NAME_LENGTH) : "");
  }, [found, language]);

  function searchAgain() {
    setError(null);
    setChanged(false);
    goToStep(othersRef.current);
    void retry();
  }

  async function confirm(chosenName: string, presentations: Presentation[]) {
    if (!found) return;
    setBusy(true);
    setError(null);
    const { supplier, supplier_code } = found.product;
    try {
      onSaved(await api.createComparedProduct(chosenName, presentations, { supplier, supplier_code, version: found.version }));
    } catch (failure) {
      setError(describeFailure(failure, language));
      setChanged(failure instanceof ApiError && failure.code === "candidates_changed");
      setBusy(false);
    }
  }

  return (
    <>
      <section className="add-product__step" aria-labelledby={`${id}-others`}>
        <h3 id={`${id}-others`} ref={othersRef} tabIndex={-1}>{t("comparison.add.others")}</h3>
        <p className="add-product__hint">
          {t("comparison.add.judge", { description: reference.cost.description, supplier: reference.supplier })}
        </p>
        <Button className="button--action" disabled={busy} onClick={onBack}>{t("comparison.add.chooseOther")}</Button>
        <CandidateChoices
          candidates={candidates}
          comments={comments}
          error={searchError}
          reference={reference.supplier}
          none={t("comparison.card.none")}
          renderKeys={(row, describedBy) => (
            <PickKeys
              row={row}
              picks={picks}
              busy={busy || changed}
              describedBy={describedBy}
              onPick={(answered, equivalent) => setPicks((current) => withAnswer(current, answered, equivalent, language, true))}
            />
          )}
          onRetry={() => void retry()}
        />
      </section>
      {candidates && candidates.length > 0 && (
        <ConfirmPicks
          picks={picks}
          isNew
          name={name}
          busy={busy}
          error={error}
          saveLabel={t("comparison.card.confirm")}
          instead={changed && <Button key="again" autoFocus onClick={searchAgain}>{t("comparison.card.again")}</Button>}
          onName={setName}
          onCoverage={(pick, coverage) => setPicks((current) => withCoverage(current, pick, coverage))}
          onSave={(chosenName, presentations) => void confirm(chosenName, presentations)}
        />
      )}
    </>
  );
}
