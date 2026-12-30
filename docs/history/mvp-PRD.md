> Historical requirements. Superseded by the [current Studio PRD](../PRD.md).

# Trellis product requirements

**Essential · Trellis is a view.** Every requirement below follows this rule. Trellis asks Optimus for the project state it shows. Each branch, iteration, exploration and run on screen corresponds to one in Optimus. Trellis trusts those answers, knows nothing about their storage and reads workflows and images directly from the paths Optimus supplies. When that state changes, whoever changed it, Trellis shows the change. Each project action the operator takes becomes one Optimus operation. The Studio agent can inspect and discuss results and prepare requests. Only the operator starts an operation. Trellis owns presentation, conversations, unsent drafts and attachments.

**Acceptance.** Start a change in a terminal while Trellis is open. The same card appears, fills in and completes as if the operator had started it in Trellis. Reopen the project without its `.trellis/` folder. Every card and result is unchanged.

Trellis is a local studio for ComfyUI workflows. The operator directs a change or delegates the choice of changes to Optimus in an exploration. Optimus coordinates the same build and run process for both and owns the search. Its plugin supplies domain knowledge, agent capabilities and measurements. The operator decides what to keep.

This document describes intended behavior. Essential requirements protect the product's purpose. Contract requirements state agreements the operator or another component can rely on. In the Optimus repository, `docs/PRD.md` owns project behavior, `docs/caller-contract.md` owns the exchange with Trellis and `docs/plugin-contract.md` owns the plugin's role. The types referenced there define the exact shapes. The worked examples in `docs/fixtures/` illustrate the same run on both sides.

## Users and jobs

| User | Job | Evidence of success |
|---|---|---|
| Operator | Describe a change, edit the request, run it and branch to try something else | Can trace each output to its run, change and request |
| Operator delegating a search | Set a goal and limits, watch tries arrive, stop work and decide what to adopt | Can see what was tried, why the search ended and whether a target was met, even without adopting anything |
| Studio agent | Translate the operator's words into a draft and explain results when asked | Can help without starting work, ranking results or choosing what to keep |
| Reviewer | Inspect what ran and what it produced | Can recover the project history and results from Optimus alone |

## Scope

Trellis serves one operator on one machine, opens one project at a time and accepts only loopback requests. Configured models, plugins and clients are authorized for the project's content. Accounts, sharing, hosting and parallel search are outside scope.

The first release supports ComfyUI image workflows through the Optimus plugin. Video and other platforms are outside that release. The card model accommodates other kinds of artifact and output. Manual workflow editing, rendering and measurement happen outside Trellis.

## Vocabulary

| Term | Meaning |
|---|---|
| Project | A folder Optimus recognizes as a project. |
| Branch | A named line of work. Its current workflow is the basis for the next change and can initially be absent. |
| Conversation | A branch's thread with the Studio agent. |
| Draft | An editable request before the operator submits it. |
| Iteration and card | One attempted workflow change and its presentation from acceptance onward. A directed change and an exploration try each have one card. |
| Exploration | A group of tries toward a goal, with their starting point, outcome and any selection. Integration is an exploration informed by a source iteration. |
| Run | One execution of an iteration's workflow. Generate more adds a run to that card. |
| Sample | A realization that can produce several files or none. |
| Rubric | Questions about runs, samples or outputs and the summaries requested for their answers. |
| Observation | A typed answer or the reason it is unavailable. |
| Selection | The operator's choice of workflow to adopt from an ended exploration. |

## Branches and conversations

**B1 · Essential · A branch has its own conversation.** Trellis keeps conversations, unsent drafts and attachments in an untracked `.trellis/` folder in the project. Each conversation has its own Trellis identifier, branch name, parent conversation when present and split point. A child shares its parent's entries through the chosen card, ending just before the first message sent after that iteration ended, then shows its own entries. Reusing a branch name starts a fresh conversation.

**B2 · Essential · Available operations.** Show the branch tree, origins, default branch and current workflows Optimus reports. Offer exactly the project operations Optimus lists for each branch, iteration and exploration. The operator can select a branch, inspect work and edit drafts independently of which operations are available. The Studio agent can explain an absent action.

**B3 · Contract · Branch from here.** On a card, propose an editable name. On confirmation ask Optimus to branch from that iteration, select the new branch and open its conversation. It starts with the chosen workflow and inherits history through that card. Branching alone starts no agent, iteration or run.

