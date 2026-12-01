# Targeted Pattern review-queue optimization

Only `pattern_group_queue.py` changes for business logic. It recognizes exact
Shopify product titles ending in the same design code, even when the GMC
Title contains a variant suffix (`..., Men's Polo / L`). Product IDs remain
independent and each approved group creates PRODUCT-scoped rules, not
SKU-global rules. Existing Color, Material, and Pattern inference unchanged.

Offline validation on the supplied 3,627-row `Review_Pattern_Queue`:
- 3,741 unique products preserved
- Group rows decrease from 3,627 to 3,620 (7 fewer manual decisions)
- `NBT914`: eight previously separate product IDs form one review group
- Simulated approval: eight PRODUCT rules and eight history rows
- Simulated re-run: zero duplicate new rules

The existing Google Sheets sync workflow continues to generate
`Review_Pattern_Queue`; it does not automatically approve any Pattern.
Make a backup before installing, then run the existing
`GMC Attributes Employee Google Sheets Sync (Read Only)` workflow.
No GMC or live Google Sheet updates were performed by the offline tests.
