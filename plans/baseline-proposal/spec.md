# Baseline proposal: feature specification

Status: draft for lead approval. Nothing here is published or committed until approved.

## Source and context

- Story: `docs/stories/baseline-proposal/story.md` is the outcome, behavior and acceptance-criteria owner. This specification adds implementation agreements and does not restate it.
- Feature branch: `feature/baseline-proposal/main`, created from `main` at `91993bf`.
- Slice plan: `plans/baseline-proposal/plan.html`, with assets in `plans/baseline-proposal/roadmap-assets/`. At feature completion it is archived to `docs/stories/baseline-proposal/` and this directory is removed.
- Depends on the merged project shell: the project, its Integration thread and its repository.
- Run config contract: `docs/model.md` owns the meaning of the run config, its version identity, completeness rule and checks. This feature implements that contract as Pydantic types, the completeness rule and one committed example, in the slice after the persisted thread. Baseline execution plans against the same document and starts delivery after that slice merges.

## Agreements

- **Workflow format.** The agent drafts and adapts UI-format ComfyUI workflows, which is the only format comfy-opt imports today. comfy-opt rejects API-format input with a structured error. An operator-supplied UI workflow that the agent modifies is the preferred path, because emitting UI JSON from scratch (node positions, links array, widget arrays) is error-prone.
- **Reopening condition.** If the spike finds the agent cannot reliably emit UI format, report that to comfy-opt, which would then reopen API-format import. That report is the trigger their roadmap names.
- **Proposal schema.** The run config schema is Trellis-owned and versioned. It is translated into comfy-opt's goal spec at one adapter boundary that this feature does not build. The goal spec has a task type, weighted axes (relative ratios, normalized at load), required, optional and forbidden elements, pinned inputs and named input slots. The proposal must stay expressible in that form.
- **Checks are Trellis's.** comfy-opt has no hard quality gates. Required and forbidden elements are ordinary axes with continuous scores, and optional elements are a separate ungated list. Pass or fail and thresholds belong to Trellis, which applies them to the manifest's per-axis scores and per-element detections. The proposal therefore states each required check's measure, whether it applies per output or to an aggregate, the threshold, and the evidence that satisfies it.
- **Unverified is not a fail.** A missing output keeps its slot with status missing, and a check without evidence is unverified. A check on a missing output is unverified too. None of these is shown as a pass or a fail.
- **Manifest assumption.** The per-output manifest is designed but not built and may change before its first release, with additive-only changes after. This feature designs against the architecture's description (per-axis scores, per-element detections with evidence references, evaluator version, per-output status) and builds no dependency on a frozen schema.
- **Reference bindings.** Drafted as state in the project repository, which is also the experiment target. The binding records which reference feeds which named input slot.
- **Agent boundary.** Routine tests use a fake at the agent boundary. Spikes may make a small number of real Claude Agent SDK calls with trivial, non-confidential prompts, as the lead authorized on 2026-12-14. Anything beyond that needs a new authorization.

## Agreements from the spikes

Evidence is in `spike-results/session-recovery/` and `spike-results/trusted-entry/`, with findings on issues #56 and #57. Pin the Claude Agent SDK version, because the CLI behavior the findings rely on may change between releases.

- **Agent configuration.** Run the agent with no built-in tools, an in-process MCP server of Trellis operations only, an explicit allow-list, `permission_mode="dontAsk"`, no setting sources or skills, verbatim prompts, a registered stderr callback and a minimal environment. A pre-tool hook denies by name and logs names only. The default SDK options are not isolated, so this configuration is required. The single write operation is the draft of a run config.
- **Session placement.** Each project sets `CLAUDE_CONFIG_DIR` to a directory inside `.git/trellis-studio/` so no session state lives outside the project, and sets a long transcript retention. Trellis keeps a thread record (thread id to SDK session id) and its own append-only turn log written from the stream it receives. Reopen renders from that log and starts no process. The next message resumes the session by id. The log, not the SDK transcript reader, is the history of record, because the reader drops pre-compaction turns.
- **Stopping a reply.** Interrupt the client for that thread only. The SDK reports an interrupt as an error, so Trellis keys on the terminal reason. A crashed backend leaves no interrupt marker, so Trellis marks a reply that was in flight at startup as partial.
- **Concurrency.** One client per thread. This feature has only the Integration thread, so concurrency stays a design constraint and not a tested capability. An SSE reconnect during a reply is tested in the first slice.
- **Workflow drafting.** The spike found valid UI-format output in 8 of 8 attempts on a small sample, with stale link counters that Trellis normalizes. Drafts are checked structurally before being shown as ready. This does not reopen the API-format question.
- **Trusted entry.** The operator enters a trusted value through a dedicated loopback route or command that never touches the agent or the conversation store. The value goes in the body only, is stored outside Git and outside the SDK session directory with owner-only permissions, and the agent sees handle names only. The route returns no length or hash, uses a custom validation handler that returns no input echo, logs error classes only, and an unhandled error leaks nothing. Trellis checks outgoing text against the registered values before sending and before logging. A pasted value Trellis has not registered cannot be detected, which limits the guarantee.
- **Error text.** Provider and runner error text can echo content and is classified before display, never shown raw or logged raw.
- **Read projections.** Typed allow-lists scrubbed against the registered values: workflow summaries without free-text widget values or host paths, installed resources as names and versions, media as opaque ids with purposes, trusted values as handle names. They cannot be tested against comfy-opt's boundary until it exists.
- **Sibling requests.** comfy-opt needs to supply a handle resolver that puts no value in command arguments, repository files or the goal spec, scrubbed errors and logs with a statement of which fields can carry resolved values, and a way to mark handle-reference fields. These are recorded in the roadmap ledger and not filed.

