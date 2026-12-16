# Trusted entry: notes

- The project planner's guidance of 2026-12-16 settled text only, no length floor, exact matching without encoded forms, and refusal before persistence or dispatch including fork replay. The spike evidence under `spike-results/` supports the narrower claim.
- Storage choice (R1) was made at intake and awaits the engineer's veto at feature PR review. A headless machine with no credential store cannot register values, which the spec treats as an explained refusal.
- Open for slice design: the exact fork replay seam, and whether the SDK diagnostic suppression can be done at the logger or must wrap the client.
