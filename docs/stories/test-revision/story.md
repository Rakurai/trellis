# Revise the test suite to its protective core

## Outcome

The routine Python, component and browser suites keep the tests that guard approved behavior and shed the rest. A smaller suite runs faster, reads more easily and costs less to change, and it leaves no approved rule unasserted. Later features add tests beside the existing ones, so the suite that remains is the pattern they copy.

## Behavior

- Authority and idempotent approval stay protected: nothing but an operator action starts a render, and an approval or a retry never starts a second one.
- Qualification verdicts stay protected: per-output and aggregate results stay distinct, and an unverified output is not reported as a failed one.
- Recovery stays protected: an interrupted attempt is told apart from a running one, and recovery never signals a process.
- Repository integrity stays protected: a refused open or save changes nothing, and the working tree is untouched.
- The trust boundary and the loopback refusal stay protected: a trusted value never appears in tool results, the thread, errors or logs, and the studio listens on loopback only.
- Tests that protect copy wording, cosmetic layout, representation or incidental structure go, and so do duplicates whose failure another retained test already catches.
- Where two areas each deleted a test on the grounds that the other holds the protection, the protection is kept at one place.
- The product behaves exactly as before. Only test files and the support code they alone used change.

## Acceptance criteria

1. Every test the audit ledger marks `delete` is removed, and every test it marks `consolidate` is folded into its named target with the distinction preserved.
2. Every test the ledger marks `keep` is still present and unchanged, apart from the consolidated targets and the shared fixtures a removal makes unused.
3. The tests restored on reconciliation and review are present: the three slot-completeness rules in `tests/test_completeness_workflow.py`, the render-count disclosure in `tests/test_run_config_view.py`, and the six restored by delivery review (the interrupted-attempt-frees-the-branch test, the gone-with-nothing-reported liveness test, the engine-unavailable approval test, the mutating-route enumeration, the unparsable run config view test, and the interrupted label in `web/src/RunAgain.test.tsx`).
4. Support code that only deleted tests used is removed. Support code a retained test uses is untouched.
5. The full mechanical set passes on the final tip: `uv run ruff check`, `uv run mypy`, `uv run pytest`, and `npm run typecheck`, `npm run lint`, `npm test`, `npm run build`, `npm run check:api` from `web/`. The independent review also runs `npm run test:e2e` once.
6. No file under `src/` or in `web/src/` that is not a test or a test support file changes.

## Scope boundaries

- Excludes product code. Code left unused by the pruning, such as `IntegrationThread.subscribers` in `src/trellis_studio/thread.py` and `src/trellis_studio/examples/baseline/`, is reported to the engineer and left in place.
- Excludes new tests and any reorganization or relocation of the tests that stay.
- Excludes changing the test standards. `docs/TEST_STANDARDS.md` stays the bar.
- Excludes running the suite as part of judging value. The audit reasoned statically, and the delivery checks run the suite once per tier.

## Accepted losses

The audit judged each of these not worth owning a test for. The engineer can reopen any of them.

- Signing and default-branch isolation of project creation.
- A reply that finishes before a stop arrives stays completed.
- The first save needing a workflow.
- Viewing a non-proposal commit's run config returns 404.
- Real-browser `EventSource` coverage outside the create-project flow.
- UI-level coverage of editing checks, seeds and output count.
- The unreadable-directory refusal at create time.
- Panel collapse in `web/src/Panels.test.tsx`, unless the design treats it as a requirement.

## Open questions

None block delivery. The retained test `tests/test_baseline_unmeasured_check.py` rests on provisional assumption A14 and needs rewriting when that assumption settles.
