# Landing screenshots

The images in `web/public/landing/` are real captures of the Pricor app, not mock-ups.

- Source: the app built from this repository, run locally with an empty temporary database
  (`PRICOR_DB` pointing to a scratch file) and the local models.
- Data: the shipped sample list `distribuidora-ejemplo-semana-1.xlsx` (a fictional distributor,
  see `src/pricor/samples/README.md`); no real supplier or user data.
- Flow: upload the sample, accept the suggested columns, answer "Sí, incluyen IVA", accept the
  suggested unit question, then pesos; captured at 1440 x 900 CSS px with a device scale of 2.
- Processing: the sidebar is cropped out (its local-only privacy line does not apply to the
  hosted demo), scaled with Lanczos and encoded as WebP (quality 82) with ffmpeg.

The "Así se trabaja" steps show crops of the full captures, one decision each, so the app's text
reads at about its real size. The crop is `w:h:x:y` in px of the 1800 px wide capture (1600 px for
the detail), encoded with `ffmpeg -vf crop=... -c:v libwebp -quality 84`. Narrow crops are served
below 720 px.

| File | Screen | Crop |
|---|---|---|
| `app-questions.webp` | Calculation rules, with the live example of one product's math (hero) | full capture |
| `app-question-detail.webp` | The currency question and the live math (step 2, wide) | detail capture |
| `app-step-question-narrow.webp` | The live math card only (step 2, narrow) | `528:470:1068:8` of the detail |
| `app-step-columns.webp` | "¿Qué contiene cada columna?": three columns and their suggestions (step 1, wide) | `1640:620:40:530` |
| `app-step-columns-narrow.webp` | The same rows, column and suggestion only (step 1, narrow) | `700:620:58:540` |
| `app-step-sign.webp` | "Todo listo para firmar": products ready and the assumptions (step 3, wide) | `1640:910:40:236` |
| `app-step-sign-narrow.webp` | The title and the products-ready card (step 3, narrow) | `830:370:40:236` |

Recapture them when those screens change, so the landing never shows an outdated app. Keep the
full captures of a recapture outside `public/` and commit only the crops the page uses.
