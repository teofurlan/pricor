# Benchmark: deterministic pipeline

Times for the import pipeline without any model stage, before and after the reading and export changes of issue #29. Measured on 2026-12-22 on Windows 11 with Python 3.14.

- **Before:** `030ceba`. It already includes the faster session storage from the same issue.
- **After:** the reading and export changes of this branch, on top of `030ceba`.

## Method

Each list goes through the production reader, use case, SQLite store and exporters, with fixed column roles and fixed answers. Every time is the median of 5 runs after one warm-up. Both versions ran in turns on the same list, so a slow moment on the machine affects both.

To time the current version on your own lists:

```
uv run python -m tools.benchmark.pipeline --raw data/raw --runs 5
```

## Results

Seconds, before → after.

| List | Rows | Read | XLSX export | Full pipeline | Change |
|---|---|---|---|---|---|
| bulonera (xlsx) | 10,342 | 7.58 → 6.83 | 10.08 → 3.72 | 36.21 → 30.06 | −17% |
| dipel HAGA_SU_PEDIDO (xlsx) | 4,800 | 4.82 → 3.19 | 3.30 → 2.41 | 15.57 → 12.54 | −19% |
| dipel LISTA_PAGINA_WEB (xlsx) | 4,800 | 4.00 → 2.95 | 3.91 → 1.63 | 14.61 → 11.87 | −19% |
| dipel PRECIO_SUGERIDO (xlsm) | 4,727 | 2.08 → 2.19 | 3.26 → 1.60 | 13.49 → 9.48 | −30% |
| electricidad (xlsx) | 4,814 | 2.07 → 1.86 | 3.61 → 2.03 | 9.85 → 9.58 | −3% |
| megamayorista librería (xlsx) | 4,351 | 1.61 → 1.09 | 2.46 → 1.25 | 8.14 → 7.11 | −13% |
| ferretería (xls) | 1,058 | 0.36 → 0.12 | 1.59 → 0.60 | 5.04 → 3.48 | −31% |

The rows read and the exported files were identical in both versions for every list. The comparison ignores the save date inside the XLSX file and line-ending differences.

## Limits

- **Compare the two versions, not the absolute times.** The machine was short of memory and running other programs, so these times are several times higher than the ones recorded in issue #29.
- **The full-pipeline change is approximate.** Runs of the same list varied, and the ranges of the two versions overlap for every list except bulonera and LISTA_PAGINA_WEB. For electricidad, the export gain was mostly cancelled by slower times in stages this change does not touch. The XLSX export gain is the clearest result.
- **Not covered:** PDF and CSV inputs, the password-protected Dipel list, and the two DistriLap lists, which have no header row.

## Rejected: python-calamine

`python-calamine` 0.11.0 was tested as a faster Excel reader. It did not read every cell the same way: four real lists came out different. 1,525 `#N/A` cells came back empty, and some percentages lost their format (`55.00%` became `0.55`). Adopting it would change what the user sees, so reading stays on openpyxl and xlrd.
