# Create one project for Studio and the Optimus CLI

## Outcome

I can start a workflow in Studio, review its first render and choose it as Main revision 1. When I reopen the project from Studio or the command line, I can identify the same accepted workflow and recover the evidence I reviewed. I never have to locate a private copy of a particular attempt to continue working.

## What the operator can do

1. Create a blank project, close it and return with Main still empty. Describe a goal or supply a ComfyUI workflow. Add references with their purposes and bind the ones that feed the graph. Review and edit the proposal directly or through a brief conversation with the Studio Agent.
2. See the exact workflow, bindings, evaluation criteria, seed, output count and cost limits before launch. **Approve and go** authorizes that version for one standalone baseline with zero optimization iterations. Retrying the approval recovers the same attempt. Editing the proposal requires new approval. Drafting and reopening consume no render budget.
3. Inspect the actual images, measurements, failed or unverified checks and evidence gaps. A failed render remains inspectable. A completed result with an applicable workflow remains selectable even with no score. Revisit an earlier result after changing the draft. Main stays empty until acceptance.
4. Review the chosen baseline and use **Accept baseline as Main** to establish revision 1 once. A changed review basis needs fresh review. Repeating acceptance after a restart opens the same revision. Keep the chosen proposal, workflow, evaluation, references, evidence and source conversation linked. Keep the other attempts available.
5. Reopen revision 1 in Studio after restart. Validate the accepted workflow with the installed Optimus CLI at the same project root. Inspect the retained manifest and image digests directly from the shell without executing again. The standalone result remains distinct from a measured baseline on an optimization branch.

## Evidence for intake

- Start blank, then try an imported image-to-image workflow with a bound reference. Use distinct references, sampler settings and seeds in two approved proposals. Select the earlier completed result after editing the second. Compare Studio’s accepted project against the earlier inputs and output digest independently at the command line. Verify one accepted revision and the original number of executions after reopening and retrying acceptance.
- Include a catalog-declared seed input, an approved seed of zero, one replica and a valid zero score. Show an unjudged image separately. Verify that the actual count and seed match the approved proposal. A missing file should explain the gap while retaining the workflow and other evidence.
- Open an external Optimus project passively. Using an external selection to start a project requires a separately chosen writable destination. Preserve the source, its branches and its artifacts.

## Boundary

One durable Optimus project owns the workflow and its history. Trellis retains the operational information needed to draft, authorize, inspect and accept it. comfy-opt imports and measures. Optimus performs standalone evaluation. A later exploration starts from a selected origin under its own approval. Integration into an established Main always requires a new Optimus session on current Main. Neither operation runs during first acceptance.
