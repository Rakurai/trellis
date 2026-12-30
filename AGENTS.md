# Trellis Studio

Read docs/PRD.md and docs/architecture.md. docs/history/ is historical only.
Loam owns Contracts 1–3 under ../loam/docs/contracts/. Optimus owns Contract 4 in ../optimus/docs/contracts/.
Use the Loam reader for evidence and its service client for operations. Never interpret Loam storage.
Use clo only for optional exploration. Keep ordinary work usable without Optimus.
Trellis owns tabs, drafts, conversations, attachments, workspaces and presentation.
Only explicit operator approval starts work. Limit agent tools to inspection and drafting.
Trust sibling applications. Avoid migrations and format versions. Preserve private SDK session data.
Keep private inputs, identity and local notes outside this repository. Work on local main, no pushes.
Use isolated worktrees for substantial delegated coding. Check lint and types before merging.
Use the shared editable environment. See README.md for standalone development setup.
For standalone development use make setup and make check-fast. Use the venv directly so uv does not prune the editable Loam install.
Build with npm --prefix web run build. Prefer focused checks and a single integrated exercise.

## Shared engineering standards

Read the program's [code](../trellis-program/docs/CODE_STANDARDS.md),
[documentation](../trellis-program/docs/DOC_STANDARDS.md) and
[test standards](../trellis-program/docs/TEST_STANDARDS.md) before editing.
Keep these rules in force across process changes. In an isolated worktree use
the program docs directory supplied with the assignment.
