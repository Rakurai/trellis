# Trellis Studio

Local workflow editing, rendering and comparison through Loam. Optimus is optional for delegated exploration.
Requirements are in the [PRD](docs/PRD.md) and design notes in the [architecture](docs/architecture.md).

## Set up

Use the shared editable environment when available. For standalone development, check out
[Loam](../loam/README.md) beside Trellis. Install uv, Python 3.12 or 3.13, a current Node.js and npm.
From the Trellis root run

```sh
make setup
make check-fast
npm --prefix web run build
.venv/bin/trellis-studio --port 8765
```

Use the virtual environment directly after setup. A later `uv sync` can remove additional editable installs.
For live work start the Loam service with [comfy-opt](../comfy-opt/README.md) installed and configure
ComfyUI below. Install the adapter in Studio’s environment too for verified scalar fields and sample locks.

Open `http://127.0.0.1:8765` in a current Chromium with JSON reviver source and `JSON.rawJSON` support
for exact 64-bit seeds. Studio accepts only loopback requests. Pass a project directory as a positional
argument to open it instead of the last project.

## Configuration

Set these in the process environment. Keep credentials outside project directories.

| Variable | Purpose |
| --- | --- |
| `TRELLIS_COMFYUI_DIR` | ComfyUI installation containing `main.py` and `.venv/bin/python`. Each project runs its own instance from it. Required for managed startup. |
| `LOAM_URL` | Loam service address, defaults to `http://127.0.0.1:8771`. |
| `TRELLIS_CLO` | Optimus executable, `clo` by default. Without it Studio omits new exploration. |
| `ANTHROPIC_API_KEY` | Required for Studio replies. Without it the agent is unavailable. |
| `ANTHROPIC_BASE_URL` | Model endpoint, inherited by the SDK. |
| `TRELLIS_AGENT_MODEL` | Studio model. |
| `TRELLIS_AGENT_MAX_TURNS` | Positive integer capping each reply. Unset uses the SDK default. |
| `TRELLIS_AGENT_THINKING` | SDK JSON object such as `{"type":"disabled"}`. Unset by default. |
| `TRELLIS_AGENT_EFFORT` | SDK effort name such as `medium`. Unset by default. |
| `TRELLIS_HOME` | Home for the recent and last-project lists. Defaults to your home directory. |

The model server decides whether the model, thinking and effort settings take effect.

## Using Studio

1. Open a project from recents, a local directory or a path, or create an empty one. Studio starts that
   project's ComfyUI and shows when it is starting, ready or stopped. Only one Studio can hold a given project.
2. Start from Import workflow or Describe a workflow. Each sidebar entry is a branch. New change continues it and
   New branch splits at the current tip.
3. **For a single change**, state an instruction or exact edit, adjust rubric, inputs and sampling, then approve.
   Only approval starts work, and it submits exactly the visible request.
4. **Edit in ComfyUI** opens an editable workflow on this branch. Edit and render there, then
   review and publish it. The reviewed capture is what runs.
5. **For exploration** with Optimus, review scope, budget and criteria, then approve. Adopt a try or
   dismiss the search to continue the branch.
6. Compare results on the cards or select up to four pictures to compare side by side.

The Studio agent can inspect and draft but never submits. Check the branch and basis before sending.
If a send fails, recover that message separately from newer typing. Check the conversation before
resending anything unconfirmed.

A builder instruction and exact edits need separate changes. To keep pending exact edits
and also delegate work, approve the edits first and give the builder its instruction in the next
change. To switch within this draft, tell Studio explicitly what to replace.
You can ask Studio to withdraw one exact edit if the others still apply.
After the last withdrawal, add an instruction or edit before approving. Studio preserves a title
you enter yourself.

Use **Retry** to revise a failed construction request against its original parent. To build on a usable
failed artifact instead, choose **Fix this**. If only execution failed, render the existing workflow.
For an unsuccessful first render with added evaluations, retry the request or explicitly discard it to
return to ordinary rendering. Discard leaves earlier evidence intact.

Expand the bottom activity bar to follow Studio replies and all Loam work for the project, including work
started elsewhere. Choose Summary for major transitions, scroll back to pause following, then choose Jump to
live. Select an operation to focus history, or View card to inspect evidence and use Stop. Stale readings show
the last known state, so check the connection and saved records before retrying. Recent history is held only
in memory. Closing Studio leaves accepted work running.

## Recovery

Branch records, saved drafts, threads and workspace records live in the project's `.trellis` directory. Back up or move the
whole project including it. Unsent messages stay in the browser session. If an index is unreadable Studio keeps the workflows available, blocks writes to the
damaged file and warns. See [Reading and recovery](docs/architecture.md#reading-and-recovery).

## Changing the API

After changing the Studio API, run `npm --prefix web run openapi` then `npm --prefix web run generate:api`.
Commit both generated files. `make check-fast` checks drift.
