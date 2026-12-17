# Slice plan for the Optimus project browser

17 December 2026 · [Story](../../docs/stories/optimus-project/story.md) · [Spec](spec.md) · [Project planning PR](https://github.com/Rakurai/trellis/pull/233)

Delivery authorized. The feature starts at `13188a4`. Design uses the approved story and spec at `712be20`. Reconcile the actual planning merge before integrating the feature into main.

1. **Open an external project and inspect an earlier experiment** · [#234](https://github.com/Rakurai/trellis/issues/234) merged in [#238](https://github.com/Rakurai/trellis/pull/238) at `fe3deff`. The operator can select a run and inspect an earlier commit, its outcome and one verified image or an explanation. Existing Studio projects still open. R1, R2, R4 and R6.
2. **Open existing standalone results across evaluator versions** · [#239](https://github.com/Rakurai/trellis/issues/239) merged in [#243](https://github.com/Rakurai/trellis/pull/243) at `b9e9930`. Saved result, retained stub, four-image scored pipeline and a constructed no-analyst variant reopened with matching media digests and evidence categories. The disposable attempts declared counts matching each report. No new launch or capacity change. R4 and R6.
3. **Show multiple outputs on run records** · Next. Carry the same per-output protection to external experiments. A missing or unsafe slot must not hide a verified neighbor. R4 and R6.
4. **Preserve selection while history advances** · Tentative. Starting with slice 1’s links, keep the earlier selection and message subject through an advancing ref, a restart and a cleared cache. Cover absent history, measured baseline and abandoned records. R1, R2 and R6.
5. **Compare actual workflow changes** · Tentative. Compare the selected revision with its measured parent or a chosen base. Show the summary, underlying diff, comparable metrics and missing context. R3.
6. **Make Main acceptance the operator’s decision** · Tentative. Show warnings and preserve evidence while eliminating the quality veto from the existing acceptance path. Prove stale-base, overwrite and retry protections and reopen the accepted revision. R5 and R6.

## Evidence still needed

The first slice resolved all four synthetic PNGs by commit and SHA-256 from two branches populated through the pinned producer libraries. Its source snapshot, including Git metadata, remained unchanged. UI tests and route tests cover the new flow separately. Existing browser tests cover project creation and references. Verify the interaction together in a browser and confirm real optimization render retention when a suitable target is available. Standalone replay cannot establish that association.

The standalone checks cover the [#96 producer](https://github.com/Rakurai/comfy-opt/pull/96). Verify any changed report shape before the adapter transition. [Review observations](https://github.com/Rakurai/trellis/issues/239#issuecomment-7796701298) to revisit include captions when no image was judged or retained, digest verification across a retention copy, and Main handling of a missing image. Historical records can lack a digest.
