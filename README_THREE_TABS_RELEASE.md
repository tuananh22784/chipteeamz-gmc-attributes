# ChipteeAmz GMC Employee Review — 3-tab workflow (read-only GMC)

## Employee-facing tabs ONLY

1. `Pending_Material`: enter `confirmed_style`, `confirmed_material`, then `status=APPROVE`. `scope=PRODUCT` means the employee certifies material for the **entire Shopify Product ID**, not merely the displayed variant. `scope=ITEM` is for known mixed-material products, or a specific variant. `scope=STYLE` remains a restricted expert-only global style rule. Employees MUST check production fabric specs before approving; never infer Material from product ID alone.
2. `Pending_Color`: enter `confirmed_value`, choose `status=APPROVE`. All Color rules are per GMC Item ID / variant.
3. `Pending_Pattern`: enter `confirmed_value`, choose `status=APPROVE` (or `NOT_APPLICABLE` where appropriate). `scope=PRODUCT` applies to one Shopify Product ID. `scope=PRODUCT_GROUP` shows a **pipe-separated list** of product IDs in the `product_id` field and readable group membership in `variant_options` / `product_title`. Approving creates independent persistent PRODUCT rules for each listed ID. Review the included product titles carefully before approving. `NBT914` is deliberately excluded from cross-product grouping.

The other tabs (`Approved_Rules`, `History`, `Approved_Attributes`, `Attribute_History`, and the legacy `Review_Material_Product`, `Review_Pattern_Queue`) are NOT for employee editing. On each Color/Pattern sync, these six backend/legacy tabs are hidden (not deleted); the three `Pending_*` tabs are visible. The workflow no longer invokes the two `Review_*` modules; old data remains intact.

## Migration and safety

- Back up Google Sheets before replacing code. Preserve cached `out/` and source evidence.
- On first workflow execution, previously unedited Material `ITEM` Pending entries migrate to Product scope when all **audited** variants belong to a compatible single style, subject to conflict checks. User-edited ITEM entries are preserved, not silently rewritten.
- Product Material rules apply to Shopify-verified variants of the same product with no contrary resolved style; explicit per-item overrides take precedence. This is staff attestation; absence of an audited conflict does not independently verify unseen Shopify variants.
- Pattern groups are reconstructed from real audited titles and preserved user edits. Group membership and example title are verified at review time, so stale approvals fail closed. Rule/history persistence is append-only and idempotent on retry, but Google Sheets updates spanning tabs are not atomic.
- Workflow must remain `GMC Attributes Employee Google Sheets Sync (Read Only)`; `gmc_write=false`.
- Google Sheets may have existing data-validation drop-down restrictions for Material `scope` from previous workflows. Update Material scope dropdown options to `ITEM`, `PRODUCT`, `STYLE` if `PRODUCT` appears invalid; do NOT remove other protections.
- `Review_Material_Product` and `Review_Pattern_Queue` legacy tabs are NOT read or synchronized by this release; do not enter new approvals there. Any previously filled unprocessed rows in those legacy tabs require manual migration/inspection before staff operation.

## Operator preflight

1. Run `python -m unittest discover -s tests -q` in the GitHub repo root.
2. Backup `Pending_Material`, `Pending_Color`, `Pending_Pattern`, rule/history tabs, and the latest artifact cache.
3. Upload files from inside `gmc_final_work/` in the ZIP into the GitHub repository root; commit. The ZIP directory itself must NOT become a subfolder of the repo.
4. Trigger GitHub Action with `refetch_batches=1` (read-only GMC). Check audit row count and checkpoint are unchanged. Inspect `Pending_Material` Product scope, `Pending_Pattern` Product Group scope and 8 separately reviewed NBT914 products.
5. Employee pilot: approve one known Product-scope Material sample with verified matching fabric specs, one Color variant and one Pattern grouped product; run action and verify persistent records, history, audit changes. Run twice to ensure no duplicate rules and no data loss.
6. Do not enable GMC API write until separate explicit authorization and feed override checks.

## Notes

Offline test coverage is not a substitute for real Google Sheets acceptance tests. The current audit is 4,500 GMC items, not the full catalog. Employee validation of product-wide fabrics remains mandatory.
