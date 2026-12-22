# What Trellis needs from Optimus and comfy-opt

Working analysis for the owner to bring to Optimus. It states what Trellis, as the caller, must be able to run and read, and whether the Optimus product requirements and plugin contract already meet each need. It is provisional: when Optimus settles the gaps, the settled contract lives in Optimus's documents and this file is deleted.

Sources read: Optimus `docs/PRD.md` and `docs/plugin-contract.md` at Optimus commit `596c743` (the PRD first locked at `6c025bf`; the later commits finalize wording and drop the integration-source open question, and change no operation). Requirement IDs below (O3, G1, C3 and so on) are Optimus's. Nothing in the Optimus or comfy-opt checkouts was changed.

## Reading the tables

- **Met**: the Optimus documents state the behavior Trellis needs, including its observable form.
- **Ambiguous**: the behavior is stated, but Trellis cannot build against it until a name, a field, a location or a rule is fixed. The cell says what.
- **Missing**: no Optimus requirement covers it.
- Optimus owns the git representation (G1). Where a row says what Trellis must read, it states the information, not an encoding. Optimus and comfy-opt must stay unaware of Trellis, so no row asks for Trellis workflow in either.

## 1. Commands and their inputs

| ID | Trellis needs | Optimus source | Status | What is needed |
|---|---|---|---|---|
| X1 | Create a project in an empty directory and learn the branch and setup commit | O1 `clo start` | Met | Nothing. Trellis passes the platform and project name and reads the C2 result. |
| X2 | Recognize an existing project without naming a branch | G1 (setup commit "on `main`") | Ambiguous | Trellis recognizes a project today by `clo/manifest.json` on `main`. The direction is that no branch is special, and a project must stay recognizable if its first branch is renamed or removed. Needs one documented, branch-independent test, for example the manifest at a fixed path in any branch tip or a `clo` read that says "this is a project and this is its platform". |
| X3 | Submit a directed change: branch, instruction, caller context, input files, rubric edits, sample count | O2 `clo change`, R3 | Ambiguous | Inputs are named but their spelling is not (stated as independent of argument spelling). Needs the argument names and the rule for each input file's destination (today Trellis passes `--file <destination>=<source>`; the destination must come from the plugin's declared inputs, not from Trellis). Needs how rubric edits are passed: a replacement document, or additions and removals. |
| X4 | Know whether a change's "goal" exists | O2 acceptance ("with an empty rubric and no goal") | Ambiguous | O2 lists no goal input, yet its acceptance mentions a goal. The Trellis change draft is a goal plus rubric questions. Needs a ruling: is a change's instruction its only statement of intent, with "how to judge" held entirely by the rubric? R1 hides the rubric from the builder, so the draft must keep the builder's instruction and the judging questions apart, and Optimus must say which is which. |
| X5 | Submit an exploration: target branch, goal, scope, try budget, optional target condition, optional initial instruction and context, rubric additions, sample count | O3 `clo optimize` | Ambiguous | Same spelling gap as X3. Also needs: (a) where the maximize or minimize direction goes in the request (M2 and C1 mention a minimize objective but O3 lists no field for it), (b) the grammar of a mechanical target condition (S3: a predicate over named rubric summaries), including relative conditions (S4), (c) how "stop when every check passes" is expressed. Trellis only renders and submits them, so the schema (X10) must carry the grammar. |
| X6 | Render again or render more at a commit, without a commit | O4 `clo run --at <commit> --count N` | Met | Behavior stated. Needs only the C2 result shape (X20) and X17 for discovery. |
| X7 | Start an integration: source card or branch into any target tip | O6 | Ambiguous | No command spelling or input list. Needs: source revision, target, the O3 inputs, the O8 reference-example field and the explicit way a caller resolves a conflicting rubric edit (what the refusal returns, what the caller sends back). R1 hides Git history from the builder, so needs a statement of whether Optimus delivers the reference commit's diff to the builder or the caller must paste it as context. |
| X8 | Apply a chosen try, or the starting revision | O9, S2 | Met | Behavior stated. See X9 for the open check-out case. |
| X9 | Apply to a target that is checked out in the project directory | G3 ("never silently update another checkout") | Ambiguous | Trellis never checks out. If the project directory has the target checked out, a `--no-ff` merge changes that work tree. Needs the rule: refuse with a distinct code, or update the checkout when clean. Either is workable if stated. |
| X10 | Fetch the versioned JSON Schema without a model call | C1 | Ambiguous | The behavior is stated and the command is not. Needs the command and its selector (manifest, policy, rubric, each operation's input, effective controls, the plugin's declarations), and the active plugin's version in the result. |
| X11 | Validate a draft before submitting it, with no side effects | C1 acceptance ("validation returns field paths, codes and corrections before submission") | Ambiguous | Needs a named validate-only call per operation that returns the same errors Submit would, and the effective defaults it would apply (sample count, budget, limits), so Trellis can show the real values before the operator presses go. |
| X12 | Continue an unfinished or interrupted optimization | F3 | Missing | F3 and O5 describe continuing it and locating it, but no operation in the O-table does. Trellis needs a named continue call that takes the optimization ID. |
| X13 | Discard a finished or interrupted optimization | G3 (delete the inactive, unmerged `optimize/<id>` branch) | Met | Trellis deletes the branch. Needs: confirmation that the `optimize/<id>` name is a contract, and whether a leftover worktree for it needs cleanup by the caller or by Optimus. |
| X14 | Convert a ComfyUI UI export to the platform's API workflow | P1 "Discover resources" (optional, "native import") | Ambiguous | Trellis today calls `comfy-opt import` directly, which couples it to a plugin binary. Needs either an Optimus-level import call that routes to the plugin, or an explicit statement that callers use the plugin's own command. |
| X15 | Stop a running operation | F3 SIGINT, C2 exit 130 | Met | Trellis starts operations detached in their own session and signals the group. Needs only a statement that SIGINT to the operation's process group is supported. |
| X16 | Concurrency: one writer per project | G3, C2 `RUN_IN_PROGRESS` | Ambiguous | Needs confirmation that `clo run` (which writes evidence) counts as a writer, so Trellis disables "generate more" while an optimization runs. |

