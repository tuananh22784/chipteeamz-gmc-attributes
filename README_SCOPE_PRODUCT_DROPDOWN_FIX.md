# Hotfix: Pending_Material scope dropdown (ITEM / PRODUCT / STYLE)

Root cause: V3 accepted `PRODUCT` in `material_sheet_sync.py` but the existing
Google Sheets data-validation remained `ITEM,STYLE`. `create_template.py` also
created only that old list. The Sheets sync previously updated values, never
reinstalled the dropdown on the live spreadsheet.

This release adds `GoogleSheets.ensure_material_scope_dropdown()` and calls it
after tab existence checks on every online Material sync. It changes **only**
column I, rows 2 through the last grid row, on `Pending_Material` using Google
Sheets `setDataValidation` (ONE_OF_LIST: `ITEM`,`PRODUCT`,`STYLE`). No employee
values, rows, rule tables, or other dropdowns are cleared. The local Excel
template uses the same three values. Existing values of `ITEM` remain `ITEM` if
`build_pending` detects variant material/style conflicts or edited legacy
entries; a dropdown choice does **not** certify Product-wide material.

To deploy: extract inner `gmc_final_work/` into repository root, commit, run
`GMC Attributes Employee Google Sheets Sync (Read Only)`. Refresh the Sheet and
check I2 dropdown. No need to re-create the sheet. GMC writes remain OFF.

Do not select `PRODUCT` on an incompatible item: approval has product sibling
checks. The scope is a privilege to approve a verified identical fabric for
all variants, not a blanket default for every item.
