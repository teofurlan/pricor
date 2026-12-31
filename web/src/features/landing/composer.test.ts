import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fireEvent } from "@testing-library/react";
import type { Handoff } from "../../shared/lib/handoff";
import { fileProblem, formatSize, initComposer, initSampleButton, MAX_FILE_BYTES } from "./composer";

const MARKUP = `
<div data-composer data-state="idle" data-msg-type="TIPO" data-msg-size="PESO" data-msg-supplier="PROVEEDOR"
     data-msg-sample-tag="Lista de ejemplo" data-msg-busy="Abriendo">
  <input type="file" data-composer-input />
  <div data-composer-idle>
    <button type="button" data-composer-sample data-sample-id="distribuidora-ejemplo-semana-1"
      data-sample-supplier="Distribuidora Ejemplo" data-sample-title="Distribuidora Ejemplo, semana 1">Ejemplo</button>
  </div>
  <div data-composer-detail inert>
    <form data-composer-form novalidate>
      <span data-composer-name></span><span data-composer-meta></span>
      <button type="button" data-composer-change>Cambiar</button>
      <button type="button" data-composer-remove>Quitar</button>
      <input type="text" data-composer-supplier />
      <p data-composer-supplier-error></p>
      <textarea maxlength="1000" data-composer-note></textarea>
      <span data-composer-counter></span>
      <button type="submit" data-composer-submit><span data-composer-submit-label>Empezar</span></button>
    </form>
  </div>
  <p data-composer-status></p>
</div>`;

function setup() {
  document.body.innerHTML = MARKUP;
  const save = vi.fn<(handoff: Handoff) => Promise<void>>().mockResolvedValue(undefined);
  const navigate = vi.fn<(url: string) => void>();
  const root = document.querySelector<HTMLElement>("[data-composer]")!;
  initComposer(root, { save, navigate, now: () => 1234 });
  const q = <T extends HTMLElement>(name: string) => root.querySelector<T>(`[data-composer-${name}]`)!;
  const pick = (file: File) => fireEvent.change(q("input"), { target: { files: [file] } });
  const submit = () => fireEvent.submit(q("form"));
  return { root, save, navigate, q, pick, submit };
}

const file = (name: string, size = 100) => new File([new Uint8Array(size)], name);
const settled = () => new Promise((resolve) => setTimeout(resolve, 0));

afterEach(() => {
  document.body.innerHTML = "";
  vi.useRealTimers();
});

describe("fileProblem", () => {
  it("accepts the supported extensions in any case", () => {
    for (const name of ["a.csv", "a.XLSX", "a.xlsm", "a.xls", "a.Pdf"]) expect(fileProblem(file(name))).toBeNull();
  });

  it("rejects other types and names without an extension", () => {
    expect(fileProblem(file("a.docx"))).toBe("type");
    expect(fileProblem(file("lista"))).toBe("type");
  });

  it("rejects files over 20 MB but accepts exactly 20 MB", () => {
    expect(fileProblem({ name: "a.csv", size: MAX_FILE_BYTES })).toBeNull();
    expect(fileProblem({ name: "a.csv", size: MAX_FILE_BYTES + 1 })).toBe("size");
  });
});

describe("formatSize", () => {
  it("uses KB below a megabyte and a decimal comma above", () => {
    expect(formatSize(10)).toBe("1 KB");
    expect(formatSize(2048)).toBe("2 KB");
    expect(formatSize(1.5 * 1024 * 1024)).toBe("1,5 MB");
  });
});