## 2. The CLI output contract

| ID | Trellis needs | Optimus source | Status | What is needed |
|---|---|---|---|---|
| X20 | One final success document on stdout, a structured error on stderr, progress apart from both | C2 | Met | Behavior stated. Needs the document shapes in the schema (X10) and a version field Trellis can refuse when it does not recognize the major version. |
| X21 | Distinguish refusal, directed abandonment, halt and interruption | C2 exit codes 1, 2, 130 | Ambiguous | Exit 1 covers both a refusal and a change abandonment, so Trellis must read the stderr code. Needs the full list of stable codes in the schema, in one letter case (the PRD writes `TARGET_MOVED` and `change_abandoned`), and each code's category. |
| X22 | The lesson of an abandoned change | F2 "return any lesson with the failure result without making a commit" | Ambiguous | C2 puts errors on stderr "with no success document", so there is nowhere defined for the lesson. Needs the lesson inside the structured error. |
| X23 | Stop reasons, target status and outcome words as closed sets | S1, S3, F2 | Ambiguous | The words are in prose (budget exhausted, target met, strategic stop; met, unmet, inconclusive, none; unscored). Needs them as enumerations in the schema, so Trellis maps each to wording without guessing. |

## 3. How Trellis reads change and optimization records

Trellis reads history with plain Git today and parses commit-message trailers. Under the direction Optimus owns the representation, so Trellis needs either `clo history` and `clo show` with a machine-readable result, or a schema-versioned record it can parse. The Optimus documents promise the content (G1) and name the operations (O5) but give neither a result shape nor a command spelling. The list below is what Trellis must be able to read, whichever route Optimus chooses.

