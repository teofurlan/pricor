import { useEffect, useState } from "react";
import type { OutputFormatApiClient, StandardColumnsApiClient } from "../../shared/api/client";
import type { FileStyle, OutputColumnDefinition, OutputFormat } from "../../shared/api/types";
import type { PricingChange } from "./PricingControl";
import { OutputFormatPanel } from "./OutputFormatPanel";
import { useI18n } from "../../shared/i18n";
import { describeFailure } from "../../shared/i18n/serverText";

/**
 * The product file's fields, in file order, mirroring the server's `OUTPUT_FIELDS`. The server
 * sends them with a stored format; they are needed here only while there is none.
 */
export const OUTPUT_FIELDS = [
  "supplier_code", "description", "unit_cost_net", "currency", "vat_rate", "units_per_pack", "barcode",
  "suggested_retail_price", "category", "unit_price", "unit_cost_net_converted", "fx_rate", "fx_source", "fx_date", "source_row",
];

interface Props {
  api: OutputFormatApiClient;
  /** Absent when the server cannot remember changes to the standard columns. */
  standardColumnsApi?: StandardColumnsApiClient | null;
  /** The stored format after every load or change; null when the standard format applies. */
  onChange?(format: OutputFormat | null): void;
  /** Must keep the same identity between renders. */
  onDirtyChange?(dirty: boolean): void;
}

export function OutputFormatContainer({ api, standardColumnsApi, onChange, onDirtyChange }: Props) {
  const [format, setFormat] = useState<OutputFormat | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  // The failure itself, not its text, so the message follows the interface language.
  const [failure, setFailure] = useState<unknown>(null);

  const [standardChanged, setStandardChanged] = useState(false);

  function publish(next: OutputFormat | null) {
    setFormat(next);
    onChange?.(next);
  }

  const { language } = useI18n();
  const message = (failure: unknown) =>
    describeFailure(failure, language);

  useEffect(() => {
    let active = true;
    api.getOutputFormat()
      .then((stored) => { if (active) publish(stored); })
      .catch((caught: unknown) => { if (active) setFailure(caught); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
    // The API instance is stable for the app lifetime; the format is loaded once per mount.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api]);

  useEffect(() => {
    if (!standardColumnsApi) return;
    let active = true;
    // Only for the note about the standard columns; without it the page works the same.
    standardColumnsApi.getStandardColumns()
      .then((stored) => { if (active) setStandardChanged(stored.customized); })
      .catch(() => undefined);
    return () => { active = false; };
  }, [standardColumnsApi]);

  async function resetStandard(client: StandardColumnsApiClient) {
    setBusy(true);
    setFailure(null);
    try {
      await client.resetStandardColumns();
      setStandardChanged(false);
    } catch (caught) {
      setFailure(caught);
    } finally {
      setBusy(false);
    }
  }

  async function change(action: () => Promise<OutputFormat | null>) {
    setBusy(true);
    setFailure(null);
    try {
      publish(await action());
    } catch (caught) {
      setFailure(caught);
    } finally {
      setBusy(false);
    }
  }

  /**
   * Saves the columns and the pricing that changed, stopping at the first failure. The server
   * refuses a selling-price column while no markup is stored, and refuses to clear the markup while
   * a column uses it, so a markup that is set lands before the columns and one that is cleared after. The file style
   * goes after the columns: the server only accepts the template style once a confirmed
   * template-linked column exists.
   */
  async function save({ columns, pricing, fileStyle }: { columns: OutputColumnDefinition[] | null; pricing: PricingChange | null; fileStyle: FileStyle | null }) {
    setBusy(true);
    setFailure(null);
    const steps: Array<() => Promise<OutputFormat | null>> = [];
    if (columns) steps.push(() => api.defineOutputFormat(columns));
    if (fileStyle) steps.push(() => api.setOutputStyle(fileStyle));
    if (pricing) {
      const pricingStep = () => api.setOutputPricing(pricing);
      if (pricing.markup_percent === null) steps.push(pricingStep);
      else steps.unshift(pricingStep);
    }
    try {
      for (const step of steps) publish(await step());
    } catch (caught) {
      setFailure(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <OutputFormatPanel
      format={format}
      loading={loading}
      busy={busy}
      error={failure === null ? null : message(failure)}
      fields={OUTPUT_FIELDS}
      onDirtyChange={onDirtyChange}
      onResetStandard={standardColumnsApi && standardChanged ? () => void resetStandard(standardColumnsApi) : undefined}
      onUpload={(file) => void change(() => api.uploadOutputFormat(file))}
      onSave={(changes) => void save(changes)}
      onSavePricing={(pricing) => void change(() => api.setOutputPricing(pricing))}
      onRemove={() => void change(async () => { await api.deleteOutputFormat(); return null; })}
    />
  );
}
