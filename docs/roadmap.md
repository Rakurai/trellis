# Roadmap

Features are listed in intended order. Each is a candidate until it has a specification under `plans/<feature>/`. Slices are planned per feature, not here.

## Features

1. **Integration-contract spike.** Run `clo status`, `history`, `show` and the `comfy-opt` CLI against a real experiment target. Record which outputs are machine-readable today, which need `--json` or non-interactive changes, how a halt appears, and whether each tool exposes a usable version. Evidence goes in `spike-results/`. Real output captured here becomes the fixtures for the fake tools.
2. **Resource manager.** Start or attach to ComfyUI, check health, verify the MCP server and VLM endpoint, serialize queue access, place endpoint tiers and credentials, and check the supported `clo` and `comfy-opt` versions at startup.
3. **Task intake.** Wrap import, goal spec, trusted sidecar and axis tuning, ending at the human-confirmed setup gate.
4. **Single-chain lifecycle and supervision.** Start, detach and reattach, interrupt behavior, halt classification (transient versus configuration), retry or alert, and state derived from git. Runs survive their front ends, which settles the supervisor process model.
5. **Results and export.** Winner selection with an override, `comfy-opt export`, a run report and links to the commit trail.
6. **Viewer GUI.** A read-only local web app: tasks, chain history, iteration results with images and video, metrics, evaluator prose, the commit trail, and textual diffs of surfaces and the API workflow. Chooses the frontend framework by spike.
7. **Control GUI.** Setup, setup-gate confirmation, start, stop, resume, winner selection and export from the web app.
8. **Cross-chain exploration.** Several chains on one target, winners compared. After version one.
9. **Setup automation.** Agent-assisted model-family selection and goal axes. After version one.

## Changes needed in sibling repositories

The sibling repository's tracker owns each change and its conventions govern the request. Trellis requests only additive changes (new flags, fields, commands, outputs). A change that would break a frozen wire schema goes to the owner for a decision before a request is drafted. A request states the observed need, the behavior wanted, evidence from the spike, and acceptance criteria, so an agent in the sibling repository can implement it without reading Trellis. Filing a request needs the engineer's authorization each time, and the body is drafted under `.scratch/` first.

Status is `proposed`, `filed` or `landed`. A request becomes `landed` when the change is released and the real-tool contract test passes. Each filed request has a Trellis-side tracking issue that links the sibling issue by URL; the Trellis slices that need the change are blocked by that issue.

| Request | Sibling | Sibling issue | Status | Unblocks |
| --- | --- | --- | --- | --- |
| Machine-readable (`--json`) status, progress and halt output | optimus | none | proposed, pending the spike | Features 2 and 4 |
| Non-interactive start and resume | optimus | none | proposed, pending the spike | Feature 4 |
| Stop and resume semantics for external supervision (issues #53 and #54 may already cover part) | optimus | none | proposed, pending the spike | Feature 4 |
| Correct the `ProposerCheckObjection` docstring, which describes severity gating the code does not implement | optimus | none | proposed | None |
| Attach-mode log-capture shim | comfy-opt | none | proposed | Feature 4 |
| Non-interactive way to run setup | comfy-opt | none | proposed, pending the spike | Feature 3 |
| Narrow comfy-opt to the adapter and workflow-shape CLI, and point its shared-queue open item at Trellis | comfy-opt | none | proposed | None |

Trellis also absorbs comfy-opt's deferred user-ergonomics items: long-run UX, mid-chain goal edits, export winner selection, LLM credentials placement and the recommended VLM endpoint default.
