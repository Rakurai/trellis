# Trellis Studio product requirements

One local operator improves ComfyUI image and movie workflows by making changes, inspecting pictures and deciding where to continue. At each step the operator should know the workflow they are changing, which picture they mean, what will run and what they learned.

Trellis owns the working context and presentation. Loam supplies workflow facts and performs commissioned work. Optimus adds optional bounded exploration. See the [architecture](architecture.md) for the service boundaries and the [operator guide](../README.md) for setup.

## T1 · Open and work independently

Accept local connections only. Open one project at a time and allow only one Studio per project. Offer direct path entry, local directory browsing, removable recent entries and reopening the last project. For a new project ask for a name, derive and preview a folder under a project root the operator can change, and keep optional configuration out of the way. Allow an empty start or a saved workflow at creation. An empty project offers a direct draft, Chat and workflow import. An operator can start a draft with a file or reuse a project upload in Chat or a named input. A build input alone never sets an execution override.

Keep workflow browsing and project creation roots independent. Retain the selected JSON in the project before review. A matching filename cannot authorize private media use. Require explicit assignment on import. Preserve the review path if the original disappears. Silently skip unavailable recent projects on startup and in the chooser without removing saved paths.

Publish uploaded stills and movies once into the project's ComfyUI input directory, available before any render. List media added directly in ComfyUI. Keep same-name additions distinct and support explicit import of a prior private media file or an external file. Preserve project references across relocation. Treat the project's input and output directories as additive. The operator keeps originals unchanged.

Show available operations, domain choices, service limits, defaults, advanced configuration and the project's ComfyUI status. Let the operator adjust sample count and optional execution timeout within service limits while preserving other settings and existing drafts. Keep the local connection usable when the browser reports no internet.

Ordinary work remains available without Optimus. Explain unavailable capabilities, including agent access. Allow inspection of saved evidence while services are unavailable. Show work commissioned elsewhere in the project.

## T2 · Work on a named branch

Use a branch sidebar, a central timeline, Chat and bottom activity bar. Let the operator resize both sidebars and collapse them to a visible reopening control. Distinguish selection, ancestry, draft, failure and activity. Show this branch's own changes and exploration groups oldest first. Follow the newest work at the bottom on entry and while already at the bottom. Preserve position and focus when inspecting earlier work. Link to the exact basis on its owning branch. Keep the next draft or pending work in the timeline. Show the branch and basis through Edit, Send and Approve. Bring a selected result into view. Inspecting another card or selecting a picture never retargets the draft.

- **New change** continues the current branch. **Branch from here** opens an independent working context even from the current tip. Opening a branch starts no work. An empty branch starts independently with no inherited changes or conversation.
- Editing an earlier result branches there with conversation through the split. Preserve subsequent turns and the original draft on the original branch. References add context without changing ancestry.
- Settle edits before leaving. Preserve reading position, conversation and unsent work by project and branch. Rename, archive and restore the exact branch, including a branch with only a draft. Keep workspace links and evidence. Archiving never stops work.
- External work cannot take over an operator branch. Keep ambiguous siblings separate. When local organization is missing or damaged, explain the loss and expose recoverable workflows and lineage.

Keep focus visible and distinct from selection. Support keyboard jumps between branches, work, Studio and activity. At narrow widths, make collapsed panels easy to reopen. At 1280 × 720 with both side panels open and activity collapsed, keep a complete thumbnail and the current change's primary actions visible with fifteen metrics and either an empty or full selection drawer.

### Recover from failure

Show the recorded failure cause beside the recovery actions when available. For a failed change D based on C, **Retry** restores D's submitted request and overrides for editing against C. A fresh instruction defaults to C's settings instead. For a failed root the basis is empty. Both stay on this branch. Opening, cancelling or receiving a refusal leaves D in place. On acceptance show the replacement in D's position, with D's request, evidence, artifact and diagnostics under prior attempts. Allow another retry if the replacement fails.

**Fix this** uses D's usable artifact as parent and carries the intended change and relevant diagnostics. A failure without a usable artifact remains inspectable. If construction succeeded but rendering or scoring failed, keep the completed workflow and allow another execution.

## T3 · Direct and approve one change

Offer a concise instruction, exact scalar edits and expert JSON Patch. Exact editing requires no language model. Show verified node and field names, current and proposed values, choices and bounds. Keep expert editing available when installed definitions are unavailable. Load a parent workflow on request and allow retry after a read error.

When Studio inspects a workflow, distinguish its editable values from effective file bindings and known resource availability. Keep the workflow readable when live checks are unavailable. When delegating, preserve the information needed to identify the intended picture. A selected picture remains available for inspection until explicitly supplied for construction.

