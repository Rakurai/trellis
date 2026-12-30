# Trellis Studio architecture

FastAPI serves the local React workspace from web/dist and accepts only loopback requests.
Trellis holds one project lock and keeps tab state, threads, drafts, attachments and workspace metadata in .trellis.
Each tab follows a single parent path. References link to context outside that lineage.
The Studio agent has inspection and drafting tools only. Approval is always an operator action.
With no ID, `read_artifact` returns the reviewed capture for an import or publication.
The first page includes the actual publication diff. Ordinary edits replay the draft patch on its parent. Supplying a change ID reads
that recorded artifact unchanged. Studio appends agent edits in order and checks the complete JSON Patch
against the draft parent before saving. Loam and the adapter retain responsibility for workflow validity.
The SDK accepts messages up to 8 MiB to accommodate encoded image results. Original attachments stay intact.

Loam owns [project evidence](../../loam/docs/contracts/loam-project-and-inspection.md),
[adapter operations](../../loam/docs/contracts/loam-adapter.md) and
[commissioned work](../../loam/docs/contracts/loam-service.md).
Read through its Python reader even offline. Use the service client for live operations.
[Optimus](../../optimus/docs/contracts/optimus-caller.md) provides optional exploration via clo.
The open project and tab are independent of Loam or Optimus activity. The browser reads /api/state for evidence and independent integration refreshes.
With no clo on startup Studio omits delegation. Search reports refresh asynchronously, including external work.
Studio validates each report independently against [Contract 4](../../optimus/docs/contracts/optimus-caller.md).
It displays individual answers, scalar summaries and file citations. An unreadable report is named
and any retained reading is marked stale. Readable siblings stay available.
Closing Studio leaves accepted work running. Trellis applies a choice by opening its lineage.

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

Studio recognizes the instance by the user directory in `/system_stats`. ComfyUI creates a database only
when its asset system is on, which is off by default. The path is passed explicitly, because ComfyUI would otherwise
move the installation's shared database into the first project.

`library.py` asks Loam for an editable copy of each ended change that has none yet, once ComfyUI is ready. Copies go to
`<workflows_dir>/Changes/<number>-<summary>-<id>.json`. Failed conversions are retried every five minutes.
Changes finished while Studio is closed appear at the next open. Conversion limitations are shown in Studio.
A repeat sends the initial execution overrides. Loam combines them with construction inputs for rendering
and new copies. Studio shows the effective bindings for each run and highlights differences in comparison.

## Local records

The per-user list in `$TRELLIS_HOME/.trellis/recent-loam-projects.json` keeps the ten most recent project paths. Removing one clears its matching last-project pointer without touching project contents. The loopback `/api/directories` picker lists folders and identifies project roots.

Studio saves samples as `defaults.count` (falling back to `samples` when reading) and an optional per-request timeout as `defaults.trellis_request_seconds`. Send the timeout as `limits.seconds` on fresh changes and repeat execution. Leave machine limits and existing drafts alone, preserve other project keys through Loam update and restore the original request on Retry.

The last-project pointer lives in `$TRELLIS_HOME/.trellis/last-loam-project.json`. TRELLIS_HOME defaults to the home directory.
Per-project `.trellis/tabs.json` retains branch identity, name, archive, split and thread offsets, draft, accepted work and ordered entries. A change entry can retain prior attempts. A search entry keeps its starting basis and ordered try identities, adoption or dismissal and exact follow-up. Loam owns actual lineage. Optimus owns assessment and lesson detail. Back up and relocate the entire project including `.trellis`.

Preserve existing tabs and threads. On refresh reserve known assignments, reconcile reported try membership first, then place remaining work by graph. Extend only external tips along unambiguous paths. Split ambiguous siblings and protect operator branches, including their first children. Renaming, explicitly archiving or opening an editable copy claims its branch, so late reports link to its workflows without moving them. Sort ties by stable identity. Record assignment and any replacement on acceptance, independent of later evidence. Retain group placement when reports disappear. A linked try records factual membership without claiming a second placement. Resolve its location through the existing branch owner, reopening an archive when needed. A reused exploration reads the recorded mandate only. A new submission receives a new identity. Preserve partial reports, original lessons and chronological reassessments. Never guess unseen tries or infer intent from timestamps.

