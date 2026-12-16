# Trusted entry plan

> Historical record of a completed feature. Process choices it mentions (validation tiers, merge authority, worker routing, test editing) are superseded by `docs/agents/workflow.md` and poc-workflow `a905f7d` (2026-12-16). Do not treat them as current rules.

As of 2026-12-16 · feature branch `feature/trusted-entry/main` · spec `plans/trusted-entry/spec.md` (retired at completion; recoverable from Git history, with its durable meaning in `docs/architecture.md`). The spike evidence under `plans/trusted-entry/spike-results/` is retired with it and recoverable the same way.

## Outcome

The operator registers confidential text from the Studio, locally, and discusses its public handle. Trellis keeps a registered value out of everything it sends to the agent, out of newly stored conversation, and out of errors and logs. The agent reads project evidence only through typed projections.

## Route

### Register a trusted value and keep it out of the agent's input — Accepted

Issue #205, children #206 to #208, PR #209. Independent review supported it. The Trusted values form, the loopback entry endpoint, `keyring` storage, the outbound check in `Thread.send` for the Integration thread and forks, fork-replay withholding, SDK diagnostic suppression and `list_trusted_handles`.

### Let the agent read recorded evidence through projections with no free text — Accepted

Issue #210, children #211 to #213, PR #214. Review found a defect (unprojectable check ids made a result unreadable), fixed with placeholders, and a confirmation review was clean. References, results, Main revisions and forks are read through typed projections.

### Let the agent read installed node types and models as names only — Accepted

Issue #215, child #216, PR #217. Review blocked on a missing architecture edit, which was added and confirmed. `list_installed_resources` reports names, counts and ComfyUI's own version.

## Decisions

- Storage is the operating system's credential store through `keyring`, keyed by a per-project random id kept under `.git/trellis-studio/`. Cloning or restoring a repository does not bring values, so handles read as unresolved there. A machine without a usable store cannot register values and refuses in words.
- Any nonempty text is a valid value, with no length floor. Matching is exact on text before serialization, with no encoded forms. The operator is told that a value pasted before registering is not protected.
- A registered value the store cannot read at check time refuses the message and withholds tool results rather than sending them unchecked. A project with no registered handle never reads the store.

## Whole-feature review

An independent reviewer traced all ten story criteria across the slices and found no blocking defect.

- **Fixed:** an architecture sentence claimed that no authored text reaches the agent, while a version read still shows workflow text. It is now scoped to the evidence projections.
- **Not changed, for the lead:** see the next section.

## Left open

- **Story wording against what was built.** The story says projections carry no operator-authored title and that installed resources have versions. A version read still shows node titles, check labels and measures, constraints, readiness messages and conforming check ids, and node types and models have no version because ComfyUI's API reports none. Criterion 9's "does not change an approved run" holds only because no run consumes a trusted value yet, and no test asserts it. The lead decides whether to narrow the story or deliver the stricter reading.
- **Reference purpose.** References carry only an id and media type, so the agent cannot tell them apart. A closed vocabulary for a purpose is undecided, and it should be settled before the agent is relied on to bind references.
- **Subfolder models** are named by file name only, so a draft may not match ComfyUI's loader value. Names with spaces are counted and not shown, and names are not screened against registered values beyond the whole-result withholding.
- **Matching is per turn, not on the assembled text.** A value that spans the prompt template and message content would not match.
- **`list_trusted_handles` returns an empty list** when it cannot read the store, so "none" and "unavailable" read alike. A corrupt handle record refuses every message with a 500 that the OpenAPI document does not declare.
- **`comfyui.py` sets the `httpx` logger to WARNING at import**, which is process-wide. A scoped filter would match the SDK suppression.
- **Not verified against the real thing.** Routine tests use a fake agent, a fake credential store and a fake ComfyUI. The real SDK session directory, a real keychain and a real ComfyUI were not exercised, and a real agent call is a smoke test that needs the lead's authorization.
- **No browser spec** covers the Trusted values form.
