# Open an iteration's workflow in ComfyUI: spike findings

## Question

PRD K6 and T19 require that the operator can open an iteration's editable workflow in ComfyUI without changing recorded work or the project's current workflow, even while a different workflow is current. How can Trellis do that, and what must the operator have in place?

## Result

Methods exist, and K6 and T19 stand as written. Observed behavior is marked O and inference I.

- **Chosen for the first feature: download, then open or drop.** Trellis offers the file at the iteration's `artifact` path for download, and the operator opens or drops it into ComfyUI. O: dropping an API-format file onto the ComfyUI page opens it in a new tab and leaves the current tab open and unmodified. It needs no ComfyUI address in Trellis and writes nothing.
- **Investigated alternative: a server-side copy into ComfyUI's library.** Trellis's server posts a copy to ComfyUI's user-data store and the operator opens it from the Workflows sidebar. O: it works and leaves the current tab alone. It needs a configured ComfyUI address and leaves a copy behind, so it is not part of the first feature.
- **Not available.** No URL parameter loads an arbitrary file, no ComfyUI push or remote-open interface was found, and a browser page served by Trellis cannot call ComfyUI because ComfyUI rejects cross-origin requests.

## Evidence

### Format and loading

- O: the artifact is an API-format workflow, with no node positions (comfy-opt's PRD W1 and its workflow parser, which accepts only API format). Optimus supplies its absolute path in `artifact`, including on unsuccessful cards (caller contract, Iteration).
- O: with ComfyUI 0.47.0 and frontend 1.61.13, an API-format file dropped onto the page opened as a new tab with an automatic layout. The same content opened from the Workflows sidebar's store, with the same result.
- I: widgets depend on node definitions from the running ComfyUI, so a node pack the operator lacks shows as missing nodes. The graph opens, and its execution is not reproduced (see below).

### Server-side copy into the library

- O: `POST /userdata/workflows%2F<name>.json?overwrite=false` stored the file byte for byte, answered 409 for an existing name and refused path traversal. The frontend lists a new file only after a sidebar refresh.
- O: the request carries no `Origin` header, so ComfyUI accepts it.

### Other candidates

- O: `?template=` loads only templates that custom-node packs list in `example_workflows`, and `?workflowId=` is a stub in this build. Both were read from the frontend bundle and not run.
- O: none of the ComfyUI MCP tools available to the spike opens a workflow in the live panel, and `save_workflow` overwrites by name. The panel tools were not available and are unverified. I: they are agent tools and not an interface Trellis can depend on.

### Recorded file and the operator's open workflow

- I: both methods only read `artifact`, never write it and never call Optimus, so recorded work and the current workflow are unchanged. Edits in ComfyUI affect only the copy the operator saves.
- O: both methods added a tab and left the operator's existing tab unmodified.

### Cross-origin limit

- O: ComfyUI answers 403 to a request whose `Origin` has a different port from its own, and 200 to the same request with a matching `Origin`. I: any browser-side write from the Trellis page is therefore rejected, so a write must come from Trellis's server.

## What opening does not promise

Opening the editable graph shows the workflow's nodes and links. It does not reproduce execution-specific settings, such as a run's seeds, realized sample settings or uploaded file names, and it does not resolve every external dependency, such as missing node packs or models.

## Unknowns

- A representative artifact with custom nodes or a large graph was not opened. The feature's acceptance work should include a real browser check with one. No render is needed.
- The click-through in the Workflows sidebar was run through the frontend's own functions and not by hand.
- The server-side copy needs a decision on the ComfyUI address (a non-default port, remote host or authentication) and on removing copies.