describe("composer", () => {
  it("starts idle with the details hidden from the keyboard", () => {
    const { root, q } = setup();
    expect(root.dataset.state).toBe("idle");
    expect(q("detail").hasAttribute("inert")).toBe(true);
    expect(q("idle").hasAttribute("inert")).toBe(false);
  });

  it("prefills the supplier from the file name and shows the file", () => {
    const { root, q, pick } = setup();
    pick(file("Acme_lista_2024.xlsx", 2048));
    expect(root.dataset.state).toBe("chosen");
    expect(q<HTMLInputElement>("supplier").value).toBe("Acme");
    expect(q("name").textContent).toBe("Acme_lista_2024.xlsx");
    expect(q("meta").textContent).toBe("2 KB");
    expect(q("detail").hasAttribute("inert")).toBe(false);
    expect(q("idle").hasAttribute("inert")).toBe(true);
    expect(document.activeElement).toBe(q("supplier"));
  });

  it("picks the sample with its supplier and Spanish title", () => {
    const { root, q } = setup();
    fireEvent.click(q("sample"));
    expect(root.dataset.state).toBe("chosen");
    expect(q<HTMLInputElement>("supplier").value).toBe("Distribuidora Ejemplo");
    expect(q("name").textContent).toBe("Distribuidora Ejemplo, semana 1");
    expect(q("meta").textContent).toBe("Lista de ejemplo");
  });

  it("shows a message and stays idle for a wrong extension", () => {
    const { root, q, pick, save } = setup();
    pick(file("lista.docx"));
    expect(root.dataset.state).toBe("idle");
    expect(q("status").textContent).toBe("TIPO");
    expect(save).not.toHaveBeenCalled();
  });

  it("shows a message and stays idle for a file over 20 MB", () => {
    const { root, q, pick } = setup();
    pick({ name: "grande.csv", size: MAX_FILE_BYTES + 1 } as File);
    expect(root.dataset.state).toBe("idle");
    expect(q("status").textContent).toBe("PESO");
  });

  it("keeps the current choice when a bad file replaces it, and clears the message on a good one", () => {
    const { root, q, pick } = setup();
    pick(file("Acme.csv"));
    pick(file("otro.exe"));
    expect(root.dataset.state).toBe("chosen");
    expect(q("name").textContent).toBe("Acme.csv");
    expect(q("status").textContent).toBe("TIPO");
    pick(file("Beta.csv"));
    expect(q("status").textContent).toBe("");
  });

  it("keeps a supplier the visitor typed when another file is chosen", () => {
    const { q, pick } = setup();
    pick(file("Acme.csv"));
    const supplier = q<HTMLInputElement>("supplier");
    fireEvent.input(supplier, { target: { value: "Mi proveedor" } });
    pick(file("Beta.csv"));
    expect(supplier.value).toBe("Mi proveedor");
  });

  it("blocks an empty supplier and saves nothing", () => {
    const { q, pick, submit, save, navigate } = setup();
    pick(file("Acme.csv"));
    fireEvent.input(q("supplier"), { target: { value: "   " } });
    submit();
    expect(q("supplier-error").textContent).toBe("PROVEEDOR");
    expect(q("supplier").getAttribute("aria-invalid")).toBe("true");
    expect(save).not.toHaveBeenCalled();
    expect(navigate).not.toHaveBeenCalled();
    fireEvent.input(q("supplier"), { target: { value: "Acme" } });
    expect(q("supplier-error").textContent).toBe("");
  });

  it("saves the file with a trimmed note and opens the app on the hand-off", async () => {
    const { q, pick, submit, save, navigate } = setup();
    const chosen = file("Acme_lista.xlsx");
    pick(chosen);
    fireEvent.input(q("note"), { target: { value: "  Con IVA, en pesos.  " } });
    submit();
    await settled();
    expect(save).toHaveBeenCalledWith({ file: chosen, supplierName: "Acme", note: "Con IVA, en pesos.", createdAt: 1234 });
    expect(navigate).toHaveBeenCalledWith("/app?handoff");
  });

  it("sends on Enter in the note and keeps Shift+Enter for a line break", async () => {
    const { q, pick, save, navigate } = setup();
    pick(file("Acme_lista.xlsx"));
    fireEvent.input(q("note"), { target: { value: "Con IVA" } });
    const shifted = fireEvent.keyDown(q("note"), { key: "Enter", shiftKey: true });
    await settled();
    expect(shifted).toBe(true);
    expect(save).not.toHaveBeenCalled();
    const plain = fireEvent.keyDown(q("note"), { key: "Enter" });
    await settled();
    expect(plain).toBe(false);
    expect(save).toHaveBeenCalledWith(expect.objectContaining({ supplierName: "Acme", note: "Con IVA" }));
    expect(navigate).toHaveBeenCalledWith("/app?handoff");
  });

  it("does not send on Enter while the supplier is empty", async () => {
    const { q, pick, save } = setup();
    pick(file("Acme_lista.xlsx"));
    fireEvent.input(q("supplier"), { target: { value: "  " } });
    fireEvent.keyDown(q("note"), { key: "Enter" });
    await settled();
    expect(save).not.toHaveBeenCalled();
  });

  it("omits a blank note and sends the sample id for the sample", async () => {
    const { q, submit, save, navigate } = setup();
    fireEvent.click(q("sample"));
    fireEvent.input(q("note"), { target: { value: "   " } });
    submit();
    await settled();
    expect(save).toHaveBeenCalledWith({ sampleId: "distribuidora-ejemplo-semana-1", supplierName: "Distribuidora Ejemplo", createdAt: 1234 });
    expect(save.mock.calls[0][0]).not.toHaveProperty("note");
    expect(navigate).toHaveBeenCalledWith("/app?handoff");
  });

  it("goes busy while saving and ignores a second submit", async () => {
    const { root, q, pick, submit, save } = setup();
    pick(file("Acme.csv"));
    submit();
    submit();
    expect(root.hasAttribute("data-busy")).toBe(true);
    expect(q<HTMLButtonElement>("submit").disabled).toBe(true);
    expect(q("submit-label").textContent).toBe("Abriendo");
    await settled();
    expect(save).toHaveBeenCalledTimes(1);
  });

  it("opens the plain app when the save is rejected", async () => {
    const { pick, submit, save, navigate } = setup();
    save.mockRejectedValue(new Error("no IndexedDB"));
    pick(file("Acme.csv"));
    submit();
    await settled();
    expect(navigate).toHaveBeenCalledWith("/app");
  });

  it("opens the plain app when the save never answers", async () => {
    vi.useFakeTimers();
    const { pick, submit, save, navigate } = setup();
    save.mockReturnValue(new Promise(() => undefined));
    pick(file("Acme.csv"));
    submit();
    await vi.advanceTimersByTimeAsync(4000);
    expect(navigate).toHaveBeenCalledWith("/app");
  });

  it("returns to idle and forgets the choice on remove", async () => {
    const { root, q, pick, submit, save } = setup();
    pick(file("Acme.csv"));
    fireEvent.click(q("remove"));
    expect(root.dataset.state).toBe("idle");
    expect(q<HTMLInputElement>("supplier").value).toBe("");
    submit();
    await settled();
    expect(save).not.toHaveBeenCalled();
  });

  it("shows the note counter only near the limit", () => {
    const { q } = setup();
    const note = q<HTMLTextAreaElement>("note");
    fireEvent.input(note, { target: { value: "a".repeat(799) } });
    expect(q("counter").textContent).toBe("");
    fireEvent.input(note, { target: { value: "a".repeat(950) } });
    expect(q("counter").textContent).toBe("950 / 1000");
  });

  it("marks the drag, then takes the dropped file", () => {
    const { root, q } = setup();
    const dataTransfer = { types: ["Files"], files: [file("Acme.csv")] };
    fireEvent.dragEnter(root, { dataTransfer });
    expect(root.hasAttribute("data-drag")).toBe(true);
    fireEvent.drop(root, { dataTransfer });
    expect(root.hasAttribute("data-drag")).toBe(false);
    expect(root.dataset.state).toBe("chosen");
    expect(q<HTMLInputElement>("supplier").value).toBe("Acme");
  });

  it("clears the drag mark when the pointer leaves, and ignores drags that carry no files", () => {
    const { root } = setup();
    fireEvent.dragEnter(root, { dataTransfer: { types: ["text/plain"], files: [] } });
    expect(root.hasAttribute("data-drag")).toBe(false);
    const dataTransfer = { types: ["Files"], files: [] };
    fireEvent.dragEnter(root, { dataTransfer });
    fireEvent.dragLeave(root, { dataTransfer });
    expect(root.hasAttribute("data-drag")).toBe(false);
  });
});

