# Baseline proposal: feature specification

Status: draft for lead approval. Nothing here is published or committed until approved.

## Source and context

- Story: `docs/stories/baseline-proposal/story.md` is the outcome, behavior and acceptance-criteria owner. This specification adds implementation agreements and does not restate it.
- Feature branch: `feature/baseline-proposal/main`, created from `main` at `91993bf`.
- Slice plan: `plans/baseline-proposal/plan.html`, with assets in `plans/baseline-proposal/roadmap-assets/`. At feature completion it is archived to `docs/stories/baseline-proposal/` and this directory is removed.
- Depends on the merged project shell: the project, its Integration thread and its repository.

## Agreements

- **Workflow format.** The agent drafts and adapts UI-format ComfyUI workflows, which is the only format comfy-opt imports today. comfy-opt rejects API-format input with a structured error. An operator-supplied UI workflow that the agent modifies is the preferred path, because emitting UI JSON from scratch (node positions, links array, widget arrays) is error-prone.
- **Reopening condition.** If the spike finds the agent cannot reliably emit UI format, report that to comfy-opt, which would then reopen API-format import. That report is the trigger their roadmap names.
- **Proposal schema.** The run config schema is Trellis-owned and versioned. It is translated into comfy-opt's goal spec at one adapter boundary that this feature does not build. The goal spec has a task type, weighted axes (relative ratios, normalized at load), required, optional and forbidden elements, pinned inputs and named input slots. The proposal must stay expressible in that form.
- **Checks are Trellis's.** comfy-opt has no hard quality gates. Required and forbidden elements are ordinary axes with continuous scores, and optional elements are a separate ungated list. Pass or fail and thresholds belong to Trellis, which applies them to the manifest's per-axis scores and per-element detections. The proposal therefore states each required check's measure, whether it applies per output or to an aggregate, the threshold, and the evidence that satisfies it.
- **No verdict is not a fail.** A missing output keeps its slot with status missing, and a check without evidence is unverified. Both are shown as having no verdict.
- **Manifest assumption.** The per-output manifest is designed but not built and may change before its first release, with additive-only changes after. This feature designs against the architecture's description (per-axis scores, per-element detections with evidence references, evaluator version, per-output status) and builds no dependency on a frozen schema.
- **Reference bindings.** Drafted as state in the project repository, which is also the experiment target. The binding records which reference feeds which named input slot.
- **Agent boundary.** Routine tests use a fake at the agent boundary. Spikes may make a small number of real Claude Agent SDK calls with trivial, non-confidential prompts, as the lead authorized on 2026-12-14. Anything beyond that needs a new authorization.

## Planned shape

The plan opens with two spikes. Slices are cut from their findings and stay tentative until then.

1. **Spike A, session and transport recovery.** Project-local session placement, restoring a thread after reopen without replaying a stream, stopping a reply without side effects, concurrent threads, and whether the agent can reliably emit UI-format workflows. The first slice (references with purposes and a persisted thread) is cut from this.
2. **Spike B, trusted entry and diagnostics.** What stays out of outgoing chat, stored sessions, errors and logs, which tool projections are safe, and how the local trusted-entry path works. The slice that gives the agent project reads and trusted entry waits for this.

## Unresolved

- Slice breakdown, pending the spikes.
- Exact manifest fields, pending comfy-opt's implementation. Revisit when the baseline-execution feature is planned.
