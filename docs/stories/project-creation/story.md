# Project creation, inspection and history

**Outcome.** The operator creates or opens a project through Optimus, and sees the branch tree, origins, default branch, current workflows and history exactly as Optimus reports them, with the operations Optimus lists for each branch, card and exploration. Trellis keeps only its own data, in `.trellis/`.

**Source.** `plans/roadmap.html` item "Project creation, inspection and history" (`s-project`); PRD B1, B2, K1, P1, P2, R1, R3, T18. Nothing in this feature ran against a real Optimus: Optimus's code on main does not yet serve `status`, `schema`, `start` as the contract defines it, or `--request` transport for the new reads. Acceptance is against the fake `clo`, built from the contract's types, as the card feature's was.

## Behavior

- **Card reader corrections come first.** A supplied input is a path or an ordered list of paths, and a card shows each in order. An edit's summary can be absent while its diff stays, and the card shows the diff without a summary line. The caller fixture is refreshed to Optimus's current example, and tests exercise both cases.
- **Is this folder a project?** Trellis asks Optimus through `status`. `NOT_A_PROJECT` offers creation. Any other refusal is shown as Optimus supplied it (R3).
- **Create.** The operator names a project in an empty folder, picks a plugin from the list Optimus supplies (the first is the default), and may supply a starting artifact. Optimus's refusal, with its code and message, shows as supplied.
- **Open and reopen.** The last project reopens at startup. Only one studio opens a project at a time. A second studio is refused with an explanation that names the cause. The refusal is held by an operating-system file lock in `.trellis/`, released by the system when the process exits, so a crash leaves a project that opens.
- **Inspect.** Trellis reads `status` when a project opens and after its own operations, and shows the branch tree with each branch's origin, the default branch and each branch's current workflow, which may be absent. It trusts Optimus's answer and does not read Git.
- **Operations.** For each branch, card and exploration, Trellis shows an operation only where Optimus lists it and Trellis has the operation wired. Main shows what Optimus says it accepts and nothing else. The operator can select a branch, inspect work and edit drafts whatever is listed (B2).
- **History.** The card list shows each entry once, newest first, with older pages loaded on demand by `next_page`. When new activity arrives, the reader's place is kept. A history request for an unknown branch is answered as 404 `BRANCH_NOT_FOUND`, and the tree refreshes.
- **What Trellis keeps.** Conversations, unsent drafts and attachments live in `.trellis/` in the project, with one conversation for each branch and its own identifier. Files the earlier Trellis left under `.git/trellis-studio/` stay untouched and unread, so earlier conversations do not appear.
- **Attachments and paths.** An attachment stays at its path, unchanged, for as long as a retained card uses it. Project paths are read from each response and never stored, since Optimus resolves them against the project's present location.
- **What goes.** Git discovery, the branch listing from Git, branch create and delete through Git, the Optimus run-lock probe, commit counts and the exploration's Git-based run tracking.
- **Not here.** Live refresh of work started elsewhere comes with `s-change`, so PRD T5 stays unmet until then and no Refresh control is added. Branching and discard are `s-branch`. Apply, Discard and Stop on an exploration are `s-explore`.

## Acceptance criteria

1. The refreshed fixture carries `inputs.images` as a two-path list and an edit with no summary. A card shows both paths in order, and an edit shows its diff with no summary line, with no parse failure.
2. A test loads three pages by `next_page` and shows each item once, in Optimus's order, newest first. The test replaces the one deleted with the old card tests.
3. New activity arriving while the reader is part-way through the list does not move the reader or repeat an item.
4. Opening a folder that is not a project offers creation. Creating one with a plugin from the fake's list, with and without a starting artifact, opens it. Optimus's refusal shows its code and message.
5. Reopening the project without `.trellis/` leaves every card and result unchanged (PRD acceptance).
6. A second studio on the same project is refused with an explanation. After the first process is killed, the project opens.
7. Main offers Integrate without Explore when `status` lists integrate only, and a branch that lists Explore shows it (PRD T18).
8. An operation Optimus lists but Trellis has not wired is not shown.
9. `status` is read on open and after each of Trellis's own operations, and no module reads Git for project state. Nothing under `.git/trellis-studio/` is read or written.
10. History for an unknown branch returns 404 `BRANCH_NOT_FOUND` and the tree refreshes.
11. No stored document holds a project path from an Optimus response. An attachment a retained card names is not deleted or moved.
12. The studio can still start a change on an existing branch through Approve & Go, and Approve on an integration branch still works, each only where Optimus lists the operation.

## Out of scope

Real runs against Optimus. Branching and discard (`s-branch`). Exploration, Apply, Discard and Stop (`s-explore`). Live refresh, the watch path, the form-driven draft and the replacement of the process-id check (`s-change`). Generate more (`s-more`). Moving earlier conversations.
