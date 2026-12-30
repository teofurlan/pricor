import { describe, expect, it } from "vitest";
import { initSectionMenu } from "./sectionMenu";

function bar() {
  const root = document.createElement("nav");
  root.dataset.sections = "";
  root.innerHTML = `
    <button data-sections-key aria-expanded="false">Menu</button>
    <ul><li><a href="#how">How it works</a></li></ul>`;
  document.body.replaceChildren(root);
  const key = root.querySelector("button")!;
  initSectionMenu(document);
  return { key, link: root.querySelector("a")!, open: () => key.getAttribute("aria-expanded") === "true" };
}

describe("top bar section menu", () => {
  it("opens and closes from its button", () => {
    const { key, open } = bar();
    key.click();
    expect(open()).toBe(true);
    key.click();
    expect(open()).toBe(false);
  });

  it("closes with Escape, giving the focus back, and with a press elsewhere", () => {
    const { key, link, open } = bar();
    key.click();
    link.focus();
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(open()).toBe(false);
    expect(document.activeElement).toBe(key);

    key.click();
    document.body.dispatchEvent(new Event("pointerdown", { bubbles: true }));
    expect(open()).toBe(false);
  });

  it("closes when a link is followed, so it does not cover a section of the same page", () => {
    const { key, link, open } = bar();
    key.click();
    link.click();
    expect(open()).toBe(false);
  });
});