| ID | Trellis must read | Optimus source | Status | What is needed |
|---|---|---|---|---|
| X30 | Which commits are cards, which are not, and each record's kind | G1 ("each record identifies its kind", versioned) | Ambiguous | Needs the closed list of record kinds and a rule for a commit Optimus did not write (a hand commit). Trellis shows only Optimus's records as cards. |
| X31 | For a change or completed try: try ID, parent, request, hypothesis when supplied, supplied-input identities, intervention and criteria, execution identity, attempt counts, requested and actual sample counts, plugin and measurement provenance, output identities, observations with availability, evidence references, measurement failures, lesson or the reason it is absent, reference commit, condition results | G1 | Met in content | Content is stated. Needs it behind a stable read (above). |
| X32 | The summaries the rubric declares, with total, available and missing counts | M2 | Ambiguous | M2 says Optimus computes them "from stored answers", and G1's record list does not include them, so it is unclear whether they are stored or computed on read. Trellis must not compute them: it would duplicate Optimus's arithmetic and risk disagreeing. Needs the read to return them. |
| X33 | For an optimization: ID, target branch and start SHA, goal, conditions, scope, budget and effective controls, initial instruction, pending rubric additions, members in order (completed and abandoned), end record (stop reason, strategic explanation, try counts, target status and evidence), selection and merge records | G1, O5 | Met in content | As X31. Needs "expand one optimization in order" as a single read, returning members whether the branch still exists or the optimization is only reachable through a merge's second parent. |
| X34 | For an abandoned member: ordinal, request, hypothesis, failed stage, reason, bounded diagnostic, attempt counts, lesson when available | G1 | Met in content | As X31. |
| X35 | Every optimization that is not merged: which are running, interrupted or halted, finished and unapplied, with their target | O5 "locate unfinished work", G3 reservation | Ambiguous | Needs one list call (or listing rule) that returns state per optimization and the target it reserves, so Trellis can show a card for each and offer continue, apply or discard. |
| X36 | The branch rubric at any commit, including additions made during an optimization | M1, G1 | Ambiguous | See section 6. |
| X37 | The artifact and declared inputs at any commit | G1 (exact executed artifact in the tree) | Ambiguous | The artifact's path is plugin-defined. Trellis hard-codes `workflow.json` today. Needs the manifest or schema to name the artifact files and editable surface, so the Studio Agent can read the artifact at a commit without domain knowledge in Trellis. |
| X38 | The diff of a try | G1 ("derived from the parent") | Met | Plain `git diff` on the commit works. |
| X39 | Detect that something changed, cheaply, about once a second | C3 "query project activity" | Ambiguous | See section 4. Today Trellis polls refs and a lock file. |

## 4. The progress channel

Trellis starts operations as detached processes that outlive it. A restarted Trellis has to find a run it did not start, reconstruct what happened, and follow it.

| ID | Trellis needs | Optimus source | Status | What is needed |
|---|---|---|---|---|
| X40 | An ordered event stream with version, kind, run, sequence, time and the optimization, try, attempt, sample and output IDs | C3 | Met in content | Event meanings are stated. Wire spelling is left open, which is fine, but the schema must publish it. |
| X41 | Where the stream goes | C3 ("separate from the final result") | Ambiguous | Trellis redirects stdout and stderr to files because the process must survive Trellis. Needs the transport: a file the caller names, a socket, or stderr with a distinguishing envelope. A file with sequence numbers is the simplest: a restarted Trellis re-reads it from any offset. |
| X42 | Find and follow an operation Trellis did not start | C3 ("without probing a private lock file") | Missing | No operation returns "an operation is active on this project, here is its run ID, branch, kind and where its events are". Needs a status call. This replaces Trellis's `flock` probe of `.clo-worktrees/run.lock`, which is a private layout. |
| X43 | A live try's content as it develops: request and hypothesis, the candidate diff, repairs and Check objections, images, observations, lesson | C3 rows | Ambiguous | Request, hypothesis, objections, sample and output availability, observations and lesson are covered. The candidate diff is not: Build events carry "affected paths when known", not content. Needs an event or a retrievable record that carries the in-flight diff (G2 forbids storing rejected edits in Git, which is compatible with a transient event). |
| X44 | Resolve a provisional evidence reference to bytes while the run is active | C3, G2 | Ambiguous | Needs the evidence-resolution call (X50) to work for provisional references. |
| X45 | Reconcile live content with the commit that lands | C3 ("try committed" carries the durable SHA) | Met | Behavior stated. |
| X46 | Learn that an operation was halted or interrupted and whether it can continue | C3, F3 | Met in content | Needs the continue call (X12). |
| X47 | Learn that a run died with no final document | C2 ("requires reconciliation against Git") | Ambiguous | Needs the status call (X42) to say "no process, unfinished optimization X", so Trellis does not guess from a pid. |

## 5. Apply and discard

