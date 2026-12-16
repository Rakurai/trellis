# Idle fork specification

Status: **approved by the lead on 2026-12-15**, with every decision in the plan accepted as proposed and delivery of the whole feature delegated. `docs/stories/idle-fork/story.md` owns the outcome, behavior and acceptance criteria and is cited, not restated. `docs/intent.md` owns authority, branches and the trusted-content boundary, and `docs/model.md` owns conversation position. This document settles what the story left to intake and adds the implementation requirements.

- Feature branch: `feature/idle-fork/main`, created from `main` at `43e4ba4`.
- Worktree: `.claude/worktrees/feature-idle-fork`, created by this workflow.
- Plan: `plans/idle-fork/plan.md`. At feature completion it is archived to `docs/stories/idle-fork/`, then `plans/idle-fork/` is deleted.
- Source story: `docs/stories/idle-fork/story.md`, whose open question closes once this spec is approved.

## Scope

Add **Branch from here** on a recorded result, the idle fork workspace it opens, and that workspace's conversation, which can be continued but never runs anything. Approval, attempts, qualification and result semantics are unchanged, and a fork never changes Main, the source result, the source thread or the source's proposal line. Forking from a Main revision waits for Main acceptance, as the story says. A revision records its source result and that result's position, so the same fork operation serves it later with no change of meaning. Nothing here edits comfy-opt, Optimus or the roadmap.

## Settled decisions

### What a fork inherits, and from where

A forkable result is an attempt with a retained result, complete or interrupted, qualifying or not. A running attempt has no result yet, so forking it is refused in words. The fork request names the result by its attempt identifier and reads three things from the attempt's own record, never from the thread's or the proposal line's current tip:

- **Workflow and evaluation** are the run config version the attempt ran, identified by its commit. A fork never inherits a later draft that the source thread produced after that attempt.
- **Output references** are the attempt identifier and slot identifiers of the source result, which are handles. The fork copies no image bytes and no scores. A slot whose retained image is gone shows as unavailable, and a slot that was missing stays visibly missing.
- **Conversation position** is the position the attempt recorded when it was created. It is the only measure of how much conversation the fork inherits.

Reference bindings in the inherited run config resolve by reference identity against the project's references, which cannot be removed, and the fork copies no reference media. A reference whose file is gone shows as unavailable and is never substituted. References the operator attaches in the fork belong to the fork.

### How the conversation prefix is stored

The fork **copies** the inherited prefix into its own turn log. The fork's thread lives beside the Integration thread at `.git/trellis-studio/threads/<fork-id>/`, with the same record, turn log, `agent/` and `references/` layout. Its turn log begins with the source thread's first `N` records, copied verbatim, then one fork divider record. `N` is the recorded position's revision, `0` for an empty position, and `0` for an unknown one.

- **A prefix of a valid log is a valid log.** Every record after a reply's start refers to a start earlier in the same log, so a cut is well formed with no repair. A position recorded while a reply was streaming ends inside that reply, which the fork shows as partial, exactly as the parent showed it at that instant. The fork never continues it.
- **The divider is a record**, not a view-time annotation. It carries the origin: the source attempt identifier, the position as recorded, and what the fork did with it (prefix of `N` records, empty, or start of conversation with the reason). The fork's own conversation positions count its log, copied records and divider included, so the rule in `docs/model.md` holds unchanged for a fork.
- **The source is read, never written.** The fork reads the source thread's first `N` records and nothing after them, so a message sent in the parent later cannot reach the fork and a message in the fork cannot reach the parent. The thread's existing torn-tail repair truncates a log on first read, which is a write to the source. Slice design makes the fork's read of the source write-free, by using the loaded records or a read without repair.
- **An unusable position forks from the start.** An unknown position, as the story requires, and a recorded position larger than the source log now holds, which means records were lost, both give an empty prefix and tell the operator in words which case applies. The recorded position is never reinterpreted.

Why copy and not reference the parent's log. A copy reads through the same code as any thread, leaves the fork complete if the parent's log is later damaged, and needs no composition of two logs. The log is append-only text, so duplication costs little. A reference would couple every read of the fork to a second file that the fork does not own.

