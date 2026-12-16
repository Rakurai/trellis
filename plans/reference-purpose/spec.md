# Reference role: specification

Status: draft for the lead's approval, 2026-12-16.

- Story: `docs/stories/reference-purpose/story.md` (drafted in project planning on 2026-12-16 and revised at intake).
- Feature branch: `feature/reference-purpose/main`, from `main` at `e42fec8`.
- Slice plan: `plans/reference-purpose/plan.md`, retained in `docs/stories/reference-purpose/` at completion.

## Outcome

Each reference carries a role from a fixed list. The Studio Agent reads that role, so it can tell references apart and bind them to workflow inputs without reading operator-authored text. The Studio Agent only turns the operator's requests into backend actions (Jason, 2026-12-16), and the role is input to that translation, not a judgment the agent makes.

## Requirements

- **R1 Vocabulary.** A role is one of `subject`, `structure`, `pose`, `palette`, `style`, `texture`, `other`, or `unassigned` for a reference that has none. The set is closed and defined once in the backend. The OpenAPI document and generated frontend types carry it, so the form and the agent read the same list.
- **R2 Attach.** `POST /api/project/references` takes a required `role` field beside `purpose`. A missing value, or one outside the assignable roles (`unassigned` is not assignable), is refused with `reference_invalid` in words, and nothing is stored. The free-text purpose is unchanged.
- **R3 Stored record.** The reference metadata gains `role`. A stored record without one, including every reference attached before this feature, reads as `unassigned`. No migration rewrites existing files.
- **R4 Change a role.** A new operator-only route sets the role of an attached reference to an assignable value. It is idempotent, rejects unknown references and values like R2, and replaces the metadata atomically. The agent has no operation that changes a role.
- **R5 Agent listing.** `list_references` returns `{id, media_type, role}` per reference. The projection is built field by field, like the existing ones, so purpose, filename and size still never reach it. The tool description says the role tells references apart and that the agent should still ask the operator when roles do not settle which reference to use.
- **R6 Isolation from runs.** A role is not part of the run config, a proposal version, an attempt record or the engine binding. Changing a role changes none of them.
- **R7 Studio.** The attach form offers the roles as a required choice. The reference list shows each role and lets the operator change it, and an unassigned reference is visibly marked.

## Constraints

- Trellis consumes the comfy-opt and optimus contracts unchanged (Jason, 2026-12-16: Trellis is a runner that exercises optimus). The engine binding keeps carrying the free-text purpose.
- The trusted-entry boundary holds: the agent sees no operator-authored text through the reference listing. The role is a closed value, so it needs no outbound screen.
- Validation follows the primer's policy. Capability test areas this feature can affect: `tests/test_references.py`, `tests/trusted/test_agent_evidence.py`, `tests/test_agent_tools.py`, `tests/test_agent_operations.py`, and the frontend `References` and `ProposalForm` tests. `app.py` is a hub module, so the slice tip widens to the feature set when it changes.

## Acceptance

The story's six acceptance criteria, traced to R1 to R7.

## Open for the lead

- The role list itself (R1). Proposed from the roles references play in image workflows. Changing it later is a one-line backend change plus regenerated types, but existing references would keep their stored role.
