# Architecture

This document owns the engineering structure and its constraints.

## Code ownership

Minimize the code Trellis maintains. Use a capability of Git, Optimus, comfy-opt, the platform or an established package before writing an equivalent. Dependency count carries no weight by itself.

## Stack

- Frontend: React, TypeScript, Vite, Material UI, React Router and TanStack Query in `web/`. The built app in `web/dist` is served by the backend.
- Backend: Python, FastAPI and Pydantic in `src/trellis_studio/`, bound to `127.0.0.1`. A middleware refuses any request whose client address, `Host` header or `Origin` header is not loopback. The Studio Agent uses the Claude Agent SDK.
- Siblings: Optimus (`clo`) makes every change and every commit; comfy-opt renders and scores; ComfyUI renders. Trellis calls the `clo` and `comfy-opt` command lines through one adapter and never reads Git or calls ComfyUI itself. A refusal reaches the operator in the sibling's own words. Each sibling owns its own contract.
- Pydantic models own wire shapes. `web/openapi.json` is generated from them and the TypeScript types from that.

## Storage

Optimus owns the project's history and branches; Trellis reads them through `clo` and never runs Git.

Everything Trellis keeps is under `<project>/.trellis/`. The older `<project>/.git/trellis-studio/` is neither read nor written, and nothing migrates it.

- `threads/<thread id>/`: `thread.json` (the branch, the agent session, and the links to a parent conversation and an integrated card), `turns.jsonl` (the append-only conversation), `card.json` (the open card: a change draft's `change`, `context`, `sample_count`, `files` and `rows`, with `submitted_at` and the child's pid once submitted), and the files of the last Approve & Go (`change.request.json`, `change.out`, `change.err`). `change.out` and `change.err` are Optimus's raw output, which can carry paths from its documents; Trellis takes only the commit and the error document's own fields from them, never a file path. No other stored document holds a path an Optimus response supplied.
- `attachments/<id>/<name>`: uploaded files. A ComfyUI UI export is converted with `comfy-opt import` at upload and stored converted. The studio never deletes or moves one: a card Optimus retains names its path in `inputs`, so it stays where it was stored whatever becomes of the conversation or card that used it.
- `agent/`: the Studio Agent's session and working directory.
- `studio.lock`: an operating-system file lock held while a studio has the project open. The system releases it when the studio exits, however it exits; the file holds no process id. A second studio is refused with `project_open_elsewhere`.

A thread is keyed by an id Trellis makes, never by branch name. The per-user record of the last open project is `~/.trellis/last-project.json`.

A project is a folder Optimus reports as a project through `clo status`; a folder it does not report is refused as `not_a_project`. Creating one sends Optimus's `StartRequest` (`clo start --request -`) with the folder, a name (the folder's name by default), a plugin and an optional starting artifact. The plugins come from the start form of `clo schema`, which Trellis assumes lists them in an enum under `plugin`; the first entry is the default. A folder to create in must be empty or absent.

The branches, each one's origin (the branch and iteration it was made from), the default branch and each branch's current workflow come from `clo status`. Trellis reads it when the project opens and again after its own operations that can change the project (a started change, its end, Approve), and every other read is of the latest answer. When a refresh fails the last answer stays. A branch name the answer lacks is asked of Optimus once more, then refused as `branch_not_found`. `GET /api/project/branches` answers `default_branch`, `branches` (each with `name`, `origin`, `current`, `default`, `integrates`, `actions`, `running`, `approvable` and `approve_failure`) and `run`. A branch's `actions` are the operations its entry in the latest `status` lists, in Optimus's words. The studio offers an operation only where they are listed: Approve & Go needs `change` on its own branch, and Approve needs `integrate` on the default branch the integration branch is integrated into. The second is Trellis's reading of `integrate` and a gap in the caller contract, which does not say outright which branch lists it. A refusal is 409 `operation_not_offered` naming the branch and the operation; a branch that lists neither can still be selected, inspected, talked to and have its draft edited.

