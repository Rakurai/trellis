# Compare an experiment with its actual starting workflow

## Outcome

After reopening a project or opening its clone, the operator can see the same workflow change and measurements in Studio and the Optimus CLI. The operator can still inspect and select a result the optimizer passed over.

## Integration boundary

Read committed Optimus history and the installed adapter’s evidence. Verify this against the same imported project used for installed adapter verification, including its baseline and any recorded abandonment reason. Keep the source project untouched. This work covers browsing and comparison only. It neither starts a run nor applies a change to Main.

## Evidence for intake

- Record A as eligible, B as measured but ineligible, and C as built from A. Keep B between A and C in time. Verify that B remains visible and selectable, including its measurements and evidence. Verify the full commit for A and the exact A to C workflow diff in both viewers after cloning. Include a change unique to B so the wrong base is detectable.
- Compare the full before and after metric sets with at least two metrics and a primary value of zero. Include a warning without a constraint, a result with unknown eligibility and a missing primary value. Preserve the producer’s distinctions. An unknown parent stays unresolved, even when the preceding commit is available. Show a workflow diff even when the producer supplies no description.
- Inspect the committed result after a repair and a retry. Follow the recorded output directory to the selected attempt and verify the image digest with competing files still present. Reopen without media and keep history, measurements and comparison available.
- Use current-format projects only. A partial run, an absent score or a clone without local media still has readable history. Leave refs, files and artifacts unchanged.
