# Notes: One card for each iteration

Working notes for slice design. The PRD owns behavior; `plans/iteration-card/spec.md` owns what the slice implements.

## Where Optimus's published contract and the PRD differ

Compared against Optimus `c0a6aad` (`docs/caller-contract.md`, `src/clo/models/caller.py`, `docs/fixtures/caller/iteration-more.json`). Each is returned to the lead; none blocks the slice, and the card shows what the contract supplies.

- **K7, Check objections.** The PRD shows "Check objections and repairs in order". An Iteration carries `repairs` (diagnostics, in order) and no separate objections. The card shows `repairs` as supplied and invents nothing. If Optimus means objections to appear there, the PRD wording is the thing to correct.
- **K6, every image in the output directory.** The PRD says to show every image in a run's output directory. The contract names files by sample (`samples[].files`, relative to `output_dir`) and a run's `file_count`. The card shows the files the samples name. A file in the directory that no sample names is not shown, and Trellis does not list the directory (it would read the file layout, which the story rules out).
- **K2, the recorded reason for missing scores.** The contract has no measurement status or absent-lesson reason. The recorded reasons are an answer's `unavailable` text, a run's `limitation` and `error`, a sample's `error` and an assessment's `reason`. The card shows each beside the thing it explains. An iteration with no questions has none to show, and shows outputs and any lesson.
- **K3, the reference run.** An Exploration's `reference` (the request's reference iteration) is an iteration ID. The group view shows the goal, scope, budget, source, objective, conditions, assessments, target and stop reason from the document and does not read the reference's own run.
- **Error documents.** Optimus's Error carries `code`, `message`, `fields` and the `iteration`, `exploration` and `run` it names. It has none of the `category`, `stage` or `guidance` the earlier error document had. The studio keeps `code`, `message` and the names it is given and shows an empty category, stage and guidance as absent.

## Design decisions for slice 401

- **Transport.** `history` and `show` follow the contract's transport: `--request` carries one JSON object (`{"branch", "page"}`, `{"id"}`), the result is the History, Iteration or Exploration document, and `--output json` selects JSON. The other commands keep the earlier transport until their own items move them.
- **Card menu.** A card no longer carries a commit, so "Branch from this card" and "Integrate this card" leave the card. Branch creation by API still starts from a full commit ID and reads that commit's time and first line from Git (a leading `clo-<kind>: ` removed) for the thread and the integration title. Branch selection and the branch tree (`s-project`) rebuild this on Optimus's `branch` and `integrate` actions.
- **Approve.** A branch's Approve is offered when its history has an iteration with a named file that exists inside its run's `output_dir`. This replaces the evidence call.
- **Slice size.** The slice is one vertical change over one reader, so it stays whole. It is split into five tasks, not two slices, because the card, the file route and the agent tools share the document models and the file guard.
