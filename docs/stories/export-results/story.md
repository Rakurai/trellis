# Download outputs and open a workflow in ComfyUI

## Outcome

From a selected result, the operator downloads an individual output and exports or opens the result's workflow in ComfyUI, independently of Main. Neither action changes the project, advances Main or starts a render.

## Behavior

- Each present output on a result has a download control that serves the retained image. A missing or unavailable output shows as unavailable and offers no download.
- The workflow export should represent the selected revision in ComfyUI format, including structural edits. Verify its graph and bindings against the source.
- The operator can open that workflow in their local ComfyUI. If ComfyUI is unreachable, the operator is told and the file download still works.
- A Main revision offers the same actions for its accepted workflow and outputs.
- An original image keeps its bytes and embedded metadata. Generated download headers and filenames use the result identity without host paths or engine diagnostics.

## Acceptance criteria

1. Downloading a retained Studio image works after the engine's working files are gone. For an external image verify identity against the selected execution while its media is available.
2. A missing file or absent or mismatched digest makes that image unavailable. The run, other images and operator choices remain available.
3. Compare the exported workflow against the chosen result and Main revision separately, including a choice that differs from the highest score.
4. If ComfyUI is unreachable, explain why opening failed and keep the file download available.
5. Neither action starts a render or changes the project, Main or any attempt.
6. Downloaded images retain their original bytes, including metadata. Generated filenames, headers and diagnostics contain no host paths or engine messages.

## Scope boundaries

- Excludes a persistent collection of selected images, which is a separate open decision.
- Excludes exporting an evaluation or an evidence bundle.

## Open questions

Intake settles how "open in ComfyUI" works with the operator's local ComfyUI, for example by handing over the file or by loading it through its interface.
