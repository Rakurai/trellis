# Slice plan for the Optimus project browser

17 December 2026 · [Story](../../docs/stories/optimus-project/story.md) · [Spec](spec.md) · [Project planning PR](https://github.com/Rakurai/trellis/pull/233)

Delivery authorized. The feature starts at `13188a4`. Design uses the approved story and spec at `712be20`. Reconcile the actual planning merge before integrating the feature into main.

1. **Open an external project and inspect an earlier experiment** · [#234](https://github.com/Rakurai/trellis/issues/234) merged in [#238](https://github.com/Rakurai/trellis/pull/238) at `fe3deff`. The operator can select a run and inspect an earlier commit, its outcome and one verified image or an explanation. Existing Studio projects still open. R1, R2, R4 and R6.
2. **Open existing standalone results across evaluator versions** · [#239](https://github.com/Rakurai/trellis/issues/239) merged in [#243](https://github.com/Rakurai/trellis/pull/243) at `b9e9930`. Saved result, retained stub, four-image scored pipeline and a constructed no-analyst variant reopened with matching media digests and evidence categories. The disposable attempts declared counts matching each report. No new launch or capacity change. R4 and R6.
3. **Show multiple outputs on run records** · [#244](https://github.com/Rakurai/trellis/issues/244) merged in [#247](https://github.com/Rakurai/trellis/pull/247) at `a7f74ae`. Each slot remains visible with independently verified media or an explanation. A corrupt slot cannot hide a verified neighbor, including when their displayed identities collide. R4 and R6.
4. **Preserve selection while history advances** · [#248](https://github.com/Rakurai/trellis/issues/248) merged in [#251](https://github.com/Rakurai/trellis/pull/251) at `d7172a6`. An earlier selection, full message subject and images survived a branch advance and reload. A fresh viewer resolved the same commit and refused it after rewind. Both sidebar suffixes are visible. Eight baseline images matched, measured zeroes remained explicit, and older unmeasured starts stayed distinct despite files on disk. R1, R2 and R6.
5. **Compare actual workflow changes** · Next. Compare the selected revision with its measured parent or a chosen base. Show the summary, underlying diff, comparable metrics and missing context. R3.
6. **Make Main acceptance the operator’s decision** · Tentative. Show warnings and preserve evidence while eliminating the quality veto from the existing acceptance path. Prove stale-base, overwrite and retry protections and reopen the accepted revision. R5 and R6.

## Evidence still needed

Two recorded CLI histories, one using the installed version and one with a measured baseline, served all 32 expected per-replica digests without changing their sources. Scripted clients supplied images and judgment. The Chromium flow covered an earlier commit with six slots, including missing and corrupt media in the same record. The [live standalone baseline](https://github.com/Rakurai/trellis/pull/243#issuecomment-7806054364) exercised one unjudged output. Retention through a live optimization remains unproven.

The standalone reader retained judged and unjudged evidence with the newer adapter, including rescore provenance. Revisit [review observations](https://github.com/Rakurai/trellis/issues/239#issuecomment-7796701298) on captions, digest verification across a retention copy, and Main handling of missing images. Historical records can lack a digest.
