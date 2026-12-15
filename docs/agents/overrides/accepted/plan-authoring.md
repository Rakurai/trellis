# Override: plan-authoring

**Status:** local, decided by the engineer on 2026-12-14. Upstream issue not yet filed.

## Instruction

Write a new feature slice plan as Markdown at `plans/<feature>/plan.md`, with no assets, instead of repository HTML. The project roadmap stays HTML. The content rules in the skill still apply. Only the markup changes.

Shape of `plan.md`:

- A title line, then one line with the as-of date, the feature branch with its current commit, and the spec path.
- An **Outcome** section stated once.
- A **Route** section with one `###` heading per slice or spike, in recommended order. Each heading carries the name and its state label: Proposed, Proposed next, Tentative, Authorized, In progress, Accepted, Spike · done. Under it, the capability the slice contributes, its issue and PR links, a **Requires** line for each prerequisite with the party and input, and a **Finding** line for a concluded spike.
- Decisions that change the route follow the route, each with its options and their consequences. Settled ones are folded into the affected slices.

An existing feature keeps its recorded `plan.html` until it completes. Convert one only at the lead's request.

## Scope

The planner and implementor roles whenever they author or reconcile a feature slice plan.

## Evidence

The plugin offers only Jira or repository HTML for slice plans. This project has no Jira, and the engineer judged the HTML plan not worth its authoring and review cost per feature.

## Retirement condition

Retire when the plugin supports a Markdown slice plan. Then follow its shape. The archive step in the primer stays.
