# Trusted entry: slice plan

As of 2026-12-16 · branch `feature/trusted-entry/main` at `271920c` · spec `plans/trusted-entry/spec.md` · archive destination `docs/stories/trusted-entry/`

## Outcome

The operator registers confidential text locally and discusses its public handle. Trellis keeps the value out of agent inputs, newly persisted conversations and diagnostics, and the agent reads project evidence only through projections with no free text.

## Route

### Register a trusted value and keep it out of the agent's input · Accepted

Capability: the Studio form and loopback endpoint, credential-store storage with handle names, the outbound check on the Integration send path, the fork send path, fork replay and tool results, suppression of raw SDK diagnostic text, `list_trusted_handles` for the agent, and the notices about pasted-before-registering values and common values. Covers acceptance criteria 1 to 5, 7 to 10 for the paths that exist.

Issue: #205 (children #206, #207, #208), PR #209, merged 2026-12-16. Independent review supported it with no blocking findings.

### Expose recorded evidence safely · Authorized

Capability: tighten `list_references`, and add safe read operations for recorded results, Main revisions and forks. Covers criterion 6 for those.

Issue: published after slice 1 merged. Requires: slice 1, accepted.

### List installed resources · Tentative

Capability: installed node types and models from ComfyUI as names and versions. Media listing moved into slice 2's reference projection.

Requires: slice 2 for the projection pattern. ComfyUI reachability is needed to verify discovery.
