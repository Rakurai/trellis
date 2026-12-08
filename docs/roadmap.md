# Roadmap

Features are listed in intended order. Each is a candidate until it has a specification under `plans/<feature>/`. Slices are planned per feature, not here.

comfy-opt has no code yet and is building toward its own route in its `docs/roadmap.md`. Features that need it name the comfy-opt feature they wait on. The lifecycle core does not wait: it develops against optimus alone.

## Features

| # | Feature | Outcome | Needs |
| --- | --- | --- | --- |
| 1 | Integration-contract spike, part A (optimus) | Run `clo status`, `history`, `show`, `scaffold-check` and a halt against optimus's `invoice-extractor` example. Record which outputs are machine-readable, how a halt, stop and resume appear, and whether `clo` exposes a version. Evidence goes in `spike-results/`, and real output becomes the fixtures for the fake tools. | Nothing |
| 2 | Single-chain lifecycle and supervision | Start, detach and reattach, interrupt behavior, halt classification by operator action, retry or alert, and state derived from git. Runs survive their front ends, which settles the supervisor process model. Allows one `optimize` per target at a time, because concurrent runs corrupt each other, and cleans up the branch and worktree a signal leaves behind. Developed and tested against optimus and the fake tools. **Delivered**; semantics in `docs/model.md`. | Feature 1; optimus requests marked in the ledger |
| 3 | Resource manager | Start or attach to ComfyUI, check health, verify the MCP server and VLM endpoint, serialize queue access, place endpoint tiers and credentials, and run the startup compatibility guard. | Feature 1 |
| 4 | Task intake | Wrap import, goal spec, trusted sidecar and axis tuning, ending at the human-confirmed setup gate. | comfy-opt import and goal loader (their feature 2) |
| 5 | Results and export | Winner selection with an override, `comfy-opt export`, a run report and links to the commit trail. | comfy-opt export round trip (their feature 4) |
| 6 | Integration checkpoint (spike B) | Run the real `comfy-opt` CLI and one authorized live chain on a real ComfyUI. Replace fixtures that drifted, and settle the `comfy-opt` rows of the ledger. | comfy-opt walking skeleton (their feature 3), Features 2 to 5 |
| 7 | Viewer GUI | A read-only local web app: tasks, chain history, iteration results with images and video, metrics, evaluator prose, the commit trail, and textual diffs of surfaces and the API workflow. Chooses the frontend framework by spike. | Features 2 and 5 |
| 8 | Control GUI | Setup, setup-gate confirmation, start, stop, resume, winner selection and export from the web app. | Features 4 and 7 |
| 9 | Cross-chain exploration | Several chains on one target, winners compared. After version one. | Feature 8 |
| 10 | Setup automation | Agent-assisted model-family selection and goal axes. After version one. | Feature 8 |

Video results appear in the viewer only once comfy-opt's video evaluation exists (their feature 10).

## Changes needed in sibling repositories

The sibling repository's tracker owns each change and its conventions govern the request. Trellis requests only additive changes (new flags, fields, commands, outputs). A change that would break a frozen wire schema goes to the owner for a decision before a request is drafted. A request states the observed need, the behavior wanted, evidence from the spike, and acceptance criteria, so an agent in the sibling repository can implement it without reading Trellis. Filing a request needs the engineer's authorization each time, and the body is drafted under `.scratch/` first.

Status is `proposed`, `filed` or `landed`. A request becomes `landed` when the change is released and the real-tool contract test passes. Each filed request has a Trellis-side tracking issue that links the sibling issue by URL; the Trellis slices that need the change are blocked by that issue.

| Request | Sibling | Sibling issue | Status | Unblocks |
| --- | --- | --- | --- | --- |
| `clo status` reports a halted chain and populates `run_id` (the `-o json` output exists, but a halted chain reads as `running` with an empty `run_id`) | optimus | none | proposed; evidence in `spike-results/optimus-contract.md` | Features 2 and 7 |
| Resume an existing run branch non-interactively (a second `optimize` starts a new run) | optimus | none | proposed; evidence as above | Feature 2 |
| Stop cleanly on SIGTERM and SIGINT: restore the branch, remove the worktree, record the stop (optimus issues #53 and #54 do not cover it) | optimus | none | proposed; evidence as above | Feature 2 |
| `--version` on `clo` | optimus | none | proposed; confirmed absent | Feature 3 |
| Command listing the adapters `clo` can see (or Trellis checks in clo's environment instead) | optimus | none | proposed, optional | Feature 3 |
| Correct the `ProposerCheckObjection` docstring, which describes severity gating the code does not implement | optimus | none | proposed | None |
| Attach-mode log-capture shim (open item in comfy-opt) | comfy-opt | none | proposed | Feature 2 on a user-launched ComfyUI |
| Non-interactive import (comfy-opt's architecture already requires it) | comfy-opt | none | proposed; already committed in comfy-opt's architecture, so file nothing | Feature 4 |
| `comfy-opt export --iteration` winner override (open item in comfy-opt) | comfy-opt | none | proposed; already committed in comfy-opt's architecture, so file nothing | Feature 5 |
| Command to re-insert trusted descriptions into chain history for the owner (open item in comfy-opt) | comfy-opt | none | proposed | Feature 7 |

Trellis also absorbs comfy-opt's deferred user-ergonomics items: long-run UX, mid-chain goal edits, export winner selection, LLM credentials placement and the recommended VLM endpoint default. Narrowing comfy-opt to the adapter plus the workflow-shape CLI is done in its documents.

## Follow-ups from delivered features

- Lifecycle: a race between clearing a stale lock and a concurrent start can leave the lost run's orphan `clo` running and briefly allow two holders. Exactly one run still starts. Take it before any second front end can start runs. See `docs/model.md`.
- Lifecycle: `RunStatus.halt_message` carries `clo`'s text for the local operator, so the web API must decide what to serve.
- Spike A left the `success`, `revise` and `abandoned` outcomes, `CLO-Outcome` trailers and `show` output uncaptured; they need a capped real chain.
