import * as feature from "./index";

describe("the import feature public API", () => {
  it("exposes the flow controller and its stage, and nothing else at runtime", () => {
    expect(Object.keys(feature).sort()).toEqual(["ImportFlow", "useImportFlow"]);
  });
});