Explain where a proposed exact edit cannot apply and how to correct it. Tell Studio when a valid edit batch leaves the workflow unchanged, independently of any seed or other control changes. Use a new fixed start for one fresh seed and random for ongoing variation unless the operator specifies another policy. If pending workflow edits conflict with a controlled seed start, explain the conflict before claiming readiness. Preserve the operator’s edits.

Edit the draft directly beneath the current tip. Keep its title, instruction or exact edits and one approval action prominent. Reveal optional settings in place. Show the instruction or actual edits, attachments, construction inputs, execution overrides, references, randomness, sample count, scoring and optional execution. Start with the selected parent's settings and effective criteria. Honor frozen controls. Preserve numeric types and exact large seeds. Keep invalid edits visible until corrected or explicitly discarded. An upload belongs to the project, basis and input selected when it began. Reject stale destinations and preserve intervening edits.

Distinguish saved, invalid and ready states. When an execution override shares a name with a construction input, show both before approval. Keep a compact review in reach with the named basis, meaningful changes, locks, scoring, sample count and warnings. Provide a jump to each objection. One consequence-specific approval submits exactly the saved revision and captured material shown. Distinguish Booleans, numbers and strings in the approval check. On refusal retain edits for correction. Prevent duplicate submission. Show accepted work once even after a refresh failure. Associate receipts only with their originating project and operation.

Explain how to assign a selected output to a named input. Keep unsuccessful assignments visible before approval with the current build file and any render override until corrected or dismissed. An unsuccessful assignment leaves the binding unchanged. Required inputs still need a file.

For a captured workflow, show the file inputs and required saves it declares, including inherited names and current assignments. Allow the operator or Studio on request to assign an existing project file to a missing input without renaming the file or changing the capture. Studio may also replace an occupied build input when it names the file being replaced, as Files does for the operator. Show the effective file before and after in the receipt and the edit summary, derived from the draft rather than prose. A render override is never set, cleared or implied by a build assignment. Keep seed review independent. Identify stale assignments and offer a direct path to correct them.

### Author criteria

Use the project adapter's [method catalog](../../loam/docs/contracts/loam-adapter.md#authoring-catalog) in all rubric editors and Studio drafting. Group outputs by registered method and effective parameters. Show parameters, references, scope, types and units. Let the operator select multiple outputs and compatible summaries. A Boolean fraction defaults to equality with true. Boolean and text comparisons support equality and inequality.

Preserve unchanged identities and compatible summaries when editing parameters. Never merge distinct questions during typing. Removing an output removes only its question and dependent summaries. Explain invalid settings and keep unknown inherited questions visible for review and Retry.

Ordinary, manual, agent-assisted and delegated continuations protect inherited questions and summaries and permit additions. Offer **New branch from here** to redefine or remove inherited checks, including at the tip. Require review when inherited checks have changed. Retry retains the original request. Only approved extensions affect later inheritance (T5).

### Discuss and edit with Studio

Explain before Send that Studio can inspect, explain, suggest a summary and edit the draft. It cannot approve, run, adopt, discard, execute shell commands or access arbitrary files. Let it inspect the actual capture, publication diff or draft patch applied to the parent. Preserve the operator's instruction and context. Identify edits and offer one-step Undo of the latest reply's edits only while the saved revision still matches.

Preserve the submitted title throughout history and when naming a basis, including after reopening. Show the builder’s account of the actual change separately. Suggest a history title for the complete pending change. Explain what switching between a populated instruction and exact edits would remove and require explicit replacement. When only the operator can resolve a choice, end the reply and show the question in Chat. Preserve saved edits and keep an unresolved question visible after Stop and reopening. Let the operator answer in the next message. Do not turn a question into an assistant message or a permission to change protected work. Let Studio correct its own arguments and refresh stale information on the same basis. Allow withdrawal of one operation when the rest still apply. Withdrawing the last leaves an editable draft awaiting a source before approval.

Include selected pictures by default. Sharing an attachment or picture permits inspection. Only deliberate assignment supplies a construction input. Listing a project input does not share its contents. Exclude individual references without changing the drawer. Show compact attachment and reference labels. Retrieve pictures on demand. When the operator asks to use a selected picture for construction, let Studio supply it under a name in the draft. Preserve the parent, other inputs and execution overrides. Sent references stay identifiable after the drawer changes. Send against the displayed parent, including an explicit empty basis. Refuse a changed basis before logging or starting a reply. Keep a refused message separate from newer typing and attachments, even after switching branches. Stop only the intended reply. Keep credentials out of project records and retain attachments used by saved work.

## T4 · Publish a manual edit

**Edit in ComfyUI** opens a named editable copy at the next position on the current branch when editing its tip. An earlier result opens a branch through that result. Show the exact file, opening instructions, basis and incoming previews across sessions. Preserve bound inputs even when filenames collide. Keep inspection copies separate. If the branch advances or becomes occupied, review on a new branch from the original basis. Show the destination before approval.

