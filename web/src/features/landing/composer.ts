/**
 * The landing's composer: pick a list (or the sample), name the supplier, add an optional note,
 * and open the app with it. Vanilla on purpose, the landing ships no React. The markup is in
 * Hero.astro; every element is found by a `data-composer-*` attribute and every sentence the
 * script shows comes from `data-msg-*` attributes, so the copy stays in the i18n files.
 */

import { saveHandoff, HANDOFF_PARAM, type Handoff } from "../../shared/lib/handoff";
import { supplierFromFileName } from "../../shared/lib/supplierName";

export const MAX_FILE_BYTES = 20 * 1024 * 1024;
export const ALLOWED_EXTENSIONS = ["csv", "xlsx", "xlsm", "xls", "pdf"];
export const NOTE_MAX = 1000;
/** The note counter appears only when the limit is near. */
const NOTE_COUNTER_FROM = 800;
/** A save that never answers must not leave the visitor waiting on the landing. */
const SAVE_TIMEOUT_MS = 4000;

export interface ComposerDeps {
  save(handoff: Handoff): Promise<void>;
  navigate(url: string): void;
  now(): number;
}

const defaults: ComposerDeps = {
  save: (handoff) => saveHandoff(handoff),
  navigate: (url) => location.assign(url),
  now: () => Date.now(),
};

/** Keeps the list for the app and opens it. */
async function openApp(handoff: Handoff, deps: ComposerDeps): Promise<void> {
  let saved = false;
  try {
    await Promise.race([
      deps.save(handoff),
      new Promise<never>((_, reject) => setTimeout(() => reject(new Error("save timed out")), SAVE_TIMEOUT_MS)),
    ]);
    saved = true;
  } catch {
    // No IndexedDB, private mode or a stalled save: the visitor picks the list again in the app.
  }
  deps.navigate(saved ? `/app?${HANDOFF_PARAM}` : "/app");
}

/** Coming back with the back button restores the page from the cache mid-navigation. */
function onRestored(ready: () => void): void {
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) ready();
  });
}

export type FileProblem = "type" | "size";

export function fileProblem(file: Pick<File, "name" | "size">): FileProblem | null {
  const extension = file.name.slice(file.name.lastIndexOf(".") + 1).toLowerCase();
  if (!file.name.includes(".") || !ALLOWED_EXTENSIONS.includes(extension)) return "type";
  return file.size > MAX_FILE_BYTES ? "size" : null;
}

