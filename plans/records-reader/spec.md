# Spec: Cards from Optimus's records

- **Story:** `docs/stories/records-reader/story.md` (written from the lead's approved intake agreement, 2026-12-22).
- **Authority:** `docs/PRD.md` K1, K2, K3, K5, K6; Optimus `docs/caller-contract.md` sections on `clo history`, `clo show` and `clo evidence`, and the fixtures under Optimus `docs/fixtures/caller`.
- **Feature branch:** `feature/records-reader/main`, from `main` at `dbafb6c`. Worktree `.claude/worktrees/feature-records-reader`, created by this workflow.
- **Slice plan:** `plans/records-reader/plan.md`; retained at completion in `docs/stories/records-reader/`.

## Scope

Replace the card reading in `src/trellis_studio/cards.py` and its helpers, which parse `CLO-*` trailers and manifest files, with a reader that calls `clo history` and `clo show` and `clo evidence` through the existing Optimus adapter in `optimus.py`. Update the wire models and the web app's card views to what those calls return. Remove the trailer parsing and the file-layout evidence reading once nothing uses them.

## Decisions

- Card reading only (lead, 2026-12-22). The run lock, `run.err` and submit path stay until the change feature replaces them.
- Evidence reading belongs to this feature because a card cannot show images without `clo evidence` (roadmap ledger).
- Optimus is called through its command line by the adapter, and the contract's keys are used as published with no Trellis copy of closed sets.

## Validation

Tests use a fake `clo` that replays the contract fixtures. No real Optimus, comfy-opt or ComfyUI run. A fixture the contract lacks for a case is recorded in `notes.md` and tested with a minimal hand-written document shaped by the contract.

## Constraints

No card field from Git trailers. No Trellis ranking or derivation. No branch-name rules. Validation follows the primer's policy: `make check-fast` and named tests only.