A card is an Iteration or Exploration that Optimus's `clo history --request` returns for a branch, one page at a time. One item is read with `clo show --request`, and its files by their paths in the document; Trellis reads no card from a commit message or from the file layout.

`GET /api/project/branches/{branch}/history?page=N` and `GET /api/project/items/{id}` serve those documents as Optimus supplied them. `GET /api/project/items/{id}/file?path=<absolute path>` (`src/trellis_studio/iteration_files.py`) reads the item again and serves a file only when its path, resolved through `..` and symlinks, lies inside one of the item's runs' `output_dir` (an exploration's tries and baseline included) or is the item's `artifact`; any other path, a directory and a file that is not there are refused with 404 `output_not_found`, and a file that is there but cannot be read fails with 500 `output_unreadable` and the system's reason. The card tells the two apart by the studio's failure kind. A file that is not a raster image, SVG included, is sent sandboxed as a download. The agent's `read_image` uses the same guarded read. Approve is offered on an integration branch with no run active whose own cards, across every history page, have a sample file inside a run's `output_dir`; cards inherited from another branch do not count. A branch is an integration branch only where its thread record links an integrated card, and no operation writes that link yet, so no branch offers Approve. When a branch's history cannot be read, the branch list carries `approve_failure` with the cause, the integration bar shows it with no Approve, and the approve route fails with the same cause.

## The change draft

A change card is an editable draft in `card.json`, with no goal. Its rows are the questions of the branch tip's rubric (`clo show <branch> --view rubric`) that carry a `kind_id`, each as `question_id`, `kind_id`, `text`, `value` and `every_image` (for a boolean kind, read at seeding from a summary of the rubric that makes the question true for every image). The value is stored, never shown on the form, never sent and left out of the rows the agent reads, until the exploration draft gives it a home. They are seeded when the draft is first written with rows null; a later write with rows null keeps the stored rows. The kinds' labels, bounds, units and allowed values are read from `clo schema row-kinds` and never stored.

`GET /api/project/row-kinds` answers `clo schema row-kinds`. `POST /api/project/branches/{branch}/card/validate` builds the `clo change` request from the stored draft, the row kinds and the branch rubric at its tip (`src/trellis_studio/change_request.py`, the one builder Approve & Go also calls), runs `clo validate change --request -`, and answers `valid`, `errors` (Optimus's `path`, `code` and `correction` with the form `field` and row `question_id` each resolves to), `sample_count` (Optimus's effective count) and `removed` (the rows the draft dropped, with their summaries) and `every_image_removed` (for each row still on the form whose every-image choice is off, the summaries the request removes; a row whose kind is no longer boolean has its every-image summary removed whether or not the choice is cleared). An error's `attachment` is the file it is on when its path is `inputs.<name>[<i>]`; any other `inputs` path is `files` with no attachment. The shape of the `clo schema plugin` answer (`schema.inputs`) and the error path `inputs.<name>[<i>]` are Trellis's reading of Optimus, not confirmed by it. It changes nothing and is allowed during a reply. A row's `value` is not part of the request, the form shows no control for it and the agent cannot set it (decision recorded in `docs/stories/editable-change-draft/notes.md`, "Slice 5 design decisions").

A draft's file is `attachment` and `input` (the declared input it is assigned to, null until assigned). The card view's files also carry `name`, the upload's file name. `GET /api/project/plugin-inputs` answers `{"inputs": [...]}` from `clo schema plugin` (`schema.inputs`), each declaration as Optimus printed it. The request's `inputs` key maps each input name to the stored attachment paths of the files assigned to it, in draft order; an unassigned file is not sent and the studio does not check names, kinds or counts. A form or agent write whose rows repeat a `question_id` is refused with `draft_invalid`.

The agent writes the draft during its reply; the operator's form replaces the whole draft with `PUT /api/project/branches/{branch}/card` (a row with no `question_id` gets one). The card view carries `replying`, true exactly while a reply runs on the branch's thread, taken from `Threads`; the edit is refused with `reply_running` then, and while the card runs. The one-second poll sees `replying` change, so the client re-reads the card when a reply starts or ends.

## Approve & Go: the change call

Submit of a change draft is Approve & Go. It is refused with `operation_not_offered` when the branch's `actions` lack `change` (before anything is validated or started), with `reply_running` while a reply runs on the branch, and with `run_active` while any run is active. It builds the request once with `build_request`, has `clo validate change` check that document, and sends that same document. A file with no input, or a request Optimus finds invalid, is refused with 422 `draft_invalid` in words (the file's name, or each correction Optimus gave) and starts nothing. Otherwise it writes the document to `change.request.json` in the thread directory, starts one detached `clo change --request <file> -o json` in its own session, with stdout to `change.out` and stderr to `change.err`, records `submitted_at` and the pid in `card.json` and answers 202. The child outlives Trellis. Stop sends SIGINT to its process group; Optimus exits, discards the try in flight and keeps committed cards. Approve & Go holds the one run slot. The submit route takes no body: the page first settles the form (waits for a save in flight, saves the form if it differs from what was last sent or read, re-reads the verdict) and presses submit only when the verdict is valid and every file has an input. The control is disabled while a reply runs.

