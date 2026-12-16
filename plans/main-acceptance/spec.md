# Main acceptance specification

Status: **approved by the lead on 2026-12-15**, with the three decisions in the plan accepted as proposed and the checkout rule restated: move only the ref when `main` is not checked out, and when it is, refuse before changing anything if the advance would overwrite a working file. Slice design confirms the Git mechanism and tests both cases. `docs/stories/main-acceptance/story.md` owns the outcome, behavior and acceptance criteria and is cited, not restated. `docs/intent.md` owns authority and the workspace layout, and `docs/model.md` owns qualification. This document settles what the story left to intake and adds the implementation requirements.

- Feature branch: `feature/main-acceptance/main`, created from `main` at `43e4ba4`.
- Worktree: `.claude/worktrees/feature-main-acceptance`, created by this workflow.
- Plan: `plans/main-acceptance/plan.md`. At feature completion it is archived to `docs/stories/main-acceptance/`, then `plans/main-acceptance/` is deleted.
- Source story: `docs/stories/main-acceptance/story.md`, updated on this branch to close its open questions once this spec is approved.

## Scope

Add the operator's acceptance of one recorded baseline result as Main revision 1, the stored revision and its stable view, and move the result view into the workspace layout. Approval, attempts, qualification and result semantics are unchanged. Nothing here edits comfy-opt, Optimus or the roadmap.

## Settled decisions

### Where Main's revisions live

Main is the project repository's `main` branch, which creation already makes with the marker commit as its only commit. That marker commit is not a revision, so Main has zero revisions until the first acceptance.

- **One commit per revision.** A revision is one commit on `main`, made under Trellis's fixed identity and independent of the user's hooks, signing and configuration, as creation is. Its parent is the previous Main tip. Its message names the revision number and the source result identifier and carries no other text.
- **Tree.** The commit's tree is its parent's tree (so the marker stays) with these paths added or replaced:
  - `workflow.json`: the approved workflow, byte-for-byte the blob of the source run config version's `workflows/baseline.json`.
  - `run-config.json`: the approved run config version's blob, which carries the evaluation's checks and its version identifier.
  - `main-revision.json`: the revision record, a JSON object with `format` 1, the revision `number`, the source run config version's commit, the evaluation version, the source result's attempt identifier, and the source result's conversation position exactly as the attempt recorded it (an unknown position stays unknown).
  - `main-evidence.json`: the evidence snapshot defined below.
