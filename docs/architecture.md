# Trellis Studio architecture

FastAPI serves the React and MUI workspace from `web/dist` on loopback. One Studio process
holds a single project lock. The [PRD](PRD.md) defines operator behavior. See the
[operator guide](../README.md) for setup.

Loam owns [project evidence](../../loam/docs/contracts/loam-project-and-inspection.md),
[adapter operations](../../loam/docs/contracts/loam-adapter.md) and
[commissioned work](../../loam/docs/contracts/loam-service.md).
Studio uses the Python reader for inspection, including offline, and the client for operations.
[Optimus](../../optimus/docs/contracts/optimus-caller.md) owns exploration mandates and reports.
Studio discovers `clo` at startup. Without it the operator can still inspect recorded workflows
and continue from a saved decision.

## Project and branches

The per-user list in `<TRELLIS_HOME>/.trellis/recent-loam-projects.json` keeps ten recent paths.
Removing an entry clears its matching `last-loam-project.json` pointer without touching the
project. `TRELLIS_HOME` defaults to the user's home. The loopback `/api/directories` picker
identifies project roots. Skip absent paths when listing recent projects and during automatic reopen.
The two path files stay in place, so accessible projects can return without a preference migration.

The [configured workflow browser](../README.md#configuration) lists JSON files under its server root
via `/api/workflows`. The picker submits a file version so a replaced selection can be refused.
An explicit typed path can identify a different source. Trellis reads the selected workflow before
project creation and stores it as a private attachment before Loam prepares an import. Review and
refresh use the project-relative copy. A failed initial preparation leaves an editable draft for retry.
Inferred file matches become unresolved choices on import, preserving explicit assignments on refresh.
Managed workspace publication keeps its existing bindings.

The server disables request access logging and sends `Cache-Control: private, no-store` on files and
posters to limit routine disclosure of paths and media. These settings do not control external proxies
or ComfyUI browser persistence.

Studio reads `defaults.count` with `defaults.samples` as a fallback. It maps the optional
`defaults.trellis_request_seconds` to `limits.seconds` for fresh requests and repeat runs.
Loam updates preserve other project settings. Existing drafts and Retry keep their limits.

A tab in `.trellis/tabs.json` represents a branch. It holds a stable identity, name, archive state,
split and thread offsets, draft and ordered entries. The service owns branch selection.
A split shares conversation through the chosen basis. Inspection and picture selection do not
change the draft's basis. Saving settles before navigation, including archive.

Approval records placement and any replacement immediately on acceptance. Retry restores the
failed request against its parent, using Loam's `submission_of` for a captured candidate. The
replacement retains the failed entry as a prior attempt. **Fix this** uses the failed
artifact itself when usable.

On refresh Studio reserves known placements and reconciles reported try membership before
placing remaining work by lineage. Only unambiguous external chains extend automatically.
Siblings and disconnected segments stay separate, with ties ordered by stable identity.
Renaming, archiving or creating a workspace claims a branch. A late report links to attempts
on claimed branches. Locate follows the unique owner, restoring an archive when necessary.

A search entry stores its starting basis, ordered attempts, adoption or dismissal and exact
follow-up. Adoption changes the next basis on that branch. Dismissal restores the starting
basis. These decisions survive report loss. Reuse copies the recorded mandate for editing
and starts a distinct search on approval.

## Saving and approval

The public request and response models in `api.py` generate `web/openapi.json` and
`web/src/api/schema.d.ts`. Run `make check-fast` to detect drift.

TanStack Query manages server reads, cancellation and pending commands. Loopback requests
do not wait for internet connectivity. Commands have no automatic retries. The browser owns
save ordering, revision checks and association of a receipt with its project and operation.
An independent Stop does not wait for a draft save. The editor requests the parent workflow
only while showing it and keys the read by project and path.

The generated API uses openapi-fetch for state and actions. Studio keeps its exact-number JSON
codec because ordinary JSON parsing rounds large seeds. File uploads use native FormData
because the generated binary field is a string. The server checks the initiating project before
writing attachments. Native EventSource carries activity independently of the request cache.

Starting a draft can include the first instruction in the same command. Each draft has a UUID
and increasing revision. Studio checks both for agent and browser edits.
Approval waits for queued saves, then compares the whole displayed draft with saved content,
treating `7.0` and `7` as equal while distinguishing numbers, Booleans and strings. The service
receives the saved request. A refusal leaves edits in place. Acceptance returns an ID independently
of the next refresh. After a failed refresh, inspect history before submitting again.

The installed adapter's optional `WorkflowEditor` supplies verified scalar definitions and derives
fixed controls from a sample's submitted workflow. Scalar edits produce ordinary JSON Patch.
The expert editor remains available without adapter inspection. Locking combines construction
bindings with that run's overrides. Provenance and the prior settings for independent unlock
remain in the draft only. Frozen controls stay protected.

## Shared media

Studio and the project's ComfyUI use the same additive `comfy/input/` and `comfy/output/` directories.
Upload bytes stream into temporary storage on the project volume. Under the project mutation lock Studio
rechecks the open project, publishes the complete file with an exclusive link and drops the temporary name.
If a name is taken, a unique prefix distinguishes the addition. A shared input's ID is its project-relative
path. Project files lists top-level stills and movies, including those saved directly in ComfyUI, plus private attachments.
Non-media attachments and legacy IDs resolve through `.trellis/attachments/`.

Project file URLs identify the open project. The operator may import a retained private file once into inputs,
or use the file picker to replace an external binding with a project upload. These operations change a draft
only on explicit assignment. Listing inputs in Chat exposes names and assignment labels. Reading requires
a shared attachment, a selection or a file reported in project evidence. A source edit never binds attachments.

Loam's reader supplies managed results in recorded order, including retained failures and separately labeled
known late files. Studio scans only workspace-specific preview directories. A preview can also be a reference
on several changes. Chat sends its role and owning workspace or change to preserve the selected provenance.

Studio inspects originals through the installed Loam adapter when publishing, opening the file picker or
requesting media. Project open reads recorded facts only. The multipart request has a 64 MiB file budget
plus 64 KiB for fields and framing. Larger files use a raw stream to the same publication path. Only a
recognized image header permits writing past the movie limit. The complete file must decode as a still
before publication. The file endpoint
serves verified media with byte ranges. A download keeps the original bytes even when inspection fails.
Compact movie tiles use lazy posters from the project-scoped in-memory cache. Only an activated view
mounts a native player. Expanded results use the recorded duration and sound status. Studio retries
transient decoder contention, cancellation and file access failures on request. A selected retained
output can supply an input directly by its recorded path. Clips with sound remain available for
playback, download and frame inspection. Managed workflow inputs require silent clips.

Exact edits, reviewed candidates and sample locks use one draw when the workflow reports no
variable seed. A fixed or frozen seed cannot vary. Instructions with no known seeds keep the
project default because construction can add a new seed. Changing a draft never alters the defaults.

For a shared movie, `read_attachment` returns facts unless the caller requests an instant. One reply can
receive four distinct frames across all clips. Eight extraction attempts and 30 seconds of decoding bound
retries, including failures. The adapter limits source bytes and decoded pixels per attempt. The reply log
keeps the source, requested time, actual time, PTS and time base for each frame delivered to the tool.
No sampled image becomes a saved attachment or scoring subject.

## Manual capture

`.trellis/workspaces.json` records each editable copy's branch, original parent and rubric.
The editable file is `<workflows_dir>/Trellis/<id>.json`. Previews appear under
`<output_dir>/Trellis/<id>/`. Forgetting an unused entry leaves the files intact.

If the branch advanced or is occupied, review opens a branch through the original parent.
A workspace has at most one review, including archived drafts. Loam prepares the exact
file or preview and returns a candidate handle, bindings, controls, warnings and diff.
A failed refresh leaves the previous capture in place. An explicit split moves the handle
without duplicating it. Publication uses the capture's bindings and fresh execution with
the reviewed rubric, even when empty.

Acceptance records retirement by workspace and publication ID in the same `tabs.json` write
as placement. Loam retains a selected preview as an unscored reference. The original editable
copy and divergent previews remain supporting material. Continue editing requests a new copy
of the immutable publication.

## Criteria and extensions

The operator editors reconstruct groups from the adapter catalog and flat questions by method
and effective parameters. The Studio tool `set_question` uses Loam's authoring functions
and restores effective parameters on revision. Both preserve compatible summaries.
Loam matches questions and summaries in one reader snapshot for comparison. The browser
aligns summary rows by their position in that comparison.

`.trellis/evaluations.json` holds approved observation IDs by change and local summary definitions.
A new summary over an existing question uses the reader's reduction without another evaluation.
The effective rubric combines the original with approved additions. Independent observations
remain evidence only. Repeat execution sends the original execution overrides over construction
bindings and explicit scoring when extended.

Studio checks the tip, project-wide children and eligible subjects on a fresh snapshot at admission.
An ordinary draft on the basis prevents extending it. First execution retains a pending request
until attached evidence arrives or the operator discards an unsuccessful attempt. Discard checks
the request identity and run, rechecks live ownership on interruption and refuses stale, active
or settled attempts. A later child prevents extension but still permits discard. Interrupted runs
are excluded from subjects. Unfinished runs with unknown ownership block extension.

Protection applies to operator and agent edits. Before approving ordinary changes, publications,
exploration and repeat execution, Studio compares reviewed inheritance with fresh evidence.
Stale or incomplete inheritance prevents submission. If first execution settles during editing,
saves remain possible and approval requires explicit inclusion of new criteria. An explicit split
can redefine criteria. Retry restores the submitted request.

## Studio conversation and pictures

The assistant-ui external store runtime presents a persisted branch thread. Session storage keeps
unsent text, attachment identities and drawer exclusions by project and branch. A send captures
the displayed basis and retains a snapshot until acknowledgement. Rejected content stays separate
from newer typing even across navigation.

After session setup, the service checks the agent draft's parent under the thread lock before
writing the message. That basis stays fixed through the reply. The operator message includes
the current draft. Tool edits advance the reply's snapshot. A concurrent save requires a fresh
`read_draft`. Undo keeps one copy preceding the latest reply's edits and checks the same draft
identity and revision. A successful Undo advances the revision.

The Studio agent has inspection and drafting tools only. Approval is always an operator action.
With no ID, `read_artifact` returns the reviewed capture for an import or publication.
The first page includes the actual publication diff. Ordinary edits replay the draft patch on its parent. Supplying a change ID reads
that recorded artifact unchanged. Studio appends agent edits in order and checks the complete JSON Patch
against the draft parent before saving. Loam and the adapter retain responsibility for workflow validity.
On the first artifact page, the optional Loam adapter inspector can summarize resource information and image bindings alongside the original workflow. Use the draft's build inputs and distinguish any render overrides. The agent can inspect a picture on demand, describe it to the builder or explicitly supply it as a named input. Selection alone never provides the builder with pixels.

The exact edit receipt compares the workflow before and after the batch. A saved operation can leave the workflow unchanged. Control changes and rendering remain separate.

The SDK accepts messages up to 8 MiB to accommodate encoded image results. Convert static WebP to PNG only for inference. Original attachments stay intact.

A choice between keeping and replacing a pending source closes tool admission. The thread saves the question and interrupts the reply. Already accepted edits settle before completion. Chat carries the question into the next request only if the branch, draft, parent and source still match. A changed target requires a fresh decision. Manual Stop and failures retain their own outcomes.

Switching a populated source requires the displaced kind in `replace_source`. The receipt reports the saved parent, construction input names, source, title, operation count and displaced work. Title ownership stays private to the branch. Withdrawals replay the remaining operations in order on the same parent without adding attachments. Complete JSON artifacts appear as a workflow value in tool responses. Partial or non-JSON reads use text pages.

Each reply uses current read-only adapter guidance and the restricted `comfyui` server.
Its `COMFY_OPT_RESOURCE_TOOLS` environment value selects a comma-separated subset of
`node_info`, `list_local_models`, `read_guide`, `search_templates` and `inspect_template`.
An absent marker selects the first two for older adapters. An empty selection or unavailable
equipment leaves only Studio tools. Permissions, activity labels and lookup guidance follow
the same selection, including on resume. Studio can draft known edits without discovery.
The builder receives the drafted instruction, so include confirmed choices and relevant references there.

Studio validates selected file
identifiers against known outputs and previews, recording compact provenance with the message.
Tools resolve image contents on demand. Repeat reads of unchanged images in one reply return a reminder without the bytes. Selected pictures have message-local labels such as `p1`. Chat checks each path, role and owning change and run or workspace against the open project. A preview and a published reference can share bytes while keeping their own provenance. Reading one leaves the draft untouched. On request, `read_draft` lists project media uploads by filename and stable upload label. `use_input` assigns an upload, attachment or selected picture to a free input name. For a capture, Studio uses the adapter's declared media bindings and retains the reviewed source and independent seed decisions. Assigning an existing input moves its file from an unused name. A file already serving another binding stays assigned to both. This does not select a workflow or change execution overrides. An occupied input changes only when `use_input` names the current file in `replaces`. A different or missing name is refused with the current file, so stale intent cannot overwrite a binding. The receipt's `files` compares each changed input's build file, render override and effective file before and after. It warns when an override still governs renders. The agent's draft view lists each input's build file, render override and effective file for a reviewed capture, and for an ordinary draft once any input has a file. The reviewed capture and override stay unchanged. Undo restores the whole prior draft. Attachment labels such as `a1` and recorded images
named `<change ID>/<image number>` resolve to project references for judged questions.

The gallery shows each workflow's samples in chronological execution order. Each additional
execution appends files to the same gallery, with its own provenance and measurements.
A workspace gallery follows its previews. Compare follows
the project's ordered selection across branches. Equal dimensions preserve transforms and
a size change restores Fit.

## Reviewing Studio sessions

Within a project's `.trellis/agent/`, look up a tab in `index/<session_id>.json`.
This records the thread ID, tab and parent split point beside the SDK data, separate from
`.trellis/threads/<thread_id>/turns.jsonl`, the operator-facing thread. A reused tab name
can have several sessions. Follow the session ID to `config/projects/*/<session_id>.jsonl`.
The index is written before contact with the SDK, so an attempt that never connected can lack a transcript.

The SDK appends resumed turns to the same transcript. Read record timestamps for elapsed intervals,
assistant `message.usage` for reported token and cache counts, and `message.content` blocks of type
`tool_use` and `tool_result` for tool calls and results. Missing usage is unknown.
The Studio sets SDK retention to 36,500 days.
Treat these local files as private project data. They can contain prompts, replies and tool contents.

## Live activity

Each open project has one Loam subscription through [Contract 3](../../loam/docs/contracts/loam-service.md).
The event loop combines that stream with Studio reply lifecycle, SDK request, tool and timing facts.
An opaque scope per opening links the project view to the feed without disclosing a path.
The browser opens one EventSource at `GET /api/activity` alongside its first state request.
The first snapshot and later updates bypass evidence projection. Closing a project closes its streams.
A browser leaving has no effect on commissioned work.

Named SSE messages carry JSON. A `snapshot` replaces items, health and recent history.
An `activity` replaces just items and health. An `event` adds one transition.
A Loam reconnect replaces only Loam data before Studio issues a fresh merged snapshot.
Loam loss preserves its last readings as stale while Studio continues. Browser disconnection
marks the entire view stale. Studio takes the history limit from Loam and passes it to the browser
in each snapshot. Both keep the newest events regardless of detail level. Gaps are possible after loss or eviction. The stream
has no durable cursor. A 128-message queue per reader and three-second send deadline bound
slow consumers. Heartbeats never enter history.

The panel groups children by producer and accepted root, independently of the tab showing
their evidence. The headline and card status favor active children, then waiting children.
Only a group whose children are all stopping appears as stopping. Stop targets an individual record on its existing card. The card uses the
same live data, retaining inspection as a fallback. Only reconnects, retained samples and
outcomes schedule extra evidence refreshes. Node readings update in place and elapsed time
uses the browser clock. Optimus reports retain their separate refresh and presentation.

## ComfyUI instances

`comfyui.py` owns the lifecycle in [T8](PRD.md). On open, Studio points the project settings at `<project>/comfy` and
a port between 8200 and 8699, then starts a detached keeper process. The keeper runs ComfyUI from the installation in
TRELLIS_COMFYUI_DIR. It stops ComfyUI and exits when no Studio holds `.trellis/studio.lock`, the ComfyUI queue is empty,
and neither Loam nor `clo` reports activity. An unclear answer counts as busy. `comfy/instance.lock` allows one keeper.

Studio recognizes the instance by its user, input and output directories in `/system_stats`. ComfyUI creates a database only
when its asset system is on, which is off by default. The path is passed explicitly, because ComfyUI would otherwise
move the installation's shared database into the first project.

`library.py` asks Loam for an editable copy of each ended change that has none yet, once ComfyUI is ready. Copies go to
`<workflows_dir>/Changes/<number>-<summary>-<id>.json`. Failed conversions are retried every five minutes.
Changes finished while Studio is closed appear at the next open. Conversion limitations are shown in Studio.
These inspection copies are never read back or overwritten.

## Reading and recovery

Each refresh uses one fresh Loam reader snapshot on a worker thread. Studio reads the
artifact itself on demand. Evidence includes correction history, observations and reported
usage. An unfinished record is marked interrupted only after live activity omits it and a fresh reader
confirms it is still unfinished. A pending branch then returns to its previous basis. Studio preserves
the original record without replay. A failed change can still have a usable artifact. Its card shows the failure in either case.

Before returning a conversation, Studio rechecks the selected branch after the last asynchronous
read. A stale projection is rejected and the next refresh can recover. Optimus reports refresh
independently. Each report is validated separately. An unreadable report leaves its last reading
marked stale and its siblings available. Pending identifiers come from live activity. Original
assessments remain separate from later reassessments.

Back up or move the whole project, including `comfy/` and `.trellis/`. Preserve original media paths and contents.
When a local tab or workspace index exists but cannot be read or validated, Studio blocks
replacement writes to the damaged file. Studio exposes recoverable workflows and warns that organization is unavailable. Close Studio, preserve a copy of the damaged index, then restore a known
good copy or repair its contents and reopen the project. Removing an index loses its metadata.
