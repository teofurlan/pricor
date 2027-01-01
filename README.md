# Pricor

Pricor turns heterogeneous supplier price lists (Excel/CSV) from Argentine stores into one normalized catalog that the store's own system can import. Models propose what each column means and suggest answers to what the file does not say; a deterministic engine runs the resulting plan with exact decimal math, so no model ever touches the numbers.

> The models fill the form, the engine does the math, you approve.

![Two fictional supplier lists go through column roles, questions and exact receipts into one common format](docs/media/pricor-demo.gif)

## How it works

1. **Profile.** Deterministic code finds the header row, number formats and column types.
2. **Classify.** A cascade proposes a role for each column: the fine-tuned Laya classifier (optional), then a general model (GPT-6 Luna in the web app, Gemma in a local setup), then you. A stage settles a column only at or above its calibrated confidence; everything else moves on.
3. **Ask.** Deterministic questions cover what the file does not say: VAT included, price per pack, discounts, currency and exchange rate. Gemma may suggest an answer; nothing is applied until you answer. If you choose one currency and the file has rows in another, Pricor says how many and asks you to confirm before going on.
4. **Calculate.** A closed catalog of operations runs with Python `Decimal`. The preview shows every step from the original cell to the final cost.
5. **Approve and export.** You get the products file plus a rejected-rows report. The approved plan is saved per supplier, so next week's list reuses it and only moved, new or missing columns are asked again.

Around that flow: a price-change report between consecutive lists, a comparison of the net cost per unit of the same product across suppliers (you confirm which rows are the same product and what each cost covers), an output format defined from your own template, and semantic memory for notes you choose to keep.

