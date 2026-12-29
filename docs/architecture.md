# Trellis Studio architecture

React, TypeScript, Vite, Material UI, React Router and TanStack Query implement the workspace in web/.
FastAPI serves web/dist and the Studio API on loopback. Loopback checks apply to the client, Host and Origin.
Pydantic describes Studio responses. Generate the OpenAPI document and browser types when the API changes.

Optimus owns projects, history, branches, accepted work and outputs. Trellis invokes clo using the caller contract.
The backend follows the watch path and sends refresh notices over server-sent events.
The browser rereads visible state and presents cards in the order Optimus gives them.
Workflow downloads and images come from the paths Optimus names.

Trellis stores conversations, unsent drafts, attachments and Studio agent sessions in the project's .trellis folder.
An operating system lock limits a project to one open Studio. The last-project preference belongs to the local user.
The Claude Agent SDK provides the Studio conversation with Trellis inspection and draft tools.
Only an operator can submit a project operation. Running work outlives the Studio.

## Reviewing Studio sessions

Within a project's `.trellis/agent/`, look up a branch in `index/<session_id>.json`.
This records the thread ID, branch and parent split point beside the SDK data, separate from
`.trellis/threads/<thread_id>/turns.jsonl`, the operator-facing thread. A reused branch name
can have several sessions. Follow the session ID to `config/projects/*/<session_id>.jsonl`.
The index is written before contact with the SDK, so an attempt that never connected can lack a transcript.

The SDK appends resumed turns to the same transcript. Read record timestamps for elapsed intervals,
assistant `message.usage` for reported token and cache counts, and `message.content` blocks of type
`tool_use` and `tool_result` for tool calls and results. Missing usage is unknown.
The Studio sets SDK retention to 36,500 days. Thread retirement leaves the agent directory intact.
Treat these local files as private project data. They can contain prompts, replies and tool contents.

## Branches, search and discard

An integration is an exploration on a receiving branch with a source iteration. A reference is separate.
Trellis uses the single merged rubric supplied by the integration form. Absolute and relative targets
and their baseline, assessments and stop reasons are recorded by Optimus. The Studio displays them as given.

On branch removal Trellis retires the thread, clears the draft and forgets the unsent conversation text.
It keeps a retired parent while a descendant needs the shared conversation prefix. Attachments are
project-wide and remain available at their original paths. Reusing a name after an observed removal
creates a new conversation. If another client removes and recreates the same name between two Studio
observations, for example while Studio is closed, the caller contract cannot distinguish those branches.
