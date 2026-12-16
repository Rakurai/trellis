# Test Architecture: `tests/` (Python suite)

The suite's boundaries and level use are sound; three structural findings are worth fixing: test files act as helper libraries for each other, the failure-explanation table is asserted at both the adapter and the full-route boundary, and the baseline/main files are named for delivered slices instead of capabilities. The Vitest and Playwright suites need no change.

Work the frontier: any ticket whose blockers are all done.

## Run budget — applies to every ticket

- A pure relocation or rename is verified by collection: `uv run pytest --collect-only -q <paths>` shows the same test count at the new paths, with fixtures resolving and no import errors.
- One run over the files the ticket edited, plus one re-run after fixing what it surfaced: `uv run pytest <paths>`, with `uv run ruff check <paths>` and `uv run mypy` on touched Python. Plan so the first run is verification; if the second is not green, report rather than spend a third.
- Scope every run to paths, adding any test that shares a support module the ticket edited. Never the whole suite inside a ticket. No `npm` or Playwright command is needed; nothing under `web/` changes.
- Report what was run, what was deliberately not run, and what is left unverified.

## Move shared test helpers out of test modules

**Blocked by:** None — can start immediately

**Structural finding:** 29 test files import helpers from other test files (52 import lines), so test files are libraries for each other. Renaming or moving any `test_baseline_*` file breaks about 20 others, and `main_support.py` imports from `test_baseline_approval`. Route and ref constants are also respelled per file.

**What to do:** Move each cross-imported helper into a support module, with no change to behavior or assertions, then repoint every importer. No test imports from a `test_*` module afterwards. Put route helpers (`approve`, `await_complete`, `APPROVALS`, `view`, `await_state`, `await_status`, `started_attempt`, `record_of`, `run_again`, `fail_attempt`, `error_kind`, `RUN_CONFIG`, `ATTEMPT`) and qualification config builders (`check`, `at_least`, `at_most`, `config_with`) in `baseline_support.py`, or in a new `attempt_support.py` if that file would pass roughly 500 lines. Put the trust-surface helpers (`Surfaces`, `marker`, `marked_project`, `assert_trusted_values_absent`, `taint`, `PREFIX`, `engine_text_anywhere_trellis_wrote`) in a new `trust_support.py`. Move `assert_in_words` into `main_support.py`, `snapshot` into a new or existing project-lifecycle support module (note that `test_create_project.snapshot` and `test_open_project.snapshot` return different types; keep both signatures, or reconcile only if one caller set covers both), `create` into `attempt_support.py` or `baseline_support.py`, and `reported`/`request` into `baseline_support.py`. Replace the per-file `ATTEMPT`, `RUN_CONFIG` and `THREAD` literals and the duplicate `PROPOSAL_REF`/`RUN_CONFIG_FILE` in `proposal_support.py` with one import each. Do not merge `complete_run_config`, `complete_body`, `complete_draft` and `complete_config`; they build different layers deliberately.

**What this disturbs:** Imports only. Support modules import by bare name from `tests/` (pytest puts `tests/` on `sys.path` through `conftest.py`), so new support modules need no `__init__.py`. Keep `baseline_support` free of imports from `test_*` to avoid a cycle (`main_support` currently imports from a test file; that edge goes away).

**Files:**
- `tests/test_baseline_approval.py`, `test_baseline_restart.py`, `test_baseline_run_again.py`, `test_baseline_trust.py`, `test_baseline_partial.py`, `test_baseline_qualification.py` — remove the helper definitions listed above
- `tests/test_open_project.py`, `test_create_project.py`, `test_attempt_store.py`, `test_main_failures.py`, `test_engine_adapter_liveness.py` — remove the helper definitions, as above
- `tests/baseline_support.py`, `tests/main_support.py`, `tests/proposal_support.py` — receive the helpers; `main_support.py` stops importing from `test_baseline_approval`
- the other 22 importers (`grep -l '^from test_' tests/*.py`) — repoint imports