- **Number.** The revision number is the parent's number plus one, so the first is 1. The number is read from `main-revision.json`, never counted from names or the clock.
- **Evidence snapshot.** For each check and each slot it covers, the verdict Trellis computed when the operator reviewed it; each slot's status, scores and detections with their opaque evidence references; the aggregates; and, for each present slot, a reference to the retained image (attempt identifier and slot identifier) with the SHA-256 digest of its bytes. It holds no image bytes, no engine message or log text, and no engine path. Trellis computes it from the attempt's retained record, which Trellis wrote, and never from the engine's run directory.
- **Engine files stay outside the working tree.** The engine's run directory (`.git/trellis-studio/attempts/<id>/run/`) and any engine target stay where baseline execution put them, under the Git directory. Acceptance reads none of them and copies none of them into a commit or the working tree. The retained output images stay in the attempt's `outputs/` beside its record, are not versioned, and the revision refers to them. A revision therefore survives the removal of the engine's working files, and a retained image that is gone shows as unavailable while the evidence and digest remain.
- **Advancing Main.** The commit is built with Git plumbing (blobs, tree, commit) and Main moves to it in one compare-and-swap from the base the operator reviewed, taken under the studio's single Main writer. When `main` is the checked-out branch the advance also brings the index and working tree to the new commit through Git itself, in one operation that refuses before changing anything if a working file would be overwritten. After acceptance the checked-out `main` shows the accepted files and a clean status. The operator's other working files, staged changes and untracked files are never touched, and a refusal leaves Main, the index and the working tree exactly as they were.
  - **Confirmed mechanism (slice #169 design, Git 2.50).** When `main` is not the checked-out branch, `update-ref refs/heads/main <new> <reviewed>` is the whole advance. When it is, three steps run under the Main writer: `read-tree -m -u -n <reviewed> <new>` refuses before changing anything when a working file would be overwritten (an untracked file, an unstaged edit or a staged change at a path the revision replaces); `update-ref refs/heads/main <new> <reviewed>` moves the ref only from the reviewed tip, so a moved or unlockable ref changes nothing; then `read-tree -m -u <reviewed> <new>` brings the index and working tree and leaves every other change alone. If that last step fails, the ref goes back to the reviewed tip. `git merge --ff-only` is not used because it changes the working tree before it updates the ref, so a stale `main.lock` or an unwritable refs directory would leave the files changed with Main unmoved. Moving the ref alone on a checked-out `main` leaves a stale index that Git reports as staged deletions of the revision's files.
  - **Record fields.** `main-revision.json` holds `format`, `number`, `run_config_version`, `evaluation_version`, `source_attempt` and `conversation_position`. `main-evidence.json` holds `format`, `evaluation_version`, `verdicts`, `outputs` and `aggregates`. The commit message is `Main revision <n>: result <attempt id>`.
- **Reading.** A revision is read from its commit by number, found by walking Main's first-parent history. Only a revision commit that validates is a revision. An unreadable or invalid revision record is a visible failure, never an empty Main.

### Accepting

- **Acceptable.** A result can be accepted only when its attempt is complete, the qualification Trellis computes from its retained evidence says it qualifies, and Main has no revision. An attempt that is running or interrupted cannot be accepted, an interrupted one because the engine never reported an end. A result whose required checks are unverified, including every placeholder-scored one, does not qualify and so cannot be accepted. Each refusal gives its reason in words, naming the check and slot for a qualification failure. A missed optional target is shown on the acceptance and recorded in the evidence snapshot and does not refuse it. When Main already has a revision, the acceptance of any other result is refused with the revision it would have followed named; this feature creates revision 1 only.
- **Review before effect.** A read returns what accepting would publish: the workflow, the evaluation version with its checks, the verdicts and evidence snapshot, any missed optional target, the source result and its conversation position, and a **review token**, the SHA-256 digest of the evidence snapshot together with the Main tip it was computed against. The operator's accept action sends the attempt identifier and that token. It authorizes the displayed result and nothing else.
- **Server decides.** The interface offers the action only when the read says the result is acceptable, and the accept command rechecks everything itself.
- **Idempotent.** The accept command first looks in Main's history for a revision whose source attempt is this one and returns it unchanged, whether the retry follows a failure, a restart or a double click. Only when none exists does it check the token: a different evidence digest, a missing retained image, or a Main tip other than the reviewed one refuses with the cause named and Main unchanged, and the operator reviews again. Two interleaved accepts of the same result produce one revision and both receive it. Two interleaved accepts of different results produce one revision and the other is refused as above.
- **Never a render.** Accepting reads the attempt's retained record, the proposal blobs and Main. It never calls the engine adapter's launch, never contacts ComfyUI and never starts an attempt. Nothing in the studio other than the accept command moves `main`, and the agent has no tool that reads or changes Main in this feature. Revision views, downloads and opening a workflow in ComfyUI work without accepting.
- **Failure.** A write that fails, a refused advance, a changed source and a vanished artifact each leave Main, the index and the working tree unchanged and the project usable, name their cause in words, and allow the same acceptance to be retried. A failure's text is classified before display. Git's or the engine's raw text is never shown or logged.

### Views, addresses and layout

- **Addresses.** The result keeps `/results/:attemptId`. A revision opens at `/main/revisions/:number`. The backend decides that these locations exist, an address that does not resolve is explained in words, and a viewed result or revision is recorded as the last location so the project root returns to it. A recorded location that no longer resolves falls back to Integration.
- **Layout.** The result and revision views open in the workspace region of the sidebar, workspace and conversation layout from `docs/intent.md`, with the conversation panel still showing the Integration thread. The result no longer renders as a full page. The sidebar lists Main with its revision (`Main · revision 1`, or empty) linking to the revision, and the header chip reflects the same state. Collapsing either panel leaves the result as it was. A project view carries Main's revision count and latest revision instead of the fixed empty value.
- **Revision view.** It shows the revision number, workflow, evaluation version and checks, verdicts, missed optional targets, source result link, conversation position in words, and each output as an image or as unavailable. The source result link returns to `/results/:attemptId`.
- **Events.** A Main change is announced on the project event stream, and an open client converges on current durable state after a reconnect.
- **Trust.** Results, revisions, errors and logs follow the trusted-content boundary. A distinctive trusted value planted in the engine's message text or the attempt's inputs appears in no revision blob, response, error or log. `workflow.json` and `run-config.json` are the approved proposal's own blobs, carried unchanged, so a value inside them is approved proposal content and the proposal holds trusted material as handles only. The test therefore holds those two blobs equal to the proposal's and requires the planted value absent from every other blob, record and commit message on `main`, and from every response and log.

## Constraints

- Substitute at the engine boundary only. Routine tests drive the real routes and real Git, and produce a qualifying result through the existing substitute engine shaped to report real scores. They never read a real baseline, because a placeholder-scored one cannot qualify. A real render is not needed by any test in this feature.
- Acceptance depends on the retained attempt record and the proposal blobs, not on the engine's manifest shape, so it is independent of the live baseline feature's adapter changes. Both features touch the result view and its tests, so the one that merges second rebases onto the first.
- No new persisted file outside the Git directory and no database.

## Acceptance evidence

The story's ten criteria each need a test at the cheapest level that can expose them. The ones that need more than one request:

- **4, interleaving.** Two accepts of one result race on a real repository and produce one commit on `main`. A retry after a restart returns it.
- **5 and 6, authority.** A full drive of drafting, approval, run, run again, location changes and every agent tool leaves `main` with zero revisions and the engine's launch count unchanged by accepting.
- **7, failures.** A refused working-tree overwrite, a changed image and an unwritable repository each leave `main`, the index and the working tree as they were, and a retry succeeds once the cause is gone.
- **8, layout.** A rendered result and revision sit inside the sidebar, workspace and conversation, with the sidebar's Main entry present, and reload to the same view.
- **9, retention.** After deleting the attempt's `run/` directory the revision and its evidence still read, and after deleting a retained image it reads as unavailable.
- **10, trust.** A planted value appears in no committed blob, response, error or log.

## Completion

No real run is needed. Feature completion reports whether `docs/architecture.md`'s storage section and the roadmap should record Main's layout, for the lead to reconcile. This feature's session updates the architecture storage section itself once the lead approves this spec, because it settles a durable decision there.
