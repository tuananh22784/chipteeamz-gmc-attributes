# V3.4 - Staff-confirmed PRODUCT Material precedence over generic Shopify style

This is the full V3.3 source tree with a targeted fix in `unified_rules.py`.

## What changed

- For PRODUCT-scoped Material rules already approved in `sheet_approved_rules.csv`, generic Shopify style labels such as `Women` no longer block the employee's `confirmed_style`.
- Specific contradictory variant styles (such as `Hoodie` vs. `Short Sleeve Polo Shirt`) still block applying a product-wide rule.
- Existing GMC material is never overwritten. Unverified Shopify rows remain ineligible.
- Item-level confirmations retain priority over product-level confirmations.
- All Color and Pattern approval rules, grouping, staff-approved values, and the NBT914 exception are unchanged. GMC WRITE remains OFF.

## Real-data verification

On `audit(20261207-074700).csv` and `sheet_approved_rules(1).csv`:

- PRODUCT:7521610563682, `Women` -> staff-confirmed `Short Sleeve Polo Shirt`, `Polyester`.
- PRODUCT:7493785780322, `Women` -> staff-confirmed `Short Sleeve Polo Shirt`, `Polyester`.

Both return `STAFF_APPROVED_READ_ONLY` on re-evaluation.

## Deploy

1. Back up `out/` cache and Google Sheets; leave staff approvals untouched.
2. Upload the contents of `gmc_final_work/` into the GitHub repository root, replacing existing files, and commit.
3. Run the existing `GMC Attributes Employee Google Sheets Sync (Read Only)` with `refetch_batches=1`.
4. Inspect the resulting `audit.csv` and `summary.json`: both Product IDs should have `approved_material=Polyester` and `material_decision=STAFF_APPROVED_READ_ONLY` (assuming same data/Shopify verification).
5. Verify existing approved counts and rule keys are preserved before enabling any GMC write. Keep GMC write OFF.

Validation: 185/185 offline unit tests, and actual-data two-product assertion passed. Live GitHub/Google Sheets validation is still required.
