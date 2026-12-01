# Material Product ID Review (staff-confirmed; GMC READ ONLY)

This module adds `Review_Material_Product` to the existing spreadsheet. It does **not** modify the rules for Pattern, Color, or Material master/style. `NBT914` stays separate in the Pattern grouping module.

## Why Product ID alone is insufficient for Material

One Shopify Product ID can contain several variants with different materials. The new queue only suggests candidates when **all audited variants of that Product ID** are in Material Pending, all have Shopify-verified IDs and no pre-approved/current materials, and their resolved styles do not conflict. It does **not** claim to know about variants beyond the 4,500-item audit. A staff member must check the listed variants and explicitly assert that they share one material.

The queue is a supplemental view of `Pending_Material`, not a replacement. Existing item-level Pending remains available until an approved group has been durably recorded and rebuilt.

## Staff review workflow

1. Open tab `Review_Material_Product` after GitHub workflow finishes.
2. Compare `shopify_product_id`, `variant_count`, `item_ids`, `variant_styles`, `example_titles` with the actual Shopify product and material specifications.
3. Only if all **listed** variants genuinely have the same fabric composition:
   - set `same_material_verified` to `YES` (uppercase);
   - enter `confirmed_style` (exact garment style; for blank styles verify this manually);
   - enter `confirmed_material` such as `100% Polyester`, `96% Polyester, 4% Spandex`, or `Cotton`;
   - optionally enter `staff_note` explaining evidence;
   - set `status` to `APPROVE`.
4. Run `GMC Attributes Employee Google Sheets Sync (Read Only)`. It creates an `ITEM:` rule and a History entry for **each listed Variant Item ID**, rebuilds the audit, then removes handled Pending rows and the group row.
5. If variants differ in material, **do not approve the group**; process individually using `Pending_Material` or leave the group pending.

All identities are checked again immediately before accepting approval. A changed group membership, title, style, missing explicit YES, conflicting existing material, or incorrect Shopify Product/Variant ID prevents approval.

## Artifacts and safety

`out/material_product_group_summary.json` describes the candidates, reviewed groups and rule changes. The workflow also uploads `out/sheet_approved_rules.csv`, `out/material_sheet_sync_summary.json`, and `out/audit.csv`.

All GMC writes remain disabled. Writes happen only in Google Sheets `Approved_Rules`, `History`, `Pending_Material` and `Review_Material_Product`.

The queue uses the Sheets API with optimistic checks but operations on different tabs are not an atomic transaction. A later run can recover missing History after rules were committed. Operators should back up Sheets before the first live approval, avoid editing during sync, and verify a single test group before staff roll-out.

## Offline test results (historical audit)

`audit(20261128-103953).csv`: 21 Material Pending item rows, **1** eligible product group of **2** item IDs (`shopify_US_4444373516386_31740268314722` and `shopify_US_4444373516386_31740268970082`). This is NOT evidence that the pair shares the same fabric; human verification is required. A current live audit can differ.

Run tests with `python -m unittest discover -s tests -q`.
