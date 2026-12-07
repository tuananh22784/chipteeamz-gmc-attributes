# V3.3 - Pending Color / Pattern status dropdown fix

Employee-facing sheets remain exactly: Pending_Material, Pending_Color, Pending_Pattern.

## Fix
- On every live attribute_sheet_sync.py run, refresh Google Sheets data validation in column N (status) of the two existing Pending tabs.
- Pending_Color: PENDING, APPROVE.
- Pending_Pattern: PENDING, APPROVE, NOT_APPLICABLE.
- The update is restricted to **data validation**, not cell values; staff-entered status, confirmed values and notes are preserved.
- No extra employee-facing tab, no modification to Material, Color, Pattern decisions, grouping or NBT914 rule.
- The choices are the exact values accepted by the current ingestion validator. NOTE: NOT_APPLICABLE is reserved for Pattern and must be chosen only if a pattern truly does not apply.
- GMC write remains OFF.

## Deploy
1. Back up the current Google Sheet and GitHub source; upload the CONTENTS of gmc_final_work/ to the root of chipteeamz-gmc-attributes.
2. Commit. Run the existing `GMC Attributes Employee Google Sheets Sync (Read Only)` action (refetch_batches=1).
3. In Pending_Color and Pending_Pattern, click status cells N2/N3: options should now appear.
4. For an actual review, enter confirmed_value in column L, select APPROVE in column N; staff_note in M is optional. Run action again to ingest; inspect summary/rules/history. Pattern can use NOT_APPLICABLE if genuine.
5. The dropdown upgrade was tested offline using mocked Sheets API requests, but not yet verified against the user's live Google Sheet.

## Verification
`python -m unittest discover -s tests -q` (180 tests passed at packaging).
