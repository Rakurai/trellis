# One card for each iteration

**Outcome.** An iteration is one card, read from the Iteration and Exploration documents Optimus now publishes. The card shows the state of the iteration at the time it is read, with each file and answer exactly as Optimus recorded it.

**Source.** `plans/roadmap.html` item "One card for each iteration" (`s-card`); PRD K1, K2, K6, K7, T13, T15, P4. It replaces the card shapes of `docs/stories/records-reader/story.md`.

## Behavior

- The card reads the Iteration and Exploration documents wherever they appear, in a history item or in a show result. Their shapes replace the earlier record shapes. No card field comes from the evidence call, a commit trailer or file layout.
- Each phase renders from the document as it stands: the request and any proposal reason, the edit, Check objections and repairs in order, outputs, observations and lesson. A failed or stopped iteration keeps its phase and actual cause.
- "As they arrive" (K7) needs the watch path from `s-change`. Until then the card shows its state at the time it is read and refreshes on a plain re-read.
- Requested samples, realized samples and file count are shown apart. A partial result, a failed sample or a missing file leaves the other results visible. A false answer differs from an unavailable one, from empty text, from zero and from a question never asked, and an unavailable answer shows its reason.
- An unscored card shows the recorded reason on the card. An empty rubric shows outputs and any lesson without a score, rank or verdict. No try is marked best.
- Images and the editable workflow are named by the absolute paths in the document. The workflow's path is shown. Opening it in ComfyUI is the `s-open` spike.
- Each additional run on the document shows separately, with Optimus's combined summaries by default and access to each run. Requesting more is `s-more`.
- An exploration is one card with its tries nested in the order recorded, each try drawn by the same card, as on main today. Its group view moves onto the Exploration document. An applied exploration collapses on every branch, as the records reader does.
- Optimus's message, code, affected item and phase show as supplied.
- The Studio agent's read tools read the same new documents. No feature on main is left reading the earlier shapes.

## Acceptance criteria

1. Cards, card detail and exploration groups on screen equal what the test documents describe. The fake `clo` serves documents generated from the contract's types and the iteration fixture with two runs.
2. No card field is read from the evidence call, a commit trailer or file layout, and the evidence call is no longer made.
3. An iteration in each of running, failed, stopped and finished shows its phase, its request and, on failure, its cause.
4. Requested samples, realized samples and file count appear apart. With two requested samples where one produced an image and a mask and the other failed, one realization, two files and the failure are visible, and a false answer differs from an unavailable one (PRD T13).
5. A missing image leaves the other results visible.
6. Nothing is marked best, ranked or derived, and an iteration with no questions shows outputs and any lesson without a score or verdict (PRD T15).
7. The loopback server serves a file only when its path lies inside a run's `output_dir` or is the iteration's `artifact`. Any other path, including one that escapes by `..` or a symlink, is refused. The loopback checks of P4 are unchanged.
8. An exploration shows as one card with its tries nested in order, each drawn by the card, and members are never counted twice.
9. The agent's read tools return the new documents and have no path through the earlier shapes or the evidence call.

## Out of scope

Branch selection, the branch tree, history paging and the rest of the listing's wiring (`s-project`). Live refresh and the watch path (`s-change`). Requesting additional runs (`s-more`). Opening a workflow in ComfyUI (`s-open`). Exploration drafting, stop, apply and discard (`s-explore`). Any run against a real Optimus.
