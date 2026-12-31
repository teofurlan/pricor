# Landing screenshots

The images in `web/public/landing/` are real captures of the Pricor app, not mock-ups.

- Source: the hosted app (https://pricor.com.ar), captured on 2026-12-28 in an anonymous
  workspace, after waiting for the workspace to be ready. The two `app-step-sign*` images were
  captured again on 2026-12-31. The supplier comparison has its own source, described below.
- Data: the shipped sample list `distribuidora-ejemplo-semana-1.xlsx` (a fictional distributor,
  see `src/pricor/samples/README.md`); no real supplier or user data. The import is not approved.
- Flow: choose the sample, accept the suggested columns and ignore the ones left without a
  suggestion, answer "Sí, incluyen IVA", then pesos; captured at 1440 x 900 CSS px with a device
  scale of 2.
- Check: the "Sin asistencia automática" notice must not appear. It does when no model is
  available, for example in a local run without Ollama.
- Processing: the sidebar and the sign-in strip are cropped out, scaled with Lanczos and encoded
  as WebP with ffmpeg (quality 82 for the hero, 84 for the rest).

The approval section (`Show.astro`) shows the approval screen cropped so the app's text reads at
about its real size. The crop is `x y w h` in CSS px of the full-page capture (double it for the
2x file), scaled to the output width: `ffmpeg -vf crop=...,scale=<width>:-1:flags=lanczos`. Narrow
crops are served below 720 px. When a size changes, update `width` and `height` in `Hero.astro`
and `Show.astro`.

| File | Screen | Crop | Output |
|---|---|---|---|
| `app-questions.webp` | Calculation rules, with the live example of one product's math (hero, wide) | `252 90 1176 905` | 1800 x 1385 |
| `app-question-detail.webp` | The currency question and the live math (hero, narrow) | `272 361 1136 455` | 1600 x 641 |
| `app-step-sign.webp` | "Todo listo para aprobar": products ready and the assumptions (approval, wide) | `277 232 1066 519` | 1640 x 798 |
| `app-step-sign-narrow.webp` | The title and the products-ready card (approval, narrow) | `278 232 534 236` | 830 x 367 |

## Supplier comparison

The two `app-comparison*` images (`Versus.astro`) show "Comparar proveedores" with one product.

- Source: the app run locally from this repository on 2026-12-31. No model takes part in this screen.
- Data: three fictional suppliers, the same names as in the landing's first section. Their approved
  lists were written straight into an empty database, not imported from files; the comparison is
  the app's own.
- Rate: 1 USD = 1.500 ARS, typed by hand so the image does not depend on the day's rate.
- Processing: the white card without its outer 4 px, encoded as WebP with ffmpeg (quality 84). The
  narrow image is served at 480 px and below.

| Supplier | Row | Description in the list | Net cost | Covers |
|---|---|---|---|---|
| Proveedor A | 41 | `CA-120` Cinta aisladora 20 m negra x 10 | 8.700,00 ARS | 10 units |
| Proveedor B | 18 | `1045` CINTA AISL. NEGRA 20 MTS | 855,00 ARS | 1 unit |
| Proveedor C | 112 | `C2001` Cinta aisladora negra 20m | 0,62 USD | 1 unit |

| File | Viewport | Output |
|---|---|---|
| `app-comparison.webp` | 600 px wide | 1120 x 1063 |
| `app-comparison-narrow.webp` | 375 px wide | 670 x 1227 |

## Recapture

Recapture them when those screens change, so the landing never shows an outdated app. Keep the
full captures of a recapture outside `public/` and commit only the crops the page uses.