A change card is a `draft` or `running`, never `failed`. It is running while the studio holds the child alive, or, after a restart, while the recorded pid is alive; no run lock or commit count is read for it. When the child is gone, the two documents it wrote decide the card:

- a success document (`operation` `change`, with `commit`) in `change.out`: the card file is deleted and the commit is the result;
- an error document: the card is a `draft` again with `refusal` carrying Optimus's `code`, `category`, `stage`, `message`, `guidance`, `lesson`, `last_durable` (the commit) and `errors` (`details.errors`, each resolved to its form field as a verdict's are). A refused call, an abandoned change and an interruption all return this way;
- neither (the process died): the draft with `refusal` code `no_answer`, saying no answer came back and to read the branch's cards before sending again.

The next edit or Approve & Go clears `refusal`. Edit, Cancel and an agent write are refused while the change runs.

## State after a restart

Card state is derived, never stored. At open, a change card that records a live pid is adopted as running; the studio lets go of it when the pid is gone. Otherwise a submitted change card is read from its two documents as above. Elapsed time comes from `submitted_at`, so a crash loses nothing. Submit again resets it.

## Interface

REST carries commands and reads. One server-sent-event stream carries `ready`, `branches` (the branch list, the run or an open card changed; the client refetches) and `thread` (a branch's conversation moved, with its revision). `branches` follows a one-second poll of the studio's own cards and run, and the `status` refreshes after the studio's own operations; nothing polls Git. After a reconnect the client refetches durable state; nothing is patched from missed events. Transient UI state stays in components.

## Studio Agent

The agent prepares the open card of the branch it is on and does nothing else. The SDK session is built with built-in tools disabled, only the Trellis operations allowed, no settings sources, permission mode `dontAsk` and a private working directory, so it has no shell, filesystem, Git or `clo` access: the agent runner refuses any other tool as unknown. The runner's simple mode (`CLAUDE_CODE_SIMPLE`) is on because local models' chat templates refuse the system message it otherwise adds after the first turn; that mode also turns SDK hooks off, so none is used.

The operations are in-process tools. Reads cover the cards of a branch and one card, both through the same `clo history` and `clo show` path as the studio, the open card, a card's workflow (`read_workflow` reads the card's `artifact` through the same guarded read as the file route; with no card named it reads the branch's current card's), a card's images and attachments. Long text is paged. The one write, `write_card`, replaces the whole open card: it takes `change`, `context`, `sample_count`, `files` and `rows`.

`write_card` is refused, with words saying what to change, on a running card and on an integration branch, as well as for fields that could not be submitted. There is no submit operation: only the operator's Submit starts a change. A refusal is a result the agent can act on, never an exception. Browsing needs no agent session, and an unset `ANTHROPIC_API_KEY` is reported to the operator.
