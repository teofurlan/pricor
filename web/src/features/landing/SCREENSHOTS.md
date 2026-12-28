# Landing screenshots

The images in `web/public/landing/` are real captures of the Pricor app, not mock-ups.

- Source: the hosted app (https://pricor.com.ar), captured on 2026-12-28 in an anonymous
  workspace, after waiting for the workspace to be ready.
- Data: the shipped sample list `distribuidora-ejemplo-semana-1.xlsx` (a fictional distributor,
  see `src/pricor/samples/README.md`); no real supplier or user data. The import is not signed.
- Flow: choose the sample, accept the suggested columns and ignore the ones left without a
  suggestion, answer "Sí, incluyen IVA", then pesos; captured at 1440 x 900 CSS px with a device
  scale of 2.
- Check: the "Sin asistencia automática" notice must not appear. It does when no model is
  available, for example in a local run without Ollama.
- Processing: the sidebar and the sign-in strip are cropped out, scaled with Lanczos and encoded
  as WebP with ffmpeg (quality 82 for the hero, 84 for the rest).

The "Así se trabaja" steps show one decision each, so the app's text reads at about its real size.
The crop is `x y w h` in CSS px of the full-page capture (double it for the 2x file), scaled to the
output width: `ffmpeg -vf crop=...,scale=<width>:-1:flags=lanczos`. Narrow crops are served below
720 px. When a size changes, update `width` and `height` in `Hero.astro` and `Show.astro`.

| File | Screen | Crop | Output |
|---|---|---|---|
| `app-questions.webp` | Calculation rules, with the live example of one product's math (hero) | `252 90 1176 905` | 1800 x 1385 |
| `app-question-detail.webp` | The currency question and the live math (step 2, wide; hero, narrow) | `272 361 1136 455` | 1600 x 641 |
| `app-step-question-narrow.webp` | The live math card only (step 2, narrow) | `1030 366 376 336` | 528 x 472 |
| `app-step-columns.webp` | "¿Qué contiene cada columna?": three columns and their suggestions (step 1, wide) | `277 394 1066 375` | 1640 x 577 |
| `app-step-columns-narrow.webp` | The same rows, column and suggestion only (step 1, narrow) | `292 402 456 367` | 700 x 563 |
| `app-step-sign.webp` | "Todo listo para firmar": products ready and the assumptions (step 3, wide) | `277 232 1066 519` | 1640 x 798 |
| `app-step-sign-narrow.webp` | The title and the products-ready card (step 3, narrow) | `278 232 534 236` | 830 x 367 |

Recapture them when those screens change, so the landing never shows an outdated app. Keep the
full captures of a recapture outside `public/` and commit only the crops the page uses.