describe("closing sample button", () => {
  function setupSample(save = vi.fn<(handoff: Handoff) => Promise<void>>().mockResolvedValue(undefined)) {
    document.body.innerHTML = `<button type="button" data-start-sample data-sample-id="distribuidora-ejemplo-semana-1"
      data-sample-supplier="Distribuidora Ejemplo" data-msg-busy="Abriendo">Ejemplo</button>`;
    const navigate = vi.fn<(url: string) => void>();
    const button = document.querySelector<HTMLButtonElement>("[data-start-sample]")!;
    initSampleButton(button, { save, navigate, now: () => 1234 });
    return { button, save, navigate };
  }

  it("opens the app with the sample list", async () => {
    const { button, save, navigate } = setupSample();
    fireEvent.click(button);
    await settled();
    expect(save).toHaveBeenCalledWith({
      sampleId: "distribuidora-ejemplo-semana-1",
      supplierName: "Distribuidora Ejemplo",
      createdAt: 1234,
    });
    expect(navigate).toHaveBeenCalledWith("/app?handoff");
  });

  it("says it is opening and ignores a second click", async () => {
    const { button, save } = setupSample();
    fireEvent.click(button);
    expect(button.disabled).toBe(true);
    expect(button.textContent).toBe("Abriendo");
    button.click();
    await settled();
    expect(save).toHaveBeenCalledTimes(1);
  });

  it("still opens the app when the hand-off cannot be saved", async () => {
    const { button, navigate } = setupSample(vi.fn().mockRejectedValue(new Error("no storage")));
    fireEvent.click(button);
    await settled();
    expect(navigate).toHaveBeenCalledWith("/app");
  });

  it("is ready again when the visitor comes back with the back button", async () => {
    const { button } = setupSample();
    fireEvent.click(button);
    await settled();
    window.dispatchEvent(Object.assign(new Event("pageshow"), { persisted: true }));
    expect(button.disabled).toBe(false);
    expect(button.textContent).toBe("Ejemplo");
  });
});

