# Idle fork plan

As of 2026-12-15 · branch `feature/idle-fork/main` at `43e4ba4` · spec `plans/idle-fork/spec.md` (approved 2026-12-15)

## Outcome

From a recorded result, including a baseline that was never accepted, the operator opens an idle workspace that holds the result's exact workflow, evaluation and output references and the conversation through its recorded position. The operator continues that conversation and changes only the fork's proposal. Forking never submits a render and never changes the source or Main.

## Route

### Fork a recorded result into an idle workspace · Accepted

Issue #170, children #177 to #180, PR #183 merged at `63806ae`. Independent review found it supported with no blocking findings. Three minor observations carry forward: a corrupt `fork.json` reads as no record without a log line, and a retry would rewrite it without the same-request, different-source check (slice 3 closes this under failure); the fork workspace shows a fixed Idle chip instead of the server's `status` (slice 3); and slot availability is derived in the fork service and in the result view, which is worth unifying if a third consumer appears. No fork browser spec exists, so fork behavior rests on web tests over a fake studio and backend tests over real routes and Git.

**Branch from here** on a result opens `/forks/:forkId`. The workspace shows its linked origin, the inherited proposal version, the output slots with unavailable ones marked, the copied conversation prefix and the fork divider, and the unknown-position notice. Retrying one request returns one workspace and two requests make two. Messaging is not yet offered. This slice proves the storage decisions: the copied prefix, the fork's own proposal line and the record-last creation.

- **Covers** story criteria 1, 2, 3, 6, 8 and the stable-link part of 7, and the failure explanations.
- **Requires** only the existing results, attempt records and proposal store. The thread and proposal store now name Integration alone, so this slice generalizes them to a thread and a line each fork owns, and the Integration behavior stays unchanged. Rebase onto `feature/live-baseline/main` if it merged, since both change the result view.

### Continue the conversation in the fork · Accepted

Issue #184, children #191 to #193, PR #197 merged at `7d4208d`. Independent review approved it with no blocking findings. Two non-blocking observations carry to slice 3: the inherited version may flash while the fork's version list loads, and the Integration version list is invalidated on any fork thread event. Whether the real agent continues sensibly from a rendered prefix is still unexercised and waits on the lead's authorized smoke test.

The fork's first message starts a fresh agent session carrying the rendered prefix, later messages resume it, and an instruction saves a version on the fork's line only. Parent and fork never share a later message. A fork cannot approve or run. It covers story criteria 4, 5 and 9, including every agent tool call, with the routine tests on the substituted agent runtime.

### List forks, rename them and prove reopen and trust · Proposed next

The sidebar lists each fork with its title, origin and status. The operator can rename the fork, and the fork and its origin reopen after a rename and a restart. The cross-cutting proof lands here: failure causes in words, the planted trusted value appearing nowhere, and the exact set of routes that can start a render unchanged.

- **Covers** story criteria 7 and 10, and the slice 1 and slice 2 observations above.
- **Requires** the first two slices. The project sidebar already exists with an Integration entry, so forks are listed there. The Main acceptance layout slice had not merged when this slice came next, and waiting on another feature would hold this one indefinitely. The lead's earlier decision left the choice open in exactly this case, so this plan lists forks in the existing sidebar and records the choice for the lead to veto at the feature PR. Whichever feature merges second rebases onto the first, and Main acceptance adds its own Main entry beside the fork list.

## Decisions settled by the lead on 2026-12-15

All accepted as proposed. The sidebar slice's layout dependency is open to the lead only if the layout has not merged when that slice is next.

- **Copy the prefix into the fork's own log.** Proposed in the spec, with the alternative of referencing the parent's log and why it is worse.
- **Rebuild the agent's session from the log.** Proposed in the spec. The recorded position is a count of Trellis records, and no mapping to an SDK transcript entry exists to continue from.
- **A position beyond the source's log forks from the start with a notice**, as an unknown position does. The alternative is to refuse the fork.
- **A running attempt is not forkable.** The story says recorded result.
- **One rename command is in scope**, because criterion 7 names a rename and nothing else manages forks.
- **The sidebar slice waits for the Main acceptance layout.** Superseded on 2026-12-15 by the implementor, within the fallback this decision left open: that layout had not merged, so slice 3 lists forks in the existing sidebar. For the lead to confirm or veto at the feature PR.
