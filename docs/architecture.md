# Trellis Studio architecture

FastAPI serves the local React workspace from web/dist and accepts only loopback requests.
Trellis holds one project lock and keeps tab state, threads, drafts, attachments and workspace metadata in .trellis.
Each tab follows a single parent path. References link to context outside that lineage.
The Studio agent has inspection and drafting tools only. Approval is always an operator action.

Loam owns [project evidence](../../loam/docs/contracts/loam-project-and-inspection.md),
[adapter operations](../../loam/docs/contracts/loam-adapter.md) and
[commissioned work](../../loam/docs/contracts/loam-service.md).
Read through its Python reader even offline. Use the service client for live operations.
[Optimus](../../optimus/docs/contracts/optimus-caller.md) provides optional exploration via clo.
The open project and tab are independent of Loam or Optimus activity. The browser polls /api/state.
An unavailable clo hides delegation. Search reports refresh asynchronously, including externally started work.
Closing Studio leaves accepted work running. Trellis applies a choice by opening its lineage.

## Local records

The last-project pointer lives in `$TRELLIS_HOME/.trellis/last-loam-project.json`. TRELLIS_HOME defaults to the home directory.
Per-project `.trellis/tabs.json` tracks tips, drafts, submitted changes awaiting evidence and conversation splits.
`.trellis/workspaces.json` tracks each workspace parent and editable rubric. A workspace is a saved workflow under
`<workflows_dir>/Trellis/<id>.json`. Open it from the native ComfyUI Workflows browser to save in place.
Trellis lists previews under `<output_dir>/Trellis/<id>/`. Removing a workspace only forgets its entry.
Loam retains a published preview as an unscored reference alongside the accepted change.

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