The browser uses the service’s selected branch and links directly to cards. It keeps unsent messages and attachments in session storage by project and branch. Saved draft settlement precedes switching, including archive. Branch selection and scrolling require no separate route history.
`.trellis/workspaces.json` tracks each workspace’s owning branch, fixed parent and editable rubric. A workspace is a saved workflow under
`<workflows_dir>/Trellis/<id>.json`. Open it from the native ComfyUI Workflows browser to save in place.
Trellis lists previews under `<output_dir>/Trellis/<id>/`. Removing an unused workspace only forgets its entry. Keep the active copy on its branch even after the branch advances. A review from an occupied or advanced branch opens a new branch through the original basis. Only one review may hold a workspace at once. Capture through Loam by exact file or preview path. Preserve the returned input bindings and use no stale execution overrides.
Loam retains a published preview as an unscored reference alongside the accepted change. Record retirement by workspace ID and publication ID in the same tabs.json write that records acceptance. Keep the editable copy and divergent previews accessible separately from the immutable publication. Continue editing by asking Loam for a new editable copy of the publication.

## Reviewing Studio sessions

Within a project's `.trellis/agent/`, look up a tab in `index/<session_id>.json`.
This records the thread ID, tab and parent split point beside the SDK data, separate from
`.trellis/threads/<thread_id>/turns.jsonl`, the operator-facing thread. A reused tab name
can have several sessions. Follow the session ID to `config/projects/*/<session_id>.jsonl`.
The index is written before contact with the SDK, so an attempt that never connected can lack a transcript.

The SDK appends resumed turns to the same transcript. Read record timestamps for elapsed intervals,
assistant `message.usage` for reported token and cache counts, and `message.content` blocks of type
`tool_use` and `tool_result` for tool calls and results. Missing usage is unknown.
The Studio sets SDK retention to 36,500 days. Thread retirement leaves the agent directory intact.
Treat these local files as private project data. They can contain prompts, replies and tool contents.

## Drafts and approval

Each draft has a stable UUID and increasing revision. Browser saves run in order.
Navigating away waits for pending saves. A failed save leaves the draft open. Closing a tab
requires clearing its draft and unsent chat, including attached files. Unsent chat stays in the
browser session per tab. When browsing another completed workflow, the toolbar opens a new
draft from that workflow. Chat continues to target the current tab until the switch.
Studio checks the saved identity and revision for both browser and agent edits.
Approval waits for outstanding saves, then sends the entire displayed draft.
The server compares the saved content and revision before commissioning work.
A refusal leaves the operator's edits in place. A superseded draft cannot be approved.
Integer seeds retain their decimal digits across capture, editing and submission.
The comparison treats 7.0 and 7 as equal. It distinguishes strings, numbers and Booleans.
The service receives the saved request, including exact seeds. Publication requires fresh
execution with the reviewed rubric, even when that rubric contains no questions.

A mutation acknowledges accepted work with its ID independently of the next refresh.
If a refresh fails, check project history before resubmitting. Studio never automatically
replays a submission. Stop addresses the project and job directly while a refresh is busy.
Publish a conversation only after validating its branch is still selected after the last asynchronous read. Reject a stale projection and let the next refresh recover.

TanStack Query manages server reads, cancellation and pending commands. Loopback requests
do not wait for internet connectivity. Commands have no automatic retries. The browser owns
save ordering, revision checks and association of a receipt with its project and operation.
An independent Stop does not wait for a draft save. The editor requests the parent workflow
only while showing it and keys the read by project and path.

The generated API uses openapi-fetch for state and actions. Studio keeps its exact-number JSON
codec because ordinary JSON parsing rounds large seeds. File uploads use native FormData
because the generated binary field is a string. The server checks the initiating project before
writing attachments. Native EventSource carries activity independently of the request cache.

The public request and response models in `api.py` generate `web/openapi.json` and
`web/src/api/schema.d.ts`. Run `make check-fast` to detect drift.

## Reading and recovery

Each refresh uses one fresh Loam reader snapshot on a worker thread. Studio reads the
artifact itself on demand. Evidence includes correction history, observations and reported
usage. An unfinished record is marked interrupted only after live activity omits it and a fresh reader
confirms it is still unfinished. A pending tab then returns to its previous basis. Studio preserves
the original record without replay. A failed change can still have a usable artifact. Its tab shows the failure in either case.
Explicit splits share conversation only through the selected basis. Adoption remains on the working branch.
Optimus refreshes independently. Dismissing a report leaves its criteria available for integration.
An Optimus failure marks the last available reports as stale.

When a local tab or workspace index exists but cannot be read or validated, Studio blocks
replacement writes to the damaged file. Expose recoverable workflows and warn that organization is unavailable. Close Studio, preserve a copy of the damaged index, then restore a known
good copy or repair its contents and reopen the project. Removing an index loses its metadata.

