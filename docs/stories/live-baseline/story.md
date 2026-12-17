# Produce the baseline through the real engine

> **Historical scope.** The evaluator assumptions in criteria 4 and 5 were superseded by support for unjudged and unfamiliar evidence.

## Outcome

With the operator's authorization, an approved baseline proposal produces a real image through comfy-opt and ComfyUI. The operator restarts Trellis and reopens the same image with its provenance. Evidence that comes from a placeholder scorer is labeled as such, so a plumbing result is never read as a judgment of the image.

## Behavior

- Approving a proposal launches the real engine path. The studio's approval, attempt, idempotent retry, recovery and result behavior do not change. Only the translation at the engine boundary does.
- Trellis starts the engine the way the engine accepts, supplies the attempt's run identifier the way the engine reads it, and reads the status and per-output results the engine actually writes, including its grouping of outputs and the identity of each output.
- **Approve and go** is the operator's authorization for the real render. Its confirmation says that the run makes one real render through comfy-opt and ComfyUI before the operator confirms, and **Run again** says the same. Cancelling the confirmation records nothing and starts nothing. Trellis starts no render any other way.
- The result keeps the evidence the engine labels as coming from a placeholder scorer visible and labeled wherever its scores or qualification appear. That evidence leaves its checks unverified, so no verdict is reached from it, and the operator is told the scores are not a judgment of the image.
- A result keeps the same recorded fields as a test-backed result: the run config version, the evaluation version, the conversation position and the output slots.
- A mismatch between what Trellis expects and what the engine reports is explained in words and leaves the attempt recoverable. Mismatches include an unknown output shape, a missing status file and an evaluator kind other than the placeholder scorer.
- A run the engine reports as failed shows a fixed plain-words explanation chosen from the engine's failure phase and code. The result also offers the engine's recorded failure fields, including its message, as expandable recorded details, and operational logs stay diagnostic.

## Acceptance criteria

1. An authorized run of an approved, non-confidential, single-output proposal produces an image through the real comfy-opt and ComfyUI path.
2. After Trellis restarts, that same image reopens from its stable link with the run config version, evaluation version and conversation position, and no second render starts.
3. The routine test suite still passes against a test substitute whose shapes are the engine's recorded real shapes, not the shapes the adapter assumed.
4. A result scored by the placeholder scorer is labeled in the result view and in any qualification statement, and none of its checks reaches a verdict.
5. An engine result in an unrecognized shape, including an evaluator kind other than the placeholder scorer, leaves the attempt interrupted or failed with a plain explanation, and the operator can run again.
6. No render starts unless the operator confirms **Approve and go** or **Run again** after the disclosure, and cancelling leaves no attempt.
7. A failed run shows a plain explanation from its failure phase and code, and the result's recorded details show the engine's recorded failure fields as written. The logs and error responses carry no engine message.

## Scope boundaries

- Excludes meaningful visual scoring. That is comfy-opt's later work and is tracked in the sibling ledger.
- Excludes more than one output per approval until comfy-opt reports its capacity.
- Excludes changing comfy-opt or Optimus. Needs go to the sibling ledger.
- Excludes accepting a baseline as Main. Whether placeholder-scored evidence may be accepted belongs to the Main acceptance feature.

## Verification

The routine suite runs against a substitute that emits the engine's real record shapes. The first live run, which confirms criteria 1 and 2 and records real fixtures, happens once at feature completion and only when the operator authorizes it then.
