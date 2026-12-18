# Produce the baseline through the real engine

## Outcome

With operator authorization, an approved single-output baseline produces a real image through comfy-opt and ComfyUI. Reopening the same image after restart preserves its provenance.

## Behavior

- Approving a proposal launches the real engine path. The studio's approval, attempt, idempotent retry, recovery and result behavior do not change. Only the translation at the engine boundary does.
- Trellis starts the engine the way the engine accepts, supplies the attempt's run identifier the way the engine reads it, and reads the status and per-output results the engine actually writes, including its grouping of outputs and the identity of each output.
- **Approve and go** is the operator's authorization for the real render. Its confirmation says that the run makes one real render through comfy-opt and ComfyUI before the operator confirms, and **Run again** says the same. Cancelling the confirmation records nothing and starts nothing. Trellis starts no render any other way.
- Show the evaluator, measures, checks and reasons as recorded. An image remains useful without a score.
- A result keeps the same recorded fields as a test-backed result: the run config version, the evaluation version, the conversation position and the output slots.
- Explain unavailable evidence at the affected output. A missing image or an unfamiliar evaluator alone says nothing about process liveness.
- Show actionable execution failures with their recorded phase and reason.

## Acceptance criteria

1. An authorized run of an approved, non-confidential, single-output proposal produces an image through the real comfy-opt and ComfyUI path.
2. After Trellis restarts, that same image reopens from its stable link with the run config version, evaluation version and conversation position, and no second render starts.
3. Exercise the same boundary offline with representative producer records.
4. Compare a scored image with a valid unjudged image and an evaluator failure that retained an image. Show the recorded reason alongside each available image.
5. A whole-output reason with no target remains visible. A mismatched identity cannot supply an image. Neither case hides the attempt.
6. No render starts unless the operator confirms **Approve and go** or **Run again** after the disclosure, and cancelling leaves no attempt.
7. A failed run shows a plain explanation from its failure phase and code, and the result's recorded details show the engine's recorded failure fields as written. The logs and error responses carry no engine message.

## Scope boundaries

- comfy-opt owns visual scoring. Studio presents the observations it receives.
- This story covers one output per approval.
- Excludes changing comfy-opt or Optimus. Needs go to the sibling ledger.
- [Main acceptance](../main-acceptance/story.md) is a separate operator action.

## Verification

Routine checks use the [engine examples](../../../tests/engine_shapes/README.md). Real execution needs separate operator authorization.
