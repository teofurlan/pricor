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

| File | Screen |
|---|---|
| `app-questions.webp` | Calculation rules, with the live example of one product's math |
| `app-question-detail.webp` | Detail of the same screen: the question and the live math |
| `app-columns.webp` | "¿Qué contiene cada columna?", the column suggestions |
| `app-sign.webp` | "Todo listo para firmar", products ready and the assumptions |

Recapture them when those screens change, so the landing never shows an outdated app.
