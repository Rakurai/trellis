# Roadmap

Features are listed in intended order. Each is a candidate until it has a specification under `plans/<feature>/`. Slices are planned per feature, not here.

comfy-opt has no code yet and is building toward its own route in its `docs/roadmap.md`. Features that need it name the comfy-opt feature they wait on. The lifecycle core does not wait: it develops against optimus alone.

## Features

| # | Feature | Outcome | Needs |
| --- | --- | --- | --- |
| 1 | Integration-contract spike, part A (optimus) | Run `clo status`, `history`, `show`, `scaffold-check` and a halt against optimus's `invoice-extractor` example. Record which outputs are machine-readable, how a halt, stop and resume appear, and whether `clo` exposes a version. Evidence goes in `spike-results/`, and real output becomes the fixtures for the fake tools. | Nothing |
| 2 | Single-chain lifecycle and supervision | Start, detach and reattach, interrupt behavior, halt classification by operator action, retry or alert, and state derived from git. Runs survive their front ends, which settles the supervisor process model. Allows one `optimize` per target at a time, because concurrent runs corrupt each other, and cleans up the branch and worktree a signal leaves behind. Developed and tested against optimus and the fake tools. **Delivered**; semantics in `docs/model.md`. | Feature 1; optimus requests marked in the ledger |
| 3 | Resource manager | Attach to a ComfyUI the engineer launched (launching it is deferred), check health, verify the MCP server and VLM endpoint, place endpoint tiers and credentials, and run the startup compatibility guard. Whether Trellis also serializes queue access is decided by feature 8's evidence, not assumed here. | Feature 1 |
| 4 | Task intake | Wrap import, goal spec, trusted sidecar and axis tuning, ending at the human-confirmed setup gate. Creates a task, its first chain and the target the chain runs in. | comfy-opt import and goal loader (their feature 2) |
| 5 | Results and export | Per-chain winner selection with an override, `comfy-opt export`, a run report and links to the commit trail. Exposes the per-iteration scores, diffs and outputs that comparison reads, as operations shared by the CLI and API. | comfy-opt export round trip (their feature 4) |
| 6 | Integration checkpoint (spike B) | Run the real `comfy-opt` CLI and one authorized live chain on a real ComfyUI. Replace fixtures that drifted, and settle the `comfy-opt` rows of the ledger. | comfy-opt walking skeleton (their feature 3), Features 2 to 5 |
| 7 | Viewer GUI | A read-only local web app over registered targets: tasks, named chains, stable chain links, chain history, iteration results with images and video, metrics, evaluator prose, the commit trail, textual diffs of surfaces and the API workflow, and side-by-side comparison of two iterations, each traceable to its task, chain and iteration, with same-baseline shown for chains of one task. Chooses the frontend framework by spike (React-admin with Material UI first) and evaluates MLflow as an optional analysis view. Provable against existing histories, so it does not wait on live ComfyUI behavior. | Features 2 and 5 |
| 8 | Shared-capacity proof | Spike on a live ComfyUI. Check whether comfy-opt can attribute progress, output and cancellation to the submitting chain when two jobs overlap, and that stopping one chain cannot interrupt the other's render. Decides whether Trellis needs queue coordination beyond ComfyUI's own and whether a local index is warranted. Gates concurrent live rendering. Chain isolation needs no spike: see the note below. | Feature 6 |
| 9 | Studio control | Setup, setup-gate confirmation, and per-chain start, stop, resume and restart, with winner selection and export, from the web app. Independent actions per chain, and a second chain for a task from the same baseline. Includes a test that two clones of one baseline run, stop and recover independently. Concurrent live rendering needs feature 8. | Features 4 and 7 |
| 10 | Cross-chain exploration | Trellis proposes and schedules chains automatically and compares their winners. After version one. | Feature 9 |
| 11 | Setup automation | Agent-assisted model-family selection and goal axes. After version one. | Feature 9 |

Chains are isolated by clones, not by a spike. Everything `clo` writes is relative to its target repository (`.clo-worktrees/`, `clo/output/`, branches and worktrees in that repo's `.git`), and it keeps no temp, home or cache state, locks or ports, so two clones share nothing. Trellis's lock and run records live in the target too. The interference the contract spike saw was within one repository. How a clone records its task and baseline is a design decision for the studio features.

Video results appear in the viewer only once comfy-opt's video evaluation exists (their feature 10).

### Version-one milestone

Register two targets, launch independent chains, close and reopen the studio, and navigate back to both histories. Stop one chain while the other continues and produces its own output. Compare two outputs alongside their scores and git diffs, each traceable to its task, chain and iteration. For the same-task case, show that both chains began from the same baseline. The viewer part can be proven against existing histories before live queue and cancellation behavior is available.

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
| Attribute progress, output and cancellation to the submitting chain when two ComfyUI jobs overlap | comfy-opt | none | question, not yet a request; feature 8 establishes whether comfy-opt already does it | Feature 9 |

Trellis also absorbs comfy-opt's deferred user-ergonomics items: long-run UX, mid-chain goal edits, export winner selection, LLM credentials placement and the recommended VLM endpoint default. Narrowing comfy-opt to the adapter plus the workflow-shape CLI is done in its documents.

## Follow-ups from delivered features

- Lifecycle: a race between clearing a stale lock and a concurrent start can leave the lost run's orphan `clo` running and briefly allow two holders. Exactly one run still starts. Take it before any second front end can start runs. See `docs/model.md`.
- Lifecycle: `RunStatus.halt_message` carries `clo`'s text for the local operator, so the web API must decide what to serve.
- Spike A left the `success`, `revise` and `abandoned` outcomes, `CLO-Outcome` trailers and `show` output uncaptured; they need a capped real chain.
