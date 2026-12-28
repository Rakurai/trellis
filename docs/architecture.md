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
