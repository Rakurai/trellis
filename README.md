# Trellis Studio

A local web workspace for making and exploring changes to workflows with Optimus.

Install Optimus and its plugin together and make the resulting clo executable available on PATH.
Install the Studio dependencies and build its frontend with:

```sh
uv sync
npm --prefix web ci
npm --prefix web run build
uv run trellis-studio --port 8770
```

Open http://127.0.0.1:8770 and choose a new or existing project.
Set TRELLIS_CLO to choose a specific Optimus executable. Set TRELLIS_AGENT_MODEL for the Studio agent.

See the [product requirements](docs/PRD.md) and [architecture](docs/architecture.md).