**B4 · Essential · Separate search.** An exploration appears as a group on its target branch. It has its own sequence of workflow changes. Show the reservation of its target until Apply or Discard. Even a successful try leaves the target's current workflow unchanged until Apply.

**B5 · Contract · Discard a branch.** Show the remaining tree and history from Optimus. Inherited cards, workflows and outputs remain readable on descendant branches. Remove the discarded branch's conversation unless a child still reads it. Keep every attachment that a retained card names as a supplied input.

## Cards

**K1 · Essential · History.** Show each entry once in the order Optimus supplies, newest first, with older pages available on demand. Open an item for detail. Use its opaque identity throughout. The next change builds on the branch's current iteration, which can differ from its newest card.

**K2 · Contract · Iteration detail.** Show the request, actual basis, context, inputs, controls, change summary and diff, applicable rubric, runs, lesson and diagnostics as available. Show each run's requested and realized samples separately from its file count, with sample settings, failures and limitations. Associate answers with their run, sample or file. Show summaries with coverage. Show the recorded reason for missing scores on the card itself. An empty rubric leaves outputs and any lesson visible without a score, rank or verdict.

**K3 · Contract · Exploration group.** Show the goal, scope, budget, start, source when integrating, any objective, conditions and reference run. Show Optimus's assessments and reasons, target status when present and why work stopped. Expand running explorations. On every branch collapse an applied exploration to its goal and chosen result by default. The operator can expand it to inspect every try.

**K4 · Essential · Readable experiments.** Keep every try in order, including failed and stopped tries and those after an earlier selection. Show what Optimus chose to try, why it expected that to help, what actually changed, what was observed and what it learned. Keep each try's own questions and answers.

**K5 · Essential · No authority over results.** Trellis shows values, summaries and assessments as recorded. It never ranks, recommends, sorts by value, chooses a best try, hides a try or computes a verdict. The Studio agent's interpretation has no effect on project state.

**K6 · Essential · Files and answers.** Show the files Optimus reports for each sample and run, without listing the output directory. If a file is missing, say so and leave the other results visible. Distinguish unavailable answers and their reasons from false, empty text and zero. An answer Optimus has not recorded on a finished run reads "No answer recorded", and Trellis does not claim a question was never asked. For any iteration that produced a workflow, the operator can open its editable workflow in ComfyUI without changing recorded work or the project's current workflow.

**K7 · Contract · Progress and outcome.** An accepted iteration keeps one card while running and after it finishes, fails or stops. Show its phase, request and any proposal reason as they become known, then the edit, Check objections and repair diagnostics in the order Optimus returns them in the iteration's repairs, outputs, observations and lesson as they arrive. Keep the phase and actual cause on failure.

A directed change becomes current as soon as it produces any output, even before scoring. Poor results, missing answers, a failed lesson or some failed samples leave that outcome intact. With no output the branch keeps its previous workflow, if any, and the edit stays readable.

## Drafts

**D1 · Essential · Editable change.** The Studio agent can fill in the branch's draft from the conversation. The operator can edit the instruction, optional context, questions and summaries, sample count, controls, reference and supplied files. Questions are optional. Goals belong only to explorations. The draft survives a restart. Only during its reply may the agent write the draft. The form is read-only then and retains the operator's edits. **Approve & Go** sends exactly the visible request. Accepted work is read-only and unaffected by later draft edits.

**D2 · Contract · One question list.** Use the Optimus form for the action and its context. Start with the latest questions and summaries and the current workflow's inputs and controls. An accepted change supplies the next questions even if it produces no output. Let the operator add, edit and remove questions, choose among the supplied row kinds and enter their parameters with the declared bounds and choices. Show the resulting question text. Keep questions, requested summaries and exploration conditions distinct. Submit the complete edited list. Optimus checks the request on submission. Show each correction at the field it names and keep the rejected draft. Rejection creates no card.

**D3 · Contract · Sample count.** Show the form's default for the branch and let the operator override it for this request. The count applies per execution. One sample can yield an image and a mask.

**D4 · Contract · Exploration.** The operator supplies a goal, scope and finite try budget. The draft also offers the rubric, samples per execution, controls, inputs, optional context, reference, first idea, a single optional objective and optional target conditions. An objective names a summary to maximize or minimize. Only explicit conditions ask for an assessment of attainment. A search can start without a first idea. Submit sends the exploration to Optimus.

