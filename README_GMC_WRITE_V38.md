# V3.8 — Locked 5-item supplemental pilot

The write/verify GitHub workflow is now locked to the five exact offers, approved values and rule provenance in `config/gmc_pilot_lock_20261208.json`, taken from the user-uploaded dry-run. Never use `attribute != all` or `limit != 5` for this pilot. Code aborts if cached audit or approved rules drift.

## Before live write

1. Set `GMC_SUPPLEMENTAL_DATASOURCE` secret to `accounts/535067632/dataSources/<ID>` for a real API supplemental source.
2. Verify the supplemental source is linked to the primary Simprosys source, with desired attribute precedence. Google Merchant Center settings may need user/admin access. Do not replace other existing rules.
3. Update this repository and run `GMC Approved Attributes - Supplemental Write Pilot` with `mode=dry_run`, `attribute=all`, `limit=5`; download new output and confirm the exact five offers.
4. Run `mode=write_pilot`, `attribute=all`, `limit=5`, `confirm_account=535067632`, `linked_supplemental_confirmed=true` only after checking step 2.
5. Review `gmc_write_report.json`: `INPUT_ACCEPTED` is not final processed confirmation. Run `verify_only` later with same inputs, and check again after Simprosys sync.

No automatic writes in employee review workflow. Never include secrets in artifacts. No live API writes were run in development.
