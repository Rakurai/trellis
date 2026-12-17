# Download a retained Studio image

## Outcome

An operator can save one retained output directly from a Studio attempt result, including after reopening the project. Acceptance into Main and a score are unnecessary.

## Acceptance

- R1. Offer an accessible, clearly associated download for each safe retained image in the selected Studio attempt. Save the exact retained PNG bytes under a safe filename. Reopening or removing engine working files must not change the download. A failed evaluation may have a usable image.
- R2. A missing, unavailable or unsafe output offers no download. Reject malformed, uncertain or sensitive metadata and invalid, changed or mismatched files, including when accessed directly or changed after display. Never expose trusted values, host paths or private engine text in downloads, filenames, errors or logs. Do not strip metadata and silently return different bytes. Other safe slots remain usable.
- R3. Downloading requires an explicit operator action. It never starts execution, calls the agent, adds an attempt, changes selection or writes project data. Preserve existing viewing behavior. External Optimus records, workflow export, opening ComfyUI, collections and new Main or fork controls are outside this increment.
