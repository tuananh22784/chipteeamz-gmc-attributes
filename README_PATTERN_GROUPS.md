# Pattern Design Review Queue – additional safe grouping

Only the `Pattern` review UI is grouped; `Material`, `Color`, main `Pending_Pattern`, and GMC are unchanged.

## Workflow

- Existing workflow **GMC Attributes Employee Google Sheets Sync (Read Only)** first updates `Pending_Pattern` (one record per Shopify Product ID).
- New step `pattern_group_queue.py` creates/reconciles `Review_Pattern_Queue` in the same spreadsheet.
- Rows are merged across different Product IDs only with an identical *single* design-code token from the title, pairwise similar themes in product titles, and no conflicting nonempty proposed Pattern. This is a potential design match, **not a verified product identity**.
- The group displays all Product IDs and sample titles. Staff should inspect them; only then enter `confirmed_value` and set `status = APPROVE` (or `NOT_APPLICABLE`).
- On the following workflow run, each product receives its own durable `PATTERN:PRODUCT:<id>` rule in `Approved_Attributes`; history is appended and the group exits the review queue after a successful write. The core Audit applies these rules on the next sync.
- If group membership changes between runs, an edited group is quarantined as `STALE_REVIEW` instead of being applied to an altered set of products.
- Existing single-product rows also appear in `Review_Pattern_Queue`. Staff can use this tab as their *only* Pattern entry interface. Do not edit both this tab and `Pending_Pattern` for the same product.
- `Pending_Pattern` remains the backend source of truth and is **not** destructively replaced by the grouped view. `Pending_Color` and Material tabs are not grouped.
- All sheet write operations are guarded by optimistic re-reads. They are not fully atomic across requests; avoid staff editing during the workflow, and restore using Approved_Attributes/History on error.

## Limits

- Having the same design code does not prove identical artwork. Staff must verify the product list before approving the group.
- Design groups are intentionally conservative. Different designs or low-similarity names are left separate; never propagate confirmed Pattern across an unchecked global SKU or style prefix.
- The new script reads the live Pending_Pattern sheet, not an old Audit snapshot. Offline previews are illustrations, not a count of the actual live review queue.
- The group rule is PRODUCT-scoped and does not affect unlisted products introduced in the future. They can be added to a future review group if not already covered.
- Existing approved Pattern values are never overwritten. GMC Write remains OFF.

## Starting in GitHub

Commit repository contents, then run the existing `GMC Attributes Employee Google Sheets Sync (Read Only)` workflow. New `Review_Pattern_Queue` tab is created automatically. Set `refetch_batches=1` if Shopify re-fetch is already complete; zero eligible items does not force a new GMC scan. The run's `pattern_group_review_summary.json` is the authoritative **live** reduction count.

Do not ask staff to edit until you check the actual group membership and queue preview. Group approvals are processed at the **next** run. A PRODUCT rule is created for every Product ID in that group, never for a global design code. Color and Material remain unchanged.
