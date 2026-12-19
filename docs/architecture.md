# Architecture

This document owns the engineering structure and its constraints.

## Code ownership

Minimize the code Trellis maintains. Use a capability of Git, Optimus, comfy-opt, the platform or an established package before writing an equivalent. Dependency count carries no weight by itself.

## Stack

- Frontend: React, TypeScript, Vite, Material UI, React Router and TanStack Query in `web/`. The built app in `web/dist` is served by the backend.
- Backend: Python, FastAPI and Pydantic in `src/trellis_studio/`, bound to `127.0.0.1`. A middleware refuses any request whose client address, `Host` header or `Origin` header is not loopback. The Studio Agent uses the Claude Agent SDK.
- Siblings: Optimus (`clo`) makes every change and every commit; comfy-opt renders and scores; ComfyUI renders. Trellis calls their command lines and reads Git. Each sibling owns its own contract.
- Pydantic models own wire shapes. `web/openapi.json` is generated from them and the TypeScript types from that.

## Storage

The project's Git repository is the history. Trellis reads it with plain `git` and never checks out, commits or edits the work tree, so it cannot dirty it.

Everything Trellis keeps is under `<project>/.git/trellis-studio/`:

- `threads/<thread id>/`: `thread.json` (branch, agent session, optional parent link `{thread id, count}`, optional `integrates` `{sha, title}`), `turns.jsonl` (the append-only conversation), `card.json` (the open card), `run.out` and `run.err` (standard output and error of the last run), and `run/` (the files that run was given).
- `attachments/<id>/<name>`: uploaded files. A ComfyUI UI export is converted with `comfy-opt import` at upload and stored converted.
- `agent/`: the Studio Agent's session and working directory.
Beside that directory, `.git/trellis-studio.lock` is held while a studio has the project open.

A thread is keyed by an id Trellis makes, never by branch name. The per-user record of the last open project is `~/.trellis/last-project.json`.

## Backend modules

- `app`: routes, project open and create, server-sent events. One project is open at a time, held by the lock above.
- `project_store`: open and create. A project is the top level of a Git repository whose `main` holds `clo/manifest.json`; creating runs `clo start --platform comfy-opt`.
- `cards`: reads cards from `git log --first-parent`. A commit is a card only if its trailers say `CLO-Outcome` is `measured`, `unscored` or `abandoned`. Images come from the `CLO-Output-Dir` trailer through `retained_image` and `recorded_evidence`, which check each PNG against the manifest digest. A missing file gives a card marked images unavailable with the reason.
- `branches`: branch tips from Git and the thread each branch keys. `lifecycle`: create from a card, delete, integrate and Approve.
- `thread`: the conversation, with replies from the agent and the shared prefix of a branch made from a card.
- `open_card`: the open card of a branch, Submit, Stop and Cancel. `goal`: the goal model. `attachments`: uploads. `settings`: environment.
- `optimus`: the one place that builds `clo` and `comfy-opt` command lines and reads their output. A refusal carries Optimus's own message.
- `watcher`: the event hub and the one-second poll of branches, the run and open cards.
- `agent/`: the Studio Agent (below).

## Starting and reading a run

Submit writes `card.json` (with `submitted_at`, the branch tip as `base` and the child's pid), writes `goal.yaml` and a first `clo/policy.yaml` into `run/`, passes attachments from where they are stored, and starts one detached `clo optimize --branch B [--experiment] --instruction TEXT --file DEST=SOURCE… -o json`, with stdout to `run.out` and stderr to `run.err`. The child outlives Trellis. A change passes the card's instruction. An experiment passes `--experiment` with the card's idea as the instruction, or "Render the workflow unchanged." when empty. `clo/policy.yaml` is supplied from `policy.default.yaml` only when the branch has none, so the first run commits it.

- Submit holds the one run slot. A second Submit while a run is active is refused naming the branch.
- While Trellis holds the child, running means the process is alive. Stop sends SIGINT to its process group; Optimus exits, discards the try in flight and keeps committed cards.
- The run lock (`.clo-worktrees/run.lock`) is probed with a non-blocking `flock` only at project open and then each second while a run Trellis did not start holds it. It is never probed around a Submit, since a probe can make the starting run fail with `RUN_IN_PROGRESS`.
- Results are commits. Trellis never parses a run's output for state; `run.out` is read only for Optimus's stop reason and a scoring error, shown in words.
- New cards on a running branch are the commits after `base`.

## State after a restart

Card state is derived, never stored. At open, if the run lock is held and an open card records a live pid, that run is adopted as running. Otherwise a submitted card is:

- **done** when it has commits after `base` and `run.err` ends in no error: the card file is deleted and the commits are the result;
- **failed** otherwise, showing the last `CLIError` line of `run.err` (its `code` and `message`), or Optimus's stop reason from `run.out`, or "The run ended without a commit."

Elapsed time and new-card counts come from `submitted_at` and the commits after `base`, so a crash loses nothing. Submit again resets both.

## Interface

REST carries commands and reads. One server-sent-event stream carries `ready`, `branches` (refs, the run or an open card changed; the client refetches) and `thread` (a branch's conversation moved, with its revision). After a reconnect the client refetches durable state; nothing is patched from missed events. Transient UI state stays in components.

## Studio Agent

The agent prepares the open card of the branch it is on and does nothing else. The SDK session is built with built-in tools disabled, only the six Trellis operations allowed, no settings sources, permission mode `dontAsk` and a private working directory, so it has no shell, filesystem, Git or `clo` access: the agent runner refuses any other tool as unknown. The runner's simple mode (`CLAUDE_CODE_SIMPLE`) is on because local models' chat templates refuse the system message it otherwise adds after the first turn; that mode also turns SDK hooks off, so none is used. The operations are in-process tools whose names live in `agent/operations.py`:

- reads: `list_cards` (latest 20 of a branch), `read_card` (a card by sha, or the open card), `read_file` (`workflow.json`, `goal.yaml` or `clo/policy.yaml` at a branch or card, paged), `read_image`, `read_attachment`.
- the one write, `write_card`, which replaces the whole open card with `kind`, `change`, `goal` and files `{attachment, dest}`, where `dest` is `workflow.json` or `input/<file>`.

`write_card` is refused, with words saying what to change, on a running card, an experiment on Main, an empty change, a malformed goal (naming the field), a bad destination, an unknown attachment, and a change card on an integration branch. There is no submit operation: only the operator's Submit starts a run. The instructions in `agent/prompt.py` name the operations from the same constants. A refusal is a result the agent can act on, never an exception. Browsing needs no agent session, and an unset `ANTHROPIC_API_KEY` is reported to the operator.
