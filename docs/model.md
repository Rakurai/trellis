# Domain model

The MVP2 model describes the meaning of records shown in Studio. Producer contracts own their representation.

## Workflow, iteration and run

A **workflow version** identifies a reusable definition with its inputs, outputs and adjustable controls. A **candidate** is a prepared workflow for review. It may still need input images. Saving a draft does not create an iteration.

An **iteration** is the durable record of one intentional execution, including a failed execution. It is independently inspectable with or without a run. Its card brings together the available facts below.

- Starting workflow version or empty origin, requested change and who chose it.
- Resulting workflow version and actual differences. An intentional regeneration can have an empty diff. A requested edit that did nothing is not a regeneration.
- Resolved bindings, exact input identities, effective settings and seeds.
- Execution outcome, output identities, retained artifacts, errors and optional measurements.
- Ancestry, source evidence, operation identity and any associated proposal, approval or conversation position.

A **run** groups iterations under an objective, approved scope, budget and decisions. The actual starting version may differ from the preceding iteration. A search baseline is a distinct execution from a standalone first render. Show the cost of any baseline separately from the iteration limit. Replicas are draws within an execution. Each bounded repair within a search experiment has its own execution attempt and artifacts under the same iteration. Repairs and replicas consume no additional iteration numbers.

A **Main revision** identifies one published result. Multiple executions can use the same workflow version. A failed execution still has a card. A successful execution may be unpublished, for example after Main moves. For Integration, the source finding explains the idea. Current Main supplies the new session’s starting version. Each iteration’s actual parent determines its workflow diff, even when the selected source or preceding chronological card differs.

## Proposal and approval

A versioned proposal associates the starting point and actual candidate with the operator's request. A reference is an image with a stable identity and purpose. A binding assigns it to a named workflow input. Replacing the image preserves the slot. Removing the slot changes the workflow. A filename cannot identify the bytes used in an earlier execution.

Preparation can precede binding. Execution needs a validated candidate, all required bindings, a resolved seed policy and a disclosed budget including output and replica counts. A directed request may omit all evaluation criteria. A search also identifies its objective, allowable changes, required measurements, stopping conditions and limits.

An approval identifies one version and the operation it authorizes. An approved request can encompass several execution attempts during search. A repeated submission recovers the same operation. A deliberate rerun gets a fresh identity even when the candidate, settings and outcome match exactly. Reopening, remeasuring and publishing a result create no additional iteration.

## Evidence and measurement

An execution can succeed, fail, be interrupted or remain unresolved independently of assessment. An output may have been produced and later become unavailable. Preserve the identity of each slot and the evidence for any other outputs. A failed assessment leaves the execution outcome unchanged.

A measurement attaches to existing evidence under stated criteria. Preserve earlier measurements and their provenance. Distinguish no assessment requested, pending, unavailable, unjudged, failed and measured zero. Compare only compatible measurements. A required or forbidden element can have a reported check. An optional preference can have a detection. Distinguish a missing detection from a failed or unverified check. A score axis supplies a value without a Studio threshold.

Optimus owns search eligibility. A finite primary measurement, including zero, can coexist with a search restriction. An unrelated metric cannot replace a missing primary value. An automatic search decision that needs missing evidence remains unresolved. Operator selection remains independent of eligibility.

## Fork and conversation

An idle fork points to the exact selected iteration, workflow, bindings, references, evaluation context, available outputs and conversation through the recorded position. A divider identifies its origin. Later messages in the parent stay there. A result created outside Studio can have no conversation. A branch title can change without changing any result identity.
