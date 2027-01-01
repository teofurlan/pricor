"""HTTP API for the first-import flow (FastAPI).

All bodies are JSON except the upload, which is multipart. Session state is
always returned in the same shape (`id`, `status`, `header`, `columns`,
`role_issues`, `questions`, `answers`, `answered_questions`, `reused_answers`,
`notices`, `approved`, `mode`, `based_on_plan_version`, `changes`); follow `status`:

    header_choice_required      -> PUT  /imports/{id}/header
    role_confirmation_required  -> PUT  /imports/{id}/roles
    questions_pending           -> POST /imports/{id}/answers (one per question)
    fx_rate_required            -> PUT  /imports/{id}/fx (type a rate) or POST /imports/{id}/fx/refresh
    ready_for_preview           -> GET  /imports/{id}/preview, POST /imports/{id}/approve
    approved                    -> frozen

Endpoints:

    POST /output-format           multipart: file (.csv/.xlsx/.xlsm/.xls/.pdf; a PDF yields the
                                  headers of its first table), [sheet] -> 201 proposed format
    GET  /output-format           saved proposed or confirmed format (404 when absent)
    PUT  /output-format/mapping   {"sources": ["field:supplier_code", "empty", "constant:..."]}
                                  -> confirmed format (422 for wrong count or invalid source)
    PUT  /output-format/pricing   {"markup_percent": "30" | null, "round_up_to": 1|10|50|100|null,
                                   "vat_percent": "21" | null}
                                  store-wide selling-price setting; null markup clears it; "vat_percent"
                                  adds VAT, at that rate when the row has none
                                  (422 for an invalid value, 404 without a saved format)
    (every output-format body also carries "file_style", "template_style_available" -- usable now --
     and "template_has_style" -- a style was captured, whatever the state)
    PUT  /output-format/style     {"file_style": "standard" | "template"} -> full output-format body
                                  (404 without a format, 422 when "template" has no captured XLSX
                                  template style or no confirmed template column)
    PUT  /output-format           {"columns": [{"name": "SKU", "source": "field:supplier_code",
                                  "template_index": 0 | null, "kind": "code" | null}]} -> confirmed
                                  format with exactly these columns, in this order (422 for a blank,
                                  long or repeated name, an invalid source, an unknown template
                                  column, an unknown kind or a non-numeric number/price constant).
                                  kind is text|description|code|number|price; absent/null takes the
                                  kind the source suggests. Every format body also carries
                                  "fit": {"matched", "total", "unmatched": [names], "mismatch"}
    DELETE /output-format         remove the store-wide format -> 204
    GET  /output-format/standard-columns  {"customized", "hidden", "names"}: what the store changed
                                  about the standard columns, used while it has no format of its own
    PUT  /output-format/standard-columns  {"columns": [{"field", "visible", "name"?}]}: the columns of
                                  one list, in order; columns left out keep what they had
    DELETE /output-format/standard-columns  undo every change -> 204
    POST /sheets                  multipart: file -> {"sheets": ["..."]}
    GET  /suppliers               {"suppliers": ["..."]}  saved suppliers with an approved plan
    GET  /suppliers/details       {"store_markup_percent", "suppliers": [{name, last_import_at,
                                   import_count, plan_versions, markup_percent, store_links_count,
                                   sessions_count, compared_products_count, notes}]}
    POST /suppliers/rename        {"supplier", "new_name"} -> updated supplier summary
                                  (404 supplier_not_found, 409 supplier_already_exists, 422 invalid_input)
    POST /suppliers/merge         {"source", "target"} -> merged target summary (moves history &
                                  notes; target wins on plan, markup, conflicting store links &
                                  compared products that have both) + "compared_products_kept":
                                  in how many of those the target's presentation stayed
    DELETE /suppliers             ?supplier=NAME -> 204; removes plans, price history, markup,
                                  store links, supplier notes, sessions and its presentations in
                                  compared products (404 supplier_not_found)
    GET  /suppliers/markup        ?supplier=NAME -> {"supplier", "markup_percent", "store_markup_percent"}
    PUT  /suppliers/markup        {"supplier": "NAME", "markup_percent": "45" | null}
                                  replaces the store-wide markup for that supplier; null clears it
    GET  /compared-products       ?rate_type=blue&side=venta or ?rate=1420,50 -> {"exchange_rate",
                                  "products": [...]}: the cost of each product by supplier
    GET  /compared-products/changes  -> {"exchange_rate", "changes": [...]}: products whose cheapest
                                  supplier was changed by a list of the last 7 days
    GET  /compared-products/search  ?q=TEXT[&supplier=NAME][&limit=20] -> {"total", "products": [...]}:
                                  rows of the latest approved lists with those words, code or barcode
    GET  /compared-products/candidates  ?supplier=NAME&supplier_code=CODE -> {"version", "product",
                                  "candidates": [...]}: rows of other suppliers that may be the same; saves nothing
    POST /compared-products/candidates/comments  {"supplier", "supplier_code"} -> {"comments": [...]}:
                                  what a model says sets those rows apart; saves nothing
    GET  /compared-products/{id}  same query -> {"exchange_rate", "product"}
    POST /compared-products       {"name", "presentations": [{"supplier", "supplier_code", "description",
                                  "quantity", "unit", ["equivalent"]}], ["seen": {"supplier",
                                  "supplier_code", "version"}]} -> 201 {id, name, presentations}; with
                                  `seen`, 409 `candidates_changed` if those candidates are now others
    PATCH /compared-products/{id} {"name"} -> the product
    DELETE /compared-products/{id}  204
    PUT  /compared-products/{id}/presentation  one presentation, as above -> the product; adds the
                                  supplier, changes what it takes part with, or confirms it again
    DELETE /compared-products/{id}/presentation  ?supplier=NAME -> the product without that supplier
    GET  /preferences             {"csv_delimiter": "comma" | "semicolon" | null}; null: never chosen
    PUT  /preferences             {"csv_delimiter": "comma" | "semicolon"} -> the saved preferences
    POST /imports                 multipart: file, supplier_name, [sheet], [language],
                                  [force_first_import], [note], [continue_anyway]  -> 201 state
                                  A file that opens but does not look like a price list is a 422
                                  `not_a_price_list` whose error also carries
                                  `details: {"verdict": "unsure"|"not_price_list", "reasons": [...]}`;
                                  send `continue_anyway=true` to import it regardless
    GET  /imports                 ?limit=20 (1..50) -> the unfinished imports, most recently changed first
    GET  /imports/{id}            current state
    DELETE /imports/{id}          discards an unfinished import; 409 once it is approved
    GET  /imports/{id}/sample     ?limit=5 (1..20) -> {"header": [...], "rows": [[...], ...],
                                  "row_numbers": [3, ...]}  (rows with a price first)
    PUT  /imports/{id}/header     {"row_index": 3 | null}   (null = the sheet has no header)
    PUT  /imports/{id}/roles      {"roles": {"2": "cost_price"}}   (column index -> role)
    POST /imports/{id}/answers    {"question_id": "currency", "option": "ARS", ["confirmed": false]}
                                  One currency for a list whose column holds another is held back: the
                                  question stays open and `currency_mismatch` in the state says how many
                                  rows it affects, until the same option is sent with `confirmed: true`
    POST /imports/{id}/questions/{question_id}/ask
                                  {"message": "...", "history": [{"role": "user|model", "text": "..."}]}
                                  -> {"reply": "...", "suggested_option": "yes" | null}
    POST /assistant/ask           {"message": "...", "screen": "...", "language": "es"|"en",
                                   "session_id": "<id>"|null, "supplier_name": "..."|null,
                                   "history": [{"role": "user|model", "text": "..."}],
                                   "comparison_rate": {"rate_type", "side"} | {"rate"} | null}
                                  -> {"reply": "...", "citations": [{...}], "proposal": {"query", "total",
                                  "products"} | null} (read-only; 503 if no model).
                                  Who is cheaper is answered only from /compared-products, with
                                  `comparison_rate` when the user chose one there. `proposal` has up to 5
                                  rows, as /compared-products/search gives them, when the product asked
                                  about is not compared
    PUT  /imports/{id}/fx         {"rate": "1420,50"}  a manual exchange rate for this run
    POST /imports/{id}/fx/refresh ask the live source for the plan's rate again
    GET  /imports/{id}/output-preview  ?limit=10 (1..50) -> {"header", "rows", "total", "columns",
                                  "selling_price_currencies"}: the start of the products file as text,
                                  before or after approval
    GET  /imports/{id}/preview    ?offset=0&limit=50&q=&status=all  -> per-row original, trace, final values
    POST /imports/{id}/approve    freezes the plan and the result
    GET  /imports/{id}/export     ?format=csv|xlsx (default csv)&delimiter=comma|semicolon  -> the products file
                                  (semicolon also writes decimals with a comma)
    GET  /imports/{id}/rejected   ?format=csv|xlsx (default csv)&delimiter=comma|semicolon  -> the rejected-rows report
    POST /imports/combined-export {"session_ids": ["<id>", ...], "format": "csv"|"xlsx",
                                  "kind": "products"|"rejected", "delimiter": "comma"|"semicolon"}  -> one file, 1 to 50 approved
                                  imports in the given order, a `supplier` column first (409 when
                                  the files were approved with different output formats)
    POST /events                  {"event": "landing_visit"|"visit"|"import_started"|"approved"|
                                  "downloaded"|"signs_visit"|"signs_list_loaded"|"signs_printed",
                                  "group": "<id>"|null} -> 204; logs one `pricor_event` line, no
                                  workspace needed (422 invalid_input for an unknown event)
    GET  /imports/{id}/report     ?threshold=0.30  -> what changed since the previous import
    GET  /imports/{id}/report/export  ?threshold=0.30&format=csv|xlsx&delimiter=comma|semicolon  -> the same, as a file
    GET  /imports/{id}/cheapest-changes  -> {"exchange_rate", "changes": [...]}: products whose cheapest
                                  supplier this list changes, before or after signing it
    POST /imports/{id}/store-match  multipart: file (the .csv a Tiendanube store exports) -> each
                                  approved row next to the store product or variant with its exact
                                  code; the file is not kept (409 before approval, 422
                                  `not_a_store_export` when needed columns are missing)
    PUT  /imports/{id}/store-links  {"supplier_code", "items": [{"url_id", "variant"}]} -> the same
                                  body; links the code to those products by hand, for this and
                                  the supplier's next lists; an empty list removes its links
    POST /imports/{id}/store-update  multipart: file (the same export) and prices, a JSON object
                                  {"<item row_number>": "<new_price>"} with what the user approved
                                  -> the CSV to import in the store: the products with an approved
                                  price, with nothing else changed (409 `store_review_changed` when
                                  a price is not the one `store-match` gives now)

Currency conversion: when the prices include a foreign currency the `fx_conversion` question
asks whether to convert to ARS and with which rate (`keep`, `<rate_type>:<side>` such as
`oficial:venta`, or `manual`). The plan stores only that choice; each run snapshots its own
rate, reported as `fx` (`null` when the plan does not convert): `snapshot` is `null` until a
rate is available (`error` says why the live source failed), and `snapshot.stale` flags a
cached quote used offline. Converted values appear next to the originals, never in place of
them. The price report keeps comparing in each record's own currency.

A supplier with an approved plan is reused automatically: `mode` is `"reuse"`,
`based_on_plan_version` names the plan, and `changes` lists what differs in the new file
(`moved`, `retyped`, `new`, `missing` columns, `sheet_changed`, `header_row_changed`).
Columns the plan settled have `decided_by: "saved_plan"`, and `reused_answers` lists the ids
of the answers that came from the plan and were not given again. Send `force_first_import=true` to
start from scratch instead; `mode` is then `"first_import"`.

The price-change report compares an approved import with the supplier's previous approved
one by `supplier_code`, in each record's own currency. `threshold` is a ratio (`0.30` is
30%, the default). It is a 409 `no_previous_import` for a supplier's first import and a 409
`invalid_operation` before approval; a bad threshold is a 422. Costs are exact decimal
strings and `*_pct` fields are percentages rounded to two decimals for display.

The store match returns {import_id, supplier_name, summary, pricing, matched: [{row, item,
matched_by, barcode_differs, status, new_price, cost, change_pct, large_change, promotion,
no_price_reason}], unmatched_rows: [{row, reason, candidates}], unmatched_items: [{item, reason}]}.
A pair needs a code that is unique on both sides. Row reasons: `not_in_store`,
`several_store_items`, `several_supplier_rows`. Item reasons: `no_code`, `no_supplier_row`,
`ambiguous`. `matched_by` lists the store fields that carry the code (`sku`, `barcode`).
`status` compares the new selling price with the store's: `up`, `down`, `same`, `new` (the store
has none) or `no_price`, with its reason (`no_markup`, `other_currency`, `no_cost`). A change
beyond 30 % is `large_change`. `promotion` is `active`, `not_below_price`, `below_cost` or null.
`pricing` says which markup was used: the one fixed at approval (`frozen`), else the current one.

A candidate has {supplier, supplier_code, cost, proposed, reasons, differences}. `reasons` are
`barcode` and `text`; `differences` lists the numbers, sizes and pack counts that only the `product` or
only the `candidate` has; `proposed` is a quantity for the user to confirm, or null.
A comment has {import_id, row_number, differences}, only for the candidates with something that
`differences` above does not say. Each difference has a `kind` (`brand`, `model`, `colour`, `size`,
`pack`) and the value that each description states, copied from it. 503 if the model fails; the
candidates do not depend on it.
A product found by the search has {supplier, supplier_code, cost, proposed, repeated_code}. A code
repeated in its list does not name one product, so it cannot be compared.

A compared product has one presentation per supplier: a code of its lists and how much its saved cost
covers (`quantity` in `unit`: `piece`, `m`, `cm`, `mm`, `m2`, `kg`, `g`, `l`, `ml`), always confirmed by
the user. `description` is the one the user read: when the code later brings a clearly different one,
the supplier is `to_review` until it is sent again. Each supplier has {presentation, cost,
repeated_rows, unit_cost, currency, comparable_cost, old_list, blockers}. `cost` is the saved net cost
with its file, row and list date, `unit_cost` is per base unit in the supplier's currency, and
`comparable_cost` is in the `currency` of the comparison. `cheapest` lists the suppliers with the
lowest one (several when `tie`, none with fewer than two to compare), and `saving_percent` is how much
less the only one costs than the next ("1.7", "<0.1", or null). A supplier with `blockers` is never there: `missing_from_latest_list`, `ambiguous_code` (see `repeated_rows`), `to_review`,
`zero_cost`, `no_exchange_rate`, `units_not_convertible`. A list older than 30 days (`old_list`) only
warns. One rate converts every cost in USD, not the ones saved with each import; `exchange_rate` is
null when no cost needs it, and its `snapshot` is null, with the `error`, when there is no rate.

Each of the `changes` has {import_id, supplier, listed_at, previous_cheapest, lost, product}: the list
that made it, who was the cheapest without it, and the comparison with it. Both use the same rate, so a
new rate alone is never a change. `lost` is {supplier, blockers} when the cheapest changed because that
supplier can no longer be compared, and null otherwise. Only changes of the cheapest are listed.

Both downloads are attachments (`Content-Disposition`) and exist only for approved
sessions (409 otherwise); an unknown `format` is a 422. The XLSX export carries the
rejected rows as a second sheet. Column order and text/number rules are in
`pricor.shared.ports.exporter` and the exporter modules.

`GET /samples` lists the synthetic sample price lists shipped with the package (`id`,
`file_name`, `supplier_name`, `week`, and `title`/`description` keyed by language `en`/`es`);
`GET /samples/{id}` downloads one as XLSX, or 404 `sample_not_found`.

Errors share one body, `{"error": {"code": "...", "message": "..."}}`, with
404 (unknown session), 409 (operation not allowed in this state), 413 (file too
large), 415 (unsupported file type) and 422 (invalid input or unreadable file).
Nothing a model says is ever executed: questions are deterministic and a model
hypothesis is only a suggestion.

Output templates read the first non-empty row as names (blank names become Column N)
and up to five following rows as samples. POST replaces the saved format and leaves
it proposed, never active until PUT confirms every column. GET, POST and PUT return
{name, state, fields, columns: [{index, name, samples, proposal: {source,
proposed_by, confidence}, source}]}; source is null until confirmation. Sources
are field:<name> from fields (the complete product field list, including conversion
and source_row), empty, or constant:<1–200 characters>. Model proposals are validated
and fall back to header heuristics on failure; confidence is uncalibrated. Confirmed
formats affect only product downloads, never the rejected report. Deleting the format
or uploading an unconfirmed replacement restores the standard products format.

Question help is read-only, including for answered questions: only POST /answers
confirms an option. The message is trimmed to 1–500 characters; optional history
contains at most 6 earlier turns of that same question, each at most 1,200
characters. Replies are non-empty and at most 1,200 characters; suggested_option
must be one of that question's option tokens or null. Unknown sessions or unasked
question ids return 404, invalid bodies 422, and unavailable or invalid model
replies 503 with code model_unavailable in the same error envelope.
"""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI

from pricor.importing.application.ask_about_question import AskAboutQuestion
from pricor.assistant.application.ask_assistant import AskAssistant
from pricor.entrypoints.http import (
    assistant, compared_products, export, imports, memory, output_format, preferences, price_report,
    store_match, supplier_markup, suppliers, system, usage,
)
from pricor.entrypoints.http.system import _WarmUp
from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.entrypoints.http.errors import _install_error_handlers
from pricor.entrypoints.web_app import install_web_app


def create_app(
    dependencies: ApiDependencies, extra_routes: Callable[[FastAPI], None] | None = None
) -> FastAPI:
    warm_up = _WarmUp(dependencies.warm_up) if dependencies.warm_up is not None else None

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if warm_up is not None:
            warm_up.start()
        yield

    app = FastAPI(title="Pricor", version="0.1.0", lifespan=lifespan)
    use_case = dependencies.use_case
    reader = dependencies.reader or getattr(use_case, "_reader", None)
    plans = dependencies.plans or getattr(use_case, "_plans", None)
    history = dependencies.history or (
        getattr(dependencies.reports, "_history", None) if dependencies.reports is not None else None
    )
    question_help = AskAboutQuestion(use_case.get, dependencies.question_helper)
    assistant_use_case = AskAssistant(
        dependencies.assistant,
        use_case.get,
        history=history,
        plans=plans,
        reports=dependencies.reports,
        memory=dependencies.memory,
        memory_top_k=max(4, dependencies.memory_top_k),
        comparison=dependencies.comparison,
        product_search=dependencies.product_search,
    )
    _install_error_handlers(app)
    # The order of these calls is the order routes are registered in; keep it.
    app.include_router(output_format.build_router(dependencies))
    app.include_router(imports.build_sheets_router(dependencies, reader))
    app.include_router(memory.build_router(dependencies, plans))
    app.include_router(supplier_markup.build_router(dependencies))
    app.include_router(suppliers.build_router(dependencies))
    app.include_router(compared_products.build_router(dependencies))
    app.include_router(preferences.build_router(dependencies))
    app.include_router(imports.build_router(dependencies, question_help))
    app.include_router(assistant.build_router(assistant_use_case))
    app.include_router(export.build_router(dependencies.exports))
    app.include_router(price_report.build_router(dependencies))
    app.include_router(store_match.build_router(dependencies))
    app.include_router(system.build_router(dependencies, warm_up))
    if dependencies.read_usage is not None:
        app.include_router(usage.build_router(dependencies.read_usage))

    if extra_routes is not None:
        extra_routes(app)
    if dependencies.web_dist is not None:
        install_web_app(app, dependencies.web_dist)
    return app
