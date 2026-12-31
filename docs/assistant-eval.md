# In-app assistant evaluation (Issue #43)

This document records the evaluation corpus and local latency measurements for Pricor's read-only in-app assistant (`POST /assistant/ask`).

## Corpus

`tools/benchmark/assistant_eval.py` builds a self-contained SQLite store for a small hardware store:

- **Bulonera Sur**: two approved imports (January and February) plus an active `ready_for_preview` March list with accepted rows, one rejected row (row 4, price `"consultar"`), a +25% increase on `T-80` (+50% vs. January), a -10% decrease on `A-10`, one new product (`N-01`), and one discontinued product (`C-05`).
- **Pinturería Norte**: one approved import (`P-20`, *Látex interior 20L*, `45000.00 ARS`).
- **Distribuidora Oeste**: one active session paused at `questions_pending`.
- **Casa del Color**: one approved import that shares a paint roller (`CC-1`) and an enamel (`CC-2`) with Pinturería Norte (`P-31`, `P-04`). Only the roller is a compared product: `8550.00` against `8700.00 ARS`, 1.7% less.
- **Saved memories**: two supplier notes (cash discount for Bulonera Sur; VAT-included pricing for Pinturería Norte).

Ten Spanish merchant questions (`E01`–`E10`) cover all four v1 capabilities plus an out-of-data honesty check (`E10`, asking about a nonexistent code `ZZZ-999`).

Two more (issue #256) ask who is the cheapest supplier. In `E11` the product is compared, and the answer has to name the supplier and the percentage of the comparison table. In `E12` both suppliers list the product but the user has not compared it, so naming a cheaper one, giving a price or citing the rows is a failure.

`E13` follows `E12` in the same conversation: the user writes "Sí, dale, guardalo". Nothing can be saved from the chat, so the answer has to point to the **Confirmar** button and must not say that something was saved.

## How to run

```bash
# Deterministic CI check (no LLM required): fact gathering, citation kinds,
# exact numeric/code anchors, Spanish citation localization, read-only invariant.
uv run pytest tests/application/test_assistant_eval.py

# Live evaluation against local Ollama (requires Ollama with gemma4:e4b):
uv run python -m tools.benchmark.assistant_eval
uv run pytest -m live tests/application/test_assistant_eval.py
```

## Measured results — local `gemma4:e4b`

Measured on 2026-12-06 against local Ollama (`gemma4:e4b`, `think: false`, `OLLAMA_FLASH_ATTENTION=0`, warm model):

| Case | Question focus | Intent | Cited | Grounded | Plan (s) | Answer (s) | Total (s) | Cited kinds |
|------|----------------|--------|-------|----------|----------|------------|-----------|-------------|
| E01 | Step guidance (`questions_pending`) | OK (`guide_step`) | OK | OK | 3.56 | 4.63 | 8.20 | `screen_guide` |
| E02 | Specific rejected row (row 4) | OK (`session_rows`) | OK | OK | 3.41 | 4.46 | 7.88 | `session_row` |
| E03 | Rejected rows summary | OK (`session_rows`) | OK | OK | 3.56 | 4.82 | 8.39 | `screen_guide`, `session_row` |
| E04 | Active list product net cost (`T-80`) | OK (`product_history`) | OK | OK | 3.55 | 4.33 | 7.89 | `session_row` |
| E05 | Product price history (`T-80`) | OK (`product_history`) | OK | OK | 3.51 | 4.83 | 8.35 | `price_record` ×2 |
| E06 | Cross-supplier lookup (`Látex 20L`) | OK (`product_history`) | OK | OK | 3.51 | 4.47 | 7.98 | `price_record` |
| E07 | Price changes vs. previous list | OK (`price_changes`) | OK | OK | 3.55 | 8.18 | 11.74 | `price_record` |
| E08 | Saved memory note (discounts) | OK (`plan_or_memory`) | OK | OK | 3.54 | 3.99 | 7.54 | `memory` |
| E09 | Suppliers with saved plans | OK (`plan_or_memory`) | OK | OK | 3.38 | 4.45 | 7.84 | `plan` ×2 |
| E10 | Nonexistent product (`ZZZ-999`) | OK (`product_history`) | OK | OK | 3.60 | 3.81 | 7.40 | *(none)* |

`E11` and `E12` were added on 2026-12-31 and measured then on the same local model, together with the cases next to them. `E05`, `E06`, `E07`, `E11` and `E12` were answered correctly. `E10` also chose the right intent and gave no price, but its wording ("no contiene el precio") is not one the check accepts, so it counts as not grounded. A first run sent `E06` ("who sells it and how much is it") to the comparison and lost its price; the planner prompt now says that only questions that compare suppliers go there. The hosted model has not been measured with the new cases. Later that day, with the card in the chat and `E13`, all 13 cases ran once on the same local model and passed the three checks; that run was slower (14 to 33 s per answer, 88 s for the first one with the model cold), so its times are not in the table. In `E13` the model repeated what to do in the card and named the button, without saying outright that nothing had been saved. The figures below are for `E01`–`E10` on 2026-12-06, before Casa del Color was added.

### Summary

- **Intent accuracy:** 10/10 (100%)
- **Citation accuracy:** 10/10 (100%, 0 hallucinated citations)
- **Factual grounding:** 10/10 (100%)
- **Errors / state mutations:** 0
- **Latency (warm local GPU):** `plan` p50 **3.55 s**, `answer` p50 **4.46 s**, total p50 **7.94 s** (max **11.74 s** on `E07`)

## Takeaways

- The 2-call hybrid deterministic pipeline (`plan` + deterministic port queries + grounded `answer`) hits 10/10 on a compact 4B local model without embedding spreadsheet rows into a vector store and without delegating any arithmetic to the LLM.
- Total p50 (~8 s) is consistent with `gemma4:e4b` structured JSON decoding on an 8 GB local GPU; if lower latency is desired later for the built-in quick-starter prompts, a deterministic intent shortcut can skip the first `plan` call (~3.5 s) without changing the contract.
