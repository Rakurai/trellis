# Notes: Editable change draft

## Open decisions (2026-12-22, from slice 2 design)

1. **A row's `value`.** The caller contract gives a question no place for it: bounds and allowed values belong to the kind, and a kind's `parameters` go into the question text, not a key. A change request has no conditions to carry a threshold. Until settled the value is stored and shown and is not sent. The likely home is a threshold on an exploration's target condition (PRD D4), so it is a gap for the exploration draft and for Optimus's contract to settle. It does not block slices 2 or 3.
2. **Supplied files as `inputs`.** The contract maps a declared input name to caller paths, and the caller states no destination. Slice 2 sends no `inputs`. Slice 3 settles this from `clo schema plugin` and the plugin contract before it builds the final request, and returns the gap to the lead if the contract cannot settle it.