| ID | Trellis needs | Optimus source | Status | What is needed |
|---|---|---|---|---|
| X48 | The selectable revisions for a finished optimization: each completed member (including unscored), the starting revision, with evidence | S2 | Met in content | Same read as X33. |
| X49 | Refusals as codes it can show: unfinished, already applied, not a member, `TARGET_MOVED` (expected and actual tips), target busy, target checked out | S2, G3, C2 | Ambiguous | `TARGET_MOVED` and `RUN_IN_PROGRESS` are named; the rest need codes (X21). |

## 6. Rubric document and schema

| ID | Trellis needs | Optimus source | Status | What is needed |
|---|---|---|---|---|
| X50 | The path, file format and schema of the branch rubric document | M1, C1 (schema "includes the rubric") | Ambiguous | M1 says each branch carries a rubric document. Neither its path nor its format is stated. Needs both, plus a statement that the rubric is read at a commit like any file in the tree. |
| X51 | The set of row types the operator can add: for each, the answer type, source, subject scope, parameters, bounds, allowed values and units | plugin-contract "Question fields" and "Measurement capabilities" | Ambiguous | The question fields (ID, text, answer type `boolean`/`integer`/`float`/`text`, source `run`/`vlm`, scope, bounds, allowed values) are stated, but the plugin contract's "measurement capabilities" lists supported combinations, not ready-made row templates. A form needs to know that, for example, "a boolean question about each image" is one offered kind. Needs the schema to publish each offered row kind with a human label, so Trellis renders a dropdown without domain knowledge. |
| X52 | Summaries and target conditions as form rows: which summary operations exist (count, fraction meeting a predicate, median), their parameters and where a target condition is declared | M2, S3 | Ambiguous | The three operations are stated. The declaring syntax and the relation between a rubric question, a summary and a target condition are not. The owner's "check row" (a question the operator wants to pass on every image) is, in Optimus terms, a boolean question plus a fraction summary plus a mechanical condition. Needs the schema to say whether a form row is a question only, or a question with its summary and condition. |
| X53 | Seeding the next draft from the branch rubric | M1 ("a draft starts from the branch rubric") | Met | Trellis reads the rubric at the branch tip (X50). |
| X54 | Effective defaults shown before work: sample count, try budget, Check retries, repairs, model turns, time limits | N1, C1 | Ambiguous | Needs these in the effective-controls schema (X10), plus where the project default sample count lives and who may set it. The owner's direction is a project default with a per-draft override; if Trellis holds that default itself, a change can validate in Optimus under one default and run under another (C1 forbids exactly this). Needs the default to live in Optimus's own configuration. |

## 7. Per-output observations, evidence and manifest files

Trellis reads images, per-image answers and run metadata today from comfy-opt's own `manifest.json` in a `clo/output/...` directory, checking the digest of each file. That layout is the plugin's own and not a contract.

| ID | Trellis needs | Optimus source | Status | What is needed |
|---|---|---|---|---|
| X60 | Resolve an evidence reference to a file and its integrity state | G2, P1 "Retain local evidence" | Ambiguous | G2 requires readers to report missing, unreadable, unsupported and mismatched evidence distinctly, and says the layout is the plugin's. Needs a `clo` call that takes an evidence reference and returns the bytes or a path plus one of those four states, so Trellis need not know any plugin's layout. |
| X61 | For each output: ID, sample ID, media type, the evidence reference, every observation (question ID, source, availability, value and type, reason, provenance) | plugin-contract "Observation fields" | Met in content | Fields are stated. Needs media type per output (so Trellis can show a PNG, a video or text without assuming images) and the read of X31. |
| X62 | Per-sample realized inputs, such as the seed | P1 "Control sampling" (optional) | Met in content | Stated as optional. Trellis shows them when recorded. |
| X63 | Batches from "generate more" at a commit: batch ID, requested and actual counts, per-output results, which earlier observation was reused | C4, O4 | Ambiguous | C4 says references are "discoverable locally by revision" but names no operation. Needs a read that lists the batches for a commit, usable after a restart. Also needs the answer to: does a batch carry its own declared summaries, computed over that batch only? C4 says the historical aggregate never changes, so no combined figure exists unless Optimus defines one. |
| X64 | Time, token and cost by role | N2 | Met | Optional display. |

## 8. comfy-opt needs

