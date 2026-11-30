import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { CSV_DELIMITER_STORAGE_KEY, getStoredCsvDelimiter, setStoredCsvDelimiter } from "./csvDelimiter";

beforeEach(() => localStorage.clear());
afterEach(() => localStorage.clear());

describe("CSV delimiter preference", () => {
  it("defaults to the comma when nothing is stored", () => {
    expect(getStoredCsvDelimiter()).toBe("comma");
  });

  it("remembers the semicolon in the browser", () => {
    setStoredCsvDelimiter("semicolon");
    expect(localStorage.getItem(CSV_DELIMITER_STORAGE_KEY)).toBe("semicolon");
    expect(getStoredCsvDelimiter()).toBe("semicolon");
    setStoredCsvDelimiter("comma");
    expect(getStoredCsvDelimiter()).toBe("comma");
  });

  it.each([["tab"], [";"], [""], ["SEMICOLON"]])("falls back to the comma for the invalid value %j", (value) => {
    localStorage.setItem(CSV_DELIMITER_STORAGE_KEY, value);
    expect(getStoredCsvDelimiter()).toBe("comma");
  });

  it("never throws when storage is blocked", () => {
    const original = Storage.prototype.getItem;
    Storage.prototype.getItem = () => { throw new Error("blocked"); };
    try {
      expect(getStoredCsvDelimiter()).toBe("comma");
    } finally {
      Storage.prototype.getItem = original;
    }
    const setter = Storage.prototype.setItem;
    Storage.prototype.setItem = () => { throw new Error("blocked"); };
    try {
      expect(() => setStoredCsvDelimiter("semicolon")).not.toThrow();
    } finally {
      Storage.prototype.setItem = setter;
    }
  });
});