## Studio agent tools

Every operator message includes the current draft, even after a session resumes.
One reply owns a snapshot of the draft it last saw. A successful tool edit advances that
snapshot. If another writer changes the draft, the agent must call `read_draft` again.
The draft tools change only the source, appended context, sample count, one seed,
questions and their linked summaries, or references. They cannot submit work.
Switching a populated source requires the displaced kind in `replace_source`.
A successful write reports the saved source, title, operation count and displaced work.
Title ownership stays private to the branch. Withdrawals replay the remaining operations
in order on the same parent without adding new attachments. Withdrawing the last one
returns to an empty edit draft. Complete JSON artifacts appear as a workflow value
in tool responses. Partial or non-JSON reads use text pages.

The prompt includes seed policies and read-only adapter guidance. The `set_question` tool
uses Loam's catalog description, typed choices and question authoring function. For revisions
Studio restores effective parameters before applying edits and preserves compatible summaries.
Each editor reconstructs groups from the catalog and the draft's flat questions. The selected
outputs share the same effective parameters. Changing a parameter updates the group in place.
For comparison, the server uses Loam's question and summary matching across a single snapshot.
The browser aligns summary rows by their position in that comparison, never by local IDs.
The optional
ComfyUI server supplies node and model lookups. No editing equipment or skills are
included. The agent can name this message's attachments as `a1`, `a2` and so on, or
a recorded image as `<change ID>/<image number>`. Studio resolves those labels to
project file references for judged questions. Loam handles scoring and unavailable files.

## Pictures and conversation

Keep an ordered selection of up to four distinct output files in the open project. A workflow gallery spans runs in evidence order. A workspace gallery covers that workspace's previews. The viewer follows its gallery independently of selection. Compare uses selection order. Preserve transforms for equal dimensions and fit on a dimension change.

The branch conversation uses assistant-ui's external store runtime over the persisted thread. Retain unsent text, upload identities and drawer exclusions outside the runtime by project and branch. Capture each send before dispatch, including the displayed basis. After session setup, verify the parent of the agent draft under the thread lock before the first message write. Keep that parent fixed for the reply. Block another send until a refused message is resolved. Never concatenate independent requests or union their attachments. Resolve acknowledgements and rejected content against that originating draft, including after navigation. Send file identifiers only. The server validates against known outputs or previews and records compact provenance with the operator message. Tools resolve content on demand.

Keep a single before-image for the latest Studio draft edit response on each branch. Undo requires the same saved identity and revision. A newer operator edit takes precedence. Retain the description of the edit in the reply’s end record when Undo expires. Neither the conversation nor its tools can approve work.

## Editing and extending a workflow

Use the installed Loam adapter’s optional WorkflowEditor for verified scalar fields and fixed controls from the recorded submission. Exact edits produce ordinary JSON Patch. A lock prepares a draft, never an execution. Combine construction inputs with the selected run’s overrides. Retain provenance and the prior settings in the draft only. Never replace a modified draft. Preserve frozen controls and decimal seed digits.

Studio stores approved observation IDs by change in `.trellis/evaluations.json`. A new summary over an inherited question is a local reduction using the reader. Store its definition with those IDs. Never recommission a question just to summarize it. Resolve the effective rubric from the original plus those observations, excluding incidental evidence. Record a first execution request until attached evidence is available or the operator discards an unsuccessful request. Bind discard to the displayed request identity and run. Recheck ownership of interrupted runs and reject stale, active or settled requests. Discard only the pending request, independently of leaf eligibility. Omit interrupted runs from evaluation subjects. An unfinished run blocks additions unless a live ownership check and a subsequent reader snapshot confirm the interruption. Read a fresh Loam snapshot at admission. Check the branch tip and project-wide children and snapshot eligible subjects. A later child keeps its reviewed rubric. Never extend a parent or cascade an observation. Use explicit scoring for repeat runs with extensions.

Check protected inherited questions and summaries on both operator and agent edits and at approval. Before submitting ordinary continuations, manual publications, exploration mandates and repeat executions, compare the displayed effective rubric with a fresh reader snapshot. Refuse stale or incomplete inheritance. Preserve the explicit split and literal Retry exceptions. An ordinary open draft prevents extending its basis. If a first execution finishes while editing, allow saves and require explicit inclusion of new criteria before approval. A new branch may redefine them. A prepared candidate moves to the split branch with its existing capture so two drafts cannot own one handle. Retry keeps the submitted request. Use the same inheritance policy for workspace publication and exploration.
