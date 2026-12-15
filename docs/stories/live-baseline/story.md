# Produce the baseline through the real engine

## Outcome

With the operator's authorization, an approved baseline proposal produces a real image through comfy-opt and ComfyUI. The operator restarts Trellis and reopens the same image with its provenance. Evidence that comes from a placeholder scorer is labeled as such, so a plumbing result is never read as a judgment of the image.

## Behavior

- Approving a proposal launches the real engine path. The studio's approval, attempt, idempotent retry, recovery and result behavior do not change. Only the translation at the engine boundary does.
- Trellis starts the engine the way the engine accepts, supplies the attempt's run identifier the way the engine reads it, and reads the status and per-output results the engine actually writes, including its grouping of outputs and the identity of each output.
- A real render, even of a non-confidential workflow, needs the operator's explicit authorization for that run. Trellis never starts one without it, and says what the run will cost in renders before it asks.
- When the engine reports that a score comes from a placeholder scorer, the result says so wherever its scores or qualification appear. A placeholder score never qualifies or disqualifies a result silently, and the operator is told the check was not a judgment of the image.
- A result keeps the same recorded fields as a test-backed result: the run config version, the evaluation version, the conversation position and the output slots.
- A mismatch between what Trellis expects and what the engine reports, such as an unknown output shape or a missing status file, is explained in words and leaves the attempt recoverable.

## Acceptance criteria

1. An authorized run of an approved, non-confidential, single-output proposal produces an image through the real comfy-opt and ComfyUI path.
2. After Trellis restarts, that same image reopens from its stable link with the run config version, evaluation version and conversation position, and no second render starts.
3. The routine test suite still passes against a test substitute whose shapes are the engine's recorded real shapes, not the shapes the adapter assumed.
4. A result scored by the placeholder scorer is labeled in the result view and in any qualification statement.
5. An engine result in an unrecognized shape leaves the attempt interrupted or failed with a plain explanation, and the operator can run again.
6. No render starts without the operator's authorization for that run, and a refused authorization leaves the attempt unstarted.

## Scope boundaries

- Excludes meaningful visual scoring. That is comfy-opt's later work and is tracked in the sibling ledger.
- Excludes confidential content. No run in this feature uses it until the trusted-entry feature and comfy-opt's trusted-content boundary exist.
- Excludes more than one output per approval until comfy-opt reports its capacity.
- Excludes changing comfy-opt or Optimus. Needs go to the sibling ledger.

## Open questions

Intake settles how the authorization is asked for in the interface and which engine record shapes the test substitute reproduces.
