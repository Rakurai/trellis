# Trellis Studio

A local web workspace for making and exploring changes to workflows with Optimus.

Install Optimus and its plugin together and make the resulting clo executable available on PATH.
Build the Studio frontend and run it locally.

```sh
uv sync
npm --prefix web ci
npm --prefix web run build
uv run trellis-studio --port 8770
```

Open http://127.0.0.1:8770 and choose a new or existing project.
Set TRELLIS_CLO to choose a specific Optimus executable. Set TRELLIS_AGENT_MODEL for the Studio agent.

Set ANTHROPIC_BASE_URL and ANTHROPIC_API_KEY for a local Anthropic-compatible endpoint.
The Studio passes the environment through to Optimus. Configure builders and plugins there.
Set TRELLIS_HOME to change the parent of the .trellis last-project preference. The default is your home directory.

Use New change for a directed edit and Approve & Go to submit it. A card's actions include branching
and requesting more samples when available. Explore takes a goal, scope and try budget.
After the exploration ends, choose an offered result to apply. Stop replaces Send while work can be stopped.
Reopen a project to see its current activity.

See the [product requirements](docs/PRD.md) and [architecture](docs/architecture.md).
