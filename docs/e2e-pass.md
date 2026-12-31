# End-to-End Pass with Real Supplier Lists

## Pass 2 — 2026-12-22 (Full 10 real lists + 9 simulated week-2 lists, #28)

Isolated Pricor instance on port `8799` backed by a fresh temp SQLite database (`PRICOR_DB` outside the repo), never touching the user's real database.

### Environment

- **Server:** `uv run pricor --no-browser --port 8799` (`GET /config` → `{"model_provider": "ollama", "demo": false, "workspaces": false}`)
- **Models available:** Isolated Ollama (`OLLAMA_FLASH_ATTENTION=0`, `gemma4:e4b`, `bge-m3:latest`), Laya classifier active (`PRICOR_LAYA_DEVICE=cpu`, `PRICOR_PRELOAD_MODELS=1`), `PRICOR_OLLAMA_TIMEOUT=180`
- **Lists tested:** All **10 real supplier lists** across 6 distinct Argentine distributors under `data/raw/` (2026-10-13 snapshots) plus **9 simulated week-2 lists** (every readable list exercised end-to-end through `POST /sheets`, `POST /imports`, header choice, column roles, plan questions, preview, pre-sign price report, approval, CSV/XLSX exports with `,` and `;`, rejected-row exports, post-approve report & exports, `GET /activity`, and `POST /imports/combined-export`).

### Per-list results

