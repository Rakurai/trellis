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
Check with uv run ruff check and uv run mypy, npm --prefix web run lint and npm --prefix web run typecheck.
Build with npm --prefix web run build. Prefer focused checks and a single integrated exercise.
