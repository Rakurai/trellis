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
| `TRELLIS_AGENT_MAX_TURNS` | Positive integer capping each reply. Defaults to 32. |
| `TRELLIS_AGENT_THINKING` | SDK JSON object such as `{"type":"disabled"}`. Unset by default. |
| `TRELLIS_AGENT_EFFORT` | SDK effort name such as `medium`. Unset by default. |
| `TRELLIS_PROJECT_ROOT` | Suggested parent for new projects. Defaults to `<TRELLIS_HOME>/Trellis`. |
| `TRELLIS_WORKFLOW_DIR` | Server folder for browsing saved JSON workflows. Defaults to `user/default/workflows` under `TRELLIS_COMFYUI_DIR` when available. Read access suffices. |
| `TRELLIS_HOME` | Home for the recent and last-project lists. Defaults to your home directory. |

The model server decides whether the model, thinking and effort settings take effect.

## Start from a saved workflow

Choose **New project → From workflow**. Use **Browse workflows** to pick a JSON file on the server,
type a server path, or upload a file from your browser. Edit the suggested name and check the destination.
An existing project offers the same choices under **Import workflow**.

Trellis keeps an independent copy in the project. Assign project files to media inputs, even if a filename
matches. If the renderer is still starting, choose **Refresh review** when ready. Approving an import
records the workflow without running it. No agent is required.

Absent projects disappear from Recents until accessible again. For privacy, media responses request
no browser storage. ComfyUI can separately retain unsaved workflows in the browser. To avoid that,
save edits explicitly and disable workflow persistence in the managed ComfyUI settings if available.

## Using Studio

1. Reopen a recent project, open a local folder or name a new project. Check its proposed folder
   before creating it. Studio starts that project's ComfyUI. Only one Studio can hold a given project.
2. Describe a workflow and choose **Start draft**, ask in Chat or import a workflow. Check the draft's
   title, instruction or exact edits. Adjust files, samples, seeds and evaluation as needed.
   **Review details** shows the branch, basis and exact request. Check the render source for each input.
   An override replaces the build file for execution only. Clear the override to use the build file again.
   One sample can produce several files. An instruction may change the outputs declared by its basis.
   Approval submits the saved request.
3. Each branch reads from oldest to newest. Use the sidebar to find a change and **New change** to
   continue the branch. Open a card's menu and choose **Branch from here** to work independently.
4. Click a card to inspect its evidence. **Generate more samples** adds to the same gallery and keeps
   earlier pictures. Select up to four pictures across branches for comparison.
5. **Edit in ComfyUI** opens an editable workflow. Edit and render there, then review and publish it.
   The reviewed capture is what runs.
6. The project menu offers **Explore** when Optimus is available. Review scope, budget and criteria,
   then approve. Adopt a try or dismiss the search to continue the branch.

The Studio agent can inspect and draft but never submits. Check the branch, basis and next message before
sending. Tray numbers identify the selected files included in that message. Removing one from Chat leaves
it selected. **Clear tray** removes live selection references while keeping direct attachments, restored
messages and workflow bindings. The number selected is independent of the sample count.
If a send fails, recover that message separately from newer typing. Check the conversation before
resending anything unconfirmed.

A builder instruction and exact edits need separate changes. To keep pending exact edits
and also delegate work, approve the edits first and give the builder its instruction in the next
change. To switch within this draft, tell Studio explicitly what to replace.
You can ask Studio to withdraw one exact edit if the others still apply.
After the last withdrawal, add an instruction or edit before approving. Studio preserves a title
you enter yourself.

Use **Retry** to revise a failed construction request and its overrides against the original parent.
The failed attempt remains in place until a replacement is accepted. **Fix this** starts from a retained,
eligible workflow. Describe the correction in the new instruction. If only execution failed, render
the existing workflow.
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
