# ChipteeAmz GMC V3.8.7 — protected Pending headers + incremental GMC scan

## Changes
- Header checks for **Pending_Material**, **Pending_Color**, **Pending_Pattern** share a strict positional validator: Unicode BOM, extra surrounding whitespace and non-breaking spaces are normalized. Every original employee input column must remain at its exact index. Extra helper columns to the right (`MPN`, `Staff Code`, `SKU`) are accepted and are **not edited** by this change. If a genuine rename or column insertion is detected, the workflow fails and reports the first bad column number and actual value.
- Daily workflow reads the next bounded pages from the **processed GMC products** endpoint using `nextPageToken` and persists its *own* `gmc_daily_scan_checkpoint.json`. A final page resets pagination to start another inventory pass next time.
- **Only newly encountered US/en product IDs missing at least one of Color, Material, Pattern are appended to `out/audit.csv`.** The exact original row is not overwritten if the ID is already known (including user approved values). Downstream existing Material + Color/Pattern sheet sync generates any new Pending rows and preserves existing staff edits.
- Original `out/checkpoint.json` scanned count is kept in sync with appended audit rows because V3.8.6 validates audit count; its original cursor is otherwise preserved.
- The existing GMC write, verification, ledger, and staff SKU/MPN enrichment stages remain unchanged.

## Install
From the full ZIP, replace the project files on branch `main` (or just these four):
1. `material_sheet_sync.py`
2. `gmc_daily_incremental_scan.py` **(new)**
3. `.github/workflows/material-sheet-sync.yml`
4. `tests/test_daily_scan_and_headers_v387.py` **(new, optional but recommended)**

Ensure the pre-existing secrets `MERCHANT_SERVICE_ACCOUNT_JSON`, `MATERIAL_SHEET_ID`, `SHOPIFY_SHOP_DOMAIN`, `SHOPIFY_ADMIN_TOKEN`, and `GMC_SUPPLEMENTAL_DATASOURCE` remain configured. The workflow reads GMC account `535067632` and writes approved attributes to the existing supplemental source. Do not share service account JSON.

## Manual smoke test
Actions → `GMC Attributes Employee Sync + Automatic GMC Write` → Run workflow → branch `main`, `refetch_batches=1`, `gmc_scan_pages=1` for the first test (or `0` to disable the new scan temporarily).

**Important:** This is a real workflow: valid existing APPROVE rows may be removed from Pending once saved to history, and the existing auto-write step can send approved attributes to GMC. Back up the Google Sheet and current GitHub artifact first. Do not run in parallel with the original read-only GMC audit workflow.

Inspect the `Continue bounded GMC processed-products scan (read-only)` step, `gmc_daily_scan_summary.json`, and later the Material, Color/Pattern, GMC Write and SKU steps. After verifying, scheduled runs use **3 × 500 products/pages per day** by default. Change via YAML or manual `gmc_scan_pages` choices; this is *not* an immediate new-product detector. At 1.38 million products and 1,500 products/day, a complete pass would take roughly 920 daily runs, subject to changes and API paging. Larger batches require monitoring Shopify calls and GitHub job time.

## Safety boundaries
- The scan uses GMC `products.list` (processed final product attributes). It does **not** use `productInputs` or mutate GMC.
- No machine-learning guess is directly approved by this added step. The existing rule engine and staff approval mechanisms still decide whether a row enters Pending or can be handled by an existing approved rule.
- Known Product IDs are never overwritten by the incremental scan; revisiting an existing product with changed attributes currently requires a separate reconciled refresh. Incremental pagination is not guaranteed to surface newly created products immediately.
- Real header changes must be repaired with a read of the current tab header row. This release deliberately does not silently rename, move, or delete employee columns.
- The old `audit-live` manually resumed scan uses its own historic checkpoint; do not run it concurrently with daily sync, since both mutate the same cached audit.
