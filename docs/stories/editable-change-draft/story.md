# Editable change draft

**Outcome.** The operator reviews and edits what will be asked of Optimus before anything runs: what to change, how to judge it, the image count and the files supplied. Optimus's own validation corrects the fields it objects to, and the Studio agent only fills the form in during its reply.

**Source.** `plans/roadmap.html` item "Editable change draft"; PRD D1, D2, D3, A4, D6.

## Behavior

- The draft of a branch's open card has two parts: **what to change** (the instruction, the only statement of intent; no field called goal) and **how to judge it** (rubric rows). It also has optional context, an image count and the supplied files.
- The Studio agent pre-fills the draft during its reply. While a reply runs the form is read-only. The operator's edits are never overwritten and the draft has no revision number or per-field tracking.
- The draft is saved outside Git and survives a restart.
- Rubric rows are rendered from the schema Optimus publishes (`clo schema`): a type dropdown of the offered row kinds, a value control that fits the kind (bounded number, or dropdown of allowed values), remove and add controls. Trellis keeps no copy of any domain model. The draft starts from the branch's rubric at its tip.
- A boolean row carries "must be true for every image".
- Removing a row also removes the summaries that name it, and the draft says so before the operator submits. A change has no objective.
- Optimus validates the draft (`clo validate`); each error appears on its field, at the path Optimus names, in Optimus's words.
- The image count defaults to the effective sample count Optimus reports for the branch, shown before submit; the operator can override it for that draft.
- The submit control reads **Approve & Go**. Only the operator's action submits; the agent cannot. It builds the request document from exactly what the operator sees, has Optimus validate it, and calls `clo change`. After it the card is read-only.
- Optional context the operator or agent adds is visible in the draft (PRD A4).

## Acceptance criteria

1. The form renders rows from `docs/fixtures/caller` `rubric.json` and the schema, with no hand-kept row-kind list in Trellis.
2. Validation errors from the validate fixtures land on the named fields.
3. The effective image count from `validate-result.json` is shown and an override is kept for that draft.
4. The draft survives a restart and is never overwritten by the agent after the operator edits it.
5. The form is read-only exactly while an agent reply runs.
6. Removing a row warns about the summaries that go with it.
7. Approve & Go sends `clo change` a request document equal in shape to `request-change.json`, built only from the visible form, and the card is read-only afterwards. The fake `clo` records the request, and the test compares it with the form.

## Out of scope

Live cards, progress events and run following (the next roadmap item, "Change and live card"), explorations and their draft, integration, workspace polish (W1, W2), and any run against a real Optimus.
