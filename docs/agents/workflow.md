# PoC workflow

This primer owns repository-specific choices. Setup resolves values from repository evidence and the engineer's selections. Unresolved values are not permission to guess. Executable tooling owns command flags and settings.

| Choice | Value |
| --- | --- |
| GitHub repository (`host/owner/repo`) | `github.com/Rakurai/trellis`, private. Creating further labels or issues needs the engineer's authorization. |
| Default branch for feature integration | `main` |
| Issue relationships | Native sub-issues and blocking dependencies expected on github.com; the installed `gh` offers `--parent`, `--blocked-by` and `--blocking`. The sub-issue and dependency endpoints respond on this repository (verified read-only on issue 1). Write support is not yet exercised; use body links only if native writes fail. |
| Feature branch convention | `feature/<slug>/main` |
| Slice branch convention | `feature/<slug>/slice-<issue-number>` |
| Feature planning directory | `plans/<feature>/` (`spec.md`, `plan.md`, `notes.md`) |
| Project roadmap surface | Local Markdown, `docs/roadmap.md`. Edited in place; not retired. |
| Feature slice plan surface | Local Markdown, `plans/<feature>/plan.md`. |
| Feature plan retention | The feature's planning directory is deleted at completion; Git history is the archive. Spike evidence lives in `spike-results/`. |
| Jira, Confluence, Groundwork | Not used. |
| Sibling trackers | optimus: `bmw.ghe.com/TechOfficeUSA/BMW.TOUS.Agent.Optimizer`, issues labeled `enhancement` and `ready-for-agent`. comfy-opt: `github.com/Rakurai/comfy-opt`. Filing in either needs the engineer's authorization each time. |
| Upstream tracking issues | A Trellis-side issue per filed sibling request, label `upstream`, linking the sibling issue by URL because native dependencies cannot cross hosts. Slices that need the change are natively blocked by it. |
| Pause label | `poc:paused` |
| Validation command sources | `pyproject.toml` tool configuration, run through `uv`: `uv run ruff check`, `uv run mypy`, `uv run pytest -m "not smoke"`. Formatting is not enforced by a command; layout stays as written. |
| Validation environment/cost boundaries | The three routine commands need no further authorization and use only fakes. Tests marked `smoke` use the real `clo`, `comfy-opt`, ComfyUI and LLM endpoints, and run only when the engineer authorizes that run. |

These branch defaults apply to new features; active work retains its actual branch names. Slice issues identify their actual feature and slice branches and planning directory. Native issue relationships are preferred; body links use the plugin's issue contract. A generic ready label is not proof of an approved breakdown or available dependency.

Credentials remain in existing credential stores and machine paths in personal settings. Personal preferences cannot override shared policy. `AGENTS.md` owns document responsibilities.
