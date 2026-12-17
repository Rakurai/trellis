# Browse an Optimus project and keep the operator in control

Approved for publication and intake on 2026-12-17 alongside [the revised direction](https://github.com/Rakurai/trellis/pull/233). This changes the project-shell opening rule, live-baseline criteria 4–5 and Main-acceptance criterion 2. Existing stories describe their delivered versions.

## Outcome

An operator opens a local Optimus project they have already worked on at the command line. They select an earlier iteration, see what changed and compare its outputs with another iteration. They can do this without a Studio Agent, a new render or a prior Trellis session. Results remain available when an evaluator changes or a check fails. Where Trellis already provides an acceptance action, the operator decides.

## Behavior

- Display each discovered Optimus run branch as a thread. A thread may have no messages. Keep the branch, run and selected experiment identifiable when two runs reuse an iteration number. Show the measured baseline separately. Distinguish recorded failures and abandoned work from missing files.
- Use the selected experiment as the subject of the workspace. Show its images, summary of actual workflow changes, comparison base, measures, checks and provenance. Offer the underlying diff. Identify added, changed and removed inputs. Explain when the parent, workflow, score or artifact is unavailable. Never infer changes from a proposal or compare incompatible scores as if they used one scale.
- Read committed history and available producer evidence. Local conversation, selection, pending actions and recovery records can enrich it. Opening or selecting never imports the target, rewrites it, launches work or implicitly chooses a winner.
- For the existing baseline path, retain safe images and identify unavailable or unrecognized judgments separately. Preserve the distinction between executable integrity and quality. Report unknown evaluation semantics, missing evidence and failed constraints. The operator can accept an otherwise valid candidate despite those warnings. Preserve the original evidence. Optimus keeps its own rules for automatic search.
- Keep previous Studio projects, stable links, drafts and conversations usable without rewriting them on open. A standalone evaluation is not an Optimus iteration. Link it to a run only where the records establish that relationship.

## Acceptance criteria

1. Open a disposable copy of a real Optimus target made outside Trellis, with no Studio marker, chat, attempt record or cache. Include two run branches with an overlapping iteration number and at least two completed experiments on one branch. If no retained target is available, first produce the Git records offline with the real CLI and a scripted test adapter in a disposable repository. Separately replay genuine adapter evidence and label any unproven association. With agent and render services off, browse both by selecting their threads. Verify refs, index, working files and original artifacts are unchanged.
2. Select the earlier experiment while a later commit arrives. Preserve selection and message subject. Restart with a cleared viewer cache and resolve its link to the same commit, outputs and base. An absent branch or object is reported explicitly without falling back to the latest run.
3. Compare the chosen iteration against its measured parent or a user-selected base. Check a known edit, addition and removal against the actual source records. Show the correct output for each identity across multiple replicas, including an absent slot. With unavailable evidence show what remains and why.
4. Replay the earlier stub report, an unjudged result, a real pipeline report and a report with an unfamiliar evaluator but valid artifact layout. A low score, an unavailable judgment or unfamiliar evaluator alone never hides a valid image or turns a completed run into an interruption. Missing media, unsafe paths, mismatched run identities and unsupported structural layouts stay isolated. No raw diagnostics or confidential content reach chat.
5. On the existing acceptance path, exercise failed and unverified checks on otherwise valid candidates. Show the evidence and allow an explicit operator decision without revising thresholds, re-scoring or re-rendering. No automatic promotion. Verify stale-base, unsafe-write and duplicate-action protections still work. A missing workflow that cannot be applied has a concrete explanation.
6. Reopen a prior Studio project and its saved result and fork links. Compare retained image bytes and original evidence. No migration, new execution or model call occurs while browsing.

## Scope boundaries

The first independently demonstrable increment is read-only browsing of an external target. The operator decision change applies to already supported Main actions. A general mechanism to write to arbitrary repositories, launch optimization from a selected iteration, integrate a selected change, migrate storage, tune scores, or control concurrent runs belongs later. No producer contract change is assumed. Preserve existing trust, launch approval and recovery safeguards.

## Open questions

- At intake, verify the supported Optimus revision and how an iteration commit references retained media on that revision. Prove it on an existing target before designing any new index. A scripted adapter can verify the Git reader but cannot establish real image linkage. If evidence is absent, preserve the history view and report the specific missing producer fact.
