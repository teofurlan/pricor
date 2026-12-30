import { describe, expect, it } from "vitest";
import { line } from "./fixtures";
import { parseQuantity, roundedCost, savingPercent, sortedLines } from "./figures";

describe("roundedCost", () => {
  it.each([
    ["855", "855,00"],
    ["855.5", "855,50"],
    ["1234567.891", "1.234.567,89"],
    ["3.335", "3,34"],
    ["999.999", "1.000,00"],
    ["0.03456", "0,0346"],
    ["0.5", "0,50"],
    ["0", "0,00"],
    ["-2.5", "-2,50"],
  ])("writes %s as %s", (cost, shown) => {
    expect(roundedCost(cost, "es")).toBe(shown);
  });
});

describe("savingPercent", () => {
  it("is measured against the second cheapest cost", () => {
    const lines = [line("A", "870"), line("B", "855"), line("C", "2000")];
    expect(savingPercent(lines, ["B"], "es")).toBe("1,7");
  });

  it("leaves out the suppliers that cannot be compared", () => {
    const lines = [line("A", "870"), line("B", "855"), line("C", "856", { blockers: ["to_review"] })];
    expect(savingPercent(lines, ["B"], "es")).toBe("1,7");
  });

  it("does not show a tiny difference as zero", () => {
    expect(savingPercent([line("A", "1000"), line("B", "999.9")], ["B"], "es")).toBe("<0,1");
  });

  it("is nothing in a tie or without a cheapest supplier", () => {
    const lines = [line("A", "855"), line("B", "855")];
    expect(savingPercent(lines, ["A", "B"], "es")).toBeNull();
    expect(savingPercent(lines, [], "es")).toBeNull();
  });
});

describe("sortedLines", () => {
  it("puts the cheapest first and the ones that cannot be compared last", () => {
    const lines = [line("X", "1", { blockers: ["zero_cost"] }), line("A", "1000"), line("B", "870"), line("C", null)];
    expect(sortedLines(lines).map((item) => item.presentation.supplier)).toEqual(["B", "A", "X", "C"]);
  });
});

describe("parseQuantity", () => {
  it.each(["50", " 1,5 ", "1.5", "0,125", "1000", "0.500"])("takes %s", (text) => {
    expect(parseQuantity(text)).toBe("valid");
  });

  it.each(["", "0", "0,00", "-3", "doce", "1.234,5"])("refuses %s", (text) => {
    expect(parseQuantity(text)).toBe("invalid");
  });

  // The server reads "1.000" as one, and the cost would be a thousand times higher.
  it.each(["1.000", "12,500"])("asks what %s means", (text) => {
    expect(parseQuantity(text)).toBe("ambiguous");
  });
});
