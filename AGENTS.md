# Project guidance

Read `docs/agents/workflow.md` for repository choices and validation sources. Read `docs/CODE_STANDARDS.md` and `docs/TEST_STANDARDS.md` for design, implementation, and review; read `docs/DOC_STANDARDS.md` before prose edits. Use these committed documents as the project’s operative standards.

At assignment start, apply published and local-only entries in `docs/agents/overrides/accepted/` for the role, skills and standards in use. Supervisors consult `docs/agents/overrides/proposed/` for their role before dispatch.

## Document owners

- `docs/PRD.md` owns durable product purpose, users, behavior, vocabulary, interface contracts and acceptance scenarios across features, as target state. Optimus's product requirements own Optimus's behavior; the PRD says what Trellis must supply and read.
- `docs/architecture.md` owns approved engineering structure and architectural constraints, and describes what is built. Where it differs from `docs/PRD.md`, the PRD wins and the difference is a gap.
- `plans/roadmap.html` owns the order and outcomes of planned features, and the follow-up changes the sibling repositories need.
- `docs/stories/<slug>/story.md` owns the feature's outcome, behavior and acceptance criteria.
- `plans/<feature>/spec.md` owns the feature's approved implementation requirements and changes to established behavior.
- `plans/<feature>/plan.md` owns the feature's route through slices and spikes. Tentative later work is planning context.
- `plans/<feature>/notes.md` and `spike-results/` hold unresolved reasoning and supporting evidence.
- `docs/design/mockups/` is the visual reference for the studio workspace. `docs/PRD.md` governs where a board differs.

The slice issue selects an increment and its acceptance criteria against the feature specification and applicable repository docs. Read those owners before design or implementation. Setup placeholders identify missing decisions, not approved requirements.

## Documentation and execution

Put temporary documents in the checkout’s gitignored `.scratch/<scope>/<purpose>/`. Use the feature, issue, PR or sprint as the scope and name files for their contents. Reserve a meaningfully named purpose directory exclusively (`mkdir` without `-p`); add a random suffix when it already exists or concurrent writers are expected.

Outcomes and tests provide evidence, not authority to redefine requirements. The repository primer records branch, tracker and validation choices. The implementor supplies workers with their assignment and applicable workflow guidance.

## Sibling repositories and authorization

`optimus` and `comfy-opt` are separate repositories. Do not change them from work in this repository; record the change they need in the sibling ledger in `plans/roadmap.html`. Filing an issue in a sibling tracker needs the engineer’s authorization each time; draft the body under `.scratch/` first.

When an implemented capability changes which coding or testing conventions apply, use `poc:standards-compilation` to reassess the affected guidance. If the skill is unavailable, return the evidence and affected standards to the engineer. Editing the standards requires engineer authorization for that correction.

Ordinary bounded maintenance may proceed under project standards and existing authorization. For active slice work, publish only what your assignment authorizes:

- A designer publishes the in-scope task breakdown.
- An implementor pushes the slice branch and opens the slice PR into the feature branch.
- A worker pushes its task branch only when the assignment says so.

Creating GitHub labels, issues or remotes requires the engineer’s authorization. Merge requires the lead’s authorization, or a delegation the workflow primer records (its **Feature PR merge** and **Planning PR merge** rows).
