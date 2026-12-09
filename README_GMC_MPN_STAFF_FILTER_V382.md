# V3.8.2 — MPN employee-code filters

## What is confirmed / not confirmed

- Google Merchant API exposes processed-product `productAttributes.mpn` as a string.
- V3.8.1 did **not** extract MPN into audit or pending queues. This extension GETs GMC processed products for exact queued `offerId`, `feedLabel`, `contentLanguage`, then reads the actual `mpn` value.
- **Actual live MPN values have not been inspected** from this environment. The first successful GitHub run will show returned MPN and whether the first three characters conform to `A05`, `I01` style staff codes. MPNs like `230526_01` are **not** forced into a staff code; the cell remains blank pending owner clarification.
- This is **read-only to GMC**; it writes only two appended columns per existing pending tab and an internal cache tab in the same employee Google Sheet.

## Output in online Google Sheet

| Tab | Existing review columns (unchanged) | Appended columns |
|---|---|---|
| Pending_Material | A:N | O: MPN, P: Staff Code |
| Pending_Color | A:O | P: MPN, Q: Staff Code |
| Pending_Pattern | A:O | P: MPN, Q: Staff Code |

New `_GMC_MPN_Index` is an internal hidden tab holding exact GMC Item ID, its MPN, 3-character staff code, and lookup status. It is keyed by Item ID, so approvals, row deletion, reordering or refreshes cannot make the codes drift between products. Missing or nonmatching MPNs are left blank (do not infer from SKU/title). `Staff Code` uses an exact letter + two digits pattern, e.g. I01, A05.

After the workflow runs, click the filter icon on the `Staff Code` header and choose a code such as `I01`, independently in each pending tab. The script automatically installs a basic filter only if no existing basic filter or filter views exist; it does not replace user-created filters.

## Deploy

1. Back up the Google Sheet (the four employee-facing tabs and any backend tabs) and commit existing working V3.8.1 code.
2. Copy the **contents** of `gmc_final_work/` into the repository **root**, replacing same-named files and adding `gmc_staff_mpn_sync.py`, test, and this README.
3. No new secrets: existing `MERCHANT_SERVICE_ACCOUNT_JSON`, `MATERIAL_SHEET_ID`, and `GMC_ACCOUNT_ID` are reused. The service account needs Sheets Editor access and GMC Product read access.
4. In GitHub, execute **GMC Attributes Employee Google Sheets Sync (Read Only)** (not `GMC Approved Attributes - Supplemental Write Pilot`), with `refetch_batches=1`.
5. Open the Actions artifact `staff_mpn_sync_summary.json`. Expected initial enrichment is at most **300 previously uncached unique Item IDs** per scheduled run; cached IDs incur no repeated API calls. The live sheet adds populated MPN/Staff Code progressively as the read-only sync repeats. Do not increase limits until permissions and results are checked.
6. Manually inspect several actual `MPN` values against GMC's product-detail field and verify the staff-code convention. Empty or invalid values stay blank.

## Controls

- All changes to Google Sheets occur **after** existing material/color/pattern approval processing, without rewriting or adding columns to the approval schema itself. It only updates the new output columns, never employee input columns.
- Before writing the filter columns, the script re-reads the pending row IDs and aborts if any concurrent edits moved or changed the queue.
- If GMC returns 404, record a NOT_FOUND status, without attributing a staff code. Temporary API failures are not cached; the workflow can retry later.
- The internal cache avoids a full GMC catalog scan; only current pending item IDs are requested. At most 300 new Product GETs per run; no product updates or GMC feed writes.
- Back-end `GMC_Verification_Errors` created in V3.8.1 is not changed.
- If you need to recheck previously missing MPNs after correcting feeds, a subsequent controlled cache invalidation should be added; don't manually rewrite the cache entries while a sync is running.
