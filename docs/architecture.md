# Architecture

This document owns the engineering structure and its constraints.

## Code ownership

Minimize the code Trellis maintains. Use a capability of Git, Optimus, comfy-opt, the platform or an established package before writing an equivalent. Dependency count carries no weight by itself.

## Stack

- Frontend: React, TypeScript, Vite, Material UI, React Router and TanStack Query in `web/`. The built app in `web/dist` is served by the backend.
- Backend: Python, FastAPI and Pydantic in `src/trellis_studio/`, bound to `127.0.0.1`. A middleware refuses any request whose client address, `Host` header or `Origin` header is not loopback. The Studio Agent uses the Claude Agent SDK.
- Siblings: Optimus (`clo`) makes every change and every commit; comfy-opt renders and scores; ComfyUI renders. Trellis calls the `clo` and `comfy-opt` command lines through one adapter, reads Git and never calls ComfyUI itself. A refusal reaches the operator in the sibling's own words. Each sibling owns its own contract.
- Pydantic models own wire shapes. `web/openapi.json` is generated from them and the TypeScript types from that.

## Storage

The project's Git repository is the history. Trellis reads it with plain `git` and never checks out, commits or edits the work tree, so it cannot dirty it.

Everything Trellis keeps is under `<project>/.git/trellis-studio/`:

- `threads/<thread id>/`: `thread.json` (the branch, the agent session, and the links to a parent conversation and an integrated card), `turns.jsonl` (the append-only conversation), `card.json` (the open card: a change draft's `change`, `context`, `sample_count`, `files` and `rows`, or an experiment's idea, goal and `files`), `run.out` and `run.err` (standard output and error of the last run), and `run/` (the files that run was given).
- `attachments/<id>/<name>`: uploaded files. A ComfyUI UI export is converted with `comfy-opt import` at upload and stored converted.
- `agent/`: the Studio Agent's session and working directory.
Beside that directory, `.git/trellis-studio.lock` is held while a studio has the project open.

A thread is keyed by an id Trellis makes, never by branch name. The per-user record of the last open project is `~/.trellis/last-project.json`.

A project is the top level of a Git repository whose `main` holds `clo/manifest.json`; creating one runs `clo start --platform comfy-opt`.

A card is an Iteration or Exploration that Optimus's `clo history --request` returns for a branch, one page at a time. One item is read with `clo show --request`, and its files by their paths in the document; Trellis reads no card from a commit message or from the file layout.

