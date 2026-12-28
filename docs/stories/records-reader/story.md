# Cards from Optimus's records

> **Superseded for the card shapes** by `docs/stories/iteration-card/story.md`. Cards, details and exploration groups are now read from the Iteration and Exploration documents, and images from the paths in them. The collapse of an applied exploration on every branch carries over unchanged.

**Outcome.** The operator sees the cards of a branch as Optimus recorded them. Every field on a card comes from Optimus's own history and record views, so what the operator reads is what Optimus wrote, not what Trellis inferred from Git commit text or private files.

**Source.** `plans/roadmap.html` item "Cards from Optimus's records"; PRD K1, K2, K3, K5, K6.

## Behavior

- A branch shows the cards `clo history` returns, newest first, a page at a time, with older pages on demand.
- Opening a card shows the detail `clo show` returns: request, hypothesis when supplied, diff, rubric, each output with its observations, computed summaries with their coverage, and the lesson or the reason there is none.
- A commit Optimus did not write is not a card.
- An exploration is one card whatever its state, with its tries nested in the order recorded, abandoned tries included with stage and reason, and the stop reason and target status once the search has ended. Members are never counted twice.
- Outcomes show as recorded: completed, unscored or abandoned. An unscored card says so with its reason and shows no zero. A card with an empty rubric shows no score, rank or verdict.
- An image is shown from the evidence Optimus names, resolved through `clo evidence`. A missing, unreadable, unsupported or mismatched image shows that state and the card keeps its other evidence.
- Refusals and errors show Optimus's category and code in its own words.
- Where one record is unreadable, Trellis says so and shows the rest.

## Acceptance criteria

1. Cards, card detail and exploration grouping on screen equal what the `docs/fixtures/caller` history, record and error fixtures describe.
2. Paging reads newest first and pages back with `next_before` without recounting a card.
3. No card field is read from a commit trailer or file layout.
4. Unavailable, false, empty, zero and never-asked are distinct on screen (PRD T13).
5. Nothing is marked best, ranked or derived (PRD T15).

## Out of scope

Submitting changes, drafts, live cards, progress events, status and run following, explorations on screen beyond reading them, and any run against a real Optimus. Following a run keeps its present lock and `run.err` mechanism until the change feature replaces it.