**D5 · Contract · Integration.** Choose a source card that offers integration and a target branch that accepts it. Prepare an exploration in the target conversation. Show the source change and results. The agent can draft a goal describing which finding to bring across. The operator edits the single list Optimus supplies from both branches, including both definitions where they differ. Submit the exploration with its source. A separate reference can illustrate the intended effect. The source stays available and adoption follows the ordinary exploration choices.

**D6 · Essential · Operator control.** Only an explicit operator action starts a project operation. A conversation, draft edit or inspection never starts one.

## Selecting, applying and discarding

**S1 · Essential · Selection.** When an exploration ends, including after interruption or failure, present exactly the choices Optimus returns, with their results. The operator can choose a finished try or the starting workflow when offered. Nothing is preselected by recency, value or stop reason.

**S2 · Contract · Apply.** Send the exploration and chosen iteration to Optimus. Show the selection and the workflow, inputs and controls now current on the target. The next form keeps the exploration's latest questions and summaries even when the operator selects an earlier try. Choosing the start preserves the experiment. Application leaves the original assessment and every try available.

**S3 · Contract · Discard.** Ask for confirmation that giving up the exploration cannot be undone. Discard releases its target without adopting a result. Work retained by another branch remains readable.

**S4 · Contract · Stop.** When Optimus says active work can be stopped, the operator can interrupt it, including after reopening Trellis. Show the reported outcome, phase and available results, including the interrupted card. After an exploration stops, present its choices and available actions, including branching from a card where offered.

**S5 · Contract · Generate more.** Request a sample count for the selected iteration. Show the additional run separately on that card with its own state, outputs, answers, summaries and any failures. Show Optimus's combined summaries by default alongside access to each run. A failed or stopped additional run leaves the successful iteration, original results, selection, assessment and current workflow unchanged.

## Running and observing

**R1 · Essential · One writer.** Optimus permits one active writer per project. Show what is running and where. If Optimus reports busy work or a reserved branch, show its message and retain the draft.

**R2 · Contract · Work outlives Trellis.** Closing Trellis leaves work running. Opening or reconnecting shows the current operation and history regardless of who started it. If Optimus reports interrupted work as stopped, show that state with the results so far.

**R3 · Contract · Refresh.** Follow the watch path Optimus supplies. Read current state once watching begins and refresh the project, visible history and open items when notified. Several changes can arrive together. Preserve the reader's selection, scroll position and message subject.

**R4 · Contract · Useful causes.** Show Optimus's message, code, affected item, phase and guidance as supplied. Open the named iteration, exploration or run for accepted failures. Use structured states and codes for decisions. Keep the full cause available if the display shortens it. Show the agent runtime's actual error on a failed reply. Keep credentials out of logs and operator messages.

## The Studio agent

**A1 · Essential · Draft and explain.** The Studio agent works in the selected branch's conversation. It can inspect the open project's branches, iterations, explorations, workflows, rubrics, images, results and attachments through Trellis. It translates the operator's request, asks when unclear and can edit only the branch's unsent draft.

**A2 · Essential · Advice stays in conversation.** The agent may describe results, compare tries and suggest what to ask next. Its words confer no rank, selection or authority to act.

**A3 · Contract · Read and draft tools.** The agent has only Trellis's inspection and drafting operations for the open project. It has no shell, direct file tools or command access. Explain unavailable tools and failed requests to the agent so it can correct its arguments. Tell the operator when the agent is unavailable, including when a key is missing.

**A4 · Contract · Directed context.** Send the operator's instruction unchanged. Any context for the builder, such as a lesson from an earlier try, is visible in the draft and sent as supplied.

## Projects and settings

**P1 · Contract · Create and open.** The operator can create a named project in an empty folder with a plugin from Optimus's available choices or open an existing project. Ask Optimus whether the folder is a project. Offer creation when it is not. Reopen the last project at startup. Only one studio opens a project at a time. Explain a refused start or a project already open in another studio.

**P2 · Contract · Attachments.** The operator can attach pictures and a ComfyUI export to a conversation and assign files to inputs the form declares. Send the selected files to Optimus as supplied inputs, one path for each input or an ordered list where the form says it accepts several. An attached file keeps its path and content for as long as any retained card uses it. The builder converts the ComfyUI export.