The comfy-opt checkout still carries the pre-redesign documents and has no PRD, so these are stated from the Optimus plugin contract and need comfy-opt's own agreement.

| ID | Trellis needs | Status | What is needed |
|---|---|---|---|
| Y1 | The row kinds in X51 for images: a boolean question about each image (an element is present or absent), a bounded number (a deterministic image metric), a categorical text answer | Missing | comfy-opt's goal today is weighted axes plus required, optional and forbidden elements, and scores only increase. The plugin contract's answer types are `boolean`, `integer`, `float` and `text` with allowed sets. comfy-opt must declare which of these it offers, with labels. |
| Y2 | The plugin's declared configuration in the Optimus schema | Ambiguous | Trellis's `goal.py` hand-mirrors comfy-opt's `goal.yaml` and must stop. The domain schema (C1, plugin-contract "Domain configuration") replaces it. |
| Y3 | Evidence layout, versioning, per-file digests and the media type of each output, readable through X60 | Ambiguous | comfy-opt's manifest layout carries a `layout` version today. Needs it declared as the plugin's evidence format under P1. |
| Y4 | Incremental output events while a render runs | Ambiguous | P1 "Report incremental results" is optional. Needed for the live card to show images as they finish. Without it the live card shows images only when the execution ends. |
| Y5 | Sample control: requested count independent of goal identity, realized seeds, behavior when more samples are requested at an old commit | Ambiguous | C4 asks to continue the sample sequence "where supported". comfy-opt seeds are deterministic per replica today, so re-rendering gives the same images. Needs comfy-opt to say how "N more" gets different images. |
| Y6 | `comfy-opt import` (ComfyUI export to API workflow) | Met | Exists today. See X14 for how Trellis should call it. |
| Y7 | A statement of what happens when no analyst is configured | Met in content | Plugin-contract: the answers are unavailable with a reason and the try is "unscored". Trellis shows that state. |

## Gaps to bring to Optimus, in priority order

1. **Result and history reads have no shape or spelling (X30–X35, X39).** Everything Trellis shows depends on a machine-readable `clo history` and `clo show`. This is the most important request.
2. **No status call (X42, X47).** Trellis cannot find or follow an operation it did not start without probing a private lock file, which C3 says a caller should not have to do.
3. **Operation spellings, input names and file destinations (X3, X5, X7, X10, X11).** Without the schema command and a validate-only call, the form cannot be built.
4. **No continue operation (X12) and no apply-to-checked-out-branch rule (X9).** Both decide what an interrupted or applied exploration does to the operator's project.
5. **Is a form row a question, or a question with its summary and condition? Where does a minimize direction go? What is the condition grammar? (X4, X5, X51, X52).** This is the content of the exploration form.
6. **Progress transport and the in-flight diff (X41, X43).** A file with sequence numbers fits a detached process. The diff is needed for the live card.
7. **Evidence resolution through `clo`, with media type (X60, X61).** Without it Trellis stays coupled to comfy-opt's manifest layout.
8. **Batches from `clo run` are not listable by revision (X63).**
9. **Project default sample count must live in Optimus's configuration (X54).**
10. **Smaller:** error codes in one letter case, lesson inside the abandoned-change error, closed enumerations for stop reasons and target status, `optimize/<id>` as a contract, `clo run` counted as a writer, an import call (X14, X16, X21–X23, X13).

## Where the owner's direction and the Optimus documents differ

- The direction's change card has "a goal plus rubric questions". Optimus's change has an instruction for the builder and a rubric the builder cannot see (R1, O2). The two statements agree only if the card's goal is the builder's instruction. Trellis's draft must say which field reaches the builder. See X4.
- The earlier Trellis plan showed an exploration's "overall result". Optimus records a stop reason and target status and refuses to rank (S1, S3, M2). The Trellis exploration card shows exactly those, with no combined score.
- The earlier plan recomputed a group aggregate after "generate more". C4 says no historical aggregate changes. Trellis shows additional samples as a separate batch.
- The direction says Trellis integrates by working as an optimize draft on the target. O6 matches. The earlier "integration branch" disappears: Optimus's `optimize/<id>` branch is the only branch involved.
- The direction says the Studio agent "translates the operator's requests into backend actions". Under T3 in the Trellis PRD the agent prepares the action as a draft and the operator submits it. The PRD asks the owner to confirm this reading.