Pricor is a web app: lists are processed on its server with cloud models through [OpenRouter](https://openrouter.ai): GPT-6 Luna, served by Azure, reads lists, answers questions and points out differences between similar products of two suppliers, and Google's `gemini-embedding-001` indexes saved notes. When a list needs a USD→ARS conversion, the rate can come from [DolarAPI](https://dolarapi.com) or be typed by hand.

**Status:** a research prototype. It has been tested on public lists from six Argentine distributors, not yet with a store using it every week. The classifier comparison and its limits are in [docs/benchmark.md](docs/benchmark.md); on that data most uncertain columns still go to the user, which is the intended behavior.

## Use it

Open Pricor in the browser, with nothing to install, at **[pricor-5j263sdefq-uc.a.run.app](https://pricor-5j263sdefq-uc.a.run.app)** (Google Cloud Run). It is free during the beta; the later price is not decided.

- Each visitor gets an isolated private workspace backed by its own SQLite database and a personal link (`/#w=...`) to resume later; files are never shared across visitors. Anyone can delete their workspace, and their account, from the app.
- After an idle period, the first import can take up to about a minute while the Laya column classifier warms up on CPU.
- Hosted mode (`PRICOR_WORKSPACES_DIR`) enables a lightweight per-IP rate limit by default so public endpoints cannot be flooded; local installs leave it off unless configured.

## Development setup

This section is for working on the code; the product is the web app. It runs the models locally. Requires Python 3.13 with [uv](https://docs.astral.sh/uv/), Node 22 with npm, and [Ollama](https://ollama.com) with the `gemma4:e4b` model pulled (`bge-m3` too for semantic memory).

```text
# 1. Start Ollama with flash attention off (gemma4:e4b crashes with it on the tested setup)
OLLAMA_FLASH_ATTENTION=0 ollama serve

# 2. Build the web app once (the build output is generated, not committed)
npm --prefix web ci
npm --prefix web run build

# 3. Run Pricor: it serves the app and opens your browser
uv run pricor
```

`pricor` listens on `http://127.0.0.1:8000` (a free port is used if 8000 is busy) and opens the app (`/app`) in the browser once the server is up; `/` is the public landing page. Use `pricor --no-browser` to skip the browser, `--port N` to choose the port. If you start it before building the web app, `/` shows how to build it and the API keeps working.

Without Ollama the import still works: Gemma is skipped, you confirm the columns and answer every question yourself, and the page says so.

For front-end development, run `uv run pricor --no-browser` and, in another terminal, `npm --prefix web run dev` (Astro at http://localhost:4321, the app at `/app`; API calls are proxied to port 8000, set `PRICOR_API` to proxy elsewhere).

## Running the tests

```text
uv run pytest                    # backend
npm --prefix web run test        # front end
uv run pytest -m live -s         # opt-in smoke tests against a running Ollama
```

### CI and Cloud Run deploy

GitHub Actions runs backend tests (`uv run pytest -q`) and web tests + build (`npm test` and `npm run build`) automatically on pushes to `main` / `feat/**` / `fix/**` and on pull requests targeting `main` via [.github/workflows/ci.yml](.github/workflows/ci.yml).

[.github/workflows/deploy-cloud-run.yml](.github/workflows/deploy-cloud-run.yml) runs on pushes to `main` (and manual `workflow_dispatch`), executes `ci.yml` first, and deploys to Cloud Run only once the repository variables `GCP_PROJECT_ID`, `GCP_WIF_PROVIDER`, `GCP_SERVICE_ACCOUNT` and `GCP_LAYA_MODELS_GCS_URI` (the Cloud Storage prefix holding the gitignored `models/laya-pricor/` weights) are configured; optional overrides are `GCP_REGION` (`us-central1`) and `CLOUD_RUN_SERVICE` (`pricor`).

#### One server at a time

The deploy sets `--max-instances 1`, but two servers can still overlap: the limit applies to each revision, so during a deploy the old version finishes its requests while the new one already answers, and [Cloud Run can exceed it for a short time](https://docs.cloud.google.com/run/docs/configuring/max-instances-limits). When that happens, neither server can undo what the other one stored, because the bucket decides:

- **Before using its own copy** of the accounts or of a workspace, the server compares its version (the object's generation) with the one in the bucket, and downloads it again if it changed. A workspace deleted on the other server no longer opens.
- **A change is uploaded only over the version it was made on** (`if_generation_match`). If the other server stored something first, a change to the accounts is applied again on the new copy. Two versions of a workspace cannot be merged, so its change is refused with a 409 `workspace_conflict` and the person tries again on the updated copy.
- **When the bucket cannot be reached,** a change to the accounts is refused with a 503. A workspace already on the server keeps working and is uploaded with its next change; one that has to be downloaded answers 503 `workspace_unavailable`, never as if it did not exist.

Two cases remain, both only while two servers overlap. A change saved on one server while the other one is changing the password of the same account can be missing from the workspace that the account gets. And if the bucket fails exactly when an old copy has to be deleted, the other server can still open it until it reads the accounts again.

Raising the limit would not put stored data at risk, but it stays at 1: rate limits are counted per server, and people working on one workspace from two servers would see more refused changes. The price is that heavy traffic waits, or gets a 429, instead of starting another server.

## Configuration

All settings are environment variables; every one has a working default.

| Variable | Default |
|---|---|
| `PRICOR_DB` | `%LOCALAPPDATA%\Pricor\pricor.db` on Windows, `$XDG_DATA_HOME/pricor/pricor.db` if set, otherwise `./pricor.db` |
| `PRICOR_MODEL_PROVIDER` | `ollama` (`ollama`, `gemini` or `openrouter`; the `Dockerfile` sets `openrouter` for the hosted app; a variable on the Cloud Run service overrides it) |
| `PRICOR_OPENROUTER_API_KEY` | unset (required when the provider is `openrouter`) |
| `PRICOR_OPENROUTER_MODEL` | `openai/gpt-6-luna` (any [OpenRouter](https://openrouter.ai/models) model that reads images, supports structured output and lets reasoning be turned off) |
| `PRICOR_OPENROUTER_EMBED_MODEL` | `google/gemini-embedding-001` (saved notes are only found with the embedding model that stored them) |
| `PRICOR_OPENROUTER_TIMEOUT` | `60` (seconds per model call) |
| `PRICOR_OLLAMA_URL` | `http://localhost:11434` |
| `PRICOR_OLLAMA_MODEL` | `gemma4:e4b` |
| `PRICOR_OLLAMA_TIMEOUT` | `180` (seconds per model call) |
| `PRICOR_EMBED_MODEL` | `bge-m3` |
| `PRICOR_MEMORY_TOP_K` | `3` (memories retrieved for Gemma; a positive integer) |
| `PRICOR_LAYA_MODEL` | `models/laya-pricor` |
| `PRICOR_LAYA_DEVICE` | `auto` (CUDA when available, otherwise CPU; `cpu` and `cuda` force one) |
| `PRICOR_CALIBRATION` | the thresholds file shipped in the package (`src/pricor/entrypoints/thresholds.json`) |
| `PRICOR_FX_RATE_TYPE` | `oficial` (rate type suggested for conversion, and used to compare products: `oficial`, `blue`, `bolsa`, `contadoconliqui`, `mayorista`, `cripto`, `tarjeta`) |
| `PRICOR_FX_TIMEOUT` | `10` (seconds per DolarAPI request) |
| `PRICOR_WORKSPACES_DIR` | unset (local single-database mode; set a directory to enable private per-visitor workspaces for hosted demo mode) |
| `PRICOR_WORKSPACES_BUCKET` | unset (when set with `PRICOR_WORKSPACES_DIR`, backs up and restores each workspace's SQLite file in that Google Cloud Storage bucket under `workspaces/<sha256>.sqlite`, and keeps daily usage totals in `usage/daily.json`; a workspace without an account is deleted after 90 days without use, which needs permission to list, update and delete the bucket's objects; without a bucket the totals go to `_usage.json` in the workspaces folder) |
| `PRICOR_ADMIN_EMAIL` | unset (when set with `PRICOR_WORKSPACES_DIR` and `PRICOR_GOOGLE_CLIENT_ID`, that Google account can read the daily usage totals at `GET /usage` with its ID token as a bearer token) |
| `PRICOR_WORKSPACES_MAX_OPEN` | `16` (maximum workspaces kept open in memory before closing the least recently used idle one) |
| `PRICOR_GOOGLE_CLIENT_ID` | unset (when set with `PRICOR_WORKSPACES_DIR`, enables optional "Continue with Google" OIDC sign-in to link a visitor's private workspace to their Google account) |
| `PRICOR_SMTP_HOST` | unset (when unset, password reset links are written to the server log and nothing fails; when set, sends reset emails via generic SMTP before answering; every reset request is answered 3 seconds after it arrives, so the timing does not reveal which emails have accounts) |
| `PRICOR_SMTP_PORT` | `587` (SMTP server port when `PRICOR_SMTP_HOST` is set) |
| `PRICOR_SMTP_FROM` | unset (required when `PRICOR_SMTP_HOST` is set; `From` address on password reset emails) |
| `PRICOR_SMTP_USER` | unset (optional SMTP login username) |
| `PRICOR_SMTP_PASSWORD` | unset (optional SMTP login password) |
| `PRICOR_SMTP_TLS` | `starttls` (`starttls`, `ssl` or `none`; `none` is restricted to unauthenticated loopback relays) |
| `PRICOR_SMTP_TIMEOUT` | `10` (finite positive seconds per SMTP connection) |
| `PRICOR_PUBLIC_URL` | unset (canonical public origin such as `https://pricor.app` used in password reset links; required and must be `https://` when `PRICOR_SMTP_HOST` is set, defaults to the request host locally) |
| `PRICOR_RATE_LIMIT_RPM` | `120` in hosted mode, `0` (off) locally (per-IP requests per minute for general API and public endpoints; `0` disables) |
| `PRICOR_RATE_LIMIT_HEAVY_RPM` | `30` (capped at `PRICOR_RATE_LIMIT_RPM`; per-IP requests per minute for imports, AI questions, templates, warm-up, workspace creation and auth endpoints) |
| `PRICOR_TRUSTED_PROXIES` | `1` in hosted mode, `0` locally (trusted reverse-proxy hops used from the right of `X-Forwarded-For`; `0` uses the direct peer IP) |

`gemma4:e4b` crashes with flash attention on the tested setup (`fattn.cu:110`), hence `OLLAMA_FLASH_ATTENTION=0` in the quick start.

### Models and safety

**Model output is never executed.** A model can only pick a role for a column from a closed list, suggest an answer to a question, or propose a source for an output column. Questions and their options are deterministic, a suggestion is never applied until the user answers, and the import plan is built and run by deterministic code with exact decimal math.

If Ollama is down, slow or returns something invalid, the import continues with the stages that still work (Laya or the keyword heuristics): the user confirms the uncertain columns, every open plan parameter is asked, and the session shows a `model_unavailable` notice.

The confidence thresholds that decide which columns are shown to the user are calibrated on a validation set (`src/pricor/entrypoints/thresholds.json`); a stage without a calibrated threshold keeps a 0.75 placeholder. Method, results and limits are in [docs/benchmark.md](docs/benchmark.md).

**OpenRouter and data retention.** Every request to OpenRouter asks for zero-data-retention endpoints and denies data collection, but `zdr: true` still lets through endpoints that keep prompts to prevent abuse, unless the account forbids it. A hosted deployment also has to set, in the [account privacy page](https://openrouter.ai/settings/privacy):

- "Require ZDR for": **All models**. "Verified ZDR only" leaves GPT-6 Luna without any endpoint.
- Safety Retention exceptions: **OpenAI off**, so GPT-6 Luna runs only on Azure, and **Google on**, because the embedding model used for notes has no other endpoint.
- Every Data Training option off.

Checked against the live service on 2026-12-28.

**Gemini needs the paid service.** A hosted deployment with `PRICOR_MODEL_PROVIDER=gemini` must use a key from a Google Cloud project with an active billing account, and a model with a paid tier (`gemini-3.1-flash-lite`; the code default, `gemma-4-26b-a4b-it`, has none). On the unpaid service Google can use the content to improve its products and have people read it. What each provider keeps is recorded in [docs/model-providers.md](docs/model-providers.md).

### Storage (SQLite)

Sessions, approved supplier plans, the price history, the output format, the changes to the standard columns, the CSV separator, the compared products and memories live in one SQLite file (standard library `sqlite3`, no server). The schema is versioned (`schema_version` table) and migrated at startup; a file written by a newer Pricor is refused. Approving an import stores the plan version, the accepted records and the session state in a single transaction. Plans are never overwritten: each approval adds a version. Prices are stored as exact decimal text.

### Excel percentages

Native Excel percentage cells retain their meaning in XLSX, XLSM and XLS: a stored `0.21` with a percentage format is read as `21.00%`, not `0.21%`. The conversion uses the stored value without rounding to the displayed precision. Ordinary decimal prices, text percentages and CSV cells are unchanged. A literal percent sign (quoted or escaped in a number format) does not scale a number.

## HTTP API

The web app talks to a FastAPI server; the same API can be used directly.

```text
uv run pricor serve --no-browser         # http://127.0.0.1:8000, interactive docs at /docs
uv run uvicorn pricor.entrypoints.wiring:app_from_env --factory --port 8000
```

The import flow and every endpoint are documented in the docstring of [src/pricor/entrypoints/http/app.py](src/pricor/entrypoints/http/app.py) and at `/docs`. Uploads accept `.csv`, `.xlsx`, `.xlsm` and `.xls` up to 20 MB. Errors use one envelope: `{"error": {"code": "...", "message": "..."}}`.

In hosted mode any request that uses the workspace can also answer 503 `workspace_busy` (retry in a second) or 503 `workspace_unavailable`, and any change can answer 409 `workspace_conflict`: another server stored a change first, so this one was not saved. When `POST /imports` streams its progress (`Accept: application/x-ndjson`), that refusal comes as a last `error` line, even after `result`, so read the stream to its end. See [One server at a time](#one-server-at-a-time).

- `POST /sheets` (multipart `file`): inspects a workbook and returns `{"sheets": [...]}` with its sheet names (CSV files return a single sheet named after the file stem). Shares the size limit, allowed extensions and error envelope with `POST /imports`.
- `POST /imports` (multipart `file`, `supplier_name`, optional `sheet`, `language`, `force_first_import` and `note`): `note` is optional free text for this import only, trimmed (blank means none) and at most 1,000 characters (422 otherwise). It reaches the model as untrusted context after the saved memories, never sets an answer by itself, and comes back as `note` (string or `null`) in the session. When the model cites it, the question's `suggestion` has `"cites_note": true` (`memory_ids` keeps only saved-memory ids).
- `GET /imports?limit=20`: the unfinished (not yet approved) imports, most recently changed first, as `{"imports": [{"id", "supplier_name", "file_name", "sheet_name", "status", "mode", "updated_at"}]}`. `limit` is between 1 and 50 (default 20; 422 otherwise).
- `DELETE /imports/{id}`: discards an unfinished import (204). 404 for an unknown session, 409 once it is approved.
- `GET /imports/{id}/sample?limit=5`: returns `{"header": [...], "rows": [[...], ...], "row_numbers": [3, ...]}` with the first data rows of the sheet under their original headers (rows with a price come first; `row_numbers` says which row of the file each one is), skipping preamble, empty, section and total rows as classified by the profiler. `limit` is validated between 1 and 20 (default 5); returns 404 for an unknown session.
- `POST /imports/{id}/answers`: answers a question with `{"question_id": "currency", "option": "ARS"}` and returns the import's state. When that single currency contradicts the file's currency column, the answer is held back: the question stays open and `currency_mismatch` holds `{"chosen": "ARS", "rows": 40, "total_rows": 304, "found": ["USD"], "confirmed": false}`. Send the same option with `"confirmed": true` to apply it anyway; `currency_mismatch` then stays in the state with `confirmed` true. The next list of the supplier asks again. The state also carries `answered_questions` (the question behind each answer, with the text of its options) and `reused_answers` (the ids of the answers that came from the supplier's saved plan; an answer sent in this import leaves the list).
- `POST /imports/{id}/questions/{question_id}/ask`: optional, read-only Gemma help for an open or answered question. Send `{"message": "Does this mean VAT is included?", "history": [{"role": "user", "text": "What is VAT?"}, {"role": "model", "text": "A tax on the price."}]}`. The message is trimmed and must have 1–500 characters; the optional history holds at most 6 earlier turns of the same question (`user` or `model`), each at most 1,200 characters. Returns `{"reply": "...", "suggested_option": "yes"}` (or `null` for no suggestion) in the import's question language. Replies are non-empty and at most 1,200 characters, and suggestions must match an existing option token. Unknown sessions or unasked questions return 404; invalid bodies 422; unavailable models or invalid model replies 503 with code `model_unavailable`. The conversation is untrusted context, never executed or saved as memory; only `POST /imports/{id}/answers` confirms an answer and changes the plan.

### Which group tried the demo (`POST /events`)

Each tester group gets its own link, `/?g=<group id>`. The web app keeps the id for the browser session, removes it from the address bar and reports how far the group got with `POST /events`, body `{"event": "visit" | "import_started" | "approved" | "downloaded", "group": "<id>" | null}`. The answer is `204` with no body; an unknown event is `422` (`invalid_input`). A `group` that does not match `^[a-z0-9_-]{1,40}$` is recorded as `-`. The endpoint is public: it needs no workspace cookie and never creates a workspace.

Every accepted event writes one INFO line through the `pricor.events` logger and nothing else (no IP, user agent, workspace token or hash, file or supplier names):

```text
pricor_event event=approved group=grupo-1
```

The landing page (`/`) uses the same endpoint, always without a group: `landing_visit` when the page opens. An old link that only passes through to `/app` is not counted here, and a page the browser loads in advance counts only once the visitor opens it. Bots that run scripts are counted too.

The price sign page (`/carteles`) uses the same endpoint, always without a group: `signs_visit` when the page opens, `signs_list_loaded` when a visitor's own list opens and `signs_printed` when they press print. The built-in example counts only as a visit. The list itself, its size and its file name are never sent. These are counts of actions, not of people, and pressing print does not prove that a page came out.

It says which group arrived and how far it got, not which person. To read the lines from Cloud Run logs:

```text
gcloud logging read 'textPayload:"pricor_event"' --project pricor --limit 200
```

### Keeping the model loading (`POST /warm-up`)

The web app calls `POST /warm-up` once per page load and sends it again while the answer is `loading` (at most 5 requests, about ten minutes), so a request stays open for the whole load; any other answer or a failure ends it. The endpoint waits (up to 120 seconds) for the Laya warm-up that starts with the server, and answers `200` with `{"models": "ready" | "loading" | "unavailable"}`: `loading` when the wait ran out, `unavailable` when no warm-up is configured or it failed. It never starts a second load and never answers with a model error. It exists because Cloud Run throttles the CPU outside requests, so the background load only crawls until a request is open. The endpoint is public: it needs no workspace cookie and never creates a workspace.

### Creating an account

A new account is created only with `terms_version`, the current version of the terms of use and the privacy policy, which is stored with the date and deleted with the account. The version is `TERMS_VERSION` in `src/pricor/entrypoints/workspace_accounts.py` and in `web/src/shared/terms.ts`; change both when either text changes. Existing accounts are not asked again.

- `POST /workspace/sign-up`, body `{"email", "password", "terms_version"}`: returns `{"status": "linked", ...}`; 422 `terms_required` when the version is missing or old.
- `POST /workspace/google`, body `{"credential", "resolution", "terms_version"}`: signs in, or creates the account. A Google account that Pricor does not know gets `{"status": "terms_required", "account": {"email"}}` and creates nothing until the credential is sent again with the version.

### Changing the password and linking Google

Both `POST` bodies carry `token`, the one in the workspace link; it must match the cookie (409 `workspace_changed` otherwise).

- `POST /workspace/password`, body `{"token", "new_password", "password" | "credential"}`: changes the password of the signed-in account, or creates one for an account that only has Google. The proof is the current password or a new sign-in with the linked Google account. A change gives the workspace a new link and cookie, so every other device is signed out, and cancels pending reset links; creating the first password keeps the link. Returns `{"status": "changed" | "created", "link", "account"}`; 409 `account_required` when the workspace has no account.
- `POST /workspace/google/link`, body `{"token", "credential", "password"}`: adds Google as a second way into a password account. The Google email must be the account's (409 `google_email_mismatch`). Returns `{"status": "linked", "link", "account"}`.
- `DELETE /workspace/google`: unlinks Google and returns the workspace as it is left. 409 `password_needed` when Google is the only way in, so nobody is locked out of their account.

### Preferences (`/preferences`)

`GET /preferences` returns `{"csv_delimiter": "comma" | "semicolon" | null}` (`null`: never chosen) and `PUT /preferences` saves it with the same body. It is stored with the workspace, so it follows the account to every browser. It changes no download by itself: the web app sends `delimiter` with each one. A visitor without an account keeps the choice in the browser. A choice the account could not save stays in the browser too, and is sent again the next time the app opens.

### Deleting a workspace and its account (`POST /workspace/delete`)

Body `{"token": "<workspace token>", "password": "..." | "credential": "<Google ID token>"}`. `token` is the one in the workspace link and must match the cookie (409 `workspace_changed` otherwise), so a page left open cannot delete the workspace another tab switched to. A workspace without an account needs no proof; one with an account needs its password or a new sign-in with its Google account (`account.sign_in_methods` in `GET /workspace/current` says which), or the answer is 403 `confirmation_required`.

It waits for the requests in progress, removes the account's rows (email, password, Google link and reset links), revokes the token on this server and in the backup, and then deletes the workspace's file and its copy in the bucket. The answer is `{"status": "deleted"}` and the cookie is cleared. There are two failures, both 503: `delete_unavailable` when nothing was deleted, and `delete_incomplete` when the workspace no longer opens but a copy is left; sending the same request again deletes it, and the 90-day clean-up does it otherwise. The deletion holds on every server that uses the bucket; see [One server at a time](#one-server-at-a-time).

A bucket with soft delete keeps deleted objects for its retention time. The app tells the reader that backup copies are gone within 7 days, so keep the retention at 7 days or less, or change that text (`delete.final`).

### Rate limiting (hosted mode)

When `PRICOR_WORKSPACES_DIR` is set, a lightweight in-memory per-IP sliding-window limiter protects public and API endpoints (`PRICOR_RATE_LIMIT_RPM`, default 120/min for general calls and `POST /events`; `PRICOR_RATE_LIMIT_HEAVY_RPM`, default 30/min for `POST /imports`, AI questions, templates, `POST /warm-up`, workspace creation and deletion, sign-in, and password or Google changes). Static assets, `/config` and `/samples` are exempt. Exceeded limits return `429` with `Retry-After` and the standard error envelope (`"code": "rate_limited"`). Set `PRICOR_RATE_LIMIT_RPM=0` to disable it.

### Exports

`GET /imports/{id}/output-preview?limit=10` returns `{"header": [...], "rows": [[...], ...], "total": 1057}`: the first rows (1 to 50) of the products file as text, with the columns, names, order and values the CSV download has. It works from `ready_for_preview` on, so the file can be checked before signing, and saves nothing (409 while questions are open). `columns` in the same response lists the standard columns this list brings, hidden ones included, as `{"field", "name", "standard_name", "visible"}`; it is `null` when the store has a confirmed format of its own. `selling_price_currencies` lists the currencies of the selling prices in the whole file (`["ARS"]`, or `["ARS", "USD"]` when some rows were not converted); it is `null` when the file has no selling price.

Once a session is approved, `GET /imports/{id}/export?format=csv|xlsx` returns the products and `GET /imports/{id}/rejected?format=csv|xlsx` the rejected-rows report (409 before approval). `GET /imports/{id}/report/export` takes the same options.
- CSV delimiter: all of these (and the combined export, as a `delimiter` body field) accept `delimiter=comma|semicolon` (default `comma`, so existing callers get the same bytes). `semicolon` is for Excel with a `;` list separator (es-AR) and for store systems that expect `;`; it also writes decimals with a comma. It is ignored for `xlsx`; any other value is a 422 `invalid_input`. XLSX stays the recommended download for Excel.
- `POST /imports/combined-export` with `{"session_ids": ["<id>", ...], "format": "csv|xlsx", "kind": "products|rejected", "delimiter": "comma|semicolon"}` (`kind` defaults to `products`, `delimiter` to `comma`): one file with the rows of 1–50 distinct approved imports in the given order and a `supplier` column first. Unknown id 404, not approved or approved with different output formats 409, empty or duplicate ids 422. Downloads as `pricor-combined-<n>-files-products|rejected.<ext>`.

- Standard columns, in this order: `supplier_code, description, unit_cost_net, currency, vat_rate, units_per_pack, barcode, suggested_retail_price`, then `source_row` (the row number in the supplier's file). The rejected report is `source_row, reasons`, then the original cells under the file's own headers.
- The store can hide, rename and reorder the standard columns with `PUT /output-format/standard-columns` and `{"columns": [{"field": "supplier_code", "visible": true, "name": "SKU"}]}`, usually the `columns` of the preview in the order wanted. Only the changes are remembered, for every supplier and later list: a column nobody touched still appears when a list brings a value for it. Names are at most 100 characters and unique ignoring case, no name means the standard one, and at least one column that every list has must stay visible (422 otherwise). `GET` returns `{"customized": true, "hidden": [...], "names": {...}}` and `DELETE` undoes every change (204). An approved import keeps the columns it was approved with; a combined file uses those of the last import in the request. A confirmed format of the store's own (below) takes precedence, and the changes apply again when it is removed.
- CSV: UTF-8 with BOM, `,` delimiter, CRLF, RFC 4180 quoting, `.` as decimal separator, values written as exact text (`855.00`). With `delimiter=semicolon` the fields are separated by `;` and the numbers Pricor writes use `,` as decimal separator (`855,00`), with the same quoting, BOM and formula protection: Excel with a `;` list separator (es-AR) splits the columns and reads the numbers by default. Codes, descriptions and the original cells of the rejected report stay as they are, and so does a number in a column of type text. Excel drops the leading zeros of codes in CSV files it opens directly: use the XLSX export for that.
- XLSX: sheets `Products` and `Rejected rows` (the standalone rejected report has only the second one). Codes, barcodes and original cells are text cells; prices and rates are numeric cells. A number with more than 15 significant digits is written as text instead of being rounded.
- Text that spreadsheet software could run as a formula (`=`, `+`, `-`, `@` at the start) is stored as text in XLSX and prefixed with `'` in CSV; plain numbers such as `-123` are left alone.

### Output format from a template

Upload a CSV/XLS/XLSX template to define the products file your store needs. There is one format for the whole store, shared by all suppliers and imports. The first non-empty row supplies the column names, in their original order; blank names become `Column N` (1-based). Up to five following rows are samples; the number of columns comes from the header and those samples only. An empty file returns 422. The optional `sheet` selects a workbook sheet.

- `POST /output-format` (multipart `file`, optional `sheet`; also accepts a `.pdf`, whose first table gives the headers, and only this endpoint does — the price-list upload stays CSV/Excel) returns 201 and **replaces** the saved template in `proposed` state. It is not active yet.
- `GET /output-format` returns 200 with the saved format, or 404 if absent.
- `PUT /output-format/mapping` confirms every column with `{"sources": ["field:supplier_code", "empty", "constant:My store"]}` in column order. A wrong count, unknown field or invalid constant returns 422 without changing the saved format; no saved format returns 404. Fixed text must be non-blank and 1–200 characters; it is preserved verbatim.
- `PUT /output-format` saves a column list the user defined, already confirmed: `{"columns": [{"name": "SKU", "source": "field:supplier_code", "template_index": 0}]}`. The products file then has exactly these columns, in this order; every other field is left out. Names are required, at most 100 characters and unique ignoring case. `template_index` (optional) links a column to a column of the saved template so it keeps its samples and proposal; columns added by hand have none and `proposed_by: "user"`. An invalid list returns 422 without changing the saved format. A list with no template column has an empty `name`. Each column also takes an optional `kind` (`text`, `description`, `code`, `number` or `price`; absent or `null` uses the one the source suggests, an unknown kind or a non-numeric number/price constant returns 422): code is written as text, price as a number rounded half-up to 2 decimals. Every format body carries `"fit": {"matched", "total", "unmatched": [names], "mismatch"}`: `mismatch` is true when the template is `proposed` and fewer than half of its columns (at least 2) were recognised as product fields.
- `DELETE /output-format` removes the format and returns 204.

POST, GET and both PUTs return the same shape:

```json
{
  "name": "template.xlsx",
  "state": "proposed",
  "fields": ["supplier_code", "description", "unit_cost_net", "currency", "vat_rate", "units_per_pack", "barcode", "suggested_retail_price", "unit_cost_net_converted", "fx_rate", "fx_source", "fx_date", "source_row"],
  "columns": [{"index": 0, "name": "SKU", "samples": ["001"], "proposal": {"source": "field:supplier_code", "proposed_by": "gemma", "confidence": 0.8}, "source": null}]
}
```

Each source is `field:<name>` from `fields`, `empty`, or `constant:<text>`. Gemma proposes a source with structured output checked against this closed list; invalid replies or an unavailable Gemma fall back to deterministic header heuristics (`proposed_by: "heuristics"`; unmatched names propose `empty`). Confidence is an uncalibrated estimate, not a measured probability. The model never executes anything or activates a mapping: review every column, enter or edit fixed values, then confirm. A field may feed more than one output column. Two more sources can only be chosen by the user, and only while a markup is set: `field:selling_price`, calculated from the cost converted to pesos when the list was converted and from the original cost otherwise, and `field:selling_price_currency`, the currency of that price. `field:currency` is always the currency of the original cost. After confirmation, `state` is `confirmed` and each column's `source` holds its confirmed value; proposals remain visible for comparison.

A confirmed format changes only the product CSV/XLSX columns, names and order, using the existing exact number/text and formula-safety rules. Unavailable optional fields and `empty` sources yield empty cells; fixed values are text. Without a confirmed format, exports use the standard format. Uploading a new template returns exports to the standard format until confirmation; deleting also restores it. An approved import keeps the layout that was in force when it was approved: changing or removing the format later never changes its downloads. Rejected-row downloads and the XLSX rejected sheet never change.

### Saved suppliers

- `GET /suppliers` returns `{"suppliers": ["..."]}` (saved supplier names with an approved plan).
- `GET /suppliers/details` returns `{"store_markup_percent", "suppliers": [{name, last_import_at, import_count, plan_versions, markup_percent, store_links_count, sessions_count, compared_products_count, notes}]}`. `compared_products_count` is in how many compared products the supplier takes part.
- `POST /suppliers/rename` with `{"supplier": "Old", "new_name": "New"}` updates the name across plans, price history, markup, store links, notes, sessions and compared products (404 `supplier_not_found`, 409 `supplier_already_exists`).
- `POST /suppliers/merge` with `{"source": "Dup", "target": "Main"}` moves price history, notes and sessions to `target`; `target` wins on plan, markup and conflicting store links (inheriting markup and non-conflicting links when absent). In compared products, `source`'s presentations move to `target`; where both take part, `target`'s stays and `source`'s is removed. The response is the summary of `target` plus `compared_products_kept`, the number of products where that happened.
- `DELETE /suppliers?supplier=NAME` deletes all data associated with that supplier (plans, price history, markup, store links, supplier-linked notes, sessions and its presentations in compared products) while keeping general notes and the compared products themselves, and returns 204.

### Compared products

One product across suppliers, and who is the cheapest. The user says which row of each supplier is the product and how many units its saved cost covers; Pricor can suggest rows, but nothing is paired or assumed. The "Comparar proveedores" section of the web app uses it.

- `POST /compared-products` with `{"name": "Cinta", "presentations": [{"supplier": "Alfa", "supplier_code": "A1", "description": "Cinta aisladora 20 m", "quantity": "10", "unit": "piece", "equivalent": false}]}` returns 201 and `{id, name, presentations}`. `quantity` and `unit` (`piece`, `m`, `cm`, `mm`, `m2`, `kg`, `g`, `l`, `ml`) are required: 422 without them, for a supplier that appears twice, or for a code that is in none of its approved lists. `description` is the one the user read. Send `seen` (`{supplier, supplier_code, version}` of the candidates on screen) to be refused with 409 `candidates_changed` when the lists changed meanwhile.
- `PATCH /compared-products/{id}` with `{"name"}` renames it, and `DELETE /compared-products/{id}` deletes it (204).
- `PUT /compared-products/{id}/presentation` with one presentation adds that supplier, changes what the store buys from it, or confirms it again. `DELETE /compared-products/{id}/presentation?supplier=NAME` removes only that supplier.
- `GET /compared-products/search?q=TEXT` finds products in the latest approved list of every supplier, or of one with `&supplier=NAME` (422 if it is unknown). Every word typed has to be in the description or the code, as a whole word or as the start of one; a whole code or barcode also works. It returns `{"total", "products": [{supplier, supplier_code, cost, proposed, repeated_code}]}` with the best `limit` rows (20 by default, 50 at most). A `repeated_code` appears more than once in its list, so it cannot be compared.
- `GET /compared-products/candidates?supplier=NAME&supplier_code=CODE` suggests rows of the other suppliers' latest approved lists that may be the same product, best first, without calling a model and without saving anything. Each one has its `cost`, the `reasons` it was found (`barcode`: both rows have the same valid barcode, and not one of those reserved for internal use; `text`: the descriptions are alike), the numbers, sizes and pack counts that only one of the two descriptions has (`differences`) and, when the row says it clearly ("CAJA X50"), a `proposed` quantity to confirm. Without a good candidate the list is empty. 422 for an unknown supplier or code, or for a code repeated in the list. `version` changes when those rows are no longer the same.
- `POST /compared-products/candidates/comments` with `{"supplier", "supplier_code"}` asks the model what sets those candidates apart, and saves nothing. It is a separate request because it takes about two seconds and costs a model call. It returns `{"comments": [{import_id, row_number, "differences": [{kind, product, candidate}]}]}`, only for the candidates with something that their own `differences` do not say. `kind` is `brand`, `model`, `colour`, `size` or `pack`; `product` and `candidate` are copied from each description, and a difference that only one of them states is dropped. The model receives the descriptions only. 503 `model_unavailable` if it fails or its reply breaks the contract. How well it does is in [docs/candidate-search.md](docs/candidate-search.md).
- `GET /compared-products` and `GET /compared-products/{id}` return the comparison. Each supplier has its saved net `cost` (with file, row and list date), `unit_cost` per base unit in its own currency, `comparable_cost`, `old_list` (over 30 days; only a warning) and `blockers`. `cheapest` is a list: several suppliers in a tie, none with fewer than two to compare.
- `blockers` say why a supplier cannot be the cheapest: `missing_from_latest_list` (the last known cost is still returned), `ambiguous_code` (repeated in the list, see `repeated_rows`), `to_review` (the code now brings a clearly different description), `zero_cost`, `no_exchange_rate` and `units_not_convertible`.
- One current rate converts every cost in USD, whatever rate each import saved. The default is `PRICOR_FX_RATE_TYPE`, selling side; choose another one with `?rate_type=blue&side=compra` or `?rate=1420,50`. `exchange_rate` returns it with its type, date and source, or `null` when no cost needs it.
- `GET /imports/{id}/cheapest-changes` lists the compared products whose cheapest supplier that list changes, whether it is under review or approved, also when it is the first of its supplier. It saves nothing. The other suppliers count with the lists they had at that date, and both sides use the same default rate, so a new rate alone is never a change. It returns `{exchange_rate, "changes": [{import_id, supplier, listed_at, previous_cheapest, lost, product}]}`: `product` is the comparison with the list, and `lost` is `{supplier, blockers}` when the previous cheapest can no longer be compared (for example, it is missing from the new list), or `null`.
- `GET /compared-products/changes` returns the same for the lists approved in the last 7 days: the last change of each product, unless a later list undid it.

An unknown product is a 404 `compared_product_not_found`, and a supplier that is not in it a 404 `presentation_not_found`.

### Semantic memory

Memories are created only when you explicitly save a note or accept a Gemma suggestion ("Save as a note"); Pricor never creates them automatically. Relevant memories are retrieved as context for later Gemma suggestions, which cite the notes they used. Embeddings come from Google's `gemini-embedding-001` through OpenRouter in the web app, or from `bge-m3` through Ollama in a development setup (`ollama pull bge-m3`).

- `GET /memories` lists memories.
- `POST /memories` creates a note with `{"text": "...", "supplier_name": "..."}` or saves an accepted Gemma suggestion with `{"session_id": "...", "question_id": "..."}`.
- `PATCH /memories/{id}` replaces its text with `{"text": "..."}`.
- `DELETE /memories/{id}` deletes it and returns 204.

## Laya column classifier (optional)

The column classifier can be fine-tuned locally on a CUDA GPU (about 6 GB of VRAM). The base install does not include torch; the `laya` extra adds `laya==0.4.6` and the CUDA 12.6 build of torch 2.14.1:

```text
uv sync --extra laya
uv run python -c "import torch; print(torch.cuda.is_available())"
```

How the training data is built, how the split by distributor works and how to train and evaluate are in [tools/laya/README.md](tools/laya/README.md). Fine-tuned weights are not published.

With the extra installed and a fine-tuned model in place, Laya is the first stage of the cascade (Laya, then Gemma, then the user). Without the extra or the model the Laya stage is skipped, the session shows a `model_unavailable` notice saying why, and the keyword heuristics take its place as the first stage.

## Research corpus and benchmark

The benchmark and the Laya training use public price lists that distributors link from their own websites. Only their URLs ([data/sources.json](data/sources.json)) and hand-assigned column labels (headers only) are committed; the files themselves are downloaded locally into the gitignored `data/raw/`:

```text
uv run python -m tools.corpus.download                 # one request per listed file
uv run python -m tools.corpus.simulate_week <file>     # a clearly labeled SIMULATED "next week" list
uv run python -m tools.benchmark --help                # collect, calibrate, compare cascades, write docs/benchmark.md
uv run python -m tools.matching label                 # a page to label by hand which products are the same (answers stay in data/raw)
uv run python -m tools.matching evaluate              # how well the candidate search does on those answers (docs/candidate-search.md)
```

## Project layout

The backend follows a hexagonal (ports-and-adapters) architecture sliced by feature: `domain` has no I/O, each feature slice holds its own `application/`, `ports/` and `adapters/`, and `tests/test_layering.py` enforces the dependency rules and forbids flat top-level layer packages. See [CONTRIBUTING.md](CONTRIBUTING.md) and [docs/architecture/pricor-hexagonal.html](docs/architecture/pricor-hexagonal.html).

| Path | Content |
|---|---|
| `src/pricor/domain` | Pure core (stdlib only): profiling, plan, operations catalog, FX, price reports and the exact `Decimal` engine |
| `src/pricor/importing` | First import, plan reuse, classifier cascade, questions, readers (CSV/XLSX/PDF), SQLite store and FX providers |
| `src/pricor/export` | Product and rejected-row CSV/XLSX exporters and output-format templates |
| `src/pricor/price_report` | Price-change reports, recent activity and report exporters |
| `src/pricor/comparison` | Compared products: storage, net cost per supplier and the cheapest one |
| `src/pricor/memory` | Semantic memory management, SQLite memory store and embedders |
| `src/pricor/assistant` | In-app assistant use case and Gemma adapter |
| `src/pricor/workspaces` | Hosted-workspace adapters: Google OIDC sign-in, SMTP password reset and GCS backup |
| `src/pricor/shared` | Shared application errors, multi-slice ports, chat clients (Gemini/OpenRouter/Ollama) and CSV/XLSX writing helpers |
| `src/pricor/entrypoints` | FastAPI HTTP routers, CLI, web host and `wiring.py` (composition root) |
| `web` | Astro + React + TypeScript front end organized by feature (English and Spanish) |
| `tools` | Corpus download, Laya training, the benchmark and the labeled product pairs |
| `tests` | Backend and tooling tests, plus opt-in live tests against Ollama |

## License

Copyright 2026 The Pricor Authors. Licensed under Apache-2.0; see [LICENSE](LICENSE).
