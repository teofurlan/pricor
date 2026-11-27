# Market scan: supplier price-list tools

Date: 2026-11-26. Scope: tools that turn heterogeneous supplier price lists into usable costs, compare suppliers, or export custom outputs, with a focus on small Argentine stores. This is a quick desk scan (about a dozen sources), not an exhaustive survey.

## Summary

- **The core import job is already served.** Argentine store systems (Tango/Axoft, Contabilium, Xubio, Dux, store-specific systems such as Galpón Digital, SIMPLE Nexus, Líder Gestión, PowerProcess) import supplier prices from Excel. Most require a fixed template or a manual column mapping. *(sourced)*
- **Galpón Digital is the closest direct competitor.** Its public page describes almost the same flow as Pricor: read Excel or PDF, propose a column interpretation that the user confirms, remember it per supplier, and show what went up before applying. Unlike Pricor, it is a full cloud store system with a 15-day trial, not a local tool. *(sourced)*
- **Generic AI importers exist abroad** (Supplier Price Sync for Shopify, SupplierDesk AI, Syntact, Elbuz, Landscaipe) and so do developer-facing importers (Flatfile, OneSchema, Dromo). None targets Argentine store systems or non-technical back-office users. *(sourced; the audience fit is an inference)*
- **Cross-supplier comparison is the least covered area.** ValueMatrix (UK, food procurement) markets a comparison matrix across supplier lists. The Argentine store systems we reviewed update the cost of the supplier already assigned to each SKU and do not show "who sells X cheapest". *(partly sourced; the absence is not proof)*
- **Demand signals are weak.** The one Reddit thread found (r/NegociosArgentina, 2026) was posted by another person researching the same problem. Its only substantive reply says that "many automatic systems already exist, and many now use AI". *(sourced; contrary evidence)*
- **The market context has changed.** Lower monthly inflation since 2024 reduces how often blanket price updates happen, while the pressure on margins grows. Weekly urgency may be lower than before 2024. *(news sources; the impact on this problem is an inference)*

## Tools

| Tool | Target user | Import of varied lists | What went up | Supplier comparison | Custom exports | Notes |
|---|---|---|---|---|---|---|
| Tango Gestión (Axoft) | SMEs, ERP users | Excel with a fixed layout ("Administrador de precios") | Partial | No (one supplier per article) | ERP-internal | Users ask on forums where the template is; an update bug was reported on YoReparo |
| Contabilium / Xubio | SMEs, cloud | `.xlsx`/`.csv` with column mapping | Bulk % updates | Not found | Limited | Help-center docs |
| Dux Software | Stores, SMEs | Supplier templates | — | Not found | — | From ARS 36,000 + VAT per month (late 2026) |
| Galpón Digital | Hardware and similar stores | Excel and PDF; proposes column interpretation; remembered per supplier | Yes, before applying | Not stated | Not stated | Closest match; cloud based; 15-day trial |
| SIMPLE Nexus, Líder Gestión, PowerProcess | Hardware stores | Excel matched by supplier code | Detects new items | Not stated | — | Quoted on request |
| Supplier Price Sync, SupplierDesk AI | Shopify and e-commerce sellers | Any layout; AI reads the structure, a diff is shown | Yes | No | Shop import file | Sends sample rows to an AI service |
| ValueMatrix | Food procurement (UK) | PDFs, scans, spreadsheets | — | **Yes, comparison matrix** | — | The closest model for the "who is cheapest" job |
| Flatfile / OneSchema / Dromo | Developers (embedded importers) | Yes | — | — | — | Priced in USD; OneSchema from USD 20/month; Dromo USD 599/month |

## Demand signals

- Tango Gestión blog Q&A (2011, 2021): users ask how to import supplier prices and how to keep about 60 suppliers' costs up to date. This shows recurring need inside the ERP.
- YoReparo: a Tango user reports that an Excel price update showed new prices but kept the old ones. This shows friction in existing importers.
- r/NegociosArgentina (2026): the only reply says the problem is already solved. The person who opened the thread then asked specifically how existing tools match the same product across suppliers with different descriptions, and got no answer. That is a weak signal that cross-supplier matching is unclear to the market.

## Gaps, ranked (inference)

1. **Cross-supplier product matching and comparison** ("which supplier is cheapest for X", best price per product or category). This is hard, because codes and descriptions differ between suppliers, and none of the local systems we found advertises it. It is also the job the user's chat idea targets.
2. **Non-technical usability**, with confirmation in plain business language rather than a column-mapping grid. Galpón Digital claims this, so the gap here is partial.
3. **Local and private processing** with no subscription. This matters only if users value privacy or cost. Unvalidated.
4. **Export to any store system** through saved output formats instead of being locked into one system's catalog. This sets Pricor apart from all-in-one systems such as Galpón Digital and Dux.

## Evidence limits

- This was a desk scan of about 12 sources. Several results came from an AI search summary; only Galpón Digital and the Reddit thread were read directly.
- No interviews, pricing comparison beyond public pages, or usage data.
- "Not found" means the feature did not appear in the pages reviewed, not that it does not exist.

## Sources (accessed 2026-11-26)

- https://galpon-digital.com.ar/importar-lista-de-precios-proveedores
- https://www.reddit.com/r/NegociosArgentina/comments/1x4mae8/c%C3%B3mo_manejan_las_listas_de_precios_y_los_aumentos/
- https://www.tangogestionblog.com.ar/2021/10/compras-proveedores-actualizacion-de.html
- https://www.tangogestionblog.com.ar/2011/11/compras-listas-de-precios.html
- https://www.axoft.com/img/asistencia/compras/Compras_Administrador-de-Precios-Importar-Listas.pdf
- https://www.yoreparo.com/es/computadoras/programas/programas-gestion/preguntas/1253821/tango-gestion-990365
- https://ayuda.contabilium.com/hc/es/articles/360013089713--C%C3%B3mo-actualizo-mis-precios-de-forma-masiva
- https://ayuda.xubio.com/es-co/como-ingreso-una-nueva-lista-de-precios/
- https://duxsoftware.com.ar/precios
- https://nexus.simplesoftware.com.ar/ferreterias/
- https://supplierpricesync.com/
- https://flancer.eu/supplier-desk-ai/
- https://valuematrix.io/
- https://syntact.io/price-list-automation
- https://www.oneschema.co/pricing
- https://dromo.io/blog/oneschema-alternatives
