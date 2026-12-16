# Slice plan: reference role

_As of 2026-12-16 · story: [story.md](../../docs/stories/reference-purpose/story.md) · spec: [spec.md](spec.md) · branch `feature/reference-purpose/main` from `e42fec8`_

1. **Attach a reference with a role and show it to the agent** · Proposed next
   The attach route and form require a role, stored records without one read as `unassigned`, and `list_references` returns the role. This is the thin vertical slice that proves the agent can tell references apart (R1, R2, R3, R5, R6, and the attach half of R7). Criteria 1, 2, 3, 5 and 6.
2. **Change a reference's role** · Tentative
   The operator-only change route and the studio control, including giving an unassigned reference a role (R4 and the rest of R7). Criterion 4. Waits on slice 1's stored role.

## Open decisions

- The role list (spec R1). A: accept the proposed seven roles; the slices proceed as planned. B: revise the list first; only R1's constant and the form labels change. Recommended: A.
