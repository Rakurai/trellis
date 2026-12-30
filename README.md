# Trellis Studio

Local workflow editing, rendering and comparison through Loam. Optimus is optional for delegated exploration.
See the [requirements](docs/PRD.md) and [architecture](docs/architecture.md).

For local development keep Loam checked out alongside Trellis. Use the shared editable environment
or set up an editable checkout with the following commands.

```sh
uv sync
npm --prefix web ci
npm --prefix web run build
.venv/bin/trellis-studio --port 8770
```

Use a current Chromium with JSON reviver source and `JSON.rawJSON` support for exact 64-bit seeds.
Start the Loam service for live work. Studio runs a ComfyUI instance for each project from the installation
named by TRELLIS_COMFYUI_DIR. Open http://127.0.0.1:8770.
LOAM_URL defaults to http://127.0.0.1:8771. Set TRELLIS_CLO to choose the optional Optimus executable.
Set TRELLIS_AGENT_MODEL, ANTHROPIC_BASE_URL and ANTHROPIC_API_KEY for the Studio model.
Set TRELLIS_AGENT_MAX_TURNS to a positive integer to cap each Studio reply. Leave it unset to use the SDK default.
Optional `TRELLIS_AGENT_THINKING` accepts an SDK JSON object such as `{"type":"disabled"}`.
`TRELLIS_AGENT_EFFORT` accepts an SDK effort name such as `medium`. Both are unset by default.
The model server determines whether these settings take effect.
Keep credentials in the process environment. Use fresh Loam projects. MVP projects are unsupported.

Expand the bottom activity bar to follow Studio replies and all Loam operations, including work
started elsewhere. Detailed history includes observed tools, node starts and available usage.
Choose Summary for major transitions. Scroll back to pause following, then choose Jump to live.
Select an operation to focus history or View card to inspect evidence and use Stop.
Stale readings show the last known state. Check the connection and saved records before retrying.
Recent history is held only in memory.

After changing the Studio API, run `npm --prefix web run openapi` then `npm --prefix web run generate:api`. Commit both generated files. `make check-fast` checks drift.
