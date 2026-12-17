# Slice plan for the Optimus project browser

17 December 2026 · [Story](../../docs/stories/optimus-project/story.md) · [Spec](spec.md) · [Project planning PR](https://github.com/Rakurai/trellis/pull/233)

Delivery authorized. The feature starts at `13188a4`. Design uses the approved story and spec at `712be20`. Reconcile the actual planning merge before integrating the feature into main.

1. **Open an external project and inspect an earlier experiment** · [#234](https://github.com/Rakurai/trellis/issues/234) in design on `feature/optimus-project/slice-234`. From the project chooser, open a disposable target without a Studio marker, select either of two run threads and inspect a known earlier experiment. Display the source commit, outcome and one attributable image or an explicit unavailable state. Verify an overlapping experiment number, no source writes, no live services and previous Studio project opening. This tests the highest-risk link from branch to artifact first. Record any missing producer evidence. R1, R2, R4 and R6.
2. **Preserve selection while history advances** · Tentative. Starting with slice 1’s links, keep the earlier selection and message subject through an advancing ref, a restart and a cleared cache. Cover absent history, measured baseline and abandoned records. R1, R2 and R6.
3. **Compare actual workflow changes** · Tentative. Compare the selected revision with its measured parent or a chosen base. Show the summary, underlying diff, comparable metrics and missing context. R3.
4. **Show all safe evidence independently of evaluator support** · Tentative. Extend the reader to multiple replicas and partial output. Replay old and new standalone manifests through the existing Studio result route too. Exercise isolation and legacy fork and result links. R4 and R6. This is the compatibility evidence for the adapter transition.
5. **Make Main acceptance the operator’s decision** · Tentative. Show warnings and preserve evidence while eliminating the quality veto from the existing acceptance path. Prove stale-base, overwrite and retry protections and reopen the accepted revision. R5 and R6.

## Revisit after the first slice

Use the actual record and artifact findings to adjust the rest of the route. Prioritize the standalone reader correction sooner if its independent verification would unblock an adapter release. An offline scripted adapter can prove the Git path. A separately replayed standalone image cannot prove the real optimization artifact association. Record that limitation explicitly until verified.
