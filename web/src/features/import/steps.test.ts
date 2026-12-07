import { describe, expect, it } from "vitest";
import type { SessionState } from "../../shared/api/types";
import { firstStep, PLAN_STEPS, stepAfterColumns } from "./steps";

const session = (patch: Partial<SessionState>) => ({ mode: "new", status: "ready_for_preview", changes: [], ...patch }) as unknown as SessionState;

describe("import steps", () => {
  it("sends role confirmation to the columns step", () => {
    expect(stepAfterColumns(session({ status: "role_confirmation_required" }))).toBe("columns");
  });

  it("sends open questions and a missing rate to the questions step", () => {
    expect(stepAfterColumns(session({ status: "questions_pending" }))).toBe("questions");
    expect(stepAfterColumns(session({ status: "fx_rate_required" }))).toBe("questions");
  });

  it("goes straight to the preview when nothing needs the user", () => {
    expect(stepAfterColumns(session({}))).toBe("preview");
  });

  it("opens the columns step first for a reused import that has changes", () => {
    expect(firstStep(session({ mode: "reuse", changes: [{}] as never }))).toBe("columns");
    expect(firstStep(session({ mode: "reuse" }))).toBe("preview");
  });

  it("locks only the plan steps after approval", () => {
    expect(PLAN_STEPS).toEqual(["header", "columns", "questions"]);
  });
});
