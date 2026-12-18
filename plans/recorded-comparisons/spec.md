# Compare recorded experiments

[Approved story](../../docs/stories/recorded-comparisons/story.md) · [#292](https://github.com/Rakurai/trellis/pull/292) · `feature/recorded-comparisons/main` from `9726fc08ca8640a6934981c24cbbcc57518b4507`

An operator opening a current Optimus project or clone can follow the run in order and compare a selected experiment with the workflow that actually produced it. Keep external browsing passive, with no prior Studio state required. No optimization, Main writes, export or new execution controls.

## Acceptance

1. Show local and remote-tracking runs, recorded baselines, measured and abandoned experiments using the installed Optimus JSON commands. Preserve run and commit identity through restart, selection and branch advance. Show the recorded reason for abandonment when available. A partial run stays readable.
2. In a clone with A eligible, B measured but ineligible and C built from A, show B between A and C with measures and reasons, still selectable. C identifies A by full commit and shows the exact A → C change from the CLI. A B-only change must stay out of this comparison. Keep explicit comparison bases and the workflow edit summary available. An unknown parent stays unresolved.
3. Display both complete metric sets, including at least two metrics, finite zero and missing values. Distinguish measurement from eligibility, a warning from a constraint and missing narrative from missing edits. The operator can inspect every result.
4. Verify the selected execution after repair and retry. Use its recorded output location, output identity and digest even with competing attempts present. A missing file or clone without media keeps history, measures and comparison intact. Reads leave refs, index, files and artifacts unchanged.

## Boundaries and proof

Use the Optimus command contract reviewed at [e0ff3fb](https://github.com/Rakurai/optimus/commit/e0ff3fb28e553c76d4e63b3e221bf5575555ae8d). Remove duplicated Git interpretation where the producer supplies the facts. Git still supplies selected source blobs and explicitly requested comparisons. Keep the adapter’s existing evidence reader. No fallback to superseded formats.

Exercise the GUI offline against the installed CLI and compare with Git and the producer’s output. Repeat on the same imported project used for installed comfy-opt verification. Record any unavailable proof separately from passing substitute tests. No live services or model calls.

[Plan](plan.md) · Retain the plan beside the story in `docs/stories/recorded-comparisons/` at completion.
