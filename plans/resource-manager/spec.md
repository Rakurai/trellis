# Resource manager: specification

Roadmap feature 3. Outcome: Trellis knows whether the environment can run a chain, reports why not, and refuses to start a chain when it cannot. It owns checks and configuration placement only. It does not launch ComfyUI, serialize queue access (feature 8 decides that), or call LLMs.

## Decisions

- **Attach only.** Version one attaches to a ComfyUI the engineer launched. Launching it is deferred; reopen if the engineer wants one command to bring up the studio.
- **Config file.** One file in the user config directory (`$XDG_CONFIG_HOME/trellis/config.toml`, default `~/.config/trellis/`) holds the ComfyUI URL and, for each endpoint tier (frontier, local), a base URL, a model alias and the name of the environment variable holding its key. Key values never appear in the file, logs, run records or check output.
- **Checks are structured.** Each resource yields `ok` or `failed` with a fixed Trellis reason and a bounded timeout. Check models are shared by the CLI and the future API.
- **Compatibility guard.** Trellis declares one supported version range each for optimus and comfy-opt in one constant. Until `clo --version` exists it reads the installed distribution versions by running `importlib.metadata` with the interpreter named in the `clo` script's shebang, and confirms `clo` can see the comfy-opt platform. It switches to `--version` when that lands.
- **Gating.** `start` and `restart` run the guard and the ComfyUI and endpoint checks first and refuse naming the failed resource. There is no override. `trellis check` stays standalone.

## Requirements

- **R1:** `trellis check` reports ComfyUI health, the local endpoint and the frontier endpoint, each `ok` or `failed` with a named reason, within bounded timeouts, and exits non-zero when any fails.
- **R2:** the config file is read from the user config directory; a missing or malformed file, or a named environment variable that is unset, is a named failure and never a traceback.
- **R3:** endpoint checks send the tier's key only to that tier's base URL and report the HTTP status class, never a response body or the key.
- **R4:** the compatibility guard refuses an unsupported or unreadable `clo` or comfy-opt version and a `clo` that cannot see the comfy-opt platform, naming the mismatch.
- **R5:** `start` and `restart` refuse, without starting a supervisor, when the guard or any required check fails.
- **R6:** the check and guard operations are reusable without the CLI.

## Deferred

- **MCP server check.** The comfy-opt facade owns the MCP session, so how Trellis checks it is not known. Reopen at spike B (feature 6).
- **`clo` and comfy-opt tier-variable contract.** The names comfy-opt expects for the tier split are unmerged. Settle at spike B; until then Trellis passes only variables the config names.
- **ComfyUI launch.** See Decisions.
