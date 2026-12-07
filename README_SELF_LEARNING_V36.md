# ChipteeAmz GMC Employee Review V3.6 - Material Learning Source Fix

## Fixed defect

In V3.5 `attribute_sheet_sync.py` called `learning_report(out, rows, rules)` without passing the `Material` approvals. The optional argument defaulted to `()`, yielding `material_rules_seen: 0` even though the Material sync had successfully saved 11 rules in `Approved_Rules`.

V3.6 loads `out/sheet_approved_rules.csv` from the earlier `material_sheet_sync.py` step, validates the CSV schema and unique rule keys, compares its row count against the current run's `out/material_sheet_sync_summary.json`, and calls `learning_report(out, rows, rules, material_rules)`. Missing, malformed or stale snapshots now stop the workflow instead of silently claiming no rules.

## Scope and guarantees

- Employee actions remain **only** in `Pending_Material`, `Pending_Color`, `Pending_Pattern`.
- `Approved_Rules`, `Approved_Attributes`, and History continue to be managed by the code; do not edit them manually.
- Existing human approvals (including previously accepted terms such as `Black color`) are not rewritten, removed, or questioned by this patch.
- Color remains item/variant-scoped. Pattern retains grouped products and the `NBT914` exception. Material remains ITEM / PRODUCT / STYLE with conflict checks.
- Learning suggests values, it does not extrapolate Material across unrelated Product IDs.
- **No GMC API writes**: `gmc_write: false`.

## Evidence verified offline

- Full suite: 202 tests passed, including six new Material snapshot integration tests.
- Replay using the uploaded snapshot of 8 persisted Material rules, 479 Color/Pattern rules and a 4,500-row Audit: 8 Material rules were seen and one Style suggestion was learned (`Women` -> `Short Sleeve Polo Shirt`). The later live run reported 11 Material rules; those exact 11 rows were not supplied with this V3.6 request, so its live rule count must be confirmed by the next GitHub workflow.

## Deploy

1. Back up the live Google Sheet and the previous successful GitHub artifact before replacing code.
2. Upload **contents within `gmc_final_work/`** to repository root; preserve `.github/workflows/` paths. Do not upload `out/`, local credentials or a nested folder wrapper.
3. Commit and run **GMC Attributes Employee Google Sheets Sync (Read Only)** with `refetch_batches=1`.
4. Examine `staff_learning_summary.json`:
   - `material_rules_seen` must match `material_sheet_sync_summary.json.approved_rules`.
   - `material_style_suggestions` may be zero in genuinely conflicting/no-support data, but no longer because the data was omitted.
   - `gmc_write` must be `false`.
5. Confirm totals in `summary.json` do not regress and employee Pending tabs retain ongoing entries. A workflow failure must not be worked around by skipping validation.

This patch has been validated offline, not by interacting with the user's live Google Sheet. Production end-to-end acceptance requires the next successful workflow output.
