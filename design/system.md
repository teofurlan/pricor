# Pricor design system (synced)

Synced 2026-11-26, read-only, from `web/src/styles.css`, the source of the built `src/pricor/web_dist/assets/index-*.css`. Only values found in the source are recorded.

## Colors

| Token | Value | Usage | Source |
|---|---|---|---|
| `--ground` | `#e8eae5` | Page background | `web/src/styles.css` |
| `--surface-subtle` | `#f2f4ef` | Quiet panels | `web/src/styles.css` |
| `--paper` | `#fbfbf8` | Paper/tape surfaces, cards | `web/src/styles.css` |
| `--ink` | `#1c1c1a` | Text, strong rules, focus ring | `web/src/styles.css` |
| `--muted` | `#4f524c` | Secondary text | `web/src/styles.css` |
| `--rule` | `#c2c6bd` | Hairline dividers | `web/src/styles.css` |
| `--rule-strong` | `#858a80` | Stronger dividers | `web/src/styles.css` |
| `--red` | `#b5121b` | Errors, price decreases flagged | `web/src/styles.css` |
| `--red-bg` | `#fdf1f1` | Error background | `web/src/styles.css` |
| `--red-border` | `#d98287` | Error border | `web/src/styles.css` |
| `--amber` | `#7a5000` | Warnings, uncertain | `web/src/styles.css` |
| `--amber-bg` | `#fdf7e6` | Warning background | `web/src/styles.css` |
| `--amber-border` | `#cfa44a` | Warning border | `web/src/styles.css` |
| `--green` | `#1f5c43` | Primary approval action | `web/src/styles.css` |
| `--green-hover` | `#174734` | Primary hover | `web/src/styles.css` |
| `--green-bg` | `#edf6f1` | Success background | `web/src/styles.css` |
| `--green-border` | `#6ba58c` | Success border | `web/src/styles.css` |
| `--ink-sage` | `#1f5c43` | Ink accent | `web/src/styles.css` |
| `--ink-ochre` | `#7a5000` | Ink accent | `web/src/styles.css` |
| `--ink-brick` | `#9c2b26` | Ink accent, confirm boxes | `web/src/styles.css` |

## Typography

| Token | Value | Source |
|---|---|---|
| `--ui` | `"Archivo Variable", system-ui, sans-serif` | `web/src/styles.css` |
| `--figures` | `"Azeret Mono Variable", monospace` | `web/src/styles.css` |

- Root font size is `100%`, which respects the browser setting; line-height is `1.5`.
- Masthead name: `2rem`, weight `780`, tracking `-0.02em`. Stage title: `2rem`, weight `650`. Subtitle: `1.125rem`, weight `650`. Hint: `0.8125rem`.
- Artboards must use system fonts only, so they map `--ui` to `system-ui` and `--figures` to `ui-monospace`.

## Spacing and layout (from components)

- Shell: max width `1600px`, padding `0 36px 64px`.
- Layout rail: `9.75rem`, gap `2.25rem`.
- Common gaps: `12px`, `20px`, `24px`.

## Radius

- `3px` on confirm boxes (`.memory-card__confirm`). Surfaces are otherwise mostly square.

## Component rules

- Focus: `2px solid var(--ink)` outline, offset `3px`.
- The primary approval wears deep commercial green (`--green`).
- Figures use the monospace `--figures` stack, echoing the look of an adding-machine tape.
- Dividers are hairlines (`--rule`) rather than boxed containers.