## Agreements from the first slice's design

- **Where thread state lives.** Under `.git/trellis-studio/`: `threads/integration/` holds the thread record (thread id, the Trellis-generated agent session id and whether the session was established) and the append-only turn log, `references/<id>/` holds each reference's media and metadata, and `agent/` is the agent state directory. All are outside Git versioning and out of the working tree.
- **Turn log and view.** Each log record is one operator message, reply start, text delta, stop request or reply end. The thread's `revision` is the number of records. A reply with no end record and no live task in this process is shown as partial, so graceful shutdown and a crash recover the same way. A stop is a state, stopping, until the reply ends. One reply streams per thread, and a message sent meanwhile is refused.
- **Event stream.** `GET /api/project/events` opens with a `ready` event carrying each thread's current revision, then sends a `thread` event with the new revision after each change. Events carry no content. A client refetches the thread on `ready` and on each `thread` event, which converges it whether a change happened before, during or after its fetch.
- **Reference media.** Accepted by signature as PNG, JPEG, GIF or WebP, at most 20 MiB, identified by an opaque Trellis id and shown by purpose and filename.

## Agreements from the run config contract's design

Types are in `src/trellis_studio/run_config.py` and the rule in `src/trellis_studio/completeness.py`. They own the exact shapes and the problem vocabulary.

- **Drafts are representable.** A check's measure, threshold and evidence, a budget's seeds and output count, and a workflow file may all be absent in a draft, so the rule names them. Required identity fields (a check's id, label, kind and scope) are enforced by the type.
- **Injected sources.** One `CompletenessSources` supplies the workflow file, the installed node types and the existing reference ids. Installed node types are reported as available or unavailable, and unavailable is never read as none installed.
- **Workflow structure.** The rule reads the UI-format document and checks only what `docs/model.md` lists: link endpoints and node input links resolve, each node type is installed, and at least one `SaveImage` node exists as the output the evaluation scores. Importer-level checks such as widget-value arity belong to the drafting slice.
- **Input slots.** An image input slot is a `LoadImage` or `LoadImageMask` node. Its name is its node title, or `<type> <id>` when untitled. Two slots with one name are ambiguous and reported, not guessed.
- **Declared outputs.** Output slots are `1` to the budget's output count. A fully specified per-output check covers every slot, so an output is unscored when no such check exists. Aggregate checks never cover an output.
- **Unreadable workflow.** When the workflow file is missing or is not a UI-format document, the rule reports that alone for the workflow and does not guess its slots, links or types. Conditions that do not depend on its content are still judged.

## Planned shape

The plan opens with two spikes. Slices are cut from their findings and stay tentative until then.

1. **Spike A, session and transport recovery.** Project-local session placement, restoring a thread after reopen without replaying a stream, stopping a reply without side effects, concurrent threads, and whether the agent can reliably emit UI-format workflows. The first slice (references with purposes and a persisted thread) is cut from this.
2. **Spike B, trusted entry and diagnostics.** What stays out of outgoing chat, stored sessions, errors and logs, which tool projections are safe, and how the local trusted-entry path works. The slice that gives the agent project reads and trusted entry waits for this.

Slice order after the spikes: the persisted thread, then the run config contract, then editing and reviewing versioned proposals, then the agent drafting them, then project reads and trusted entry.

## Unresolved

- Slice breakdown, pending the spikes.
- Exact manifest fields, pending comfy-opt's implementation. Revisit when the baseline-execution feature is planned.
