# Live baseline slice plan

> Historical record of a completed feature. Process choices it mentions (validation tiers, merge authority, worker routing, test editing) are superseded by `docs/agents/workflow.md` and poc-workflow `a905f7d` (2026-12-16). Do not treat them as current rules.

Working plan under `spec.md`. Later slices are tentative until the earlier one merges into `feature/live-baseline/main`.

## Slices

1. **Engine boundary** (merged: issue #161, PR #175; independent review found and the slice fixed one defect, goal axes lacked the `description` comfy-opt's loader requires). The approved baseline runs through the engine's real contract against a test substitute that emits the real shapes. It covers the per-attempt target (import, goal, bindings, output root), the launch, reading status and manifest, the mapping onto attempt states, the evaluator-kind check, the failure explanations by phase and code, and the source-read fixtures. After it the operator sees a result from the substitute, and a failed or unrecognized run explains itself.
2. **Operator-facing behavior** (merged: issue #176, PR #196; independent review supported it with no blocking findings). The real-render disclosure on **Approve and go** and **Run again**, the placeholder label on scores and qualification, and the withheld verdict. Requires slice 1's evaluator kind.
3. **Live confirmation** (pending the lead's authorization at the time of the feature PR). One real run the lead authorizes. It confirms criteria 1 and 2 and records the real fixtures. It is not a slice issue.

## Granularity trial

The primer's trial applies to this feature: slice design may assign one worker to a linear chain of dependent tasks. Record agent count and wall-clock time per slice in the feature PR.

## Deferred

- Whether Main acceptance may accept placeholder-scored evidence: Main acceptance feature.
- Cleanup of `IntegrationThread.subscribers` and `src/trellis_studio/examples/baseline/`: the lead's separate decision.

## Carried to completion

- The fixtures are source-read. The live run confirms the real shapes, that comfy-opt reads the JSON-written `goal.yaml` and `bindings.yaml`, and whether a manifest can follow a `failed` status after a delay (the adapter treats a terminal `failed` status with no manifest as ended without output).
- `docs/model.md` says an interrupted attempt keeps the outputs the engine finished, and the Interrupted page copy says the same. The real engine's status reports no outputs, so an interrupted attempt keeps none. The lead reconciles this and `docs/architecture.md`'s baseline item.
- The manifest's output node id is not compared to the approved node (acceptable at one output).
- Slice 1 stored no evaluator kind. Slice 2 persists it as `result.evaluator_kind`; results retained earlier have none, are shown as unrecorded and are still judged (the lead decides whether they should read as "No verdict").
- The adapter finalizes an attempt when `status.json` is terminal `failed` and no manifest exists, even while the engine process lives. comfy-opt sets `failed` on a fault and then writes the manifest, so a poll between the two would finish the attempt without the manifest's retained images or failure explanation. Left as the approved spec has it. The live run should confirm the window, and a fix would wait for the process to exit when no manifest exists.
- `Finished.evaluator_kind` defaults to the placeholder kind, safe only while `stub` is the sole recognized kind.

## Granularity trial record

Slice 1: four agents (designer, one worker for the three-task chain, two reviewers); about 12 minutes of design, 20 of implementation and 3 of review. Slice 2: three agents (designer, one worker for the four-task chain, one reviewer); about 11 minutes of design, 5 of implementation and 1 of review. Both slices merged with no rework beyond the one defect the slice 1 review found.
