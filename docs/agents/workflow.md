# PoC workflow

This primer owns repository-specific choices. Setup resolves values from repository evidence and the engineer's selections. Unresolved values are not permission to guess. Executable tooling owns command flags and settings.

| Choice | Value |
| --- | --- |
| GitHub repository (`host/owner/repo`) | `github.com/Rakurai/trellis`, private. Creating further labels or issues needs the engineer's authorization. |
| Default branch for feature integration | `main` |
| Issue relationships | Native sub-issues and blocking dependencies. Writes verified on this repository on 2026-12-08: `gh issue create --parent <n> --blocked-by <n,n>` created the links, and `gh api repos/Rakurai/trellis/issues/<n>/sub_issues` and `.../issues/<n>/dependencies/blocked_by` read them back. Re-verify before the first issue write after the 2026-12-14 reset. Body links are not used. |
| Feature branch convention | `feature/<slug>/main` |
| Slice branch convention | `feature/<slug>/slice-<issue-number>` |
| Feature planning directory | `plans/<feature>/` (`spec.md`, `plan.md`, `notes.md`) |
| Project roadmap surface | Repository HTML. |
| Project roadmap editable source and published view | `plans/roadmap.html`, assets in `plans/roadmap-assets/`. Edited in place and not retired. No separately hosted view. |
| Feature stories | Repository Markdown, `docs/stories/<slug>/story.md`. No Jira project. |
| Feature slice plan surface | Repository Markdown, `plans/<feature>/plan.md`, under the accepted `plan-authoring` override. A feature planned before 2026-12-14 keeps its `plan.html` and assets until it completes. |
| Feature plan retention | At feature completion, archive `plan.md` (or a legacy `plan.html` with its relative assets) beside the story in `docs/stories/<slug>/`, verify the archive, then delete `plans/<feature>/`. Spike evidence lives in `spike-results/`. |
| Slice merge policy | Merge reviewed slice PRs into the feature branch automatically under a feature delivery request. A request that explicitly asks to inspect each slice PR still holds. |
| Delivery orchestration | One interactive session per feature performs the feature planner and implementor roles and is the only agent that dispatches. It uses subagents for slice design, coding and independent review. Those subagents do not fork or delegate further, so depth stays at two. Research a leaf needs is requested from the orchestrator. The engineer decides whether the orchestrator's context has become a constraint. |
| Granularity trial (next feature only) | Slice design may assign one worker to a linear chain of dependent tasks instead of one worker per task. The orchestrator records the agent count and wall-clock time per slice in the feature PR. Remove this row once the engineer records the result after that feature. |
| Human gates | Feature intake and spec approval, including the story. Any decision that changes agreed behavior, scope or authorization. Authorizing a real render or paid-endpoint run. Filing in a sibling tracker. Feature PR approval and merge into `main`. Design, implementation, independent review and slice merges run unattended while the review is clean and the project suite is green. |
| Code ownership in design and review | For a substantial capability, name the provider and the behavior Trellis must supply in the existing feature or slice plan. When proposing a custom implementation of common functionality, identify the closest established option examined and the specific unmet requirement or demonstrated integration cost. The independent reviewer checks that choice against the implementation and requests changes for avoidable duplication. Routine use of an established API needs no alternatives report. |
| Jira, Confluence, Groundwork | Not used. Sprint planning and review are unavailable. |
| Sibling trackers | optimus: `bmw.ghe.com/TechOfficeUSA/BMW.TOUS.Agent.Optimizer`, issues labeled `enhancement` and `ready-for-agent`. comfy-opt: `github.com/Rakurai/comfy-opt`. Filing in either needs the engineer's authorization each time. |
| Upstream tracking issues | A Trellis-side issue per filed sibling request, label `upstream`, linking the sibling issue by URL because native dependencies cannot cross hosts. Slices that need the change are natively blocked by it. |
| Pause label | `poc:paused` |
| Validation command sources | Python, from the repository root (`uv sync` installs): `uv run ruff check`, `uv run mypy`, `uv run pytest`. Frontend, from `web/` (`npm install` installs): `npm run typecheck`, `npm run lint`, `npm test`, `npm run build`, `npm run check:api`. End to end, from `web/`: `npx playwright install chromium` once (network), then `npm run test:e2e`. |
| Validation tiers | Run the cheapest tier that can expose the failure, and run each tier once per level. **Task:** the task's own tests, `ruff check` and `mypy` on touched Python, `typecheck` and `lint` for touched frontend files, and a focused `uv run pytest <paths>` or `npm test -- <paths>` for the touched area. **Slice tip:** the orchestrator runs the full mechanical set once on the combined tip: `uv run ruff check`, `uv run mypy`, `uv run pytest`, `npm run typecheck`, `npm run lint`, `npm test`, `npm run build`, `npm run check:api`. **Browser:** `npm run test:e2e` is run only by the independent reviewer, once, after the tip is green. A task or its issue never lists it as a completion criterion, and neither a worker nor the orchestrator runs it. A task may author an end-to-end spec when the slice design calls for one, and the reviewer's run is its first execution. A spec that fails goes back as a finding for a worker to fix. |
| Validation environment/cost boundaries | Routine checks use fakes at the Optimus, comfy-opt, ComfyUI and agent boundaries and need no further authorization. Tests that use a real render, a real workflow engine or a paid endpoint are marked as smoke tests and run only when the engineer authorizes that specific run. |

These branch defaults apply to new features; active work retains its actual branch names. Slice issues identify their actual feature and slice branches and planning directory. Native issue relationships are preferred; body links use the plugin's issue contract. A generic ready label is not proof of an approved breakdown or available dependency.

Credentials remain in existing credential stores and machine paths in personal settings. Personal preferences cannot override shared policy. `AGENTS.md` owns document responsibilities.