| Supplier & file | Mode | Upload / key steps | Totals (accepted / rejected) | Exports (CSV / XLSX / rejected) | Price report (pre-sign = post-approve) | Findings & severity |
|---|---|---|---|---|---|---|
| **Bulonera Camba** (`completa-lista-formato-sabana_2026-10-04.xlsx`, 2 sheets) | `first_import` | 318.9 s upload, 254.9 s `PUT /roles` | 10,313 / 28 (empty `Referencia interna`) | 200 / 200 / 200 (ES reasons) | n/a | **Medium:** High first-import + `PUT /roles` latency locally; `simulate_week` needed `--price-col 4` because sole price column is named `Precio de venta`. |
| **Bulonera Camba** (`...-SIMULATED-week2.xlsx`) | `reuse` | 4.4 s (`ready_for_preview`), 2 moved cols | 10,316 / 28 | 200 / 200 / 200 (ES reasons) | Identical: +4,928 / -1,251 / 8 new / 5 disc / 1 anom / median `+3.63%` | Matches manifest exactly (`4,928` up, `1,251` down, `8` added, `5` removed, `1` anomaly). |
| **Dipel — Lista 000** (`LISTA_000.xlsx`) | — | 5.7 s (`422 unreadable_file`) | — | — | — | Expected rejection (password-protected workbook); server message stays English, localized by web `serverText.ts`. |
| **Dipel — Página Web** (`LISTA_PAGINA_WEB.xlsx`) | `first_import` | 544.5 s upload (`model_unavailable` timeout on Gemma stage), 5.1 s roles | 4,633 / 150 (`#N/A` in `PRECIO LISTA`) | 200 / 200 / 200 (ES reasons) | n/a | **High/Medium:** Gemma column-classification timed out at 180 s (`model_unavailable`); clean fallback allowed approval. |
| **Dipel — Página Web** (`...-SIMULATED-week2.xlsx`) | `reuse` | 2.9 s (`ready_for_preview`), 3 changes | 4,636 / 150 | 200 / 200 / 200 (ES reasons) | Identical: +2,218 / -557 / 8 new / 5 disc / 1 anom / median `+3.65%` | Clean reuse and localized Spanish rejected-row export. |
| **Dipel — Haga su pedido** (`HAGA_SU_PEDIDO.xlsx`) | `first_import` | 268.1 s upload, 114.7 s roles | 4,704 / 79 (`#N/A` in `PRECIO LISTA`) | 200 / 200 / 200 (ES reasons) | n/a | **Medium:** Assigning `retail_price` to `PRECIO VENTA` is not persisted into `ImportPlan` steps (`plan_roles.py` / `plan_builder.py`). |
| **Dipel — Haga su pedido** (`...-SIMULATED-week2.xlsx`) | `reuse` | 2.1 s (`ready_for_preview`), 2 moved cols | 4,707 / 79 | 200 / 200 / 200 (ES reasons) | Identical: +2,218 / -557 / 8 new / 5 disc / 1 anom / median `+3.65%` | **Medium:** `PRECIO VENTA` silently reverted from `retail_price` to `ignore` on reuse. |
| **Dipel — Precio Sugerido** (`PRECIO_SUGERIDO_AL_PUBLICO.xlsm`) | `first_import` | 1.7 s upload (`header_choice_required`), 130.7 s `PUT /header(14)`, 138.3 s roles | 4,633 / 0 (82 empty + 11 preamble skipped) | 200 / 200 | n/a | **High:** Profiler picked row 5 (contact/WhatsApp preamble row) with `conf=0.96` (`ambig=True`) instead of the real header at row 14. |
| **Dipel — Precio Sugerido** (`...-SIMULATED-week2.xlsx`) | `reuse` | 1.9 s upload (`header_choice_required`), **32.2 s `PUT /header(14)`** | 4,636 / 0 | 200 / 200 | Identical: +2,192 / -584 / 8 new / 5 disc / 1 anom / median `+3.56%` | **High:** Reuse forced `header_choice_required` again despite saved plan; `PUT /header` re-ran Laya + Gemma (~32 s) on an empty column and returned an **English** rationale on a `language=es` session (`reuse_supplier_plan.py` omits `language` in `run_cascade`). |
| **Distribución Masiva** (`ferreteria.xls`) | `first_import` | 18.3 s upload, 130.0 s roles, 6.2 s `POST /questions/.../ask` | 1,057 / 0 | 200 / 200 | n/a | Question helper (`POST /questions/price_includes_vat/ask`) answered cleanly in Spanish in 6.2 s. |
| **Distribución Masiva** (`...-SIMULATED-week2.xlsx`) | `reuse` | 1.8 s (`ready_for_preview`), 2 moved cols | 1,060 / 0 | 200 / 200 | Identical: +514 / -118 / 8 new / 5 disc / 1 anom / median `+3.88%` | Clean reuse. |
| **DistriLap Computación** (`lista_computacion-electronica.xlsx`) | `first_import` | 0.3 s upload (`header_choice_required`), 52.9 s `header(None)`, 139.5 s roles | 7 / 0 (5 section rows skipped) | 200 / 200 | n/a | **Medium:** `GemmaPlanAdvisor` threw `ModelSchemaError` (`invalid value 'no' for parameter 'vat_rate'`) after 100 s; `simulate_week` cannot run on headerless sheets. |
| **DistriLap Computación** (`...-SIMULATED-week2.xlsx`) | `reuse` | 0.3 s upload (`header_choice_required`), 0.04 s `header(None)` | 8 / 0 (5 section rows skipped) | 200 / 200 | Identical: +3 / -2 / 2 new / 1 disc / 1 anom / median `+1.66%` | **High:** Reuse forced `header_choice_required` again even though W1 saved a headerless plan. |
| **DistriLap Librería** (`lista_libreria.xlsx`, default upload) | — | 3.7 s (`422 not_a_price_list`) | — | — | — | **High (blocker for weekly flow):** 5,675-row real headerless list rejected as `unsure` (`no_codes`) because `_is_code_like` in `price_list_check.py` ignores `CellKind.INTEGER` codes without leading zeros. |
| **DistriLap Librería** (`lista_libreria.xlsx`, `continue_anyway=true`) | `first_import` | 2.0 s upload (`header_choice_required`), 273.8 s `header(None)`, 188.6 s roles | 5,368 / 0 (307 section rows skipped) | 200 / 200 | n/a | Cleanly skipped 307 section rows once overridden. Minor: Gemma suggested `USD` (0.8, uncalibrated) for `$`-prefixed ARS prices (not auto-applied). |
| **DistriLap Librería** (`...-SIMULATED-week2.xlsx`) | `reuse` | Default blocked (`422 not_a_price_list`); override 1.5 s (`header_choice_required`), 3.0 s `header(None)` | 5,371 / 0 (307 section rows skipped) | 200 / 200 | Identical: +2,587 / -628 / 8 new / 5 disc / 1 anom / median `+3.69%` | **High:** Both the false `not_a_price_list` rejection AND `header_choice_required` repeat on week-2 reuse for an already-approved supplier. |
| **Electricidad Emilio** (`lista.xlsx`) | `first_import` | 460.4 s upload, 62.4 s roles | 2,770 / 1,356 (test harness chose `CODIGO`; Laya correctly preferred `COD_PROV`) | 200 / 200 / 200 (ES reasons) | n/a | **Medium:** `GemmaPlanAdvisor` threw `ModelSchemaError` (`invalid value '21' for parameter 'vat_rate'`) after 31 s. |
| **Electricidad Emilio** (`...-SIMULATED-week2.xlsx`) | `reuse` | 2.2 s (`ready_for_preview`), 2 moved cols | 2,773 / 1,356 | 200 / 200 / 200 (ES reasons) | Identical: +1,279 / -290 / 8 new / 5 disc / 1 anom / median `+3.66%` | Clean reuse and localized Spanish rejected-row export. |
| **Megamayorista Librería** (`Lista-Libreria.xlsx`) | `first_import` | 36.7 s upload, 41.2 s roles | 4,350 / 0 | 200 / 200 | n/a | Clean first import after GPU VRAM freed. |
| **Megamayorista Librería** (`...-SIMULATED-week2.xlsx`) | `reuse` | 5.1 s (`ready_for_preview`), 2 moved cols | 4,353 / 0 | 200 / 200 | Identical: +2,057 / -510 / 8 new / 5 disc / 1 anom / median `+3.62%` | Clean reuse; 12 ambiguous duplicate codes surfaced. |

