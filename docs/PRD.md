# Trellis · Local workflow studio

**Agreed PRD · Revised product scope**

An operator can work on ComfyUI image workflows, compare results and choose where to continue. Optimus adds delegated exploration. Its absence must leave ordinary project work available. Trellis owns the operator's organization of work. Loam supplies project facts and Optimus supplies experimental reasoning.

## Requirements

**T1 · Work independently.** Create an empty project, import an existing workflow, reopen a project and inspect work commissioned elsewhere. Show available operations, domain choices, defaults and limits. Remember the last project. Offer removable recents, local directory selection and direct entry. Show the exact destination, editable sample and execution defaults within service limits and advanced configuration without losing other settings. Lead an empty project with Import workflow and Describe a workflow. Show ComfyUI readiness and a link to open it. Accept only local callers. Open one project at a time and allow only one Studio per project. With Optimus unavailable, hide or explain unavailable exploration actions and agent tools. Every retained change and its project evidence must remain accessible.

**T2 · Work on one named branch at a time.** A tab is a persistent branch. The sidebar lists branches with distinct selection, ancestry, draft, failure and activity indicators. Rename, archive and restore by identity, even with a draft alone. Preserve the draft, conversation, workspace links and evidence. Archive never stops work. Surface branches commissioned elsewhere. Keep all recoverable workflows and actual lineage accessible if local organization is missing or damaged, and explain the loss.

Show only this branch’s changes and grouped attempts, newest first. Link to its named basis on the originating branch. Keep the draft or pending work at the next position. Selecting a result brings it into view without changing the approval target. Show the destination branch and basis through Edit, Send and Approve. Settle edits before switching. Keep unsent text, attachments and reading position with the project and branch. Support keyboard navigation, visible focus, collapsible conversation and narrow layouts.

New change continues this branch. New branch creates a distinct context immediately, including at the current tip. An ordinary edit from an earlier card opens a branch there with the conversation through the split. Keep the original branch, draft and subsequent turns intact. A reference never changes ancestry. Opening a branch starts no work.

**Retry a failed tip.** If D failed after being built from C, Retry restores D's submitted request for editing against C in the same tab. Opening the form starts no work. Cancelling or receiving a submission error leaves D in place. Once accepted, show the replacement attempt in D's place. A resulting artifact E extends C, so the tab follows C → E. Preserve the conversation and keep D, its original request, artifact and diagnostics under prior attempts on the replacement. No new tab opens.

A fresh instruction at failed tip D also defaults to C in the same tab, but starts with C's settings and rubric instead of D's submitted overrides. Show the basis in the draft. If D was a root, default to a fresh root. Both preserve D under prior attempts when the replacement is accepted.

Retry differs from explicitly fixing D. Fix this uses D's retained artifact as its parent and carries the relevant diagnostics and intended change. An attempt without an artifact remains inspectable but cannot become a parent. If a retry produces no artifact, show the failure against C. A failed additional run or scoring attempt leaves the existing change in place. If a validated change completed but its initial run failed because ComfyUI was offline, offer Execute on that same change.

**T3 · Direct a change.** Let the operator enter an instruction or specify an exact edit. Include relevant attachments, inputs, controls, optional execution and rubric. For a new draft, inherit the rubric, inputs and controls from the chosen parent alone. Retry instead restores the request as submitted, including its overrides. Show editable randomness controls alongside the rubric when importing, constructing or publishing a workflow. Start with the controls supplied by the adapter or inherited from the parent. Let the operator adjust which sources vary and how, subject to frozen inputs. Set the sample count separately. Allow additions. Protect inherited questions and summaries on ordinary, manual, Studio and automated continuations. Offer New branch from here to edit or remove inherited criteria. Explain incompatible settings. Preserve the editable draft and show field-specific corrections when work is refused. Only explicit approval starts work. The approval action submits exactly the visible request. Show accepted work once and prevent accidental resubmission while pending.

Associate each acknowledgement with its originating project and request. When a refresh fails, preserve accepted work and identify the affected operation. Never reuse a previous operation’s receipt to explain a later failure. A local connection remains usable when the browser reports no internet.

Bind an upload to the open project when the file is selected. Refuse a stale destination before storing the file. An upload completing later must preserve intervening edits and target only the original input on the same basis. Keep invalid exact edits visible until corrected or explicitly discarded. Fetch a parent workflow only on request and allow another attempt after a read error. Show keyboard focus independently of selection.

Use the project adapter’s [method catalog](../../loam/docs/contracts/loam-adapter.md) in every rubric editor. Show the method, effective parameters, reference images, scope, output types and units before approval. Select outputs with checkboxes and choose zero or more compatible summaries beside each. A Boolean fraction starts at equals true. Boolean and text comparisons allow equality and inequality only.

Derive each group from the registered method and effective parameters. Save only flat questions and summaries. Preserve unchanged IDs when revising parameters or selecting a sibling output. Removing an output removes only its own question and summaries. Keep unrecognized questions visible for review and Retry.

Studio uses the same catalog through a typed draft tool. Include the catalog once in the tool description and accept the adapter’s shared read-only guidance. Let Studio revise a question in place, preserving compatible summaries and checking the current draft revision. Resolve attachment and output labels to the corresponding reference images.

