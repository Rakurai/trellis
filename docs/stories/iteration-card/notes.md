# Notes: One card for each iteration

Working notes for slice design, kept after the feature merged. The PRD owns behavior and `story.md` the acceptance criteria. The approved spec stays in the feature branch history before its retirement.

## Where Optimus's published contract and the PRD differ

Compared against Optimus `c0a6aad` (`docs/caller-contract.md`, `src/clo/models/caller.py`, `docs/fixtures/caller/iteration-more.json`). Each is returned to the lead; none blocks the slice, and the card shows what the contract supplies.

- **K7, Check objections.** The PRD shows "Check objections and repairs in order". An Iteration carries `repairs` (diagnostics, in order) and no separate objections. The card shows `repairs` as supplied and invents nothing. If Optimus means objections to appear there, the PRD wording is the thing to correct.
- **K6, every image in the output directory.** The PRD says to show every image in a run's output directory. The contract names files by sample (`samples[].files`, relative to `output_dir`) and a run's `file_count`. The card shows the files the samples name. A file in the directory that no sample names is not shown, and Trellis does not list the directory (it would read the file layout, which the story rules out).
- **K2, the recorded reason for missing scores.** The contract has no measurement status or absent-lesson reason. The recorded reasons are an answer's `unavailable` text, a run's `limitation` and `error`, a sample's `error` and an assessment's `reason`. The card shows each beside the thing it explains. An iteration with no questions has none to show, and shows outputs and any lesson.
- **K3, the reference run.** An Exploration's `reference` (the request's reference iteration) is an iteration ID. The group view shows the goal, scope, budget, state, stop reason, target and each condition's assessment from the document and does not read the reference's own run. It does not yet draw `source`, `objective`, `conditions`, `first_idea`, `reference`, `started_at` or `baseline`, which the document carries (found in the whole-feature review); `s-explore` owns them.
- **K6 and T13, a question never asked.** The PRD asks the card to tell an unavailable answer from a question never asked. The contract has no marker for the second, so Trellis never claims it. An answer that has not arrived on a running run shows pending. On a finished, failed or stopped run it shows "No answer recorded", which states the document's content and no reason. If Optimus adds a never-asked marker, the card should show it. A sample- or run-scoped question with no answer shows nothing.
- **Malformed documents.** The `Unreadable` stand-in is gone (the PRD says Trellis trusts Optimus). A history item that breaks the contract, including a state or phase outside its closed values, fails the whole page read as `record_refused` with the field and reason. One bad document therefore hides every card on its page, and an Optimus addition to a closed value breaks history until Trellis is updated.
- **Error documents.** Optimus's Error carries `code`, `message`, `fields` and the `iteration`, `exploration` and `run` it names. It has none of the `category`, `stage` or `guidance` the earlier error document had. The studio keeps `code`, `message` and the names it is given and shows an empty category, stage and guidance as absent.

## Design decisions for slice 401

- **Transport.** `history` and `show` follow the contract's transport: `--request` carries one JSON object (`{"branch", "page"}`, `{"id"}`), the result is the History, Iteration or Exploration document, and `--output json` selects JSON. The other commands keep the earlier transport until their own items move them.
- **Card menu.** A card no longer carries a commit, so "Branch from this card" and "Integrate this card" leave the card. Branch creation by API still starts from a full commit ID and reads that commit's time and first line from Git (a leading `clo-<kind>: ` removed) for the thread and the integration title. Branch selection and the branch tree (`s-project`) rebuild this on Optimus's `branch` and `integrate` actions.
- **Approve.** A branch's Approve is offered when its history has an iteration with a named file that exists inside its run's `output_dir`. This replaces the evidence call.
- **Slice size.** The slice is one vertical change over one reader, so it stays whole. It is split into five tasks, not two slices, because the card, the file route and the agent tools share the document models and the file guard.

## Left for later

- **Menu actions.** The card menu's "Branch from this card", "Integrate this card" and "Explore from here" are gone. Nothing in the UI creates an integration branch until `s-project` and `s-branch`; the API still does, and Approve and the integration bar work for branches that exist. The lead approved the first two; Explore only filled the composer.
- **Paging test.** The test that older pages load by `next_page` and never show an item twice went with the old cards test. `useHistory` has none now.
- **Scroll.** The card list shows newest first with the open card above it and no longer pins to the bottom.
- **Combined by default.** Every run shows expanded, then the combined summaries, not combined first.
- **Small cleanups.** Duplicated file-path derivation across lifecycle, the guard, the agent and the card; dead `ProjectGit.commits_after`; the agent's `read_card` returns unset defaults; an unknown branch on the history route answers 422 and `s-project` decides whether it becomes 404.
- **Review of the corrective slice (#411), deferred.** A fraction summary shows its operation and question but not the predicate (comparator and threshold) the contract carries. The rubric shows question text only, as the earlier card did. A failed image load stays failed until its path changes or the card remounts. An SVG output downloads when opened directly and still renders in an image. The attachment route (`/api/project/attachments/{id}`) serves an uploaded SVG inline, which is outside the output-file guard.
- **Pre-existing failure.** `tests/test_change_request.py::test_a_form_that_repeats_a_question_id...` fails the same way on `main`.