### Cross-list checks

- **`GET /activity`:** HTTP 200 with `18` approved imports across `9` distinct suppliers.
- **`POST /imports/combined-export` (all 9 week-2 sessions):**
  - Products CSV: `200`, 3,063,501 B (`6.02 s`); XLSX: `200`, 1,599,322 B (`16.35 s`).
  - Rejected rows (4 sessions with rejections): CSV `200`, 248,955 B; XLSX `200`, 85,549 B.
- **Rejected-rows export localization (#123):** Confirmed in Spanish for every tested list (`"PRECIO LISTA: no es un número: '#N/A'"`, `"Referencia interna: la celda está vacía y hace falta el código de producto"`).
- **Server memory growth:** Pricor's Python process reached ~3.7 GB private memory after 15 consecutive imports on the local machine; restarting against the same SQLite database restored normal responsiveness.

### Ranked friction points logged as issues

1. **High — `#144` False `not_a_price_list` (`no_codes`) on headerless integer-code lists, repeating on reuse (`DistriLap Librería`):** `_is_code_like` in `src/pricor/domain/price_list_check.py` excludes `CellKind.INTEGER` values without leading zeros, rejecting a 5,675-row real list on both week 1 and week 2 reuse (and `ReuseSupplierPlan.start` runs the check even when a saved plan exists for the supplier).
2. **High — `#145` Plan reuse re-asks `header_choice_required`, re-runs cascade on empty columns, and drops `language` (`Dipel Precio Sugerido`, `DistriLap`):** `ReuseSupplierPlan` does not reuse `stored.fingerprint.header_row` before `_begin`, calls `run_cascade` on unmatched/empty columns (costing ~32 s on week 2), and omits `language=session.language` so Gemma rationales return in English.
3. **High — `#146` Header profiler prefers a contact/WhatsApp preamble row (`conf=0.96`) over the real header row (`PRECIO_SUGERIDO_AL_PUBLICO.xlsm`):** Row 5 (phone numbers) scored `0.96` against row 14 (`CODIGO / DESCRIPCION / MARCA / RUBRO / PRECIO SUGERIDO`).
4. **Medium — `#147` `GemmaPlanAdvisor` schema mismatches on `vat_rate` (`ModelSchemaError`):** Gemma emitted `'no'` and `'21'` instead of `'constant:21'` on 2 of 9 lists after 31–100 s, discarding all suggestions for those imports.
5. **Medium — `#148` `retail_price` role is not persisted in `ImportPlan` / `plan_roles.py` (`HAGA_SU_PEDIDO.xlsx`):** Confirming `PRECIO VENTA` as `retail_price` drops it on export and reverts it to `ignore` on week-2 reuse. **[Resolved in `#148`]** The plan now has a `parse_retail_price` step: on the two Dipel lists the value reaches the export (4,704 and 4,707 rows) and the role is kept on week-2 reuse with the column moved. The web role picker offers the role; no classifier assigns it by itself.
6. **Medium — `#27` / `#29` Local first-import latency (`PUT /roles` 41–255 s) and process memory growth (~3.7 GB after 15 imports):** Measurements appended to `#27`.
7. **Low — `#149` `tools.corpus.simulate_week` fails on headerless lists (`DistriLap`) and sole `Precio de venta` lists (`Bulonera Camba`):** Needs headerless support and fallback price-column detection matching the classifier's sole-retail promotion. **[Resolved in `#149`]** The simulator runs on the three lists without extra flags: it recognizes the columns of a headerless list by their values and uses the sale price when it is the only price.

---

## Pass 1 — 2026-11-27 (Initial baseline, T1 / S9)

Isolated Pricor instance on port `8798` backed by a fresh temp SQLite database (`PRICOR_DB` in OS temp dir), never touching the user's real database.

### Environment

- **Server:** `uv run pricor --no-browser --port 8798` (`GET /config` → `{"model_provider": "ollama", "demo": false, "workspaces": false}`)
- **Models available:** Ollama at `http://127.0.0.1:11434` (`gemma4:e4b`, `bge-m3:latest`), Laya classifier active, `PRICOR_OLLAMA_TIMEOUT=90`
- **Lists tested:** 9 files across 6 distinct Argentine distributors under `data/raw/`, including 2 simulated week-2 lists (`Distribución Masiva` and `Electricidad Emilio`) to exercise plan reuse, pre-sign price reports (T9), and `GET /activity` (T2).

### Per-list results

| Supplier & file | Mode | Upload | Steps reached | Totals (accepted / rejected) | Export CSV / XLSX | Price report (pre-sign & post-approve) | Findings & severity |
|---|---|---|---|---|---|---|---|
| **Bulonera Camba** (`completa-lista-formato-sabana_2026-10-04.xlsx`) | `first_import` | 101.7 s (201) | upload → roles → 2 questions → preview → approve → export | 10,341 / 0 | 200 (586 KB) / 200 (343 KB) | n/a | **Major:** Gemma returned HTTP 500 after ~100 s (`model_unavailable`). Laya classified `"Peso"` (`0.00245`) as `currency` (0.991) and suppressed `"Precio de venta"` as `retail_price` -> `ignore`, leaving no auto-detected cost column. |
| **Dipel** (`LISTA_000.xlsx`) | — | 0.8 s (422) | failed at upload | — | — | — | **Major:** File is password-protected (`unreadable_file`). Error text from server is in English (`"is encrypted (password-protected); remove the password first"`). |
| **Dipel (Página Web)** (`LISTA_PAGINA_WEB.xlsx`) | `first_import` | 39.8 s (201) | upload → roles → 2 questions → preview → approve → export | 4,633 / 150 (`#N/A` in `PRECIO LISTA`) | 200 (237 KB) / 200 (173 KB) | n/a | Clean partial approval; 14 preamble + 2 empty rows skipped; 150 `#N/A` rows surfaced as rejected. |
| **Distribución Masiva** (`ferreteria.xls`) | `first_import` | 10.3 s (201) | upload → roles → 3 questions → preview → approve → export | 1,057 / 0 | 200 (67 KB) / 200 (51 KB) | n/a | **Minor:** Gemma column rationales arrived in English despite `language=es`. |
| **Distribución Masiva** (`ferreteria-SIMULATED-week2.xlsx`) | `reuse` | 1.1 s (201) | upload (`ready_for_preview`) → pre-sign report → approve → export → report | 1,060 / 0 | 200 (67 KB) / 200 (53 KB) | **Pre-sign 200 & post 200 identical:** +514 up, 118 down, 8 new, 5 discontinued, 1 anomaly, median `+3.88%` | Detected 2 moved columns (`rubro`, `precio1`) and went straight to preview with 0 questions. |
| **Distrilap Computación** (`lista_computacion-electronica.xlsx`) | `first_import` | 0.1 s (201) | stopped at `header_choice_required` | — | — | — | **Blocker/Major:** File has no header row (row 0 is already product `09202`), and `header_candidates` came back empty (`0` candidates). Needs a clean "no header row" path. |
| **Electricidad Emilio** (`lista.xlsx`) | `first_import` | 12.4 s (201) | upload → roles → 2 questions → preview → approve → export | 4,123 / 3 (empty `COD_PROV`) | 200 (256 KB) / 200 (157 KB) | n/a | Cleanly skipped 457 empty + 230 section rows; surfaced 3 missing-code rows. |
| **Electricidad Emilio** (`lista-SIMULATED-week2.xlsx`) | `reuse` | 4.2 s (201) | upload (`ready_for_preview`) → pre-sign report → approve → export → report | 4,126 / 3 (empty `COD_PROV`) | 200 (257 KB) / 200 (159 KB) | **Pre-sign 200 & post 200 identical:** +1,181 up, 266 down, 0 new, 5 discontinued, 109 ambiguous, median `+3.66%` | Detected 2 moved columns (`precio`, `dto_x_cant`) and skipped questions. **Minor:** 109 ambiguous duplicate codes reported. |
| **Megamayorista Librería** (`Lista-Libreria.xlsx`) | `first_import` | 12.2 s (201) | upload → roles → 2 questions → preview → approve → export | 4,350 / 0 | 200 (267 KB) / 200 (176 KB) | n/a | Clean end-to-end. |

### `/activity` verification

- `GET /activity` returned **HTTP 200** with `7` approved imports and `5` distinct suppliers (`Bulonera Camba`, `Dipel (Página Web)`, `Distribución Masiva`, `Electricidad Emilio`, `Megamayorista Librería`), each with its exact ISO `last_approved_at` timestamp.

### Ranked follow-ups (Pass 1)

1. **Blocker / Major — Headerless spreadsheets (`Distrilap Computación`):** **[Resolved in `d385ddd`]** Added primary action *"Esta lista no tiene fila de títulos"* in `HeaderChoice.tsx` when `header_candidates` is empty.
2. **Major — `Bulonera Camba` column classification & Gemma HTTP 500:** **[Resolved in `fb9bbf6`, `b7c7098`]**
   - Sole `retail_price` now promotes to undecided `cost_price` instead of being suppressed to `ignore` (`fb9bbf6`).
   - Numeric columns (e.g. `"Peso"`) are blocked from being classified as `currency` (`fb9bbf6`).
   - `OllamaClient` now surfaces the Ollama HTTP error body detail in `ModelUnavailableError` and performs one bounded retry on transient HTTP 5xx (`b7c7098`).
3. **Major — Localized error message for password-protected Excel (`Dipel LISTA_000.xlsx`):** **[Resolved in `d385ddd`]** `serverText.ts` translates `is encrypted (password-protected); remove the password first` into plain Spanish explaining how to unlock the file.
4. **Minor — Spanish column rationales:** **[Resolved in `9942f2a`]** `run_cascade` forwards `session.language` to `GemmaColumnClassifier` so rationales are written in Spanish when `language=es`, and `serverText.ts` localizes fixed cascade/heuristic rationales.
5. **Minor — First-import latency (10–102 s):** **[Deferred -> `#27`]** Reuse imports are fast (1.1–4.2 s), while first imports take 10–40 s (102 s on Bulonera Camba). Good candidate for a dedicated performance pass.
6. **Known Phase-1 carryover (Log L7):** **[Resolved -> `#26`]** `"Seguir después"` (pausing an in-progress import and resuming later from Home).