The Studio agent can inspect, explain, draft and suggest a summary. It cannot submit, adopt, discard, run shell commands or use unrestricted file access. Explain when the agent is unavailable. Trellis owns Studio model choice, credentials and limits. Preserve the operator's instruction and deliberate context. Make it clear when the agent is revising a draft. Keep credentials out of project records and make attachments available for retained work.

**T4 · Edit a copy and publish.** Open a workspace from a change. Remember its parent and inherit an independent rubric. The operator can edit and render in ComfyUI across sessions. Show previews as they arrive, including when revisiting the workspace. Leave preview scoring out of this release.

Publish from the saved workflow or a preview with sufficient metadata. Explain when preview publication is unavailable. Review the captured candidate, actual diff, conversion warnings, editable summary, inputs, sample count, seed choices and rubric together. Allow the operator to supply the summary directly and drop any or all metrics on an explicit new branch. Remove summaries whose questions were removed. The operator must be able to refresh the candidate deliberately. Later canvas edits cannot alter the reviewed submission.

Publish the exact candidate with fresh execution and scoring. When publishing a preview, preserve the chosen image in a dedicated reference position beside subsequent generations. It survives workspace removal and never contributes a managed score. Keep the workspace based on its original parent. Publishing twice produces siblings. Continue from the new result by opening another workspace.

**T5 · Read and compare evidence.** Show request, basis, references, summary, actual edit, rubric, inputs, sampling settings, submitted seeds, ordered corrections, diagnostics and results on identifiable cards. Display available files promptly. Distinguish samples from files, failed samples from missing files and absent answers from zero, false or empty text. Keep each run accessible alongside combined results and coverage. A late file can appear without a score.

Execute on a completed change always uses its immutable workflow and effective rubric. Never silently run the open canvas. Do not offer scoring of arbitrary files on a completed card. Additional executions preserve earlier results and conclusions.

Show parent and child summaries side by side with their definitions, inputs, methods and coverage. Use Loam’s [matching rule](../../loam/docs/contracts/loam-project-and-inspection.md) for questions and summaries. Trellis makes no judgment about comparability or experimental significance. For current display, show the latest available answer per subject and question, retaining unsuccessful retries and identifying the judges used. Never count a second judgment as a second sample. Distinguish current evidence from the evidence Optimus used. No automatic ranking or recommendation.

**T6 · Delegate and adopt.** When Optimus is available, offer exploration and integration from an explicit basis. Let the operator review scope, budget, inputs, samples per try, sampling controls, first idea, questions, objectives, conditions and references. For integration, show conflicting donor and recipient definitions separately. Allow the operator to choose, keep both under distinct names or drop them before submission.

Present grouped tries in order with reasons, actual changes, lessons, progress, assessment and stop reason. A search occupies the next position in the branch. An earlier basis starts a separate branch. Keep conversation and inspection available. Adopt continues from the chosen try on this branch without rerunning. Dismiss continues from the pre-search basis. Keep attempts together with their original placement and exact follow-up, even without Optimus. Mark missing detail unavailable. The next draft inherits only its actual basis’s settings. An intentional split remains separate.

**T7 · Follow work and stop precisely.** Reflect concurrent and externally initiated work without duplicating cards or losing selection, drafts or reading position. Show what can be stopped and where. Send becomes Stop only for a reply. Stop operations and explorations from their respective cards. Closing Studio leaves accepted work running. Reopening restores what is available. Show available partial results and reported causes.

Provide one persistent project activity bar across the workspace. Replace the sidebar Activity list. Show Studio replies and all Loam work for this project, including operations submitted elsewhere. Prefer the selected operation, then work in the current tab. Show both operation elapsed time and time in the current stage. Make live status available on opening a project, even while its evidence is loading.

Count each independently accepted operation once. Group construction, its attached execution and scoring together. Show concurrent children and their waits. Count a later Execute or independent Observe separately. Count an active Studio reply separately. Distinguish active, waiting and stopping work. Keep stale work visible outside confirmed counts. A quiet but connected agent can be awaiting a response. Show the last outcome when idle.

Expand into a resizable panel with current operations and bounded chronological history, newest at the bottom. Start in Detailed view. Include a Summary view, filters by source and focus on a tab or operation. Retain observed node starts, including nodes without progress counts. Update step counts in place. Preserve reading position while inspecting history, indicate unseen entries and offer a return to live updates. Support navigation to existing evidence. Keep controls on the existing cards and reply surface.

Cards and the bar share live status. Label unavailable sources and their last known readings separately. Continue displaying other sources. On reconnect, refresh current work and available recent history. Closing or losing the display leaves accepted work running. Scope the bar to monitored work. Use the exploration group for navigation to attempts.

**T8 · Run the project's ComfyUI.** Every project has its own ComfyUI instance and port. Its user, input and output directories and its database are inside the project. Models and custom nodes stay shared. Creating a project sets this up without asking for an address or paths. Opening a project starts its instance or reuses the running one, and shows when it is starting, ready or stopped. History and images stay available meanwhile. After switching projects or closing Studio, the previous instance stops once its renders, Loam work and explorations have finished. The database is a ComfyUI cache. Trellis and Loam never read it.

