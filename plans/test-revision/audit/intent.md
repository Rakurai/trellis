# Intent (for the test-value audit)

Sources: `docs/intent.md` (product), `docs/architecture.md` (engineering constraints), `docs/model.md` (domain semantics), `docs/TEST_STANDARDS.md` (the project's own test policy), `docs/stories/*/story.md` (per-feature behavior/acceptance), `docs/agents/workflow.md` (tiers).

## Precedence
1. `docs/intent.md` governs product behavior; where a design board differs, intent wins.
2. `docs/model.md` governs domain semantics (run config, checks, qualification, attempts); `docs/architecture.md` governs storage/recovery/trust/agent constraints.
3. `docs/stories/<slug>/story.md` owns a feature's acceptance criteria. Where a story disagrees with the three above, the three above win (stories are older, per-feature).
4. `docs/TEST_STANDARDS.md` is the project's operative pruning standard: smallest suite that protects intended behavior; delete without replacement is allowed; real routes and real Git, fakes only at the Optimus/comfy-opt/ComfyUI/agent-runtime boundaries.
5. Existing tests, test names, and age are claims, never authority.

## Product
Trellis Studio: local, loopback-only web app (FastAPI + React) for ONE operator developing an image-generation (ComfyUI) workflow. Operator approves a proposed run config ("Approve and go"), a baseline executes through comfy-opt, results are qualified against required checks, operator may Run again after failure/interruption. A conversational Studio Agent drafts proposals but never performs authorized actions.

## Behaviors that matter (product vocabulary → source)
- **Authority**: only explicit operator actions launch execution; drafting/viewing/selecting/agent messages never launch a render; the agent cannot invoke an authorized action through any tool (intent Authority; TEST_STANDARDS).
- **Idempotent approval**: approving the same displayed proposal version returns the same attempt, whatever happened to it; a changed proposal needs fresh approval; one running attempt per branch (intent; model Attempts; architecture Identity).
- **Run again** is separate/explicit, only when latest attempt is failed or interrupted, records a new attempt for the same version (model).
- **Qualification**: each required check judged against its own threshold per output; aggregate never satisfies per-output; missing slot/evidence = unverified, never failed/passed; optional target misses don't disqualify; failure kinds distinct (model Result and qualification).
- **Output slots**: stable identity, missing stays visibly missing, never renumbered (model; intent Workspace).
- **Attempt recovery**: running record reconciled on read; manifest decides finished; gone process with no terminal report = interrupted; pid reuse with different start time = gone; never signals processes; partial outputs retained; unreadable record is a failure; directory without record ignored (architecture Storage and recovery).
- **Proposal versions**: commits on `refs/trellis/proposal/integration`; compare-and-swap ref move; never touches working tree/index/branch; version identity stable; completeness rules name each missing piece (architecture; model).
- **Project storage**: creation makes repo with marker-only commit, refuses non-empty dir; open requires marker at HEAD, changes nothing; advisory lock inside .git; last-project record in ~/.trellis tolerant to bad/missing; last location restored; address for nonexistent location explained and never recorded (architecture).
- **Loopback only**: binds 127.0.0.1, refuses non-loopback client or Host (architecture).
- **Thread**: append-only turn log is history of record; partial reply on crash; reopening renders from log without starting agent; session resumed by id; each thread streams independently; stop interrupts only that reply (architecture).
- **Agent sandbox/trust**: no built-in tools, allow-list, dontAsk, minimal env, CLAUDE_CONFIG_DIR inside project; errors classified, never raw text; trusted values appear in no tool result, thread, error or log (architecture; intent Studio Agent and trust).
- **Event stream**: client converges on durable state even for events between snapshot and stream (architecture Interface).
- **Frontend**: reader's selection/scroll/message subject never moved by new activity; words not just color for status; slot positions stable; stable URLs.
- **Wire contract**: OpenAPI committed at web/openapi.json; TS types generated, never hand-written.

## Posture
Young proof-of-concept (private repo, one feature-delivery pipeline run by agents, a few delivered features: project-shell, trusted-entry, baseline-proposal, baseline-execution). No production users, no deployed service; consequences of a defect are an operator confusion, a wrongly-launched (paid/GPU) render, a lost/dirty project repo, or a trust leak. High-importance classes: authority/idempotency, qualification semantics, recovery/never-touch-processes, trust boundary, repository integrity (never mutate working tree/user repo unexpectedly). Low-importance classes: copy wording, cosmetic layout, representation details, exact error-message text beyond "explained in words".
Real execution (real ComfyUI/paid) tests are excluded from routine runs; e2e Playwright is expensive and reviewer-only.

## Area map (each audited completely)
See `.test-audit/areas.md`.
