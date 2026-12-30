# Pricor: agent instructions

Product context lives in `PRODUCT.md`. The workflow (issue, branch, small PR, green CI) and the architecture rules (hexagonal backend sliced by feature, feature-based frontend) are in `CONTRIBUTING.md`; follow them for every change. The visual world of the web app is described in the Impeccable surface brief `.impeccable/surfaces/web-src.md`, which is kept locally and not tracked in git; when it is missing (for example in a fresh clone), treat the existing `web/src/styles.css` tokens and components as the reference.

## Keep documents and copy up to date

A change is not done until the text that describes it is true. Before opening a PR, check this table and update the affected files **in the same PR**, without waiting to be asked. If a change needs no update, say so in the PR.

| When a change touches | Update |
|---|---|
| What the product does: a feature, page, supported file or export format, scope | `PRODUCT.md`, `README.md`, landing page and `/archivos` (`web/src/features/landing/`, `web/src/pages/`), in-app assistant knowledge (`src/pricor/assistant/`) |
| Where lists are processed, what is stored or sent, models or providers | `PRODUCT.md`, `README.md`, privacy and waiting copy in `web/src/shared/i18n/es.ts` and `en.ts` |
| Any user-facing text | Both `es.ts` and `en.ts`; Spanish always in voseo (see below) |
| Environment variables, setup, commands, deploy | `README.md`, the docstring in `src/pricor/entrypoints/wiring.py`, `Dockerfile`, `.github/workflows/` |
| HTTP API | `README.md` ("HTTP API"), the docstring in `src/pricor/entrypoints/http/app.py` |
| Code structure or architecture rules | `CONTRIBUTING.md`, `docs/architecture/` (both files) |
| Product principles or workflow | `.github/ISSUE_TEMPLATE/`, `CONTRIBUTING.md`, this file |
| Column classifier, thresholds | `docs/benchmark.md` |
| Search for the same product in other lists, its thresholds | `docs/candidate-search.md` |
| Screens shown in screenshots or demo media | `web/src/features/landing/SCREENSHOTS.md` and its images, `docs/media/` |

Pricor is offered as a web product only: do not describe a local install or promise that uploaded lists stay on the user's computer. The exception is price signs (`/carteles`), where the file is read in the browser. When a new kind of document appears, add it to this table.

All user-facing Spanish addresses the reader as "vos" ("revisá", "tu lista"), never "usted" or "tú": the web app, public pages, translated server messages, emails, assistant guides and the language named in the model prompts. `web/src/shared/i18n/register.test.ts` and `tests/application/test_spanish_register.py` check it.

## Web UI changes go through Impeccable

Every change under `web/` that affects what the user sees (components, styles, copy, layout, states) goes through the Impeccable skill (`/impeccable`), so the interface follows one standard instead of generic AI defaults.

1. Run `impeccable context` once per session with `--target` set to the changed file, and read the surface brief it points to.
2. Read `reference/craft-floor.md` from the Impeccable skill immediately before editing UI code.
3. Treat changes as in-world: inherit the adding-machine-tape look from the surface brief unless the user asks for a redesign.
4. When the change is finished, run the detector once over the changed files (`impeccable detect --json <files>`) and fix real findings.
5. Look at the rendered result at the sizes it ships at (desktop first, then 375 px wide) before calling the change done.

Backend-only changes do not need this step.

## Checks

- Backend: `uv run pytest`
- Web: `npm test` and `npm run build`, run from `web/` (Vitest needs `web/` as its working directory to load jsdom).
