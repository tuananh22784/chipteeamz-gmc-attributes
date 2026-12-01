# ChipteeAmz GMC Attributes — release candidate for employee review (2026-12-01)

## Scope and verified inputs

Verified the user's exported `material_product_group_summary.json` and
`GMC Material Employee Review - Review_Material_Product.csv`:

- 21 Material Pending; one Material candidate group; two listed variant item IDs;
- `shopify_product_id=4444373516386`;
- 0 employee approvals, 0 new Material item rules, `gmc_write=false`;
- CSV rows=1, unique product=1, valid variant IDs=2, no structural errors.
- The material specification is **not** confirmed. Do not approve based solely on shared Product ID.

The user-provided Material queue has two example variants:
`shopify_US_4444373516386_31740268314722` and
`shopify_US_4444373516386_31740268970082`.
They have different size/color options, but this alone neither proves nor disproves equal fabric composition.

## Existing rules kept

- Pattern grouping: same Shopify Product ID variants share Pattern; cross-product grouping only when design evidence passes existing constraints. `NBT914` is never cross-merged and stays for staff review.
- Color: per merchant variant Item ID; never product-level propagated.
- Material: existing approved master/style and item rules unchanged. New review by Shopify Product ID only with explicit staff evidence `same_material_verified=YES` and approved style + composition. Creates exactly item-scoped rules for listed variants.
- No Merchant Center writes. This release does not add GMC write API calls.

## Hardening in this release

1. Material staff-entered partial reviews no longer vanish on group membership changes. Such rows become `STALE_REVIEW`; they are *not* auto-approved.
2. Material queue verifies its Sheet snapshot immediately before writing durable rules and history.
3. Duplicate durable `Approved_Rules.rule_key` values block the Material group handler.
4. Pattern queue crash recovery: if all grouped Product rules are durably stored with identical values after an interrupted cleanup, remove the already-completed group. History recovery is handled separately. Partial/mismatched rule sets still quarantine as `STALE_REVIEW`.
5. Added `prelaunch_validate.py`: read-only validation of exported Material group JSON+CSV.

## Offline verification

`python -m unittest discover -s tests -q` — 161 tests passed on 2026-12-01.
`python prelaunch_validate.py --summary material_product_group_summary.json --queue "GMC Material Employee Review - Review_Material_Product.csv"` — passed.
Simulated *only in memory*, using the exact exported two-member group with an **illustrative, unverified** material value: 1 approval created 2 item rules and 2 histories; retry generated 0 additional rules and 0 additional history rows.

## Deploy and one-time live smoke test

1. Download current Google Sheets tab backups (at minimum: `Review_Material_Product`, `Pending_Material`, `Approved_Rules`, `History`, `Review_Pattern_Queue`, `Approved_Attributes`, `Attribute_History`). Preserve the latest GitHub `out/` artifact and cache state.
2. Replace repository root code with the *contents* of this ZIP. Do not create a redundant nested folder. Do not change existing GitHub secrets. Commit.
3. Execute GitHub Actions > **GMC Attributes Employee Google Sheets Sync (Read Only)** with `refetch_batches=1`. Verify all steps succeed, and verify both `material_product_group_summary.json` and `pattern_group_review_summary.json`.
4. Verify `Review_Material_Product` has 1 PENDING group listing exactly the two Item IDs above; `NBT914` is separate on the Pattern review tab. Do not populate `confirmed_material` until product evidence has been checked.
5. For the **one controlled live approval**, after verifying the fabric composition and style against Shopify/supplier documentation: fill `same_material_verified=YES`, `confirmed_style` (accurate style), `confirmed_material` (accurate and normalized composition), and `status=APPROVE`. Stop other editors while the workflow runs. Run workflow again.
6. Require: `approved_groups=1`, `new_item_rules=2` (if no pre-existing rule), 2 distinct `ITEM:` entries in `Approved_Rules`, 2 matching History rows, both items removed from `Pending_Material`, and the review group no longer pending. Inspect audit Material approvals for both IDs. No decrease in the previously approved Color/Pattern/Material counts. GMC Write OFF.
7. Run once again with no edits. Require `new_item_rules=0`, no duplicate `ITEM:` entries, and no unexpected STALE/blocked statuses.
8. Once the controlled test passes, staff may begin working from the review tabs. For an item that cannot be confirmed from Shopify/supplier material specs, leave Pending; never guess.

**Important:** Offline tests are not a substitute for the one-time live Sheets write/retry acceptance test; multiple-tab Google Sheets writes are not transactional. Backups and no concurrent edits are required for this controlled launch. `READ_ONLY` refers to GMC, not to Google Sheets.

## Pending work outside this release

Earlier audits counted 84 items without Material approval but only 21 in `Pending_Material`. The remainder have different QA decisions or are outside the group-review eligibility, and must not be treated as completed by this change. Pattern and Color coverage are also unchanged by Material grouping.