- [ ] `grep -n '^from test_\|^import test_' tests/*.py` returns nothing
- [ ] `uv run pytest --collect-only -q` collects the same number of tests as before the change
- [ ] Tests touched by this ticket, and every test importing `baseline_support`, `main_support`, `proposal_support` or a new support module, pass (scope the run to those files)
- [ ] ruff and mypy are clean on `tests/`

## Re-level the failure-explanation table to one boundary

**Blocked by:** None — can start immediately. It touches `test_baseline_explanation.py`, which the ticket above also edits for imports, so land the helper move first if both are in flight.

**Structural finding:** The 10-row (phase, code) → `Explanation` mapping is asserted on the adapter directly in `tests/test_engine_adapter_contract.py` (`FAILURES`, 20 cases) and again through a real studio, real git and a substitute-engine subprocess in `tests/test_baseline_explanation.py` (`FAILURES`, 20 cases). A wrong row fails both. The 3 unrecognized-manifest shapes are likewise repeated against the 10 adapter shapes.

**What to do:** The adapter contract test keeps ownership of the table and the unrecognized shapes. In `test_a_failed_run_is_complete_with_the_fixed_explanation_its_phase_and_code_choose_and_can_run_again`, cut `FAILURES` to the rows that state distinct route behavior: one terminal failed status and one failed manifest (keep `("submit", "comfy_rejected", "workflow_rejected")` for the manifest and `("unreachable", ...)` for the status), each asserting `explanation.code`, non-empty text, `complete`, `failed`, `missing` slot and `can_run_again`. In `test_an_unrecognized_result_is_a_typed_error_while_the_engine_lives_and_interrupted_once_it_is_gone`, keep one shape (`"an output status the adapter does not know"`) for the lifecycle (typed error while the engine lives, `interrupted` with `result_unrecognized` once gone, run again clears it). Keep `test_the_engines_free_text_reaches_no_response_record_log_or_error` and the restart/removal test as they are; they assert surfaces the adapter test cannot see. If `Explanation` has no existing test that every member has non-empty fixed text and a distinct wire code, add one module-level test over the enum so the dropped route rows lose no protection. Check this before deleting any row: confirm in `src/trellis_studio/explanations.py` where text and code are looked up.

**Files:**
- `tests/test_baseline_explanation.py` — reduce `FAILURES` and `UNRECOGNIZED` to the rows above; drop the 18 + 2 per-row cases
- `tests/test_engine_adapter_contract.py` — unchanged; owns the table
- `tests/test_explanations.py` (new, only if no enum-completeness test exists) — every `Explanation` member has fixed text and a distinct code

- [ ] The route-level explanation tests run roughly 4 parametrized cases (down from 20 + 6), and the adapter contract still runs all 10 rows
- [ ] Every row removed from the route test is present in `FAILURES` in `test_engine_adapter_contract.py`
- [ ] Tests touched by this ticket, and `test_engine_adapter_contract.py`, pass

## Regroup baseline and main tests by capability

**Blocked by:** Move shared test helpers out of test modules; Re-level the failure-explanation table to one boundary

**Structural finding:** 25 files are named for delivered feature slices (`test_baseline_*`, `test_main_*`; docstrings cite slice numbers). Those plans are archived, so the names no longer say what is protected, and one capability's tests are spread across prefixes (approval across six files, trust across three, attempt lifecycle across four).

