import { describe, expect, it } from "vitest";
import type { PreviewPage } from "../../shared/api/types";
import { sampleCosts } from "./sampleCosts";

const item = (row_number: number, cost: string | null) =>
  ({ row_number, record: cost === null ? null : { unit_cost_net: cost, currency: "ARS" } }) as PreviewPage["items"][number];

describe("sampleCosts", () => {
  it("gives each sampled row its own cost when the first rows of the file have no price", () => {
    const items = [item(2, null), item(3, "1000.00"), item(4, "800.00")];
    expect(sampleCosts([3, 4, 2], items, "en")).toEqual(["1,000.00 ARS", "800.00 ARS", null]);
  });

  it("leaves a row out of the loaded page without a cost instead of showing another row's", () => {
    expect(sampleCosts([90, 3], [item(3, "1000.00")], "en")).toEqual([null, "1,000.00 ARS"]);
  });
});
