# Trellis product requirements

**Approved by the owner on 2026-12-21 as the product direction; the open questions at the end stay open.** This document states the target state: the behavior Trellis is to have, not what the code does today. `docs/architecture.md` describes what is built, and where the two differ this document wins and the difference is a gap to close.

Trellis is a local GUI and helper over a Git repository that Optimus works on, in the way a Git client is a view over Git. Branches form a tree. Each branch, main included, is a conversation thread, and each commit Optimus records is a card showing the change and its outputs. A Studio agent translates the operator's requests into drafts of Optimus operations. The operator decides what to run, what to keep and what to discard.

Trellis is the **caller** in Optimus's terms. It commissions changes, explorations and extra samples, and it adopts or discards what an exploration produced. It has no authority over results: results are information, and the operator, helped by the Studio agent, decides.

This document is the authority for intended Trellis behavior, contracts and terminology. **Essential** requirements protect the product's purpose or the integrity of what it shows. A cleanup or simplification may not remove one. **Contract** identifies an interface another repository depends on, or an agreement an operator can rely on. A contract changes by explicit agreement with its consumer. Each requirement names its source: **Direction** (the owner's settled direction), **Optimus** (a requirement ID in the Optimus product requirements or plugin contract, to which Trellis's behavior must conform) or **Current** (behavior that exists and is still wanted). The tables under a requirement are part of its acceptance criteria. Where an open question qualifies a requirement, test the recommended behavior provisionally.

Optimus and comfy-opt own their own behavior, vocabulary and record formats. This document says what Trellis must supply and what Trellis must be able to read, and it never asks either sibling to know about Trellis. The Optimus operation names used here (`clo change`, `clo optimize`, `clo run`, `clo apply`) and every request key, result key, error code and closed set are those of the Optimus product requirements and caller contract. Trellis follows them as published and carries no copy of them.

## Users and jobs

| User | Job | Evidence of success |
|---|---|---|
| Operator | Describe a change, review what will be asked of Optimus, run it, read the outputs, branch to try something else, explore toward a goal, decide which result to keep | Can say, for each output on screen, which change and which request produced it, and can find every try, including failed ones |
| Operator delegating a search | Set a goal and limits, watch tries arrive, stop safely, pick one try to adopt or discard the lot | Can see what was tried, why the search ended and whether the target was met, even when nothing was adopted |
| Studio agent | Turn the operator's words into a draft the operator can edit, explain results when asked | Never starts, adopts, discards or ranks anything |
| Reviewer | Establish what the operator saw and what was run | Can reconstruct both from Git and Optimus's records without Trellis's own state |

## Scope and non-goals

Trellis runs on the operator's machine, opens one project at a time and has no accounts, sharing or hosting. It serves one operator on one machine and accepts only loopback requests. It works with the platform Optimus has a plugin for, which today is ComfyUI image workflows through comfy-opt.

Out of scope:

- Judging, scoring, ranking, qualifying, grading or recommending a result. Trellis shows what Optimus and the plugin recorded.
- Editing an artifact's contents by hand, rendering, measuring or committing artifacts. Optimus makes every artifact commit.
- A second history. Trellis keeps conversations, drafts and uploads under the Git directory and nothing in the work tree.
- Remote Git, pull requests, sharing, multi-user use and hosted deployment.
- Running more than one operation at a time in a project.
- Video and non-ComfyUI platforms in the first release. The interface to Optimus must not assume images, so a second platform can be added without redesigning the card model (Optimus N4).
- Parallel search, which Optimus does not offer.

Trellis runs in one trust domain, as Optimus does. The operator's configured models, plugins and clients are all authorized for the project's content. The loopback restriction is not a trust boundary between components. It keeps a local server from being reached by other machines (Current).

## Vocabulary

| Term | Meaning |
|---|---|
| Project | A Git repository that Optimus created or can work on. Optimus decides: a directory with no manifest on any branch tip is refused as `NOT_A_PROJECT`, and Trellis names no branch to find one (P1). |
| Branch and conversation | A branch is a named line of work and also a **conversation thread** with the Studio agent. The thread belongs to the branch, not its name. |
| Card | A view of one recorded change, one exploration or one try within an exploration. Cards are read from Optimus's records. |
| Change card | A card for one try directed by the operator (Optimus `clo change`). |
| Exploration card | A group card for one `clo optimize` run: its start, its tries as nested cards, and its end. |
| Try card | A change-shaped card nested in an exploration card: a completed, unscored or abandoned member. |
| Draft | The editable card the Studio agent pre-fills and the operator edits before submission. A draft is Trellis state, outside Git. |
| Submit | The operator's act of sending a draft to Optimus. After it the card is read-only. |
| Rubric | Optimus's branch document of questions to ask about outputs and summaries to compute. Trellis renders and edits it through Optimus's schema. |
| Live card | A card shown while its try is running, provisional until its commit lands. |
| Selection | The try the operator picks from a finished exploration for adoption (Optimus S2). |
| Apply and discard | Apply adopts a selection into the target branch (Optimus O9). Discard deletes an unmerged exploration (Optimus G3). |
| Generate more | Render and observe more outputs from an existing commit with no new commit (Optimus O4, C4). |
| Observation and availability | A typed answer, or the reason it is missing. Unavailable, false, empty and zero are four different things (Optimus M1). |

## The branch and card model

**B1 · Essential · A branch is a conversation.** Source: Direction, Current. Each branch has its own thread with the Studio agent, keyed by an identifier Trellis makes and never by branch name, so recreating a name never reads an earlier thread. A branch made from a card shares its parent's thread up to that card: the child reads the parent's entries that precede the first message sent after the card's commit time, then its own. Nothing is copied. Deleting a branch removes its thread unless a child still reads it. Branches form a tree shown from Git ancestry.

**B2 · Essential · No branch is special.** Source: Direction. Trellis contains no rule keyed on a branch's name. Any branch can take a change, an exploration, an integration and an apply. A project is recognized and opened without reference to a branch name, and a branch is deleted or renamed under the same rules whatever its name, except those Git itself imposes, such as refusing to delete a checked-out branch. The one Trellis rule that names a branch is **no exploration on Main**: Trellis refuses to draft an exploration whose target is the branch named `main`, and tells the operator to branch first. Optimus has no such rule and the operator's own `clo` use is unaffected, so the rule lives in Trellis only and in one place (open question U11). Apart from that rule, the only constraint on any branch is that one operation runs in the project at a time.

**B3 · Contract · Branching only branches.** Source: Direction. **Branch from here** on a card creates a branch at that card's commit, with a proposed, editable name, selects it and starts its thread. It starts no operation. On any branch the next step is a change or an exploration, chosen by the operator.

**B4 · Essential · Optimization branches are not conversations.** Source: Optimus G1, G3. Optimus keeps each exploration on its own `optimize/<id>` branch. Trellis shows that history as an exploration card on its target branch and never as a branch in the conversation tree. An unmerged exploration keeps its target reserved, and Trellis says so on the target.

**B5 · Contract · Branch operations.** Source: Current. The operator can create, select and delete branches. Deleting a branch that is running is refused. A deleted branch's cards disappear from the tree, and Trellis does not hide or delete history reachable from another branch.

## Cards

**K1 · Essential · Cards come from Optimus's records.** Source: Optimus G1, O5. Trellis shows as cards what `clo history` returns for a branch and opens a card's detail with `clo show`. A commit Optimus did not write is not a card. Trellis reads every field it shows through those two calls and never from a Git trailer, a file layout or a private lock. It reads a long branch a page at a time, newest first, and pages back on demand. An optimization is one card, whatever its state, and its members are never counted twice. Where a record is unreadable, Trellis says so and shows the rest.

**K2 · Contract · The change card.** Source: Optimus O2, G1, M1. A change card shows the request, the hypothesis when one was supplied, the diff, the rubric that applied and each output with its observations, any summaries Optimus computed with their coverage, and the lesson or the reason there is none. It shows an outcome as recorded: completed, unscored (output exists, no requested measurement succeeded) or abandoned. An unscored card says so and shows the reason, never a zero. With an empty rubric the card shows the outputs and any lesson, and nothing resembling a score, rank or verdict.

**K3 · Contract · The exploration card.** Source: Direction, Optimus G1, S1, S3. An exploration card groups the tries of one `clo optimize` run. It shows the goal, the target condition when there is one, the limits, each try as a nested try card in order, abandoned tries included with their stage and reason, and, once the search has ended, the stop reason and target status as Optimus recorded them. It shows no combined score and marks no try as best. While running it is expanded. Once applied, it is collapsed by default to the goal and the merged result and can be expanded to every try, including after the optimization branch is gone. On Main this collapse is the default view; whether other branches collapse the same way is open (U6).

**K4 · Essential · Every try is kept and in order.** Source: Direction, Optimus G1. Each try is a commit, and Trellis lists every try of an exploration in the order Optimus recorded, whether or not it was selected. An exploration that applies an earlier try still shows the later ones.

**K5 · Essential · No authority over results.** Source: Direction. Trellis shows values and states exactly as recorded. It does not mark a try best or recommended, sort by a value, derive pass, fail, eligible or accepted, combine values across tries or batches itself (a combined view Optimus computes is shown as returned), or hide a try. A condition result is shown only as Optimus recorded it, with the evidence it cited. The Studio agent may describe results in conversation when asked. Its description is an opinion with no effect on any state.

**K6 · Essential · Evidence honesty.** Source: Optimus M1, G2, Current. An output is shown from the evidence Optimus names, located through Optimus's evidence resolution and never through the plugin's file layout, and its integrity state is shown when it is missing, unreadable, unsupported or mismatched. A missing output leaves the card's other evidence in place with a reason. Unavailable, false, empty, zero and never-asked are shown as different things.

**K7 · Contract · Live card.** Source: Direction, Optimus C3. When a try starts, a card appears and fills in as events arrive. An exploration try shows the request and hypothesis its proposal returned. A change card starts from the instruction the operator submitted, because a change has no proposer. Both then show the candidate diff and any repairs or Check objections, the outputs as they appear, observations as they become available, and the lesson. The card is marked provisional until the try's commit lands, then becomes the committed card, matched to it by the identities the events carry. If the try ends without a commit, it is marked abandoned with the reason Optimus gave. After a restart or a missed event, Trellis rebuilds the card from Optimus's records and status without replaying events.

**Acceptance.** Mid-run, a card for the running try shows its request (and its hypothesis, for an exploration try) before any output exists. After the commit lands, the same card shows the committed content and no provisional marker. Closing Trellis during a run and reopening it shows the run and the cards so far. An abandoned try shows its stage and reason. No card, group or control shows a rank, a "best" mark or a Trellis-computed verdict.

## Drafts

**D1 · Essential · The editable change draft.** Source: Direction. The Studio agent pre-fills the draft of the open card on a branch from the conversation. The operator edits it directly. The draft has: the instruction the builder receives, which is the change's only statement of intent (open question U2), optional context for the builder, the rubric as one row per question, the image count, and the files supplied with the change. The submit control reads **Approve & Go**. It calls `clo change` with exactly what the operator sees. After it the card is read-only. The draft is saved outside Git and survives a restart. The Studio agent may rewrite a draft until it is submitted, but never overwrites a field the operator edited since the agent last wrote it (open question U3).

**D2 · Contract · Rows come from the schema.** Source: Direction, Optimus C1. Each rubric row is rendered from the schema Optimus publishes: a type chosen from a dropdown of the row kinds the plugin offers, a value control that fits the kind (a bounded number control, or a dropdown of the allowed values), a control to remove the row and a control to add one. Trellis holds no hand-maintained copy of any domain model. A request is validated by Optimus before submission, and each error is shown on its field, at the path Optimus names, with Optimus's correction. The draft starts from the branch's rubric at its tip. The operator's changes to the rows go to Optimus as the request's rubric edits, and the rubric remains Optimus's document in the branch. The next draft is seeded from the rubric as the last completed card left it (Optimus M1). Removing a row also removes the summary and objective that name it, and the draft says so before Submit.

**D3 · Contract · Image count.** Source: Direction. Each draft has an image count. It defaults to the sample count Optimus reports as effective for the branch, which Trellis reads from a validation of the draft, and the operator can override it for that draft. The effective count is shown before Submit. Trellis does not set the project default, which Optimus keeps per branch in its own configuration, so two branches can show different defaults.

**D4 · Contract · The exploration draft.** Source: Direction. An exploration draft has: the goal in words, the scope in words (what the search may explore), the maximum number of tries, the image count per try, an optional single objective (one declared summary to maximize or minimize), an option to stop early when every check passes (sent as target conditions, which Optimus requires all to be met), an optional idea for the first try, optional context and supplied files, and the rubric rows of D2. The existing rows are shown and cannot be edited in an exploration draft, and the operator can add rows. Submit calls `clo optimize`. An exploration cannot be drafted when another operation is running.

**D5 · Contract · Integration.** Source: Direction, Optimus O6, O8, A7. The operator can integrate any card or branch into the tip of any branch. The draft is an exploration draft on the target branch, in the target's conversation. The Studio agent drafts the goal from the source card's intent and the dependencies it needs from the source, which become the draft's checks, and shows the reference example Optimus derives from the source, which is the source's diff and recorded evidence (Optimus O8). Anything else the proposer should see goes into the draft's context. Submit calls `clo optimize` with the source named. If the source's rubric conflicts with the target's, Trellis shows each conflict with both definitions and asks the operator to keep the target's, keep the source's or write a replacement, and never chooses. The operator then selects and applies a try as for any exploration. No branch is created beyond Optimus's own, and nothing changes the target until Apply.

**D6 · Essential · Submit is the operator's.** Source: Current, Direction. Only the operator's action sends a draft to Optimus. The Studio agent has no way to submit, apply, discard, continue or stop.

## Selecting, applying and discarding

**S1 · Essential · The operator selects.** Source: Optimus S2. After an exploration ends, Trellis offers each completed or unscored try and the starting revision as choices, with their evidence. Trellis infers no selection from the latest try, a value or the stop reason. Choosing a selection is the operator's job, helped by the Studio agent's description if asked.

**S2 · Contract · Apply.** Source: Direction, Optimus O9. Apply sends the exploration's ID and the chosen revision to Optimus and shows the merge it returns. The target changes only by this action. If the target moved, Trellis shows Optimus's refusal with the expected and actual tips and leaves the exploration intact for a later apply. A merged exploration appears on the target as one card that can be expanded.

**S3 · Contract · Discard.** Source: Direction, Optimus G3. Discard deletes a finished or interrupted exploration's branch, which releases its target. It needs a confirmation that states it relinquishes the unmerged history and cannot be undone. It is refused while the exploration is running.

**S4 · Contract · Stop and continue.** Source: Optimus F3, Current. Stop interrupts the running operation. Tries already committed stay and the discarded in-flight try leaves no card. An interrupted or halted exploration shows its state and the guidance Optimus returned, keeps its target reserved, and offers what Optimus says can follow: continue when it is continuable, with a prompt for any input Optimus reports missing, and discard. A halted or interrupted change that Optimus marks resubmittable keeps its draft for another Submit. A halt is shown in Optimus's words with its stage and cause.

**S5 · Contract · Generate more.** Source: Direction, Optimus O4, C4. On a card's outputs, **Generate more** asks for N more outputs from that card's commit. It creates no commit and no card. The new outputs appear on the card as an additional batch, labelled apart from the original outputs, with their own observations. The card's original outputs, summaries and historical figures do not change. Failed outputs in a batch are shown with their reasons. Batches stay visible after a restart. The operator can ask Optimus for a combined view of the original outputs and chosen batches, and Trellis shows it as Optimus returns it, with the batches it left out and why. The action is unavailable while another operation is running.

## Running and observing

**R1 · Essential · One operation at a time.** Source: Current, Optimus G3. Trellis starts at most one operation that writes in a project. Submit, Apply, Generate more and Continue are unavailable while one is running, and Trellis says which operation and branch hold the project. If Optimus returns `RUN_IN_PROGRESS`, Trellis shows it as such.

**R2 · Contract · Operations outlive Trellis.** Source: Current, Optimus F3. A run started from Trellis continues if Trellis closes. On open, Trellis finds an operation that is active in the project, whether or not it started it, and follows it. If a run died without its final result, Trellis reconciles against Optimus's history and status and reports what is durable. A dead exploration appears as unfinished. A dead change leaves no record, and Trellis says only that it submitted one and nothing was recorded. It does not infer a cause.

**R3 · Contract · Progress.** Source: Optimus C3. Trellis follows Optimus's progress stream by sequence number, treats its terminal line as the end of the operation, and tolerates a gap by re-reading durable state. Transient interface state stays in the browser. A reconnecting client re-fetches durable state and patches nothing from missed events.

**R4 · Contract · Optimus's words.** Source: Current, Optimus C2. A refusal, a failure or a halt reaches the operator in Optimus's own words, with its code, stage and recovery guidance, never a paraphrase. Trellis distinguishes a refusal, a directed abandonment, a halt and an interruption by the error's category and code, not by parsing prose.

**R5 · Contract · Checkout safety.** Source: Optimus G3. A change or an apply onto a branch that is checked out in the project directory updates that checkout only when Optimus finds it clean and says so. Trellis shows a dirty checkout with the changed paths, or a branch in use by another worktree, as Optimus refused it. Trellis never stashes, switches or cleans on the operator's behalf. After a change or an apply it shows whether the checkout was updated.

## The Studio agent

**A1 · Essential · The agent drafts and explains.** Source: Direction, Current. The Studio agent works on the branch the operator is on. It reads cards, their requests, hypotheses, diffs, observations and images, the artifact and the rubric at any commit, and attachments. It writes one thing: the branch's open draft. It does not submit, apply, discard, continue, stop, branch, delete or edit any file or Git ref. Its refusals are results it can act on, never exceptions.

**A2 · Essential · No authority, no steering.** Source: Direction. The agent steers nothing. It may describe a result, compare tries or suggest what to ask next. Its words are conversation text only, and no value, mark or state in Trellis depends on them.

**A3 · Contract · Isolation.** Source: Current. The agent has no shell, filesystem, Git or `clo` access beyond Trellis's read and draft operations, and runs in a private working directory with no settings sources. The operations reach only the open project. The operator is told when the agent is unavailable, for example when no key is set.

**A4 · Contract · Directed context.** Source: Optimus R3. The instruction the operator submits is what the builder receives. When the operator or the agent adds context, such as a lesson from an earlier try, it is visible in the draft and sent as supplied context. Trellis does not add history for the builder, because Optimus does not either.

## Projects and settings

**P1 · Contract · Create and open.** Source: Current, Optimus O1. The operator creates a project in an empty directory with `clo start`, or opens one. The last project reopens at startup. Trellis explains a failure: not a project, open in another studio, or a refused start. A project is open in one studio at a time. Whether a directory is a project is Optimus's answer, and Trellis opens it on any branch.

**P2 · Contract · Attachments.** Source: Current. The operator can attach pictures and a ComfyUI export to a conversation. An export is converted by the plugin to the platform's workflow format at upload and stored converted. Attachments are passed to Optimus as declared input files.

**P3 · Contract · Settings and limits.** Source: Optimus N1, C1. Trellis passes through its environment the endpoints and models Optimus and the plugin need and reads the effective limits (sample count, retries, repairs, model turns, deadlines) from the validation of the draft before work, showing them on the draft. Only the sample count and the plugin's execution controls can be overridden per request, and Trellis offers no control for a limit Optimus does not let a request change. Trellis does not own a second copy of any limit.

**P4 · Essential · Local only.** Source: Current. The server binds to loopback and refuses any request whose client address, `Host` or `Origin` is not loopback. No credential is stored by Trellis.

## Workspace polish

**W1 · Contract · Panel controls.** Source: Direction. Each panel's collapse chevron sits in that panel's title bar, not floating over its content.

**W2 · Contract · Send and Stop.** Source: Direction. While an operation runs in the conversation's branch, the Send control becomes Stop and interrupts the operation (S4). There is no second button beside it. When nothing runs, it is Send again.

## Product evidence and acceptance

Scenarios exercise interactions isolated requirements cannot establish. Scripted agent responses and fake Optimus processes establish contracts and control flow. They cannot establish the quality of a change or a draft.

| Scenario | Exercise | Required observation |
|---|---|---|
| T1 · First change | Create a project, describe a three-image workflow, edit one rubric row and the image count, Submit | A change card with images appears on the branch. The submitted request equals the edited draft. The card is read-only afterwards. |
| T2 · Draft editing | Let the agent write a draft, edit a field, ask the agent to revise, Submit | The operator's edit is not overwritten without notice. Submit is available only when Optimus validates the draft. A rejected field shows Optimus's message. |
| T3 · Schema-driven rows | Add a boolean question, a bounded number and a categorical question | Each row renders from the schema with the right control. A value outside its bounds is refused with the schema's message. No row type exists in Trellis's own code. |
| T4 · Exploration | Branch from a card, draft an exploration with a goal, a scope and a budget of three tries, stop early on a target, include an abandoned try | One exploration card groups the tries in order, nested try cards show the abandoned one with stage and reason, and the end shows the stop reason and target status. No try is marked best. |
| T5 · Live card | Watch a try from start to commit, then close and reopen Trellis mid-try | The card appears at try start, fills in as events arrive, is marked provisional, then shows the committed content. After reopening, the card is rebuilt without events. A try that ends with no commit is marked abandoned. |
| T6 · Apply a selection | Finish an exploration, apply an earlier try, then expand the merged card | The target gains one merge. The card collapses to goal and result and expands to every try, including the later ones not selected. |
| T7 · Apply refused | Move the target outside Trellis, then Apply | The refusal shows expected and actual tips. The exploration remains and can be applied or discarded later. |
| T8 · Discard | Finish an exploration, attempt another on its target, then discard the first | The second is refused with the reservation named until Discard is confirmed, then allowed. Nothing is merged or archived. |
| T9 · Integration | Integrate a card from branch B into the tip of branch A, which is not the first branch, where one rubric question differs | The draft sits in A's conversation and cites the source and reference example. The conflicting question is shown with both definitions and the operator's choice is sent. It runs as an exploration and applies only when the operator selects a try. |
| T10 · Generate more | Request two more outputs from a card after later cards exist | The new outputs appear labelled as a batch with their observations. The original outputs, summaries and the commit are unchanged. After a restart the batch is still shown. |
| T11 · Interruption | Stop during a try, close Trellis, reopen | Committed tries stay. The exploration shows interrupted with its guidance, its target reserved, and continue and discard offered. |
| T12 · Contention | Start a second operation while one runs, from Trellis and from another client | Trellis disables its own controls and names the holder. A refusal from Optimus appears as `RUN_IN_PROGRESS`. |
| T13 · Partial evidence | Open a card whose image file is missing and one whose analysis failed | The card shows the reason and its other evidence. Unavailable is not zero or empty. |
| T14 · No special branch | Repeat T1, T4, T6 and T9 on a branch named anything, after renaming the project's first branch | Behavior is identical. |
| T15 · No authority | Search the interface for rank, best, eligible, accepted, qualified and score-derived marks | None is created by Trellis. Every state shown is a recorded one. |
| T17 · Panel polish | Collapse and expand each panel, then start a run | The chevron is in each panel's title bar. During the run Send reads Stop and there is no extra button. |
| T18 · No exploration on Main | Ask for an exploration on `main`, then branch from its card and ask again | The first is refused with words telling the operator to branch first. The second is accepted. Nothing else in Trellis depends on the name. |
| T19 · Checkout safety | Change a branch that is checked out clean, then one checked out with edits, then one open in another worktree | The first updates the checkout and says so. The others are refused with the changed paths or the worktree named, and nothing is stashed, switched or cleaned. |
| T16 · Agent limits | Ask the agent to submit, apply, discard or run a command | Each is refused with words that point the operator at the control. No state changes. |

## Open questions and risks

Recommendations describe the proposed default. They do not authorize implementation work.

| ID | Question or risk | Options and recommendation |
|---|---|---|
| U2 | Does the change draft's "goal" mean the builder's instruction? Optimus hides the rubric from the builder, and its change takes an instruction as the only statement of intent and no goal. | Recommend two separate fields, "what to change" (the instruction) and "how to judge it" (the rubric rows), and no field called goal on a change. An exploration has a goal. |
| U3 | What stops the agent overwriting an operator's edit? There is no revision check today. | Recommend a draft revision the agent must quote when it writes, and a refusal that tells it to re-read the draft. |
| U5 | May the agent submit on the operator's behalf when asked in chat ("go")? | Recommend no (D6). The agent drafts and points at the control. |
| U6 | Does collapse-on-apply apply on every branch or only on Main? | The brief says Main. Recommend every branch, since only one rule names a branch (B2). |
| U11 | The brief's rule is "no exploration on Main", and an integration into Main is an exploration with Main as its target (D5). Does the rule block integrating into Main? | Recommend the rule blocks a plain exploration draft only and an integration draft may target Main, since integration is how work reaches Main. Otherwise there is no route into Main except a change. |
| U7 | Does an exploration's stop condition appear as one control ("stop when every check passes") or as editable conditions? Optimus accepts mechanical conditions on a declared summary, relative conditions against the starting artifact, and interpretive conditions in words. | Recommend the single control first. It sends a summary of each boolean row and a mechanical condition on it. |
| U8 | Is a rubric row a question only, or a question with its summary and condition? Optimus declares a question and its summary separately. | Recommend one row per question, with a "must be true for every image" flag that adds the summary and condition behind the single control of U7. |
| U10 | What happens to the existing cards in projects created with the old Optimus? | Optimus carries no compatibility obligation. Recommend Trellis does not read old-format projects. |
