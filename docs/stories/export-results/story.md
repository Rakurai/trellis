# Download outputs and open a workflow in ComfyUI

## Outcome

From any recorded result, the operator downloads an individual output and exports or opens the result's workflow in ComfyUI, independently of Main. Neither action changes the project, advances Main or starts a render.

## Behavior

- Each present output on a result has a download control that serves the retained image. A missing or unavailable output shows as unavailable and offers no download.
- The result offers its exact workflow, the one that ran, as a downloadable UI-format file. The workflow is byte for byte the approved version's workflow.
- The operator can open that workflow in their local ComfyUI. If ComfyUI is unreachable, the operator is told and the file download still works.
- A Main revision offers the same actions for its accepted workflow and outputs.
- A downloaded output or exported workflow is the stored original file, with its bytes and embedded metadata preserved. Any filename, header or diagnostic that Studio generates for the download contains no host path or engine message text.
- Neither action submits a render, changes the project, or records a new attempt.

## Acceptance criteria

1. Downloading a present output returns the retained image, unchanged after the engine's working files are gone.
2. A missing output offers no download and is shown as unavailable.
3. The exported workflow is byte for byte the approved version's workflow, for a result and for a Main revision.
4. When ComfyUI is unreachable, open-in-ComfyUI says so and the file download still works.
5. Neither action starts a render or changes the project, Main or any attempt.
6. A downloaded output or exported workflow matches the stored original byte for byte, including embedded metadata. The filename, headers, error messages and logs Studio generates contain no host path or engine message text.

## Scope boundaries

- Excludes a persistent collection of selected images, which is a separate open decision.
- Excludes exporting an evaluation or an evidence bundle.

## Open questions

Intake settles how "open in ComfyUI" works with the operator's local ComfyUI, for example by handing over the file or by loading it through its interface.
