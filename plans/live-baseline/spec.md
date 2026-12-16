# Live baseline specification

Approved by the lead on 2026-12-15. This is the implementation agreement for the feature. `docs/stories/live-baseline/story.md` owns the outcome, behavior and acceptance criteria and is cited, not restated. `docs/model.md` owns the placeholder-evidence rule.

- Feature branch: `feature/live-baseline/main`, created from `main` at `be11445`.
- Worktree: `.claude/worktrees/feature-live-baseline`, created by this workflow.
- Plan: `plans/live-baseline/plan.md`. At feature completion it is archived to `docs/stories/live-baseline/`, then `plans/live-baseline/` is deleted.
- Source story: `docs/stories/live-baseline/story.md`, updated on this branch with the decisions below.

## Scope

Replace the adapter's provisional translation of the engine contract with the real one, add the real-render disclosure to the existing approval actions, and label placeholder evidence. The studio's approval, attempt, idempotent retry, recovery, qualification and result semantics are unchanged.

## Settled decisions

- **Authorization.** **Approve and go** and **Run again** are the authorization. Each confirmation states that the run makes one real render through comfy-opt and ComfyUI. Cancelling records nothing and starts nothing.
- **Placeholder evidence.** The engine marks it with `evaluator.kind == "stub"`. Per `docs/model.md`, its checks are unverified, so no verdict is reached, and its scores stay visible and labeled. Any other evaluator kind is an unrecognized shape and fails closed: the attempt ends with a plain explanation and can be run again.
- **Failure explanation.** A fixed plain-words explanation is chosen from the engine's numeric `failure.phase` and `failure.code`. The engine's `message` and `prose` are never read, shown or logged.
- **Attempt states.** No new state. A manifest with state `complete` is a complete attempt. A terminal `failed` status with no manifest is a complete attempt with no scored slot. A process that is gone with no manifest and no terminal status is interrupted. If implementation finds that this mapping needs a new attempt state, stop and report it.
- **Progress.** The engine reports none. While its process lives the adapter reports 0 of 1.
- **Detections and thresholds.** The engine emits no detections, so detection checks are unverified. comfy-opt has no thresholds, so Trellis keeps applying them to per-axis scores.
- **Out of scope.** Whether Main acceptance may accept placeholder-scored evidence belongs to that feature.

## Engine contract

Facts below come from the source-read shapes in `plans/live-baseline/engine-shapes/`. The first live run replaces them with recorded ones.

- **Per-attempt import target.** Each attempt owns `<project git dir>/trellis-studio/attempts/<attempt id>/target/`. It is a standalone Git repository that `comfy-opt import` creates, with one commit, separate from the project repository. It lives under the project's `.git` directory, outside the working tree, so the invariant that the attempt's engine files stay outside the working tree holds and the project's history never sees it. Trellis does not write to it after launch, and never commits to it.
- **Import.** Trellis runs `comfy-opt import <approved UI workflow file> <target>` with `COMFYUI_URL`. Import needs a live ComfyUI and refuses an existing target directory. A failed import leaves no attempt record, as a failed launch does today.
- **Target inputs.** After import Trellis overwrites the target's `goal.yaml` with `task_type: text_to_image`, one equal-weight axis per check that has a measure, the approval's seed as `pinned_inputs` on every seed input of the template, and `input_slots` for the declared slots. It writes `bindings.yaml` and copies the bound reference images under `input/`. It sets `platform_config.output_root` in the target's own `clo/manifest.json` to the attempt's run directory. These are edits to the attempt's private target, never to the project repository.
- **Run directory.** `<project git dir>/trellis-studio/attempts/<attempt id>/run/`, which is the engine's output root. The engine writes `evaluations/<run id>/status.json`, `manifest.json` and `outputs/replica-0/<node>-<index>/<file>` beneath it. The run id derives from the attempt id and satisfies the engine's rule of 1 to 64 characters from letters, digits, `.`, `_` and `-`, starting with a letter or digit.
- **Launch.** `clo evaluate -d <target> -o json` with `COMFY_OPT_RUN_ID` and `COMFYUI_URL`, detached in its own session with stdin, stdout and stderr discarded. The adapter identifies the process by pid and start time as it does today.
- **Reading.** The adapter reads `status.json` and `manifest.json` and ignores the process exit code and stderr, since a run that fails after the reachability probe exits 0 and a crash exit is unstructured. Engine statuses are `running`, `complete`, `failed`. Output statuses are `scored`, `render_failed`, `evaluator_failed_with_image`, `evaluator_failed_without_image` and `missing`, which map to the existing slot statuses.
- **Capacity.** The engine collects one slot per `SaveImage` node and offers no capacity report, so the adapter keeps its limit of one output. A manifest whose slots do not match the approved slots is an unrecognized shape.

## Constraints

- No render starts in a routine test. Real-render tests are smoke tests and run only when the operator authorizes them.
- Nothing in comfy-opt or Optimus changes. Needs go to the sibling ledger, which already records the engine gaps found here.
- Trusted content stays out: no run in this feature uses confidential content.

## Completion

The lead authorizes one live run at feature completion. It confirms acceptance criteria 1 and 2, and its real status, manifest, goal and bindings files replace the source-read fixtures. The completion report says whether `docs/architecture.md`'s baseline item and the roadmap ledger's statement that the experiment target is the project repository should change, for the lead to reconcile.