export function formatSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1).replace(".", ",")} MB`;
}

type Selection = { file: File; label: string; meta: string } | { sampleId: string; label: string; meta: string };

function must<T extends Element>(root: ParentNode, name: string): T {
  const found = root.querySelector<T>(`[data-composer-${name}]`);
  if (!found) throw new Error(`Composer markup is missing data-composer-${name}`);
  return found;
}

export function initComposer(root: HTMLElement, overrides: Partial<ComposerDeps> = {}): void {
  const deps = { ...defaults, ...overrides };
  const input = must<HTMLInputElement>(root, "input");
  const idle = must<HTMLElement>(root, "idle");
  const detail = must<HTMLElement>(root, "detail");
  const sample = must<HTMLButtonElement>(root, "sample");
  const form = must<HTMLFormElement>(root, "form");
  const nameOut = must<HTMLElement>(root, "name");
  const metaOut = must<HTMLElement>(root, "meta");
  const supplier = must<HTMLInputElement>(root, "supplier");
  const supplierError = must<HTMLElement>(root, "supplier-error");
  const note = must<HTMLTextAreaElement>(root, "note");
  const counter = must<HTMLElement>(root, "counter");
  const status = must<HTMLElement>(root, "status");
  const submit = must<HTMLButtonElement>(root, "submit");
  const submitLabel = must<HTMLElement>(root, "submit-label");
  const idleSubmitLabel = submitLabel.textContent ?? "";
  const msg = (key: string) => root.dataset[`msg${key}`] ?? "";

  let selection: Selection | null = null;
  let supplierEdited = false;
  let busy = false;

  function show(chosen: boolean): void {
    root.dataset.state = chosen ? "chosen" : "idle";
    idle.toggleAttribute("inert", chosen);
    detail.toggleAttribute("inert", !chosen);
    input.tabIndex = chosen ? -1 : 0;
  }

  function choose(next: Selection, suggestedSupplier: string): void {
    selection = next;
    status.textContent = "";
    nameOut.textContent = next.label;
    metaOut.textContent = next.meta;
    if (!supplierEdited || !supplier.value.trim()) {
      supplier.value = suggestedSupplier;
      supplierEdited = false;
    }
    clearSupplierError();
    show(true);
    supplier.focus({ preventScroll: true });
  }

  function pickFile(file: File | undefined): void {
    if (!file || busy) return;
    const problem = fileProblem(file);
    if (problem) {
      status.textContent = msg(problem === "type" ? "Type" : "Size");
      return;
    }
    choose({ file, label: file.name, meta: formatSize(file.size) }, supplierFromFileName(file.name));
  }

  function pickSample(): void {
    if (busy) return;
    const { sampleId = "", sampleSupplier = "", sampleTitle = "" } = sample.dataset;
    choose({ sampleId, label: sampleTitle, meta: msg("SampleTag") }, sampleSupplier);
  }

  function clear(): void {
    if (busy) return;
    selection = null;
    supplierEdited = false;
    supplier.value = "";
    note.value = "";
    updateCounter();
    status.textContent = "";
    clearSupplierError();
    show(false);
    input.focus({ preventScroll: true });
  }

  function clearSupplierError(): void {
    supplierError.textContent = "";
    supplier.removeAttribute("aria-invalid");
  }

  function updateCounter(): void {
    const length = note.value.length;
    counter.textContent = length >= NOTE_COUNTER_FROM ? `${length} / ${NOTE_MAX}` : "";
  }

  function setBusy(on: boolean): void {
    busy = on;
    if (on) root.dataset.busy = "";
    else delete root.dataset.busy;
    submit.disabled = on;
    submit.setAttribute("aria-busy", String(on));
    submitLabel.textContent = on ? msg("Busy") : idleSubmitLabel;
  }

  async function send(): Promise<void> {
    if (!selection || busy) return;
    const name = supplier.value.trim();
    if (!name) {
      supplierError.textContent = msg("Supplier");
      supplier.setAttribute("aria-invalid", "true");
      supplier.focus();
      return;
    }
    const text = note.value.trim();
    const handoff: Handoff = {
      ...("file" in selection ? { file: selection.file } : { sampleId: selection.sampleId }),
      supplierName: name,
      ...(text ? { note: text } : {}),
      createdAt: deps.now(),
    };
    setBusy(true);
    await openApp(handoff, deps);
  }

  input.addEventListener("change", () => {
    pickFile(input.files?.[0]);
    input.value = "";
  });
  sample.addEventListener("click", pickSample);
  must(root, "change").addEventListener("click", () => input.click());
  must(root, "remove").addEventListener("click", clear);
  supplier.addEventListener("input", () => {
    supplierEdited = true;
    if (supplier.value.trim()) clearSupplierError();
  });
  note.addEventListener("input", updateCounter);
  // Enter sends, like a chat box; Shift+Enter keeps the line break. An IME composition is left alone.
  note.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
    event.preventDefault();
    form.requestSubmit();
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    void send();
  });

  // Drag and drop on the whole composer, so a list can also replace the one already chosen.
  let dragDepth = 0;
  const hasFiles = (event: DragEvent) => Array.from(event.dataTransfer?.types ?? []).includes("Files");
  root.addEventListener("dragenter", (event) => {
    if (!hasFiles(event)) return;
    event.preventDefault();
    dragDepth += 1;
    root.dataset.drag = "";
  });
  root.addEventListener("dragover", (event) => {
    if (hasFiles(event)) event.preventDefault();
  });
  root.addEventListener("dragleave", (event) => {
    if (!hasFiles(event)) return;
    dragDepth = Math.max(0, dragDepth - 1);
    if (dragDepth === 0) delete root.dataset.drag;
  });
  root.addEventListener("drop", (event) => {
    if (!hasFiles(event)) return;
    event.preventDefault();
    dragDepth = 0;
    delete root.dataset.drag;
    pickFile(event.dataTransfer?.files[0]);
  });

  onRestored(() => setBusy(false));

  show(false);
}

/** A button outside the composer that opens the app with the sample list in one click. */
export function initSampleButton(button: HTMLButtonElement, overrides: Partial<ComposerDeps> = {}): void {
  const deps = { ...defaults, ...overrides };
  const label = button.textContent ?? "";
  const setBusy = (on: boolean) => {
    button.disabled = on;
    button.setAttribute("aria-busy", String(on));
    button.textContent = on ? (button.dataset.msgBusy ?? label) : label;
  };
  button.addEventListener("click", () => {
    const { sampleId = "", sampleSupplier = "" } = button.dataset;
    setBusy(true);
    void openApp({ sampleId, supplierName: sampleSupplier, createdAt: deps.now() }, deps);
  });
  onRestored(() => setBusy(false));
}

/** Wires every composer on the page. */
export function initComposers(scope: ParentNode = document): void {
  scope.querySelectorAll<HTMLElement>("[data-composer]").forEach((root) => initComposer(root));
}
