# Idle fork notes

Working notes. `plans/idle-fork/spec.md` governs, and these hold unresolved reasoning only.

## Open, can wait

- **Prefix size.** A long Integration conversation makes the first fork reply carry a large rendered prefix. The spec does not summarize it, because a fork inherits the exact conversation. If a real long prefix exceeds the model's context, the first reply fails as any reply does and the operator sees the existing failure text. Revisit if the authorized smoke test or later use shows it matters. Candidates then are a typed cap with a stated omission, or a recorded summary the operator can see.
- **Torn-tail repair on read.** `IntegrationThread._read` truncates a torn final record on first load. The fork must read the source write-free. Slice design chooses between the loaded records and an unrepaired read, and confirms the choice with a test that compares the source directory before and after.
- **Fork of a fork.** A fork holds no results in this feature, so nothing in it can be forked. Exploration will give it attempts and this question returns then, with the position meaning already settled by the copied-log rule.
- **Fork from a Main revision.** A revision records its source result's attempt identifier and conversation position as the attempt recorded them, so the same fork operation applies. Confirm this when Main acceptance merges.

## Evidence behind the session decision

- `src/trellis_studio/conversation_position.py` defines a position as a count of turn log records. The log records message, reply, text, stop, draft-note and end records and carries no SDK identifiers.
- `claude-agent-sdk==0.2.193` offers `resume_session_at` with `fork_session`, optionally validated by `resume_drops_turn`, and an offline `fork_session(session_id, up_to_message_id=...)`. Both address entries by transcript UUID. The offline function locates transcripts through the studio process's `CLAUDE_CONFIG_DIR`, not the per-project directory that `build_options` passes to the agent subprocess.
- `docs/design/studio-spec.md` lists transcript access through compaction and exact fork positions as unverified, and the baseline proposal spike settled only that threads restore from the turn log and resume by session id.
