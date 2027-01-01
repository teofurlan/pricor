# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

The primary user is the owner or manager of a small Argentine store, such as a hardware store, distributor or kiosk. Every week they receive price lists from suppliers in Excel or CSV, each in a different format, and prepare the costs for import into their own store-management system. They work on a desktop PC (Windows) in the back office and have no technical background.

## Product Purpose

Pricor turns heterogeneous supplier price lists into consistent, importable product records: supplier code, description, net unit cost and currency, with optional fields (including a selling price from a per-supplier markup) and row-level traceability. It exists because store systems only import fixed formats, and misreading the unit, the VAT treatment or the discounts silently corrupts costs.

Success means the user approves a list knowing exactly what was assumed. A recurring supplier's next list is then reused with only its changes re-asked, and the user sees what changed in price.

## Positioning

Models only interpret the file: they propose column roles and suggest answers. The user confirms. A deterministic engine with exact decimal math, working from a closed catalog of operations, does every calculation. No model output is ever executed. Pricor prepares the file; it does not replace the store's management system.

## Operating Context

- **First import:** upload a list, confirm the header row and column roles (Laya, then Gemma, then the user), answer the plan questions (VAT included, price per pack, discounts, currency, exchange rate; choosing one currency for a list that has rows in another asks for confirmation with the number of rows), review a per-step preview of original against transformed values, see the first rows of the exact file to be downloaded and choose its columns, approve, and export CSV/XLSX plus a rejected-rows report. An unfinished import can be resumed or discarded.
- **Reuse:** the next list from the same supplier reuses the saved plan. Moved, new or missing columns are flagged, and only what changed is asked again. Before approving, the user sees every reused answer, marked as coming from the previous list, and can change it.
- **Price report:** compare consecutive lists to see increases, decreases, new and discontinued products, and anomalies with an adjustable threshold.
- **Suppliers:** a dedicated section listing every saved supplier with its last list, custom or store-wide markup (editable inline) and notes, filterable by name and sortable by latest list, where a menu on each row lets the user rename a supplier, merge duplicates (combining price history and notes while keeping the target's plan, markup and conflicting store links) or delete a supplier and all its associated data with an explicit impact summary.
- **Supplier comparison:** a "Comparar proveedores" section with the products the user chose to compare. Each one shows the net cost per unit in the latest approved list of every supplier, with its date, file and row, and which one is the cheapest according to those lists. To add a product the user searches the lists, judges the similar rows Pricor finds in other suppliers (none is chosen beforehand; no model takes part in finding them) and confirms which are the same product or an equivalent and how many units each cost covers. Once the rows are on screen, a cloud model reads their descriptions and suggests differences in brand, model, color, size or pack, labeled as an AI suggestion; it cannot add, choose or confirm a row, and when it is unavailable the screen says so. Costs that cannot be compared say why. One visible exchange rate converts costs in dollars. When a new list changes which supplier is the cheapest for one of these products, the review before signing and the price report of that list say so, also for a supplier's first list, and the home screen sums up the changes of the last 7 days with a link to each product. If the cheapest changed because a product is missing from the list or its pair needs review, the notice gives that reason; an exchange rate that moved is never presented as a change of the list. It is not buying advice: freight, minimum orders and payment terms are out.
- **Memory:** general notes (applying to all suppliers and kept if a supplier is deleted) or supplier-specific notes the user writes, or Gemma suggestions they accept ("Save as a note"), are retrieved as context for later imports. Suggestions cite the notes they used, and a Notes drawer lets the user view, edit and delete them.
- **Store update (Tiendanube):** read the store's product export, match products by supplier code (or link them by hand), review the new prices and download the import file.
- **Price signs (`/carteles`):** free, no signup: load a list, pick products and print signs on A4 sheets. The browser reads the file and never sends it; only visits, lists opened and prints are counted.
- **Account and settings:** an account menu in the app and on the landing opens "Mi perfil": change or create the password, link or unlink Google, choose the CSV separator (kept in the account) and delete the account. A visitor without an account opens the same page as "Ajustes", with the separator (kept in the browser) and the deletion of their work. The email cannot be changed.
- **Help:** a read-only in-app assistant and per-question help. Asked who sells a product cheaper, the assistant answers only from the products the user has compared, with the same cheapest supplier, percentage, warnings and sources as the table, and says which exchange rate it used. When the product is not compared yet it says so and, if the lists have rows with those words, a card under the answer shows them. There the user chooses the row to start from, judges the similar rows of other suppliers with the same help as in "Comparar proveedores", checks the units and presses **Confirmar**. Only that button saves the pair: the assistant never saves anything, whatever is written in the chat or in a list, and it does not present similar rows as the same product. If the lists changed since the rows were shown, nothing is saved and the user is asked to search again.
- **Public pages:** the landing page (`/`), the supported files page (`/archivos`), a guide to comparing two price lists in Excel (`/comparar-listas-de-precios`), a guide to turning a PDF price list into Excel (`/lista-de-precios-pdf-a-excel`), a guide to calculating chained discounts in Excel (`/descuentos-en-cascada-excel`), the terms of use (`/terminos`) and the privacy policy (`/privacidad`). The last two are linked from the footer and before a file is uploaded.

## Capabilities and Constraints

- FastAPI serves the web app (Astro public pages, React + Vite + TypeScript app); SQLite storage; an optional fine-tuned Laya classifier that runs on CPU or a CUDA GPU.
- **Web only:** Pricor is offered as a web app (Google Cloud Run). Lists are processed on the server with cloud models through OpenRouter (GPT-6 Luna on Azure; Google's embedding model for notes). Comparing suppliers sends that model the descriptions of the chosen product and of the similar rows, without supplier names or prices. Each visitor gets a private workspace, deleted after 90 days without use unless it belongs to an account, and at any time by its owner from the app (an account asks for the password or a new Google sign-in), with optional sign-in by email or Google, a per-IP rate limit and anonymous usage events. The code can still run locally with Ollama, but that is not a product offering.
- **Price today:** Pricor is free during the beta, and the landing says so next to the composer and in the closing section. The later price is not decided, so no text promises that it will stay free. Price signs (`/carteles`) are described as free without mentioning the beta.
- When a model is unavailable, the import continues and asks the user more. Model confidence is shown as uncalibrated unless a threshold was calibrated.
- Partial imports are allowed, but rejected rows are always visible and exportable. Nothing is omitted silently.
- The interface is in Spanish only, with no language toggle. The questions of each import can be asked in Spanish (default) or English. English interface strings remain in the code.
- Several price lists can be queued at once: each is reviewed and approved on its own, then all approved products download as one file with a supplier column.
- Without an output format of its own, the store can hide, rename and reorder the standard columns while reviewing a list. Only those changes are remembered, for every supplier, so the optional columns still depend on what each list brings.
- The output format can be defined from an Excel, CSV or PDF template (the first table's headers) or by hand, with simple column types (text, description, code, number, price). Supplier price lists accept Excel, CSV, and PDF: digital PDF tables (ruled or borderless column-aligned) are extracted deterministically across pages (`pdfplumber`), and scanned or non-tabular PDFs fall back to multimodal vision with an explicit warning notice so the user verifies codes and prices in the preview.
- Out of scope: export formats for other store systems or ERPs (Tiendanube is the only one), an installable desktop app.

## Brand Commitments

- Name: **Pricor** (price + order).
- Line: "The models fill the form, the engine does the math, you approve."
- Spanish interface, addressing the reader as "vos" everywhere.

## Evidence on Hand

- Real public supplier lists from six distributors (gitignored under `data/raw/`). An explicitly labeled SIMULATED week-2 list exists for Distribución Masiva.
- Benchmark of column classifiers on 29 held-out columns: `docs/benchmark.md`.
- No paying customer, user interview, measured time savings or testimonial exists. Do not fabricate any.

## Product Principles

1. Interpretation is proposed, never applied: every assumption that changes a cost is confirmed by the user.
2. Show the math: the original value, each applied step and the result stay visible and traceable.
3. Nothing silent: rejected rows, unavailable models and uncertain columns are always surfaced.
4. Private by workspace: each visitor's data is isolated, and the app says where lists are processed.
5. A recurring supplier should cost less attention each week than the last.

## Accessibility & Inclusion

Desktop first (Windows PC), meeting WCAG 2.2 AA for contrast and keyboard operation. On mobile the app must work but is not the design focus.
