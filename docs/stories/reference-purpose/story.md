# Tell references apart by a closed purpose

Draft story stub, proposed 2026-12-16. Not yet through feature intake.

## Outcome

The operator gives each attached reference a purpose from a closed vocabulary, and the Studio Agent reads that purpose through the reference projection. With several references attached, the agent can propose which reference feeds which workflow input without the operator naming them in chat.

## Context

Trusted entry (PR #218) removed the operator's free-text purpose from what the agent reads, because it is operator-authored text. References now reach the agent as an id and a media type only. The free-text purpose stays visible to the operator.

## Integration boundaries

- The vocabulary is closed and owned by Trellis, so the projection still carries no authored text. Its terms are for feature intake, starting from the roles references play in an image workflow (for example structure, palette, style, subject).
- Existing references keep their free-text purpose and need a migration or an explicit "unspecified" term.
- comfy-opt's reference binding records which reference fed which input. Whether the purpose term travels into the binding is decided at intake against the sibling ledger.

## Open questions

- Is the closed term a replacement for the free-text purpose, or added beside it for the operator?
- Which terms, and may a reference carry more than one?
