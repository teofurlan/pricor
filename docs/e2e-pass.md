# End-to-End Pass with Real Supplier Lists (T1 / S9)

Date: 2026-11-27. Isolated Pricor instance on port `8798` backed by a fresh temp SQLite database (`PRICOR_DB` in OS temp dir), never touching the user's real database.

## Environment

- **Server:** `uv run pricor --no-browser --port 8798` (`GET /config` → `{"model_provider": "ollama", "demo": false, "workspaces": false}`)
- **Models available:** Ollama at `http://127.0.0.1:11434` (`gemma4:e4b`, `bge-m3:latest`), Laya classifier active, `PRICOR_OLLAMA_TIMEOUT=90`
- **Lists tested:** 9 files across 6 distinct Argentine distributors under `data/raw/`, including 2 simulated week-2 lists (`Distribución Masiva` and `Electricidad Emilio`) to exercise plan reuse, pre-sign price reports (T9), and `GET /activity` (T2).

## Per-list results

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

## `/activity` verification

- `GET /activity` returned **HTTP 200** with `7` approved imports and `5` distinct suppliers (`Bulonera Camba`, `Dipel (Página Web)`, `Distribución Masiva`, `Electricidad Emilio`, `Megamayorista Librería`), each with its exact ISO `last_approved_at` timestamp.

## Ranked follow-ups

1. **Blocker / Major — Headerless spreadsheets (`Distrilap Computación`):** When a spreadsheet starts directly on data rows (`header_choice_required` with empty `header_candidates`), ensure the UI/API offers a clear one-click "Esta lista no tiene encabezados" option instead of stranding the user.
2. **Major — `Bulonera Camba` column classification & Gemma HTTP 500:**
   - Do not suppress `"Precio de venta"` to `ignore` when it is the **only** price column in the sheet (a supplier's selling price is the store's cost price).
   - Guard against Laya classifying numeric weight columns (`"Peso"`, values like `0.00245`) as `currency`.
   - Investigate why Gemma returned HTTP 500 on a 10,341-row / 11-column sheet after ~100 s (likely Ollama memory/context or timeout).
3. **Major — Localized error message for password-protected Excel (`Dipel LISTA_000.xlsx`):** Ensure `serverText.ts` translates `is encrypted (password-protected); remove the password first` into plain Spanish explaining how to unlock the file.
4. **Minor — Spanish column rationales:** Gemma's column classification rationales (`proposals[].rationale`) are currently in English even when `language=es`.
5. **Minor — First-import latency (10–102 s):** Reuse imports are fast (1.1–4.2 s), while first imports take 10–40 s (102 s on Bulonera Camba). Good candidate to evaluate `fast-anything` against once we inspect that repo.
6. **Known Phase-1 carryover (Log L7):** `"Seguir después"` (pausing an in-progress import and resuming later from Home) is not yet built.
