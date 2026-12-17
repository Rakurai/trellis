# Optimus project browser and operator choice

## Agreement

The operator approved the [story](../../docs/stories/optimus-project/story.md) and [project direction](https://github.com/Rakurai/trellis/pull/233) on 2026-12-17 for publication and intake. The requirements below express that agreement. The story’s six acceptance cases apply in full. Implementation and slice publication are separate from intake.

Branch `feature/optimus-project/main` was created by intake from Trellis main `13188a47a9713b40321b5c0f29920a60864cfdb7` in a dedicated Codex worktree. Planning PR #233 is pending at intake. Reconcile its actual merge into the feature before delivery. Older project opening, evaluator refusal and qualification rules are behavior being changed. Retain the original stories as the record of their versions. Keep [plan.md](plan.md) here through slice delivery and archive it under `docs/stories/optimus-project/` at completion.

## Requirements

- **R1 · Open and recover (AC1, AC6).** Open an existing local Optimus target without adding a marker, importing, checking out, initializing an agent or requiring a prior approval record. Browsing leaves the source repository and its artifacts unchanged. Resolve previous Studio projects and links through their existing records without migration. Explain an invalid target without attempting to repair it.
- **R2 · Follow a run (AC1, AC2).** Represent each discovered run branch as a thread even with no conversation. Resolve a selection by project, run and immutable experiment commit. Distinguish recorded baselines, experiments, abandoned records and standalone evaluations. Never invent missing origins. A ref advance must not move the selection or the subject of a message. Resolve stable links after cache loss. If history is unavailable, identify the problem instead of selecting another run.
- **R3 · Inspect and compare (AC2, AC3).** Show each selected iteration’s available images, measures, check status, provenance and actual workflow edits. Derive the summary and underlying diff from the same identified revisions. State the comparison base, the measured parent when known or an explicit comparison selection. Include added, changed and removed inputs. Separate a missing baseline from an empty diff and identify noncomparable measures. An iteration number alone cannot identify an experiment.
- **R4 · Retain evidence (AC3, AC4).** Preserve producer output identities and missing slots across replicas. Resolve media only within the permitted artifact location and verify association with the selected record. Keep independently verifiable evidence when another artifact is missing. Isolate unsafe paths, mismatched identities and unsupported structure. Never infer artifact ownership from a similar filename. Treat evaluator interpretation separately from structural safety. Stub or absent judgment, a new evaluator label, a failed check and a low score cannot by themselves invalidate the image or interrupt a completed run. Apply this correction to the existing standalone reader too.
- **R5 · Respect the operator (AC4, AC5).** On the existing first Main acceptance path, show all available evidence and warnings, including unverified or failed checks. Accept an otherwise valid candidate when explicitly chosen. Preserve the recorded evidence without forced rescoring or threshold edits. Keep the current safety checks for an applicable workflow, reviewed base, atomicity, duplicate requests and working files. This does not enable publishing arbitrary external commits or change the optimizer’s search behavior.
- **R6 · Keep browsing passive (AC1–AC6).** No model, render, optimization, implicit acceptance or unrequested write to the browsed repository. Keep private inputs, paths, raw diagnostics and untrusted text outside agent projections. Resolve retained conversations only where recorded. Verify the old result, fork and revision routes alongside the new reader.

## Provider boundaries and verification

Use Git’s existing ref, ancestry, tree and diff operations and the available Optimus CLI and experiment records. Keep engine dependencies behind the existing process and file boundary. Use adapter evidence for image identities and measures. Studio supplies navigation, safe presentation, comparison and explicitly authorized commands. A duplicate history store or a new upstream API requires evidence that the existing providers cannot meet a concrete requirement.

Use real disposable repositories and application routes. Exercise branch selection, original and cleared-cache links, incomplete artifacts, selection during a ref advance, user-visible diffs, missing judgment, acceptance warnings and refusal of unsafe writes. Compare refs, index, working files and artifact contents before and after browsing. Use compiler and focused tests from the primer at each applicable revision. Keep browser runs with the independent reviewer and full checks on the feature PR.

See [evidence and remaining questions](notes.md). Tool access and provider limitations are findings to report. Do not loosen a behavioral expectation to make a test pass.

## Outside this feature

New optimization launches, applying changes from arbitrary external branches, integration execution, concurrent control, storage migration, score tuning and new producer contracts. Existing authority, launch safeguards and trust boundaries remain in force.
