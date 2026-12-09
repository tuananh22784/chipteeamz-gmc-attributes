# V3.8.3: Shopify SKU first, GMC MPN fallback - staff-code filter

## Purpose

Preserve five-variant GMC write pilot and existing employee approvals. Populate staff code from the first 3 characters of the **exact Shopify ProductVariant SKU**, if it matches `Letter + two digits` (e.g. I01 / A05). Use the **GMC MPN** only if the SKU is empty or its prefix is invalid. Do not guess an employee code from title, offer ID, product-level identity, or idea/date segment.

## Google Sheet columns (existing staff fields remain untouched)

- `Pending_Material`: employee columns A:N unchanged; **O MPN, P Staff Code, Q SKU**.
- `Pending_Color`: employee columns A:O unchanged; **P MPN, Q Staff Code, R SKU**.
- `Pending_Pattern`: employee columns A:O unchanged; **P MPN, Q Staff Code, R SKU**.
- Keep `GMC_Verification_Errors` from V3.8.1 unchanged.
- `_GMC_MPN_Index` from V3.8.2 remains compatible. New hidden `_Shopify_SKU_Index` maps exact offer ID to verified Shopify SKU.

## API and lookup cost

For up to 300 not-yet-cached pending IDs per sync, Shopify GraphQL batches up to 40 exact variant nodes **per request** (rather than 300 GMC GETs). Variant parent ID is validated. Then only products whose SKU is blank/nonmatching and whose MPN is not already cached use GMC processed-products GET (at most 100 per run). The separate Shopify lookup is needed to backfill historical pending rows; **this code does not claim SKU is already stored in audit.csv**. Future audit cycles can reuse the same SKU field without rewriting resume-sensitive CSV headers.

SKU_EMPTY results are cached, so newly edited SKUs will require an explicit cache refresh procedure in a future release. Transient Shopify errors and wrong-variant responses are *not* cached and are retried at next run.

## Install

1. Back up the existing online employee sheet and GitHub repo; keep the verified V3.8 write pilot as rollback.
2. Copy contents of `gmc_final_work/` into the **root** of existing repo; include `.github/workflows/material-sheet-sync.yml` and new `gmc_staff_sku_sync.py`. Do not upload outer folder as an extra nesting level.
3. Existing secrets only: `SHOPIFY_SHOP_DOMAIN`, `SHOPIFY_ADMIN_TOKEN`, `MERCHANT_SERVICE_ACCOUNT_JSON`, `MATERIAL_SHEET_ID`, `GMC_ACCOUNT_ID`. The Shopify Admin token must have product read access. GMC service-account needs product read and Google Sheets edit permission.
4. GitHub Actions -> **GMC Attributes Employee Google Sheets Sync (Read Only)** -> Run workflow (`refetch_batches=1`). DO NOT run the Supplemental Write Pilot to test these filter columns.
5. Download artifact `staff_sku_sync_summary.json` and inspect `new_shopify_lookups`, `new_mpn_lookups`, `staff_resolved`, `staff_unresolved`, and errors; compare 5-10 real SKUs with Shopify Admin before expanding.
6. In each Pending tab, use the native Google Sheets column filter on `Staff Code`, choosing I01, A05 etc. Existing filter views are not overwritten; if a preexisting filter view excludes the new column, expand its range manually.

## Safety

- Never calls a Shopify update endpoint or GMC write method.
- Does not rewrite existing staff review/approval fields, status, or history.
- Revalidates queued item-ID ordering just before writing adjacent columns; aborts on row insertion/deletion/reorder.
- Does not perform a full GMC scan or blindly clear the three Pending tabs.
- Current implementation writes only to supplemental queue columns and hidden cached lookup tabs; `APPROVE` and `NOT_APPLICABLE` decisions still flow through their existing workflow.
- Test suite passes locally (233 tests); actual online SKU availability and completeness have not been verified in this environment.
