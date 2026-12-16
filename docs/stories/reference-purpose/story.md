# Tell references apart by a closed role

## Outcome

The operator gives each attached reference a role from a fixed list, such as structure or palette. The Studio Agent reads that role through its reference listing, so when several references are attached it can propose which reference feeds which workflow input without the operator naming each one in chat. The agent still reads no text the operator wrote.

## Context

Trusted entry (PR #218) removed the operator's free-text purpose from what the agent reads, because that purpose is operator-authored text. References now reach the agent as an id and a media type only, so the agent cannot tell several references apart. The Studio Agent only turns the operator's requests into backend actions. A role helps it carry out "use the palette reference for the colour input" without the operator restating which file that is.

## Behavior

- Attaching a reference asks for a role chosen from a fixed list, alongside the free-text purpose it asks for today. The list is: **subject**, **structure**, **pose**, **palette**, **style**, **texture** and **other**.
- The free-text purpose stays. The operator sees it beside the reference, and it still travels with a binding into the engine as today. Only the role reaches the agent.
- A reference attached before this feature has no role. It shows as unassigned until the operator gives it one. The operator can change a reference's role at any time.
- The agent's reference listing gives each reference its id, media type and role, where an unassigned role is the word `unassigned`. The listing still carries no purpose, filename, size or other operator-written text.
- A role is a property of the reference, not of a run. Changing it does not change a saved proposal version or an approved run.

## Acceptance criteria

1. Attaching a reference requires a role from the fixed list, and a request with any other value is refused in words and stores nothing.
2. The agent's reference listing shows each reference's role, and `unassigned` for one that has none.
3. The agent's reference listing carries no purpose, filename, size or other operator-authored text.
4. The operator can set or change the role of an attached reference, including one attached before this feature, and the change shows in the studio and the agent's listing at once.
5. Changing a role leaves every saved proposal version, approved run and the bindings sent to the engine unchanged.
6. With two references whose roles differ, a fake agent that binds by role can draft a proposal binding each to the intended slot without the operator naming files.

## Scope boundaries

- Excludes more than one role per reference.
- Excludes adding the role to the run config or the engine binding. The engine contract is unchanged.
- Excludes an operator-defined list of roles. A change to the fixed list is a later decision.
- Excludes reading or analysing image content to suggest a role.
