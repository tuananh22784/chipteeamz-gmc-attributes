# GMC Item ID → Shopify Product ID / Variant ID (Pattern queue)

GMC Shopify item ID format: `shopify_US_<product_id>_<variant_id>`.

Example: `shopify_US_10315597283426_50532863148130`
- country: `US`
- Shopify Product ID: `10315597283426`
- Shopify Variant ID: `50532863148130`

The `Pattern` queue MUST group all variants sharing the same verified Shopify Product ID into one product-level review entry. Never group Color by Product ID: Color may differ by variant.

If Shopify Product ID differs, they are different Shopify products. They MAY be put into a *design review proposal* by an explicit design-code + title similarity rule, but must never be merged as one Shopify product. Their Pattern approvals are persisted as separate `PATTERN:PRODUCT:<product_id>` rules.

`pattern_group_queue.py` now validates product ID and variant ID against GMC Item ID, normalizes the ID to numeric Shopify Product ID before grouping, and rejects inconsistencies. 10 unverified source rows must remain excluded until verified, never silently grouped.

`product_id_validation.json` counts refer to the historic 4,500-row offline Audit supplied in chat, *not the live Google Sheet*. No GMC writes.

On GitHub: upload code including `.github` and `tests`; run `GMC Attributes Employee Google Sheets Sync (Read Only)` with `refetch_batches=1`. Review `pattern_group_review_summary.json`. Do not infer that one shared design code means identical garment Color or Material.