### Whether the agent's session continues or is rebuilt

The session is **rebuilt**, lazily, and never continued from the source's SDK session. Creating a fork touches no agent session.

- **How.** The fork's thread record starts with a fresh Trellis-generated session id and the session not established, as a thread with no messages does today. The fork's first message starts a new SDK session. That first request carries the fork's prefix, rendered by the agent module from the turn log through a typed prompt input, as prior conversation in operator messages, the agent's replies, and the notes of drafts it saved. Later messages resume that new session by id, exactly as the Integration thread does. A fork with an empty prefix sends nothing extra.
- **Why not continue.** A position is a count of Trellis turn log records, and the log holds no SDK entry identities. The SDK addresses a fork point by a transcript entry identifier (`resume_session_at`, with `resume_drops_turn` to validate the cut). No faithful mapping from a recorded count to an entry exists for any result already recorded, and building one would be a guess, which the story forbids. Capturing identifiers for future results would leave every existing result unforkable by continuation.
- **The log is the history of record.** `docs/architecture.md` makes the turn log, not the SDK transcript, authoritative. Continuing would make a fork depend on a transcript that compaction or retention may have changed, and the earlier spike left transcript access through compaction unverified.
- **The SDK's fork operations do not fit.** The closest provider capability is `fork_session`, which copies a transcript to a new session and can cut at an entry. The unmet requirements are the position mapping above and the transcript's location. The function finds files through the host process's `CLAUDE_CONFIG_DIR`, while Trellis sets that variable per project for the agent subprocess only. Pointing it at the project's directory would mean mutating the studio process's environment. Forking at resume time works with a per-call environment but still needs the entry identifier.
- **Trust.** The SDK transcript holds tool inputs and results that Trellis does not scrub. Copying it would replicate them into a second session file. A rebuild reads only the turn log, which is already the store the trusted-content boundary governs, so a fork adds no new place for a trusted value to land.
- **What it costs, accepted.** The fork's agent starts without the parent's tool results and reasoning, so it re-reads the inherited proposal version and references through its Trellis operations as any resumed thread must. The first reply carries the whole prefix. Both are consequences of the log being the history of record.

Creation therefore needs no agent, network or SDK, cannot fail because the agent is unavailable, and is safe to retry. How faithfully the real agent continues a conversation from a rendered prefix is checked only in an authorized smoke test, because routine tests substitute the agent runtime.

### The fork's proposal line

The fork gets its own proposal line, `refs/trellis/proposal/<fork-id>`, created pointing at the commit of the inherited run config version. The workspace opens showing that version unchanged. An instruction in the fork saves a new version whose parent is that commit, with the same compare-and-swap rule as the Integration line, so it moves only the fork's ref. Creating a ref never moves another ref, the working tree, the index or the checked-out branch.

This changes one sentence of the storage section of `docs/architecture.md`. The Integration line starts at its first version and shares history with nothing. A fork's line descends from the version it was forked at, which keeps the inherited version reachable and its provenance in Git ancestry. Git supplies the ancestry, and Trellis supplies only which commit a fork starts from.

### Identity, idempotency and crash safety

- **Request key.** The fork command carries a request identifier generated by the client when the operator acts. Two operator actions on one source carry two identifiers and make two workspaces. Retrying one action, including after a restart or a double click, carries the same identifier and returns the same workspace.
- **Workspace id.** Trellis derives the workspace's opaque identifier deterministically from the request identifier, so a retry addresses the same paths. The same request identifier with a different source is refused in words and changes nothing.
- **Record last.** The fork's record `fork.json` is written last, atomically. It holds the request identifier, the origin (attempt identifier, run config version commit, position as recorded and the prefix decision), the display title and the creation time. A fork that crashed before its record is never shown. The retry with the same request identifier completes it at the same paths, replacing whatever the interrupted attempt left, and touching only paths named by that workspace id. A directory without a record that no retry claims is ignored and logged once by name, as attempt directories are.
- **Serialized.** Lookup of an existing fork, creation and the record are one decision under one fork-store lock, so two simultaneous requests with one identifier make one workspace.
- **Stable address.** The workspace opens at `/forks/:forkId`, decided by the backend like every location, recorded as the last viewed location, and reopened from the project root. The origin link resolves to `/results/:attemptId` for the recorded source. The title is a label: renaming the fork changes only the title in the record, and the address, origin and thread do not move. Acceptance criterion 7 names a rename, so this feature includes that one command and no other branch management.

