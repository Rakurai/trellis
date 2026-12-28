# Trellis Studio

Trellis is a local browser view of Optimus projects. Read docs/PRD.md and docs/architecture.md.
Use the Round 2 mockups in docs/design/mockups for layout. The PRD governs behavior.
The sibling Optimus repo owns docs/caller-contract.md, docs/plugin-contract.md and the types in src/clo/models.
Use the clo CLI for state and operations. Trust its actions, forms, reported files and watch path.
Store only conversations, drafts and attachments. Only explicit operator actions launch work.
Keep the Studio agent to inspection and drafting. Use the Claude Agent SDK.
Prefer established packages and simple code. Surface actual errors. Skip migrations and compatibility layers.
Work locally. Give independent workers separate worktrees. Merge checked work into local main.
Run uv sync and npm --prefix web ci to set up. Use npm --prefix web run build to build the UI.
With clo on PATH, run uv run trellis-studio --port 8770.
Check uv run ruff check, uv run mypy, npm --prefix web run lint and npm --prefix web run typecheck.
Regenerate browser types with npm --prefix web run openapi and npm --prefix web run generate:api.
Use targeted checks only. Exercise the first real change as soon as the applications connect.
