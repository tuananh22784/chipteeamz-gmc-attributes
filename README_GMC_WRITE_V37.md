# V3.7 Merchant API Supplemental Writer – Controlled pilot

The existing employee review workflow stays READ_ONLY and the employee only works in the 3 Pending tabs. A separate **manual-only** workflow, `GMC Approved Attributes - Supplemental Write Pilot`, writes fields from the latest approved rules and audit using Merchant API v1. No automatic writes on schedule.

## Critical configuration

1. In GMC account `535067632`, create/identify an **API supplemental product data source**, link it to the Simprosys primary source, and make sure the relevant default rules allow the supplemental source to override `color`, `pattern`, `material`. Configure via Merchant Center UI or supported data source rules; do **not** change Simprosys ownership.
2. Add GitHub Actions secret `GMC_SUPPLEMENTAL_DATASOURCE` with the full resource name `accounts/535067632/dataSources/NNNNNN`. Reuse existing `MERCHANT_SERVICE_ACCOUNT_JSON` with access to GMC. Do not upload credentials into Git.
3. Run normal Employee Google Sheets Sync first, so `out/audit.csv` and `out/sheet_approved_*rules.csv` reflect the latest staff decisions. Backup existing state.
4. Actions → **GMC Approved Attributes - Supplemental Write Pilot**: `mode=dry_run`, `attribute=all`, `limit=5`. Download `gmc_write_plan.json` and check the five item IDs and values. Dry-run requires no credentials or Google API calls.
5. Only after confirming the supplemental source is linked to primary and the plan is accurate: `mode=write_pilot`, `limit=5`, enter `confirm_account=535067632`, set `linked_supplemental_confirmed=true`. Examine `gmc_write_report.json`.
6. Later, run `mode=verify_only` with **the same attribute and limit**, after Google processes the inputs. Inspect `PROCESSED_MATCH`; `MISMATCH_OR_PROCESSING` means inspect feed rules/processing and DO NOT scale up.
7. Do not increase to 100 until a Simprosys sync has occurred and processed attributes still match. `INPUT_ACCEPTED` is not equal to `PROCESSED_MATCH`.

## Safety characteristics

- Current pilot exports **only employee-approved** values corroborated by the audit (not inferred Master values), with ITEM/PRODUCT identifiers cross-checked. Style-wide Material rules are not bulk-exported automatically without an independent style applicability validation.
- Reads processed product first and does not create missing products or take over the primary source.
- PATCH existing supplemental input by specified field mask, or INSERT into the *supplemental* source only on missing supplemental input. The writer never writes to a primary source.
- Writes only `color`, `material`, `pattern`. `productInputs.patch` updates those named fields only; INSERT has just the approved fields. These values may not appear in the processed product unless supplemental feed linkage and priorities are correct.
- Never sends values from draft Pending cells or unmapped historical item IDs.
- The dry-run/verify results are uploaded in workflow artifacts. No scheduled write; no stored secrets in downloaded artifacts.
- For a product previously inserted into the same supplemental source, PATCH avoids deleting other fields. API write acknowledgements may appear before processed product updates.

## Limitations

The user must supply and explicitly confirm the GMC supplemental **API** source ID and feed rule configuration; this cannot be inferred from a Shopify Product ID or the old supplemental CSV source. This code cannot verify feed-rule priority programmatically without a live Merchant Center session. Actual API write success is not demonstrated by offline unit tests.

## Pilot offline baseline (historical snapshot)

Dry-run performed on the previously supplied 2026-12-07 Audit and rule CSVs: 433 unique staff-confirmed Shopify item IDs eligible; sample 5 selected. This is **not** a current production count, and no Merchant API write was performed. Latest synchronized `out/` on Actions determines actual eligibility.

## What remains for production enablement

- Confirm the supplemental API data source's link and precedence relative to Simprosys. Check the processed `Product` after a write and after Simprosys next sync.
- Only staff approved ITEM/PRODUCT attributes are included in this first pilot. Existing 4,416+ Material Master-approved values are *not* bulk-submitted by this writer; expansion requires a separate explicit change and a wider representative verification.
- Auto-scheduled mass writes are intentionally absent. Increase throughput or add scheduling only once verified with actual GMC data.
