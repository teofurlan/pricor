# First-import latency benchmark (Gemini + Laya)

Measured 2026-12-22 on a Windows laptop (NVIDIA GeForce RTX 4060 Laptop GPU, plus CPU runs approximating Cloud Run) using `models/laya-pricor` (calibrated threshold `0.9924`) and Gemini `gemma-4-26b-a4b-it` (`PRICOR_MODEL_PROVIDER=gemini`, uncalibrated Gemma proposals).

## Cold start vs warm-up (`PRICOR_PRELOAD_MODELS`)

- **Laya warm-up (cold load + 1 warm-up call):** `5.48 s` on CUDA, `69.28 s` on CPU.
- **Decision on default:** Keep `PRICOR_PRELOAD_MODELS=false` by default locally so opening Pricor to browse history or reuse saved plans does not allocate ~2 GB of RAM up front. In Cloud Run, the web app already triggers `POST /warm-up` on visit (`web/src/shared/api/warmUp.ts`), warming Laya in the background while keeping `--cpu-throttling` request-based billing.

## Per-stage baseline across all real supplier lists (`data/raw/`)

Deterministic stages (`read`, `assess`, `profile`) were measured without model RAM/CPU contention. Issue #29 tracks further speedups to the deterministic pipeline separately.

| Supplier & file | Rows | Cols | Read | Assess | Profile | Laya warm (CUDA / CPU) | Laya settled | Gemma cols | Gemma (`gemma-4-26b-a4b-it`) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **Bulonera Camba** (`completa-lista-formato-sabana_2026-10-04.xlsx`) | 10,342 | 11 | 1.31 s | 1.17 s | 0.94 s | ~0.7–1.5 s / ~4–5 s* | 1 / 11 | 10 | `10.83 s` (2,340 in / 351 out, 0 thought) |
| **Dipel — Haga su pedido** (`HAGA_SU_PEDIDO.xlsx`) | 4,800 | 9 | 1.00 s | 0.65 s | 0.51 s | ~0.6 s / ~3.8 s* | 2 / 9 | 7 | HTTP 503 during run |
| **Dipel — LISTA_000** (`LISTA_000.xlsx`) | — | — | 0.02 s | — | — | — | — | — | Encrypted (422 at read) |
| **Dipel — Página Web** (`LISTA_PAGINA_WEB.xlsx`) | 4,800 | 8 | 0.78 s | 0.57 s | 0.44 s | 0.49 s / 3.45 s | 2 / 8 | 6 | HTTP 503 during run |
| **Dipel — Precio Sugerido** (`PRECIO_SUGERIDO_AL_PUBLICO.xlsm`) | 4,727 | 6 | 0.70 s | 0.41 s | 0.28 s | 0.39 s / 1.80 s | 1 / 6 | 5 | `4.72–5.10 s` (1,189 in / 209 out, 0 thought) |
| **Distribución Masiva** (`ferreteria.xls`) | 1,058 | 6 | 0.08 s | 0.08 s | 0.06 s | 0.61 s / 1.73 s | 2 / 6 | 4 | HTTP 503 / 60 s timeout during run |
| **DistriLap — Computación** (`lista_computacion-electronica.xlsx`) | 12 | 3 | 0.01 s | 0.00 s | 0.00 s | 1.56 s / 3.26 s | 0 / 3 | 3 | HTTP 503 during run (headerless) |
| **DistriLap — Librería** (`lista_libreria.xlsx`) | 5,675 | 3 | 0.25 s | 0.42 s | 0.24 s | — | — | — | `unsure` verdict (stops before cascade) |
| **Electricidad Emilio** (`lista.xlsx`) | 4,814 | 7 | 0.46 s | 0.52 s | 0.27 s | 0.68 s / 1.90 s | 2 / 7 | 4 (1 qty disc.) | 60 s timeout / schema error during run |
| **Megamayorista Librería** (`Lista-Libreria.xlsx`) | 4,351 | 5 | 0.31 s | 0.40 s | 0.30 s | ~0.35 s / ~1.6 s* | 1 / 5 | 4 | `5.09 s` |