describe("landing markup", () => {
  const read = (name: string) => readFileSync(resolve(process.cwd(), "src/features/landing", name), "utf8");

  it("offers no way out of the composer that would drop the chosen file", () => {
    const visible = read("Hero.astro").replace(/<noscript>[\s\S]*?<\/noscript>/g, "");
    expect(visible).toContain("data-composer-submit");
    expect(visible).not.toContain('href="/app"');
  });

  it("starts the sample from the closing section and offers a new account", () => {
    const close = read("Close.astro");
    expect(close).toMatch(/<button[^>]*data-start-sample/);
    expect(close.match(/href="\/app"/g)).toHaveLength(1);
    expect(close).toContain('href="/ingresar#crear-cuenta"');
    expect(close).toContain('href="/ingresar"');
  });

  it("says what Pricor costs today next to the composer and in the closing section", () => {
    expect(read("Hero.astro")).toMatch(/class="composer__note">\{t\("landing\.price"\)\}/);
    expect(read("Close.astro")).toMatch(/class="close__body">\{t\("landing\.price"\)\}/);
  });

  it("exposes the shared contact channel in both the closing section and the footer", () => {
    const close = read("Close.astro");
    const footer = read("Footer.astro");

    expect(close).toContain("CONTACT_EMAIL");
    expect(close).toContain("contactMailto");
    expect(close).toContain('t("landing.close.contactLead")');
    expect(close).toContain('t("landing.close.contactNote")');

    expect(footer).toContain("CONTACT_EMAIL");
    expect(footer).toContain("contactMailto");
    expect(footer).toContain('t("landing.footer.group.contact")');
  });
});
