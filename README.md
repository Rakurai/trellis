# Trellis Studio

A local GUI over a Git project that Optimus and comfy-opt work on. Each commit is a card, each branch is a conversation with the Studio Agent, and every change goes through one Optimus run that you start with Submit. See `docs/intent.md`.

## Install

You need Python 3.12 or later with [uv](https://docs.astral.sh/uv/), Node.js with npm, Git, and the `clo` (Optimus) and `comfy-opt` commands on your `PATH`. Rendering needs a running ComfyUI.

```
uv sync
npm --prefix web ci
npm --prefix web run build
```

## Settings

The studio reads these from the environment. Nothing is stored, and the builder run inherits the same variables.

| Variable | Use |
| --- | --- |
| `ANTHROPIC_API_KEY` | Required. Key for the Studio Agent and for the builder Optimus runs. Without it the workspace says the agent is unavailable. |
| `ANTHROPIC_BASE_URL` | Optional. Send the agent and the builder to a gateway or local model server. |
| `TRELLIS_AGENT_MODEL` | Model of the Studio Agent. |
| `TRELLIS_BUILDER_MODEL` | Model written once into a project's first `clo/policy.yaml` as `optimizer.model`. |
| `TRELLIS_ANALYST_MODEL`, `TRELLIS_ANALYST_BASE_URL` | Model and endpoint of the image analyst, written into the first policy. Without both, images stay unscored. The analyst's key is `COMFY_OPT_ANALYST_API_KEY`. |
| `TRELLIS_CLO`, `TRELLIS_COMFY_OPT` | Commands to run instead of `clo` and `comfy-opt`. |
| `COMFYUI_URL` | ComfyUI address passed to Optimus and comfy-opt. |

A project's first policy comes from `src/trellis_studio/policy.default.yaml`. After the first change it is the project's own file; edit its limits in Git.

## Start

```
uv run trellis-studio [PROJECT_DIRECTORY] [--port 8765]
```

Open the printed address, `http://127.0.0.1:8765` by default. With no directory the studio reopens the last project, or you can create or open one from the first screen. The studio accepts only requests from this machine.

## Develop

`make setup` installs both sides and the git hook. `make check-fast` runs the static checks. See `docs/agents/workflow.md` for the validation policy.