**What to do:** One atomic `git mv` and rename, sorted by what each file protects, so each file moves once. Target layout (a suggestion for the executor to confirm against each file's contents; move a file only where it fits one capability cleanly):

```
tests/approval/        test_approval.py (from test_baseline_approval), test_confirmation.py, test_proposal_version_lookup.py,
                       test_comfyui_unreachable.py, test_engine_unavailable.py, test_reconcile.py
tests/attempts/        test_attempt_store.py, test_attempt_store_interrupted.py, test_result.py, test_restart.py,
                       test_run_again.py, test_unreadable_report.py, test_position.py
tests/results/         test_qualification.py (route, from test_baseline_qualification), test_partial.py, test_placeholder.py,
                       test_slots.py, test_unmeasured_check.py, test_unavailable_image.py, test_explanation.py
tests/trust/           test_attempt_surfaces.py (from test_baseline_trust), test_main_surfaces.py (from test_main_trust)
tests/main/            test_accept.py, test_review.py, test_revisions.py, test_authority.py, test_checkout.py,
                       test_failures.py, test_advance_failures.py, test_locale.py
```
Everything else in `tests/` stays where it is: the agent, thread, references, project lifecycle, adapter, qualification-unit, completeness and proposal tests are already findable by name. Support modules, `conftest.py`, `engine_shapes/` and `substitute_engine.py` stay at `tests/` root so `from baseline_support import ...` keeps resolving.

**What this disturbs, and how to handle it:**
- Basenames: without `__init__.py`, pytest's default import mode requires unique test basenames across directories. Do not reuse a basename (`test_qualification.py` already exists as the unit test; name the route file `test_qualification_verdicts.py` or similar), or add `__init__.py` consistently.
- `SHAPES = Path(__file__).with_name("engine_shapes")` in `test_engine_adapter_contract.py` and `test_substitute_engine_shapes.py`: those two files stay at `tests/` root, so the path is unchanged. If either moves, fix it.
- `pyproject.toml` `testpaths = ["tests"]` already recurses; ruff `src` and mypy `files` are unaffected.
- `git log --follow` still tracks renames; blame survives. Check for open branches editing these files before merging; expect rebase conflicts for them.
- Update docstrings only where they name a file that moved; do not rewrite them.

**Files:** (as in the layout above; one `git mv` per file, in a single commit)

- [ ] `uv run pytest --collect-only -q` collects the same number of tests as before the move, with no duplicate-basename or import errors
- [ ] No directory holds both `test_baseline_*` and `test_main_*` names; no file under `tests/` has a name beginning `test_baseline_` or `test_main_`
- [ ] The moved files pass in one scoped run (`uv run pytest tests/approval tests/attempts tests/results tests/trust tests/main`)

## Checkpoints

- After "Regroup baseline and main tests by capability": one full `uv run pytest` run. Justification: a wide path move can change imports, fixture resolution and collection across 25 files; the scoped runs above cover only the moved files. This is the only full-suite checkpoint. The helper move and the re-leveling stay on scoped runs (they change imports and a handful of cases).

## Observations (no ticket)

- **Qualification threshold rows at the route** (`test_baseline_qualification.py`, 4 cases) overlap `test_qualification.py`'s unit cases, but each also asserts that the engine's own pass/fail claim is ignored, which the unit cannot see. Removing 2 cases saves little.
- **Execution selection:** no marker or path distinguishes subprocess/real-process tests from in-process ones, and nothing needs it yet. When the first real-render smoke test is authored, `docs/TEST_STANDARDS.md` already requires marking it so routine commands exclude it; add the marker and its `pytest` configuration then.
- **Advance-race test patches `ProposalStore.workflow_bytes`** (`test_main_advance_failures.py`) to interleave a competing writer, and `allow_outputs` patches `EngineAdapter.capacity`. The concurrency property is required by the standards and is worth keeping; a handed-in seam would need a production hook. Production architecture need, to be designed where architecture decisions live: not part of any test restructuring.
- **Four "complete run config" builders** (`complete_run_config`, `complete_body`, `complete_draft`, `complete_config`) and duplicated `workflow_document`/`prompt_check` between `agent_support.py`/`run_config_support.py` and `proposal_support.py` may be independent by design; the standards favour expectations written independently of the implementation. Not worth merging without a failure that cost something.
- **Playwright and Vitest** suites: component tests inject `fetch` and state UI behavior; the 2 e2e journeys are the only assembly checks. No duplication or misplaced level found.
- **Values question for the lead:** none surfaced; every property reviewed has an owner at some boundary.
