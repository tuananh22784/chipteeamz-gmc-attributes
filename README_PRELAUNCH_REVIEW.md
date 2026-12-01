# Pattern review pre-launch hardening (NBT914 exception)

## Scope
- Preserve all existing Material, Color, and Pattern inference rules.
- DO NOT group different Shopify Product IDs with design code `NBT914`, even when their artwork Titles match. Each of the eight products remains a separate Pending Pattern review group, with no auto-approval.
- Other design-code grouping and Product-ID normalization are unchanged.
- Fail closed when a previously displayed group's `example_titles` changes before approval, or when duplicate group keys occur.
- Recover any missing History row when an approved PRODUCT Pattern rule is already durable but GitHub was interrupted between writing Approved_Attributes and History. Re-running must not create duplicate rules/history rows.

## Offline checks
- 144/144 unit tests passed (`python -m unittest discover -s tests -q`).
- Compared supplied 3,627-row historical queue and 3,620-row proposed exact-title queue:
  - 3,741 unique Shopify Product IDs in either representation.
  - NBT914: 8 distinct Product IDs -> 8 separate review rows.
  - Result: 3,627 review rows, 111 multi-product groups, 114 redundant review rows saved.
  - No GMC write; no Google Sheets online write.
- CSV preview is for inspection only. Do not import into the live Sheet over existing employee edits.

## Before enabling employee approvals (live smoke test)
1. Back up all Google Sheet tabs, including Pending_Pattern, Review_Pattern_Queue, Approved_Attributes, Attribute_History.
2. Verify NBT914 appears as 8 independent pending groups after an ordinary read-only sync; any previously approved merged NBT914 row must be reviewed manually, not propagated.
3. On a nonproduction copy of Google Sheets, approve one carefully verified 2-product group. Run sync twice. Confirm exactly two PRODUCT-scoped rule keys, two History records, no duplicate records and that both products get the approved Pattern on the following Audit sync.
4. Simulate an interrupted write (Approved_Attributes exists, History missing) in the copy and verify History restoration with no new rule. Test an edited Title between review and processing and ensure the approval is blocked.
5. Check permissions, data access scopes and that no Merchant/Shopify writes are enabled.
6. Keep employee Pending under restricted edit access until these online checks pass.

## Known limitations
- Google Sheets append/delete operations and the preceding snapshot check are not a true atomic cross-sheet transaction. If a concurrent edit occurs during a multi-request operation, the code rejects detected changes; online smoke test and monitoring are still required.
- `example_titles` is checked against the current Pending snapshot, not fetched live from Shopify during the approval step. If product content is edited after evidence was cached, this gate alone cannot detect it. Consider refreshing Shopify product metadata or checking evidence age before scaling employee approvals.
- Approval grouped by PRODUCT applies to all its variants, as explicitly agreed for Pattern; Color remains variant-scoped.
- The group sync writes PRODUCT-scoped rules during its stage; the main Attribute Sync stage preceding it uses those rules on the NEXT scheduled/manual workflow run.