### Idle means no execution path

A fork starts idle and stays idle in this feature. **Approve and go**, **Run again** and every other execution command are neither offered in a fork nor accepted for a version on a fork's line, and refuse with a reason in words. The studio's set of mutating routes that can start a render does not grow, and the fork routes are asserted to be outside it. The agent in a fork has the same tool allow-list as in Integration, which has no launch capability, and its draft operation writes only to the fork's line. The fork command reads the attempt record, the proposal commit and the source log, and writes only the fork's own directory and ref. It never calls the engine adapter or contacts ComfyUI.

### Failure

A fork that cannot complete names its cause in words, leaves the source, Main and the project unchanged, creates nothing a later view would show, and allows the same request to be retried. Causes the studio must distinguish: the source is not a recorded result, the attempt is still running, the run config version's commit is unreadable, the source thread's log is unreadable when the position needs it, and the fork's files cannot be written. Failure text is classified before display, and Git's or the filesystem's raw text is never shown or logged.

### Views and layout

- **Branch from here** appears on a recorded result's view, offered when the server says the result is forkable. Main revisions gain it when Main acceptance merges.
- **The fork workspace** shows its title, one linked origin ("Forked from <result>"), the inherited proposal version, the inherited output slots with their available or unavailable state, the conversation with the fork divider at the recorded position, and the notice when the position was unknown. Its status reads **Idle**. Its conversation panel shows the fork's thread and its composer sends to it.
- **The sidebar** lists each fork with its title, origin and status. The sidebar and workspace layout is the one `docs/intent.md` describes and the Main acceptance feature builds. The sidebar slice here follows that layout slice.
- **Events.** Creating or renaming a fork is announced on the project event stream, and an open client converges on durable state after a reconnect.

## Constraints

- Substitute at the engine boundary and the agent runtime only. Routine tests drive the real routes and real Git, and use the existing substitute engine shaped to produce results, including one with a recorded position, one recorded before positions existed and one cut mid-reply.
- No new persisted file outside the Git directory and no database.
- Both this feature and live baseline change the result view, and Main acceptance changes the layout. The slice that touches a shared surface rebases onto whichever merged first.
- A real agent call, to judge how the real agent continues from a rendered prefix, needs the lead's authorization for that specific run.

## Acceptance evidence

The story's ten criteria each need a test at the cheapest level that can expose them. The ones that need more than one request:

- **3, unknown and out-of-range positions.** A result recorded without a position and one whose position exceeds the log both fork from the start with the matching notice.
- **4, isolation.** A message sent in the parent after the fork point, including while the fork exists, never reaches the fork's log, and a message in the fork never reaches the parent's, checked on disk and in both views.
- **5, proposal.** An instruction in the fork saves a version on the fork's line only. The Integration ref, Main and the source attempt record are byte-identical before and after.
- **6, idempotency.** The same request identifier, repeated and after a restart, returns one workspace. A crash between the copy and the record leaves nothing visible, and the retry completes it. Two identifiers make two.
- **7, reopen.** The fork and its origin reopen from their addresses after a rename and a restart.
- **9, no render.** A full drive of forking, viewing, renaming, messaging and every agent tool leaves the engine adapter's launch count unchanged.
- **10, trust.** A planted value in the engine's message text, a workflow widget value or an attempt input appears in no fork record, copied log, response, error or log.

## Completion

Feature completion reconciles the owners, for the lead to approve.

- `docs/architecture.md`'s storage section records the fork thread layout, the descendant proposal line and the rebuilt session. This feature's session updates it once the lead approves this spec, because it settles a durable decision there.
- `docs/model.md` records what a fork's prefix and divider mean for conversation position.
- The story's open question is deleted once this spec is approved.
- The roadmap is the lead's to reconcile, and nothing here edits it. Feature completion reports whether its idle fork entry needs a change.
