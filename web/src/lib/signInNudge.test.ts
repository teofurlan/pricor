import { afterEach, describe, expect, it, vi } from "vitest";
import {
  dismissExportSignInNudge,
  EXPORT_NUDGE_DISMISSED_KEY,
  isExportSignInNudgeDismissed,
} from "./signInNudge";

afterEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
});

describe("signInNudge persistence", () => {
  it("starts undismissed and persists dismissal in localStorage", () => {
    expect(isExportSignInNudgeDismissed()).toBe(false);
    dismissExportSignInNudge();
    expect(localStorage.getItem(EXPORT_NUDGE_DISMISSED_KEY)).toBe("1");
    expect(isExportSignInNudgeDismissed()).toBe(true);
  });

  it("falls back safely when localStorage throws", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(isExportSignInNudgeDismissed()).toBe(false);
    expect(() => dismissExportSignInNudge()).not.toThrow();
  });
});
