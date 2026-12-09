# V3.8.1 - GMC Verification Errors tab

This is an incremental update to V3.8's locked five-item pilot. The existing write/verify scope and lock file remain unchanged. The only new feature is an automated report to the **same employee Google spreadsheet** in a fifth tab named `GMC_Verification_Errors`.

## What happens

- After a `verify_only` or `write_pilot` run, an extra workflow step reads `out/gmc_write_report.json` and syncs errors to the `GMC_Verification_Errors` tab.
- Creates the tab automatically at index 4, after the four current tabs; does **not** modify `Huong dan`, `Pending_Material`, `Pending_Color`, or `Pending_Pattern`.
- Only non-matching verification results and write errors are considered exceptions. `INPUT_ACCEPTED` is not a processed verification and is never marked `PROCESSED_MATCH`.
- Tracks one row per product ID and attribute, preserves employee `staff_note` and original `first_seen_utc`; when an explicit processed match occurs, marks an existing error row as `RESOLVED`. No failure records are fabricated.
- CSV artifact `gmc_verification_errors.csv` and summary `gmc_verification_sheet_summary.json` are uploaded to the workflow artifacts.

## Prerequisites

- Existing `MERCHANT_SERVICE_ACCOUNT_JSON` GitHub secret.
- Existing `MATERIAL_SHEET_ID` GitHub secret referring to **GMC Material Employee Review**.
- Google Sheets API enabled for the GCP project, and the service account shared on that spreadsheet with Editor permission. These are already required for the existing employee review sync.

## How to activate

1. Upload all updated files to the same GitHub repository, preserving `.github/workflows/gmc-approved-supplemental-write.yml` and adding `gmc_verification_errors.py`.
2. GitHub Actions -> GMC Approved Attributes - Supplemental Write Pilot -> Run workflow.
3. For this already-verified 5-item pilot, use `mode=verify_only`, `attribute=all`, `limit=5`, `confirm_account=535067632`, `linked_supplemental_confirmed=true`.
4. Review the new step **Record API verification errors in employee Google Sheet**. It will create the fifth tab. With the last supplied report, there are **zero errors**, so the new tab will have headers only. This is expected.
5. If a future run has verification mismatches or API write failures, they appear as rows; those rows are tracked on subsequent runs.

IMPORTANT: This does not unlock bulk writes, change GMC source rules, or expand the five pilot IDs. No online Google Sheet is modified simply by downloading this archive; a GitHub workflow run with proper credentials is required.