Offer **Review saved workflow** and **Review this preview**. Explain missing metadata. Show the chosen picture, capture, parent, actual diff, conversion warnings, editable summary, inputs, samples, seed policies and rubric. Distinguish operational routing from creative edits. Only a deliberate successful refresh replaces the capture. Later canvas saves leave the review unchanged.

Publish the approved capture with fresh execution and its reviewed rubric, which may be empty. Keep the chosen preview beside fresh results as an unscored reference. Preserve its role and owner when a preview and multiple references share one file. Retire the workspace on acceptance. Preserve the original editable files and divergent previews in published details on their original basis. Later saves have no effect. **Continue editing published workflow** creates a fresh copy of the published capture.

## T5 · Inspect, compare and evaluate

Lead cards with a recognizable title, actual change and proportional pictures. Older changes use a compact interactive strip. The current preview ends with its images. Keep routine counts, run labels and success messages out of the preview. Keep pending work, errors and missing evidence visible. Use the chevron to collapse or preview. Clicking the card itself opens details without intercepting image or control actions. Show independent construction, execution and scoring states in details. Build the gallery from recorded associations only. A manual save in the same directory cannot become a sample. Label known late files separately.

Distinguish missing, rejected and applied Builder edits from a failed render when the records establish the stage. Preserve the offending node and diagnostics in repair drafts. Report disconnected input warnings without blocking execution. Identify verified single-frame movies alongside their duration.

Keep **Branch from here** and **Generate more samples** in the change menu. When the workflow can only produce one distinct sample, offer a single render and explain how to introduce variation. Show a failed render’s cause on the card when known. Adding samples extends this change’s gallery in order, retaining earlier files and selections, its workflow, the current draft and branch destination. Never replace the gallery with a new batch. Keep run identity available in evidence and individual inspection. A failed build remains failed even if it retained an artifact. Expand the current or pending change through completion and respect explicit expansion choices. Keep older rows interactive. Expose the request, references, basis, rubric, inputs, submitted seeds, sampling settings, corrections, diagnostics, original workflow and all runs. Distinguish failed samples, missing files and files arriving without scores.

### Pictures and settings

A movie occupies one tile, one selection and one output. Show a lazy poster or placeholder and measured duration and sound when available. Activate native controls for playback and seeking, including one active player in a mixed comparison. Preserve original download even when playback fails. Offer explicit reuse of a compatible retained result by project path. Leave still zoom and still rubric references unchanged.

Use ordinary saved workflows and exact edits for short silent H.264 MP4 clips. Show loader kinds, build bindings, execution overrides and required saves at review. Preserve sound on original files and report unsupported managed sound edits. Publish a movie workflow from its saved workflow or a verified PNG preview containing the graph. Movie metadata is never a workflow capture. Never count a poster as a result or a missing saver as a success.

Chat shares movie references. Studio can request up to four individual timestamped frames per reply when decoding is available. Identify each sampled instant and distinguish it from the shared clip. No automatic inspection, continuous motion claims, soundtrack assessment or frame forwarding to other consumers.


- Hover or focus for a delayed preview. Escape dismisses it. Retry unavailable thumbnails without losing focus or selection.
- Support keyboard operation throughout selection, viewing and comparison. Select up to four individual files across branches, attempts and previews. Explain the limit. Allow removal, clearing and saving originals. Clear selection on project switch or closing Studio.
- **View** opens the originating gallery without selecting. Navigate across the card's runs with buttons and arrow keys. Show position, run and sample. Support Fit, actual size, zoom, pan and selection. Preserve transforms for equal dimensions and fit on size change. Closing returns to the previous task and position.
- **Compare** shows two to four selected files in order, with dimensions, seeds and known input differences. Offer linked zoom and pan for matching dimensions. Keep missing files identifiable without blocking other pictures. Selection confers no ranking, input assignment or scoring.
- **Lock sample settings** prepares a draft from a managed sample's submitted values and effective inputs, including overrides. Show provenance, bindings and fixed values. Explain missing evidence. Fully fixed randomness starts at one draw. Restore variation and inputs independently. Preserve modified drafts by offering a branch or cancellation. Submitted settings pass to descendants. The source workflow retains its policy. Identical pixels are never guaranteed. Workspace previews are outside managed locks and scoring.

### Evidence and extensions

Show per-run and combined results with coverage, methods and judges. Use the latest available answer per subject and question. Use Loam's [matching and selection rules](../../loam/docs/contracts/loam-project-and-inspection.md#definition-matching-and-selection). Show compatible parent and child summaries side by side with definitions and inputs. Keep unavailable and unanswered distinct from false, zero and empty text. Retain unsuccessful attempts. Repeated judgments never add samples. Distinguish current evidence from the evidence Optimus used. Leave significance and ranking to the operator.