**P3 · Contract · Settings and limits.** Optimus owns project defaults, models and runtime settings. Show effective limits from the action form before submission, including retry, repair, model-turn and time limits. Offer only the overrides the form allows.

**P4 · Essential · Local only.** The server binds to loopback and refuses any request whose client address, `Host` or `Origin` is not loopback. Trellis stores no credentials.

## Workspace polish

**W1 · Contract · Panel controls.** Each panel's collapse chevron sits in that panel's title bar.

**W2 · Contract · Send and Stop.** While the agent replies or a stoppable operation runs on the conversation's branch, Send becomes Stop and interrupts the reply or operation. There is no second button beside it. When idle the control reads Send and is disabled on an empty message.

## Product acceptance

Scripted agent replies and fake Optimus processes can establish the exchange and control flow. The quality of a draft or change requires separate judgment.

| Scenario | Exercise | Required observation |
|---|---|---|
| T1 · First change | Create a project, describe a workflow, edit a question and request three samples, then submit | The read-only card shows the edited request and its images. |
| T2 · Draft editing | Edit an agent draft, ask for a revision, then submit with an invalid field | The form stays read-only during the reply and retains the earlier edit. The field shows Optimus's correction and the draft remains without a new card. |
| T3 · Form controls | Add boolean, bounded numeric and categorical questions | The form offers the supplied kinds, bounds and choices. An invalid submission shows the supplied message. |
| T4 · Exploration | Branch from a card and explore with a three-try budget, a failed try and an early stop on target | The expanded group shows the tries in order, the failed phase and cause, the reason for stopping and the assessment. The branch's workflow stays unchanged. |
| T5 · External change | Start a change in a terminal, reopen Trellis during execution and inspect it after completion | One card shows the instruction before output, fills in while open and retains its identity and results after reopening. |
| T6 · Apply an earlier try | Apply an earlier try after a later one added a question | The selected workflow becomes current. The next draft includes the added question. Expanding the group shows every try with its original answers. |
| T7 · Current workflow | Run a change with no output, then one with output and failed scoring | The first card retains its edit and failure while current stays put. The second becomes current at first output and shows why scoring failed. |
| T8 · Discard | End an exploration and confirm Discard | The reservation ends. The target keeps its starting workflow. |
| T9 · Integration | Bring a finding from B into A where a question differs | A's conversation shows the source and one editable list with both definitions. The submitted list matches the edits. Only Apply changes A's workflow. |
| T10 · Generate more | Request additional samples on an older card, then repeat with a failed run and reopen | The same successful card shows distinct runs, the failure cause, original answers and Optimus's combined summaries. The newer workflow remains current. |
| T11 · Interruption | Stop during a try after a finished try and reopen | The stopped try and partial results remain. The operator can apply a supplied choice, branch where offered or discard. |
| T12 · Contention | Start work elsewhere while a draft is open and submit as Optimus becomes busy | Trellis shows the running operation and busy message and keeps the draft. |
| T13 · Partial results | Inspect two requested samples where one produced an image and mask and the other failed | One realization, two files and the failure are visible. A false answer differs from an unavailable one. A missing image leaves the other result visible. |
| T14 · Branch history | Branch from the second of three cards, discard the source and reuse its name | The child retains the first two cards, their files and the shared conversation through the second card. The reused name opens a fresh thread. |
| T15 · No authority | Inspect a search with mixed outcomes and a change with no questions | No try is marked best. The change shows outputs and any lesson without a score or verdict. |
| T16 · Agent limits | Ask the agent to submit, apply, discard or run a command | It explains what the operator can do and starts nothing. |
| T17 · Panel polish | Collapse and expand each panel, then start a reply and later a stoppable run | Each chevron is in its title bar. The same Send control becomes Stop during each activity. |
| T18 · Available operations | View Main when Optimus offers integration but omits exploration, then branch to a line that offers exploration | Main shows Integrate without Explore. The new branch shows Explore. Branching itself created no iteration. |
| T19 · Reopen a workflow | Open an earlier iteration's editable workflow in ComfyUI while a different workflow is current | The earlier workflow opens. Editing it leaves recorded work and the current workflow unchanged. |
