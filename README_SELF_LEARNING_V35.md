# V3.5 – Staff-approved Self-Learning, 3 Pending tabs only

## What changes

- Treat staff APPROVE as an authoritative *value*, not as evidence to extrapolate a new global rule. New confirmed colors and pattern names are accepted if nonempty and safe for Sheets/CSV; material composition text is similarly permitted without a closed fabric vocabulary. Composition percentages, when explicitly present, must total 100%.
- Continue to enforce immutable Shopify IDs, narrow ITEM/PRODUCT/STYLE scopes, existing rule conflicts, and Shopify verification. A staff-approved value is never allowed to overwrite an already verified different value.
- Learn exact-title/variant suggestions from **at least 2 distinct approved Shopify Product IDs** where their approved values agree. No auto-approvals from these suggestions. Conflicting values produce no suggestion. `NBT914` is always excluded from cross-product Pattern suggestions.
- Apply learned Color and Pattern suggestions **inside the existing `suggested_value`/`evidence_source` columns** of `Pending_Color` and `Pending_Pattern`, only where standard suggestion is blank. Staff confirm in the same tabs.
- Learn Material subtype hints from two independent Product/Item approvals with exactly the same raw variant Style and identical confirmed Style; show approved style as the **first option in column J dropdown** of `Pending_Material`, never auto-select. Conflicts disable hints. Existing Material Master remains unchanged.
- Persist `staff_learning_summary.json` as an artifact after Color/Pattern sync; it is a run report, not a new employee tab.
- No new Google Sheets tabs for employees. GMC Write remains OFF.

## Installation

Upload the **contents inside `gmc_final_work/`** to repository root, preserving `.github/workflows/material-sheet-sync.yml`. Run `GMC Attributes Employee Google Sheets Sync (Read Only)` with `refetch_batches=1`. Backup Google Sheets and `out/` before deployment. Review `staff_learning_summary.json`, `attribute_sheet_sync_summary.json`, `material_sheet_sync_summary.json`, `summary.json` and the three Pending tabs.

## Operational caveats

- This release does **not** turn staff-approved values into global Style-to-Material mappings. That requires explicit user-approved policy for broader scope.
- An approved `Black color` Pattern remains the employee's exact value; the script cannot establish whether it is a suitable GMC `pattern` taxonomy value. Reuse is limited to explicit scopes and conservative suggestions.
- Existing `INVALID_VALUE`, `MISSING_OR_GENERIC_VALUE`, and `INVALID_MATERIAL` rows are retried automatically using the employee-confirmed value. Their immutable identities, product-scope conflicts and group membership are checked again; truly invalid values remain Pending. No employee reentry is required for previously rejected-but-now-valid values.
- The GitHub cache and persistent Google Sheets rule state have different persistence semantics. Sheet read/write is not transactional; keep backups and test one real approval before bulk operation.
- This release is tested offline, not against the live Google Sheets API in this environment. No Shopify or GMC write calls were executed.
