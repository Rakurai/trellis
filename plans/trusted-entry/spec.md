# Trusted entry: specification

Source: `docs/stories/trusted-entry/story.md`, approved by the project planner on 2026-12-16 (tracked copy, edited in this branch). Feature branch `feature/trusted-entry/main` at `.claude/worktrees/feature-trusted-entry`, created by the workflow from `main` at `57f245d`. The plan is `plans/trusted-entry/plan.md`, archived beside the story at completion.

Anchor: the operator can register confidential text locally and discuss its public handle; Trellis keeps the value out of agent inputs, newly persisted conversations and diagnostics.

## Requirements

Behavior and acceptance are the story's. Implementation requirements this feature adds:

- **R1 Storage.** A trusted value is stored in the operating system's credential store through the `keyring` library, not in a Trellis-built vault. The store entry is keyed by a per-project random identifier and the handle name. The identifier lives under `.git/trellis-studio/`, so moving the project directory keeps its handles and cloning or restoring the repository does not bring values with it. The handle names live in a project-local record under `.git/trellis-studio/` so the list needs no store enumeration. A handle whose store entry is missing reads as unresolved and is explained in words. When no usable credential store exists, registration is refused with an explanation and the rest of the studio works. No value is written to a file Trellis owns.
- **R2 Entry endpoint.** The value arrives only in a JSON request body. Its validation errors, server errors and request logging are converted so that none carries the input, following the spike's safe patterns (`spike-results/exp4_entry_endpoint.py`). Responses carry the handle and a fixed outcome only.
- **R3 Outbound check.** One boundary checks the text that is assembled for each agent call, by exact match against all registered values, before the agent runtime sees it and before the message is stored. It covers the Integration send path, the fork send path, fork replay when a session is rebuilt, and tool results. A match refuses an operator message with a generic explanation and persists nothing. A match in inherited replay content withholds that content from the new session without rewriting the stored thread. A match in tool output is withheld by the projection that produced it.
- **R4 Diagnostics.** Raw SDK and runtime diagnostic text is suppressed at its source: the SDK logger's error text and the exception text of a malformed-output failure are replaced by a classified failure before display or logging. The spike found both carry content (`exp3_runner_errors.json`). Logs name operations and failure classes only.
- **R5 Projections.** Everything the agent can read is a typed allowlisted model with no free-text field. A field the operator or an engine authored (filenames, purposes, fork titles, engine messages, widget text, host paths) is never included, and the existing `list_references` is tightened under the same rule. A new read operation exists when it answers a distinct question.
- **R6 Isolation unchanged.** The agent keeps its current isolation configuration, which the spike showed leak-free. This feature does not widen its tool set beyond the operations named in the plan.

## Constraints and context

- Architecture's Studio Agent and trust section owns the agent's isolation. Slice completion that changes what the agent can call updates that section and the "Agent diagnostics and input paths" unresolved item, so the feature records which projections are now safe.
- Fakes substitute the SDK and the credential store in routine tests. The spike's real call is not repeated in routine validation.
- comfy-opt's handle resolver and redaction are not required and not assumed. No run consumes a trusted value.

## Deferred

- Trusted files and images. Revisit when a consumer and a storage design exist.
- Protection for encoded forms of a value. Revisit when a real boundary requires one.
- A length floor or noise rule for common values. Revisit if noisy matches become a usability problem.
