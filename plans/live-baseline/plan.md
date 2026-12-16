# Live baseline slice plan

Working plan under `spec.md`. Later slices are tentative until the earlier one merges into `feature/live-baseline/main`.

## Slices

1. **Engine boundary** (next). The approved baseline runs through the engine's real contract against a test substitute that emits the real shapes. It covers the per-attempt target (import, goal, bindings, output root), the launch, reading status and manifest, the mapping onto attempt states, the evaluator-kind check, the failure explanations by phase and code, and the source-read fixtures. After it the operator sees a result from the substitute, and a failed or unrecognized run explains itself.
2. **Operator-facing behavior** (tentative). The real-render disclosure on **Approve and go** and **Run again**, the placeholder label on scores and qualification, and the withheld verdict. Requires slice 1's evaluator kind.
3. **Live confirmation** (at feature completion). One real run the lead authorizes. It confirms criteria 1 and 2 and records the real fixtures. It is not a slice issue.

## Granularity trial

The primer's trial applies to this feature: slice design may assign one worker to a linear chain of dependent tasks. Record agent count and wall-clock time per slice in the feature PR.

## Deferred

- Whether Main acceptance may accept placeholder-scored evidence: Main acceptance feature.
- Cleanup of `IntegrationThread.subscribers` and `src/trellis_studio/examples/baseline/`: the lead's separate decision.