List each ended change that has a workflow in ComfyUI's own workflow browser as an inspection copy, including results from explorations and failed changes. Never overwrite or read back a copy. Editing one leaves the recorded change intact. Publish edits through a workspace (T4).

When a report arrives late, retain every known attempt in its exploration. If an operator has organized a result on another branch, keep the result there and link to it from the exploration. Locate must reach one authoritative card. Adoption and dismissal still govern the next change on the exploration branch.

## Inspecting pictures and discussing changes

Lead each card with its title, actual change, independent statuses and proportional pictures. Keep actions ahead of expandable measurements. A failed build stays failed even when its artifact is retained for repair. Expand the newest pending or current change through completion. Keep explicit card choices. Older cards keep an interactive thumbnail row. Provide delayed hover and keyboard previews, selection separate from View, and access to full provenance and original files. Support keyboard navigation, zoom, pan, Fit and actual size. Keep the current picture and actions visible at 1280 × 720 with both panels and a populated drawer.

Select up to four files across branches, attempts and previews until the project closes. Compare two to four side by side with dimensions, seeds and known input differences. Allow linked zoom and pan for equal sizes. Selection never changes the workflow or scoring. Keep missing files identifiable without blocking other pictures.

Include selections in Studio messages by default. Allow exclusion without changing selection. Sent references stay identifiable after clearing the drawer. Preserve unsent text and attachments on branch changes and offer recovery on refusal without replacing newer typing. Send only against the displayed parent, including an explicit choice of no parent. Refuse a changed basis without logging or starting a reply. Keep a refused message separate from newer typing until the operator chooses which to continue. Show the target branch, draft and edits. Stop the actual reply. Offer one-step Undo only for the matching saved draft revision.

## Exact edits, locks and evaluation

Offer direct edits for scalar fields the installed adapter can verify. Identify the node, field, current value, choices and bounds. Keep JSON Patch available for expert edits. Keep one approval in reach with the named basis, proposed changes, locked settings, sample count, scoring and warnings.

Offer Retry for an unavailable thumbnail without changing selection or focus. Lock settings from a managed sample using its actual submitted values and effective inputs. Identify the picture and bindings. Explain missing evidence. Start with one draw. Restore variation and input settings independently. Preserve existing work by branching or cancelling when a draft has edits. Continue to inherit submitted settings. Do not promise identical pixels.

Offer Add evaluations on a completed branch tip without children anywhere in the project. Show subjects, questions, summaries and judging work before approval. Use the first execution for an unrendered workflow and retain its request for correction or retry until an observation exists. Otherwise commission only the additions against retained subjects. Compare with compatible parent evidence without commissioning it. Keep original evidence, independent observations and exploration conclusions intact. Only operator-approved extensions join the construction rubric for subsequent renders, child drafts and exploration. Warn about missing records before approval.

## Acceptance examples

- Import a workflow with two seed controls. Set one to fixed and the other to increment alongside the rubric. Confirm that subsequent executions use the submitted settings.
- With Optimus absent, publish from an earlier preview after the canvas changes. Lock its seed, branch to remove one metric and compare fresh outputs with the reference and parent. The removed metric has no child comparison.
- From A → B → C request D from B. The original tab still shows A → B → C. The new branch shows D with a link to B. Its draft started from B, and its conversation excludes messages after the split.
- D fails after validation. Cancel Retry and confirm D remains. Retry again, edit the request and approve E. The same tab now shows A → B → C → E. Prior attempts keeps D and E accessible as siblings with distinct requests and outcomes. Opening D for repair still uses D's artifact.
- Adopt an earlier try after a later try introduced a question. The next draft omits that later question. The chosen card retains its original rubric and judgments.
- Open mid-render with another request waiting. See one active and one waiting operation. Inspect earlier events while new entries arrive, then return to live. Neither a tab switch nor a panel resize loses a draft.
- Lose Loam during a Studio reply. The reply stays active and Loam becomes stale. Reconnecting restores current work without duplicating entries. Switching projects drops the prior project’s updates.

## Revision priorities

| [Historical MVP requirements](history/mvp-PRD.md) | Preserve | Revise |
| --- | --- | --- |
| B1–B5, P1–P4 | Local projects, thread continuity, durable attachments | Replace Optimus branches, reservations and tips with tabs over single parent paths. Make Optimus optional. |
| D1–D6, A1–A4 | Operator authority and editable forms | Add exact edits, editable workspaces and reviewed publication. Use the appropriate product's capabilities. |
| K1–K7, S1–S5 | Inspectable cards, comparisons, stop and operator choice | Separate preview, managed evidence and experimental conclusions. Adoption follows the chosen lineage. |
| R1–R4, W1–W2 | Reconnect, progress, useful errors and existing panel conventions | Replace one global busy state with clear activity and stop targets. Preserve familiar interactions where unambiguous. |

Detailed navigation and visual changes are separate design work. Hosting, collaboration, general support for other media platforms and destructive project cleanup are outside this revision.
