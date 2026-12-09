# ChipteeAmz GMC V3.8.6 - fully scheduled approved-attributes sync

## Scheduled behavior

The existing workflow `GMC Attributes Employee Google Sheets Sync (Read Only)` runs daily
at 07:25 UTC (14:25 Asia/Ho_Chi_Minh). Its name is kept for compatibility but it now
includes a bounded, authorized Merchant API write step. Product and variant SKUs continue
to be enriched independently, using GMC MPN as fallback.

1. `material_sheet_sync.py` and `attribute_sheet_sync.py` ingest employee `APPROVE` decisions.
   They persist approvals in `Approved_Rules`, `Approved_Attributes` and history *before*
   removing approved items from `Pending_*`. Removal means **approval saved**, not GMC verified.
2. `gmc_auto_approved_sync.py` generates a plan ONLY from saved staff rules, exact Shopify
   product/variant identity and `SHOPIFY_VERIFIED` audit records. Conflicts fail closed.
3. The GMC source must match `accounts/535067632/dataSources/<id>`, be API input and
   be a supplemental product data source. No primary product updates are performed.
4. A hidden `GMC_Write_Ledger` tab stores each `(Product ID, attribute, value, status)`.
   The ledger is authoritative across GitHub cache expiry and workflow retries.
5. Process at most 25 attributes per scheduled run. Existing processed value equal to
   approved value -> `VERIFIED` without writing. Otherwise patch isolated attr, falling
   back to insert only for 404. `INPUT_ACCEPTED` is not treated as verified.
6. On following daily runs, read processed product again; do not immediately re-write
   while processing (<12 hours). Retry bounded to 3 write attempts, with transient
   HTTP 429/5xx backoff. Failures are placed in `GMC_Verification_Errors`.
7. SKU/MPN enrichment remains capped independently; pending items carry forward.

## Deployment

Upload the files from the package into the repository root, replacing files with the
same relative path, especially `.github/workflows/material-sheet-sync.yml`.

Use existing GitHub secrets (do not paste their values in logs):
- `MERCHANT_SERVICE_ACCOUNT_JSON`
- `MATERIAL_SHEET_ID`
- `GMC_SUPPLEMENTAL_DATASOURCE` = `accounts/535067632/dataSources/10804485868`
- `SHOPIFY_SHOP_DOMAIN` and `SHOPIFY_ADMIN_TOKEN` for SKU enrichment.

Scheduled write is enabled when the updated workflow is committed. For controlled
rollout, disable the existing workflow schedule temporarily in GitHub before uploading,
run one manual job, inspect its artifact and ledger, then re-enable the schedule.

Download `gmc_auto_summary.json`, `gmc_auto_results.json`, and
`staff_sku_sync_summary.json` from GitHub Actions artifacts. Check new hidden
`GMC_Write_Ledger` and visible `GMC_Verification_Errors` in the same Google Sheet.

### Safety and known limitations

- Existing five-item pilot workflow remains unchanged and manual.
- Product data is never written to Shopify or Simprosys primary feed.
- The online pending rows are removed by legacy approval-ingestion workflows after
  preserving approval history, not after GMC processed verification.
- Existing approved records present in the audit may enter the first scheduled batch.
- The system processes only products in the current audit cache; it does not scan all
  1.38 million GMC products daily.
- `GMC_Write_Ledger` must not be manually edited. Approval conflicts stop execution.
- This package was tested offline using fakes. Actual permissions, Merchant API
  responses and processing latency must be validated from GitHub Actions runs.
- If the daily workflow is paused or fails, automatic writing cannot occur until the
  next successful run. This is scheduled automation, not an instant Sheets edit trigger.
