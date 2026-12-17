# Slice plan: reference role

_As of 2026-12-17 · story: [story.md](story.md) · spec: retired at completion, see `plans/reference-purpose/spec.md` at commit 52bdf67 · branch `feature/reference-purpose/main` from `e42fec8`_

1. **Attach a reference with a role and show it to the agent** · Accepted ([#223](https://github.com/Rakurai/trellis/issues/223), [PR #227](https://github.com/Rakurai/trellis/pull/227))
   The attach route and form require a role, stored records without one read as `unassigned`, and `list_references` returns the role. This is the thin vertical slice that proves the agent can tell references apart (R1, R2, R3, R5, R6, and the attach half of R7). Criteria 1, 2, 3, 5 and 6.
2. **Change a reference's role** · Accepted ([#228](https://github.com/Rakurai/trellis/issues/228), [PR #231](https://github.com/Rakurai/trellis/pull/231))
   The operator-only change route and the studio control, including giving an unassigned reference a role (R4 and the rest of R7). Criterion 4. Waits on slice 1's stored role.
