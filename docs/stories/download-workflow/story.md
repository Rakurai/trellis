# Download an iteration's workflow

**Outcome.** An operator can take the editable workflow of any iteration out of its card as a file, open it in ComfyUI or drop it on ComfyUI's page, and edit it there without changing recorded work or the project's current workflow.

**Source.** `plans/roadmap.html` item `s-download`; PRD K6, T19; `spike-results/open-workflow-in-comfyui/findings.md`. Decisions from the lead's planning session on 2026-12-28.

## Behavior

- A card whose iteration has an `artifact` offers a control labelled as a download, whatever the card's state, because Optimus supplies `artifact` on unsuccessful cards too. A card with no `artifact` offers nothing.
- The file is the one at `artifact`, byte for byte as Optimus wrote it. Trellis only reads it, writes nothing, asks Optimus nothing more and needs no ComfyUI address.
- The downloaded file's name identifies the iteration, taken from the branch and iteration in the card's own document, with anything unsafe in a file name removed (branch names can contain slashes). The exact pattern is settled in slice design. Trellis adds no lookup of project state.
- A hint beside the control says only how to open the file: open it in ComfyUI or drop it on its page. It does not imply the graph reproduces the run. The control's title text carries the caveat below if it fits.
- If the file is missing, cannot be read, or `artifact` names a directory, the reason shows beside the control, using the existing `output_not_found` and `output_unreadable` kinds. The rest of the card stays visible and the card never reads as if the workflow were absent. Trellis does not archive a directory.
- The existing `Workflow: <path>` line stays.
- Caveat: opening the graph shows its nodes and links. It does not reproduce a run's execution settings, such as seeds and realized sample settings, or resolve every external dependency, such as missing node packs or models.

## Acceptance criteria

1. A card with an `artifact` shows the download control in every card state, and a card without one shows none.
2. The downloaded content equals the file at `artifact` byte for byte, and its name identifies the iteration without characters unsafe in a file name.
3. A missing file, an unreadable file and an `artifact` that names a directory each show their reason beside the control, with the rest of the card unchanged.
4. The hint says only how to open the file, and the caveat appears in the story and acceptance, and in the control's title text if it fits.
5. Nothing is written to the project, to Optimus or to ComfyUI, and no ComfyUI address is configured.
6. Browser check, run by the independent reviewer and not an automatic test, with a representative workflow, ideally one with custom nodes or a large graph: the file downloads unchanged, opens in a new tab in ComfyUI and leaves the operator's current workflow there alone. It uses a throwaway ComfyUI instance, or confirms it writes nothing to the live one, which needs the engineer's authorization. No render.

## Out of scope

Writing a copy into ComfyUI's library, a ComfyUI address, copy management, zipping a directory, a render, and project creation and history (`s-project`).