*\*Estimated from per-column Laya latency (`~35–65 ms/col` CUDA, `~300–500 ms/col` CPU per `docs/benchmark.md`) where the initial combined run overlapped with local CPU/RAM contention.*

## Key findings & changes shipped in #27

1. **Laya always left columns for Gemma (0–2 settled out of 3–11):** Running Laya and Gemma sequentially forced every Gemini first import to wait `Laya + Gemma` even though Laya runs locally and Gemini runs over HTTPS with zero shared GPU/CPU contention.
   - **Change:** `run_cascade(..., parallel=True)` (enabled in `wiring.py` when `PRICOR_MODEL_PROVIDER=gemini`, off for local Ollama to avoid local GPU/CPU contention) dispatches Laya and Gemma concurrently and applies outcomes strictly in stage order.
   - **Impact:** The model stage now takes `max(Laya, Gemma)` instead of `Laya + Gemma`. On the slowest list the median dropped from **12.2 s to 8.9 s (-27%)** on CUDA (see "Measured result").
2. **Transient Gemini HTTP 503 failures:** `gemma-4-26b-a4b-it` returned frequent transient `HTTP 503` responses while `GeminiChatClient` had no retry logic.
   - **Change:** Added bounded 5xx retry (`max_5xx_retries=2`, linear backoff `1 s`, `2 s`, never retrying 429/4xx) with pre-truncation API-key sanitization in `src/pricor/shared/adapters/gemini_client.py`.
3. **Visible per-stage progress during first import:** `POST /imports` now streams `application/x-ndjson` stage events (`reading` → `profiling` → `classifying` → `building_plan`) when requested via `Accept: application/x-ndjson` (preserving `201 application/json` by default), and `ImportProgress.tsx` renders live stage progress in the UI.

## Measured result (Bulonera Camba, live Gemini)

Measured 2026-12-22 on the slowest list (11 columns) by alternating `parallel=False` and `parallel=True` on this branch, so both modes include the new 5xx retry. "Clean" runs had no 5xx retry and no Gemma failure.

| Device | Sequential, clean runs | Parallel, clean runs | Change |
|---|---|---|---:|
| CUDA | median `12.21 s` (n=6, 11.50-13.61) | median `8.86 s` (n=4, 8.59-9.36) | **-3.4 s (-27%)** |
| CUDA, including runs that recovered through a retry | median `12.79 s` (n=7) | median `9.36 s` (n=7) | -3.4 s (-27%) |

- **Scope:** these are cascade times (`classifying` stage). Reading, assessing and profiling this list adds about 3.4 s on a quiet machine and did not change, so a full first import goes from about 15.6 s to 12.3 s (derived, about -21%).
- **Overlap confirmed:** in all 14 parallel runs, the cascade time was within 0.1 s of its slowest stage.
- **Retry:** 11 of 28 runs hit at least one Gemini 5xx. The retry recovered 8 of them; 3 still failed after two retries. One more run failed without a retry (cause not recorded). A failed run continues without Gemma's proposals and asks the user more.
- **Same answers:** every run in which Gemma answered produced the same roles in both modes.
- **CPU is not a valid absolute reference:** the 4 CPU runs took 61-64 s sequential and 39-43 s parallel, but Laya was then about 12-14 times slower than in the baseline (a Dipel list went from 3.45 s to 41-50 s), for a cause that was not fully identified. They only confirm the overlap. The Cloud Run gain still has to be measured there.

## Accuracy regression check (`tools/benchmark`)

Replaying `run_cascade` on the 29-column held-out benchmark (`bench-results/collect-gpu.json`, Dipel + DistriLap) confirms identical results between sequential and parallel execution:

| Mode | Total | Settled (Laya / Gemma / User) | Auto-resolved | Auto accuracy | Escalation rate | Escalated best-guess correct |
|---|---:|---|---:|---:|---:|---:|
| `parallel=False` | 29 | 8 / 7 / 14 | 15 | **100.0%** (15/15) | 48.3% | 12 |
| `parallel=True` | 29 | 8 / 7 / 14 | 15 | **100.0%** (15/15) | 48.3% | 12 |
