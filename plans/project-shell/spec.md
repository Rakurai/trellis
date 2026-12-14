# Specification: Create and reopen a project in the studio

## Source

- Story: `docs/stories/project-shell/story.md`, copied from the draft `.scratch/project-shell/story/story.md` on 2026-12-14 and edited during intake. The story owns outcome, behavior and acceptance criteria.
- Feature branch: `feature/project-shell/main`, cut from `reset/trellis-studio` (identical to `main`) at `6f6a857e4decdbb9509891ea136970bcabe942e9`.
- Slice plan: `plans/project-shell/plan.html`. On completion it is archived to `docs/stories/project-shell/`.

## Scope

The story's behavior and its seven acceptance criteria apply unchanged. This specification adds the implementation agreements below. It changes no established behavior, because the repository holds no implementation.

## Agreements settled at intake

- **Directory choice.** The operator types a path, with a suggested default such as a `trellis-projects/` folder under their home directory. No server-side folder browser.
- **Project identity.** A Trellis project is a Git repository root with a Trellis marker file, committed in the initial commit that project creation makes. A repository without the marker is refused as not a Trellis project. The marker's name and format are a slice-design choice.
- **Already open.** A project is open elsewhere when another running studio process holds its lock. The lock lives in the working directory and is not committed. A lock left by a dead process is detected and does not block opening.
- **Per-user record.** The studio keeps the last open project in a file under `~/.trellis`. A project path given at startup takes precedence. The in-project file records the last viewed location. `docs/architecture.md` records this as the one exception to project-local state.
- **Failure messages.** Missing, unreadable, non-project and already-open directories each have a distinct message in words that names what the operator can do next. A non-empty target directory for creation leaves its files untouched.

## Constraints

- Structure follows `docs/architecture.md`: FastAPI and Pydantic loopback-only backend, generated TypeScript API types, React with Vite, Material UI, React Router and TanStack Query.
- Project state lives where `docs/architecture.md` places it. Nothing depends on `optimus`, `comfy-opt` or ComfyUI.
- Layout and states follow the Round 2 boards in `docs/design/mockups/`, at 1440 × 900.
- The first slice that establishes each toolchain records its validation commands in `docs/agents/workflow.md`.

## Deferred

None. A folder picker belongs to a later feature if typing a path proves inadequate.