`GET /api/project/branches/{branch}/history?page=N` and `GET /api/project/items/{id}` serve those documents as Optimus supplied them. `GET /api/project/items/{id}/file?path=<absolute path>` (`src/trellis_studio/iteration_files.py`) reads the item again and serves a file only when its path, resolved through `..` and symlinks, lies inside one of the item's runs' `output_dir` (an exploration's tries and baseline included) or is the item's `artifact`; any other path, a directory and a file that is not there are refused with 404 `output_not_found`, and a file that is there but cannot be read fails with 500 `output_unreadable` and the system's reason. The card tells the two apart by the studio's failure kind. A file that is not a raster image, SVG included, is sent sandboxed as a download. The agent's `read_image` uses the same guarded read. A card with an `artifact` offers a Download workflow control that fetches this route on click, saves the bytes unchanged as `<branch>-<iteration id>.json` (unsafe characters removed), and shows the failure reason beside the control, so a missing file, an unreadable one and a directory each read as their route failure. Approve is offered on an integration branch with no run active whose own cards, across every history page, have a sample file inside a run's `output_dir`; cards inherited from another branch do not count. When a branch's history cannot be read, the branch list carries `approve_failure` with the cause, the integration bar shows it with no Approve, and the approve route fails with the same cause. Creating a branch or an integration from a commit reads the commit's title and time from Git.

## The change draft

A change card is an editable draft in `card.json`, with no goal. Its rows are the questions of the branch tip's rubric (`clo show <branch> --view rubric`) that carry a `kind_id`, each as `question_id`, `kind_id`, `text`, `value` and `every_image` (for a boolean kind, read at seeding from a summary of the rubric that makes the question true for every image). The value is stored, never shown on the form, never sent and left out of the rows the agent reads, until the exploration draft gives it a home. They are seeded when the draft is first written with rows null; a later write with rows null keeps the stored rows. The kinds' labels, bounds, units and allowed values are read from `clo schema row-kinds` and never stored.

`GET /api/project/row-kinds` answers `clo schema row-kinds`. `POST /api/project/branches/{branch}/card/validate` builds the `clo change` request from the stored draft, the row kinds and the branch rubric at its tip (`src/trellis_studio/change_request.py`, the one builder Approve & Go also calls), runs `clo validate change --request -`, and answers `valid`, `errors` (Optimus's `path`, `code` and `correction` with the form `field` and row `question_id` each resolves to), `sample_count` (Optimus's effective count) and `removed` (the rows the draft dropped, with their summaries) and `every_image_removed` (for each row still on the form whose every-image choice is off, the summaries the request removes; a row whose kind is no longer boolean has its every-image summary removed whether or not the choice is cleared). An error's `attachment` is the file it is on when its path is `inputs.<name>[<i>]`; any other `inputs` path is `files` with no attachment. The shape of the `clo schema plugin` answer (`schema.inputs`) and the error path `inputs.<name>[<i>]` are Trellis's reading of Optimus, not confirmed by it. It changes nothing and is allowed during a reply. A row's `value` is not part of the request, the form shows no control for it and the agent cannot set it (decision recorded in `docs/stories/editable-change-draft/notes.md`, "Slice 5 design decisions").

A draft's file is `attachment`, `input` (the declared input it is assigned to, null until assigned) and no `dest`; an experiment's file keeps `dest` and has no `input`, and each write refuses the other kind's key. The card view's files also carry `name`, the upload's file name. `GET /api/project/plugin-inputs` answers `{"inputs": [...]}` from `clo schema plugin` (`schema.inputs`), each declaration as Optimus printed it. The request's `inputs` key maps each input name to the stored attachment paths of the files assigned to it, in draft order; an unassigned file is not sent and the studio does not check names, kinds or counts. A form or agent write whose rows repeat a `question_id` is refused with `draft_invalid`.

The agent writes the draft during its reply; the operator's form replaces the whole draft with `PUT /api/project/branches/{branch}/card` (a row with no `question_id` gets one). The card view carries `replying`, true exactly while a reply runs on the branch's thread, taken from `Threads`; the edit is refused with `reply_running` then, and while the card runs. The one-second poll sees `replying` change, so the client re-reads the card when a reply starts or ends.

## Starting and reading a run

Submit of an experiment card writes `card.json` (with `submitted_at`, the branch tip as `base` and the child's pid), writes `goal.yaml` and a first `clo/policy.yaml` into `run/`, passes attachments from where they are stored, and starts one detached `clo optimize` on the branch, with stdout to `run.out` and stderr to `run.err`. The child outlives Trellis. An experiment passes `--experiment` with the card's idea as the instruction, or "Render the workflow unchanged." when empty. `clo/policy.yaml` is supplied from `policy.default.yaml` only when the branch has none, so the first run commits it.

- Submit holds the one run slot. A second Submit while a run is active is refused naming the branch.
- While Trellis holds the child, running means the process is alive. Stop sends SIGINT to its process group; Optimus exits, discards the try in flight and keeps committed cards.
- The run lock (`.clo-worktrees/run.lock`) is probed with a non-blocking `flock` only at project open and then each second while a run Trellis did not start holds it. It is never probed around a Submit, since a probe can make the starting run fail with `RUN_IN_PROGRESS`.
- Results are commits. `run.err` supplies the error that marks a run failed. `run.out` is read only for Optimus's stop reason and a scoring error, shown in words.
- New cards on a running branch are the commits after `base`.

### Approve & Go: the change call

Submit of a change draft is Approve & Go. It is refused with `reply_running` while a reply runs on the branch, and with `run_active` while any run is active. It builds the request once with `build_request`, has `clo validate change` check that document, and sends that same document. A file with no input, or a request Optimus finds invalid, is refused with 422 `draft_invalid` in words (the file's name, or each correction Optimus gave) and starts nothing. Otherwise it writes the document to `change.request.json` in the thread directory, starts one detached `clo change --request <file> -o json` in its own session, with stdout to `change.out` and stderr to `change.err`, records `submitted_at` and the pid in `card.json` and answers 202. The child outlives Trellis. Stop sends SIGINT to its process group, as for an experiment. The submit route takes no body: the page first settles the form (waits for a save in flight, saves the form if it differs from what was last sent or read, re-reads the verdict) and presses submit only when the verdict is valid and every file has an input. The control is disabled while a reply runs.

A change card is a `draft` or `running`, never `failed`. It is running while the studio holds the child alive, or, after a restart, while the recorded pid is alive; the run lock, `run.err` and the commit count are never read for it. When the child is gone, the two documents it wrote decide the card:

- a success document (`operation` `change`, with `commit`) in `change.out`: the card file is deleted and the commit is the result;
- an error document: the card is a `draft` again with `refusal` carrying Optimus's `code`, `category`, `stage`, `message`, `guidance`, `lesson`, `last_durable` (the commit) and `errors` (`details.errors`, each resolved to its form field as a verdict's are). A refused call, an abandoned change and an interruption all return this way;
- neither (the process died): the draft with `refusal` code `no_answer`, saying no answer came back and to read the branch's cards before sending again.

The next edit or Approve & Go clears `refusal`. Edit, Cancel and an agent write are refused while the change runs.

## State after a restart

Card state is derived, never stored. At open, an open experiment card that records a live pid while the run lock is held is adopted as running, and a change card that records a live pid is adopted as running (the lock is not read for it); the studio lets go of a change when its pid is gone, and of an experiment when the lock is released. Otherwise a submitted change card is read from its two documents as above, and a submitted experiment card is:

- **done** when it has commits after `base` and `run.err` ends in no error: the card file is deleted and the commits are the result;
- **failed** otherwise, showing the last `CLIError` line of `run.err` (its `code` and `message`), or Optimus's stop reason from `run.out`, or "The run ended without a commit."

Elapsed time and new-card counts come from `submitted_at` and the commits after `base`, so a crash loses nothing. Submit again resets both.

## Interface

REST carries commands and reads. One server-sent-event stream carries `ready`, `branches` (refs, the run or an open card changed, found by a one-second poll; the client refetches) and `thread` (a branch's conversation moved, with its revision). After a reconnect the client refetches durable state; nothing is patched from missed events. Transient UI state stays in components.

## Studio Agent

The agent prepares the open card of the branch it is on and does nothing else. The SDK session is built with built-in tools disabled, only the Trellis operations allowed, no settings sources, permission mode `dontAsk` and a private working directory, so it has no shell, filesystem, Git or `clo` access: the agent runner refuses any other tool as unknown. The runner's simple mode (`CLAUDE_CODE_SIMPLE`) is on because local models' chat templates refuse the system message it otherwise adds after the first turn; that mode also turns SDK hooks off, so none is used.

The operations are in-process tools. Reads cover the cards of a branch and one card, both through the same `clo history` and `clo show` path as the studio, the open card, a branch's or card's `workflow.json`, `goal.yaml` and `clo/policy.yaml`, a card's images and attachments. Long text is paged. The one write, `write_card`, replaces the whole open card: a change takes `change`, `context`, `sample_count`, `files` and `rows` and no goal; an experiment takes the goal.

`write_card` is refused, with words saying what to change, on a running card, an experiment on Main and a change card on an integration branch, a change that names a goal, as well as for fields that could not be submitted. There is no submit operation: only the operator's Submit starts a run. A refusal is a result the agent can act on, never an exception. Browsing needs no agent session, and an unset `ANTHROPIC_API_KEY` is reported to the operator.
