# Test-value ledger: the whole test suite

**Scope and completeness.** Complete. Every test in `tests/test_*.py` (364 test functions), `web/src/*.test.tsx` and `web/e2e/*.spec.ts` (95 entries) was judged. Reconciliation matched every Python test function to a row. 14 parametrized functions are split across two rows, because some cases are kept and some deleted. All web entries match a row, and the one inventory line that looked unmatched is a `test.each` parameter list. Support files (`conftest.py`, `*_support.py`, `fake_agent.py`, `substitute_engine.py`, `studio_server.py`, `web/src/fake*.ts`, `web/e2e/studio.ts`) are not tests and carry no rows.

**Disposition counts (454 ledger rows; a row can be a cluster).** keep 209 · delete 237 · consolidate 8 · replace 0 · clarify 0.

| Area | keep | consolidate | delete |
| --- | --- | --- | --- |
| shell | 38 | 0 | 63 |
| thread-references | 21 | 0 | 13 |
| agent | 37 | 2 | 30 |
| proposal | 26 | 0 | 49 |
| qualification | 30 | 1 | 23 |
| execution | 23 | 1 | 29 |
| approval | 34 | 4 | 30 |

**Adversary tally.** Seven adversaries (one per area, prompt verbatim) challenged all 266 retained rows (keep, consolidate, replace). 209 were upheld and 57 contested. Under the written resolution policy (`.test-audit/resolution-policy.md`):
- 53 contests became `delete`: 3 in thread-references, 13 in shell, 9 in execution, 15 in proposal, 7 in qualification, 4 in approval and 2 in agent.
- 4 contests were kept over the objection or overruled:
  - `tests/test_loopback.py::test_the_started_studio_listens_on_loopback_and_not_on_the_network_interface` stays, because the trust boundary is a class the policy keeps.
  - `tests/test_attempt_store.py` retained-image round trip and unsafe-slot test stays, because a URL-supplied slot id reaches `read_image` (`approval.py:275`), which makes it a path guard.
  - `tests/test_proposal_versions.py::test_a_save_binding_an_unknown_reference_or_one_slot_twice_is_refused_and_changes_nothing` stays, because the agent area had deleted its only twin.
  - The qualification `consolidate` of `test_baseline_unreadable_report.py` stays as proposed.
- The adversaries did not challenge the 4 rows restored during reconciliation (see below). Their last verdict is the area agent's original `delete`. If you want them held to the same standard, they can be challenged in a short follow-up pass.

**Reconciliation result.**
1. Membership reconciled, as described in the scope paragraph.
2. Survivor-link check run across all rows. The adversaries had folded in mutual deletions that left four invariants asserted nowhere, so the following rows were restored to `keep`:
   - `tests/test_completeness_workflow.py::test_an_image_input_slot_with_no_binding_is_named_by_its_title`
   - `tests/test_completeness_workflow.py::test_two_image_input_slots_with_one_name_are_ambiguous`
   - `tests/test_completeness_workflow.py::test_a_binding_for_a_slot_the_workflow_does_not_have_is_named`
   - `tests/test_run_config_view.py::test_a_complete_run_config_shows_its_version_and_render_count_with_no_cost`

   The first three hold the model's slot completeness rules (no binding, one name twice, binding to a slot the workflow lacks). Approval and proposal had each deleted theirs by citing the other. The fourth holds the view's render-count disclosure. Proposal and approval had both deleted theirs, and the remaining UI tests only read hand-written fixture text.
3. Accepted losses, where the cited protection no longer exists and the loss was judged low-value:
   - Signing and default-branch isolation of creation (`test_creation_ignores_user_git_configuration_for_signing_and_default_branch` cannot go red on the defect it names).
   - A reply that finishes before a stop arrives stays completed.
   - The first save needing a workflow.
   - Viewing a non-proposal commit's run config returns 404.
   - The real-browser `EventSource` seam outside `create-project.spec.ts`.
   - UI-level coverage of editing checks, seeds and output count (the `Proposal.test.tsx` editing test asserts only labels).
   - The unreadable-directory refusal at create time.
   - `Panels.test.tsx` panel collapse (shell judged it cosmetic; if panel collapse is a committed design requirement, one test should be kept).
4. Dead support code left by the deletions is listed in each fragment's "Support notes". Product code that becomes unused is not pruning scope and goes to the engineer: `IntegrationThread.subscribers` in `src/trellis_studio/thread.py`, and `src/trellis_studio/examples/baseline/`, which only `tests/test_run_config_example.py` used.

**`clarify` questions.** None. Every disposition resolved without one.

**Open note.** `tests/test_baseline_unmeasured_check.py` is kept but depends on assumption A14, which is PROVISIONAL. It will need rewriting when that assumption is settled.

**Column key.** Per-area rows are in `.test-audit/fragments/<area>.md` (Identifier · Invariant · Margin · Worth · Disposition · Evidence and uncertainty, as the area agents wrote them). The final dispositions and adversary outcomes are in `.test-audit/ledger-parts/<area>.md`. The adversary contest folds are in `.test-audit/adversary-folds.md`.
