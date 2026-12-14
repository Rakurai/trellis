# Baseline execution: feature specification

Status: draft for lead approval. Nothing here is committed or published until approved.

## Source and context

- Story: `docs/stories/baseline-execution/story.md` owns the outcome, behavior and acceptance criteria. This specification adds implementation agreements and does not restate it.
- Feature branch: `feature/baseline-execution/main`, created from `main` at `ad32a76`.
- Slice plan: `plans/baseline-execution/plan.html`, with assets in `plans/baseline-execution/roadmap-assets/`. At feature completion it is archived to `docs/stories/baseline-execution/` and this directory is removed.
- Depends on the merged project shell, and on the proposal feature's implementation of the run config contract that `docs/model.md` documents (types, completeness rule, one committed example). The model document owns the contract's meaning, and the proposal feature owns its types.

## Agreements

- **Dependency order.** Every slice is planned against `docs/model.md`. Slices that depend on the contract are published blocked by the proposal feature's contract slice, and delivery starts only after that slice has merged. This feature consumes the contract and defines no second proposal format, and builds no interim substitute for it. A field the model document does not state is raised with the lead and not invented.
- **Approve and Run again.** Approving the same proposal version returns the original attempt, including after a failure or a restart. Run again is a separate explicit operator action. It is allowed only when the previous attempt is terminal and failed or interrupted, and it records a new attempt for the same version. Only Approve and Run again start a render.
- **Interrupted attempts.** Trellis launches the engine as a detached process and records its process identity with the attempt. If the status file is not terminal and that process is gone, the attempt is interrupted. It keeps the outputs the engine finished, reconciled from the manifest. Trellis never relaunches an attempt by itself. A process that is still alive is never treated as interrupted.
- **Cost disclosure.** Approval shows the number of renders, with no currency or time estimate. The adapter reports how many outputs the installed engine supports. An approval that declares more is refused before launch, with the reason. The live demonstration therefore runs one replica until comfy-opt ships replicas.
- **Output capacity.** The adapter holds a limit of one output until comfy-opt ships replicas, and an approval that declares more is refused before launch. The roadmap's sibling ledger records the unfiled request for a reported capacity (`l-capacity`). Remove the limit when the sibling reports one.
- **Conversation position.** A result records the thread's tip when the operator approved, as `docs/model.md` states.
- **Forbidden elements.** A required check that an element is absent is an ordinary required check. Trellis forms no composite score, and translating checks into the engine's weighted axes is the adapter's concern.
- **Engine boundary.** The baseline is `clo evaluate` through the comfy-opt adapter, with no optimization loop and no iteration count. Trellis translates the approved proposal into the engine's input at one adapter boundary. It writes the bindings before the call and does not change the sibling.
- **Manifest assumption.** The design is against comfy-opt's documented consumer interface: a minted run id, a status file replaced atomically, and a manifest with per-output identity (run id, replica index, output node and index), retained file, status, per-axis scores, check results, evaluator version and aggregates, plus the reference fed to each slot. Output status separates render failure, evaluator failure with an image, evaluator failure without one, and a scored output. Numbers and statuses are separate from free-text prose. The shape is designed but unbuilt, so all knowledge of it stays in the adapter. Nothing else depends on its field names.
- **Checks are Trellis's.** The engine supplies continuous scores and detections. Trellis applies the proposal's thresholds. A missing output keeps its slot as missing and a check without evidence is unverified. Neither is a failure and neither passes.
- **Retention.** Output images and evidence are copied into the project, outside Git, before the execution target is released. A missing artifact shows as unavailable.
- **Result identity.** A result has an identity independent of branch names, attempt numbering and engine run ids, and resolves to the same view after rename, restart and reopen. It records the proposal commit, the declared seeds and budget, and its conversation position from the thread record.
- **Verification.** Routine tests use a substitute engine at the boundary that writes status and manifest files from a separate process, so the restart and offline-completion cases are real. Real renders are smoke tests, run only on the operator's explicit authorization for each run.
- **Trust.** Results, errors and logs follow the trusted-content boundary agreed in the proposal feature. Until comfy-opt ships redaction, live runs use non-confidential content only and engine evidence is numeric only.

## Deferred

- **Live demonstration.** Waits for comfy-opt's feature 3 and the operator's authorization for each real run. Until then the manifest assumption is unverified against a real manifest. Revisit when comfy-opt reports the capability.

## Unresolved

- The manifest's exact fields, pending comfy-opt's implementation.
- Slice breakdown, pending the proposal contract.