**Add evaluations** requires a completed tip without a child anywhere in the project, including exploration attempts. Explain ineligibility and offer branching for future work. Review eligible retained subjects, checks, summaries and judging work. Evaluate only additions on this workflow. Never commission parent scoring, backfill descendants or score arbitrary files. Use existing compatible parent evidence when available.

For an unrendered workflow review additions in its first execution. Retain an unsuccessful request for correction or retry. Allow explicit discard after failure or confirmed interruption, even when a child has since appeared. Discard restores ordinary rendering and preserves evidence. It cannot cancel active work or remove settled criteria. A confirmed interruption does not block later evaluations on an eligible leaf.

Repeat execution uses the immutable workflow and effective rubric. Apply the original reviewed execution input overrides over the construction bindings, regardless of later runs. Only operator-approved extensions supplement the original criteria for further Trellis renders, child drafts and exploration. Warn about missing records. Preserve earlier conclusions and independent observations.

## T6 · Delegate and choose a continuation

Offer bounded sequential exploration from a named basis. Settle a pending draft before opening exploration setup. Returning from setup restores the draft and its editing context. Review goal, scope, first idea, references, inputs, controls, checks, objective, conditions, attempts, samples and deadline. Name each metric by question and reduction, including predicates and comparisons. No conditions means no verdict. For integration distinguish recipient and donor criteria, explain differences and resolve conflicts explicitly. Allow keeping both with distinct names. The donor is a reference only.

Keep the search at the next position on its branch. From an earlier basis, start a new branch. Allow conversation and inspection during the search. Show attempts in order with pictures, proposals, actual changes, differences, coverage, evidence, lessons, pending work and stop reason. Separate original assessment from dated reassessments. Show partial results and unavailable detail honestly.

Late reports retain every known attempt. Link to workflows already organized elsewhere. **Locate** reaches the authoritative card, restoring an archive when needed. No automatic adoption.

- **Adopt** continues from the chosen try on this branch without rerunning. Collapse to that change. Inherit only its settings and effective rubric.
- **Dismiss** continues from the pre-search basis. Keep the collapsed search inspectable. Preserve grouping, decisions and the exact follow-up across reopening without Optimus.
- **New exploration from these settings** copies the closed mandate into an editable request. Explain inherited criteria changes when revising the start. Keep the original report intact and never resume its worker.

## T7 · Follow work and stop precisely

Keep project activity visible while evidence loads. Include Studio replies and Loam work started elsewhere. Prefer the selected operation, then work on this branch. Show elapsed operation and stage time, active, waiting and stopping work, and the last outcome when idle.

Group construction and its attached rendering and scoring as one accepted operation. Show concurrent child work and waits. Count later executions, independent observations and Studio replies separately. Mark stale readings outside confirmed counts. Keep cards and activity consistent. A quiet, connected agent can still be waiting. Stop an operation or exploration on its card. Send becomes Stop only during a reply.

Expand the activity bar into a resizable panel with current operations and bounded chronological history. Start in Detailed view. Offer Summary, source filters, branch and operation focus, and navigation to evidence. Show observed node starts and update progress in place. Preserve reading position, signal unseen entries and offer a return to live updates. On source loss retain the last readings and continue displaying other sources. Reconnect without duplication. Closing Studio leaves commissioned work running.

## T8 · Run the project's ComfyUI

Manage a dedicated ComfyUI instance and port for each project without requiring manual path or address entry during project creation. Isolate user files, inputs, outputs and the ComfyUI database. Share models and custom nodes. Show readiness and how to open the instance while keeping recorded history and images accessible. During startup, let the operator draft, import and approve builds without rendering. Explain why render approval must wait. Once ready, require explicit approval as usual. After switching or closing, stop the previous instance only when its queue and associated Loam and Optimus work have finished.

List ended changes with retained workflows in ComfyUI's workflow browser, including exploration results and failed changes. Preserve inspection copies without reading edits back or overwriting them. Publish through an editable workspace (T4).

## Acceptance examples

- Import a workflow with two seed controls, one fixed and one incrementing. Confirm later executions use the submitted settings.
- Without Optimus, publish an earlier preview after a later save. Explicitly branch to remove a metric. Compare the reference, fresh outputs and parent. Reopen to check supporting files and inheritance.
- From A → B → C edit B. Confirm the new branch's basis and conversation through B. Leave the original C and subsequent turns intact.
- Retry failed D from C. Cancel, retry again and approve E. Confirm D remains accessible under prior attempts and E extends C.
- Adopt an earlier try after a later one introduced a question. Confirm the next draft excludes that question. Repeat with dismissal and verify the follow-up appears once on reopening.
- Open mid-render with another request waiting. Inspect earlier activity and recover from disconnection without losing drafts, duplicating events or carrying updates into another project.

Hosting, collaboration, general support for other media platforms and destructive project cleanup are outside scope.
