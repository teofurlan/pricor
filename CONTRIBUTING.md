# Contributing to Pricor

This is the standard way of working in this repository: how a change moves from an idea to `main`, and where code belongs.

## Workflow

1. **Start from an issue.** Every change has a GitHub issue created with one of the forms (`[fix]`, `[improve]`, `[idea]`). Scope and open questions are settled in the issue, not in the PR.
2. **Branch from an up-to-date `main`.** Name it `<type>/<short-description>`, where `type` is one of `feat`, `fix`, `refactor`, `perf`, `docs`, `test`, `chore`, `ci`.
3. **Keep PRs small.** One issue per PR, ideally under about 400 changed lines. Larger work is split into a chain of PRs, each one reviewable and green on its own (see the numbered refactor issues for an example).
4. **Use Conventional Commits** (`feat(export): ...`, `fix(web): ...`, `refactor(import): ...`). No AI attribution trailers.
5. **Write the PR for the reviewer.** Include a summary, `Closes #N`, notes for review (risky parts, how to read the commits) and the checks you ran.
6. **CI must be green** before merging. PRs are squash-merged so `main` keeps one commit per PR.
7. **UI changes go through Impeccable**, as described in [`AGENTS.md`](AGENTS.md).

## Architecture

A diagram of the current architecture lives in [`docs/architecture/pricor-hexagonal.html`](docs/architecture/pricor-hexagonal.html) (open it in a browser). Its source is `docs/architecture/pricor-hexagonal.archify.json`, generated with [Archify](https://github.com/tt-a1i/archify); update both when the structure changes.

### Backend: hexagonal, sliced by feature

The backend (`src/pricor/`) follows hexagonal architecture (ports and adapters). Dependencies always point inward:

| Layer | Contains | May depend on |
|---|---|---|
| `domain` | Deterministic price math, plans, parsing, FX, price report | Python standard library only. No I/O. |
| `application` | Use cases | `domain`, `ports` |
| `ports` | Interfaces the use cases need (classifiers, stores, exporters, FX rates, model clients) | `domain` |
| `adapters` | Implementations of ports (SQLite, openpyxl, PDF readers, Gemini, OpenRouter, Ollama, Laya, DolarAPI, GCS) | `domain`, `ports` |
| `entrypoints` | HTTP API, CLI and `wiring.py`, the composition root and the only place that picks concrete adapters | everything |

These rules are enforced by `tests/test_layering.py`, which runs in CI.

On top of the layers, code is grouped by **feature** (vertical slices), so the folder tree names what the product does:

```
src/pricor/
  domain/         shared pure core (stdlib only)
  importing/      application/, ports/, adapters/ (first import, plan reuse, cascade, questions, readers, SQLite store, FX)
  export/         application/, adapters/ (CSV/XLSX export, output format templates)
  price_report/   application/, ports/, adapters/ (price-change reports, recent activity)
  store_update/   application/, ports/, adapters/ (price update of an online store: reading its products export, matching by code)
  usage/          application/, ports/, adapters/ (daily totals of anonymous usage events)
  suppliers/      application/, ports/, adapters/ (saved suppliers overview, rename, merge, delete)
  comparison/     application/, ports/, adapters/ (one product across suppliers and the cheapest one)
  memory/         application/, ports/, adapters/ (semantic memory, embedders, memory store)
  assistant/      application/, ports/, adapters/ (in-app assistant)
  workspaces/     ports/, adapters/ (Google sign-in, password reset mailer, GCS workspace backup)
  shared/         application/, ports/, adapters/ used by several slices (errors, multi-slice ports, chat clients, CSV/XLSX writing, prompt safety)
  entrypoints/    HTTP routers, CLI, web host, wiring (composition root)
```

Inside a slice the same layer rules apply (`importing/application` never imports `importing/adapters`), plus three more: a slice never imports another slice's `adapters`, `shared` never imports a feature slice, and flat top-level `application/`, `ports/`, or `adapters/` packages are forbidden. A port used by exactly one slice lives inside that slice; `shared/ports` holds only ports used by several slices. `tests/test_layering.py` checks every subpackage recursively and resolves relative imports.

### Frontend: modular monolith by feature

The web app (`web/src/`) is one React application organized by feature:

```
web/src/
  app/            shell, providers, entry point
  features/       one folder per feature: import, export, price-report, memory, suppliers, comparison, home, assistant, account, plus auth, files and landing
  shared/
    ui/           reusable components, organized with atomic design (atoms, molecules, organisms)
    api/          the only code that talks to the backend
    lib/          generic helpers
    i18n/
```

Rules:

- Inside a feature, use the **container-presentational** pattern: containers own state and data fetching; presentational components receive props and never fetch.
- A feature exposes a public `index.ts`. Other features and `app/` import only from it.
- The import flow lives in `features/import` and is exposed as the `useImportFlow` controller and the `ImportFlow` stage; `app/` (`AppShell`) owns the sidebar, drawers and account, renders the Home screen, and lends the flow what it needs through a port.
- `shared/` never imports from `features/` or `app/`.
- A component used by two or more features moves to `shared/ui/`.

The `index.ts` rule and the `shared/` rule are enforced by `web/src/test/boundaries.test.ts`, which runs with `npm test` in CI. `shared/` may import only `shared/` (and npm packages); its tests may also use the helpers in `src/test/`. `import.meta.glob` is not allowed, because the check cannot tell which files a glob reaches. Astro pages in `src/pages/` may import a feature's `.astro` sections and stylesheets directly, because those cannot be re-exported from a TypeScript `index.ts`. There are no other top-level folders: everything under `web/src/` is `app/`, a feature, `shared/`, Astro `pages/` and `layouts/`, or the test helpers in `test/`.

### Why not micro-frontends

Micro-frontends solve an organizational problem: several teams that need to deploy parts of the UI independently. Pricor has one team, one main flow and one visual language, so they would add build, runtime and consistency costs without a benefit. Feature folders with enforced boundaries give the same separation at almost no cost, and each feature remains a candidate to split out if that need ever appears.

## Checks

- Backend: `uv run pytest`
- Web: `npm test` and `npm run build`, run from `web/`
