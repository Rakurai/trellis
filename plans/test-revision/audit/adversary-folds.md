# Adversary folds (policy: .test-audit/resolution-policy.md)

## thread-references (24 retained rows: 21 upheld, 3 contested)
- tests/test_thread.py::test_an_unavailable_runtime_is_explained_in_the_thread_and_the_project_stays_usable -> delete (margin; survivors test_a_studio_with_no_agent_runtime_fails_each_reply_as_unavailable_*, test_a_raw_runner_error_is_classified_*, Thread.test.tsx failed-reply test all retained). Confirm by link check.
- tests/test_references.py::test_references_get_distinct_identities_even_for_identical_files -> delete (regression path not credible: uuid4 per attach; ordering is display-only; test_an_attached_reference_has_its_purpose_a_stable_identity_... retained).
- web/src/References.test.tsx::an attached image with its purpose appears in the workspace as a reference -> delete (margin: references.spec.ts + proposal.spec.ts + test_references.py). NOTE: relies on e2e survivors; proposal.spec.ts was deleted by proposal area -> link check: references.spec.ts must stay (it does, upheld).
- Note: test_an_attached_reference_has_its_purpose_...: its `../../pose.png` sub-assertion can never fail; no action (no edit authority in a prune).
- web/e2e/references.spec.ts upheld, narrower unique claim: client-built <img> URL resolves after restart.

## shell (51 retained rows: 37 upheld, 14 contested)
Fold per policy. DELETE (survivors read/named by adversary, all retained):
- tests/test_create_project.py::test_created_repository_shares_no_history_with_containing_repository (margin: test_created_repository_is_valid... toplevel assertion)
- tests/test_create_project.py::test_creation_ignores_user_git_configuration_for_signing_and_default_branch (oracle: cannot go red on git_environment filtering regression; explicit -c/--initial-branch flags override anyway). RELINQUISHED: signing/default-branch isolation; test_user_git_hooks_do_not_block_creation stays. proposal.md's deletion of test_saving_ignores_user_git_hooks_signing_and_identity cited this as survivor -> accepted loss, recorded.
- tests/test_open_project.py opening_leaves_history_committed_files_and_status_unchanged (margin: partly_drafted_project_reopens_unchanged)
- tests/test_open_project.py unreadable-directory-refused (claims 2,3: no credible path; chmod fixture cost)
- tests/test_open_project.py second-open-refused and create-after-open-refused (margin: test_simultaneous_creations_open_exactly_one_project, shared hold() guard)
- tests/test_project_lock.py lock_left_by_killed_studio_does_not_block (margin: test_last_project crash case, retained)
- tests/test_last_project.py creating_records_in_per_user_dir_not_project; each_cause_a_recorded_project_cannot_open_is_reported; malformed_record_is_replaced_when_a_project_is_opened
- tests/test_location.py nonexistent_location_refused_and_not_recorded (consequence low: stale location neutralised on read; flagged: architecture says "never recorded")
- tests/test_web_app.py path_escaping_the_build_does_not_serve_outside_files (framework StaticFiles)
- web/src/App.test.tsx creating a project replaces the form with the workspace regions (margin: create-project.spec.ts test 1 + OpenProject.test)
- web/e2e/arrival.spec.ts (margin: Drafts.test.tsx "a version the agent drafts appears without a reload..." retained in agent area; test_proposal_events.py for server announcement). RESIDUAL: real EventSource seam has no real-browser coverage outside create-project e2e. Recorded as accepted.
KEPT OVER OBJECTION (policy rule 4, trust boundary): tests/test_loopback.py started_studio_listens_on_loopback_only (spawns a process, may skip on hosts with no non-loopback interface; flagged in row).
Trims inside upheld entries (adversary, not contests): not-an-openable-project cases marker_without_repository and repository_without_marker add no branch -> optional parameter trim, record as consolidate? NO: left as keep; executor not asked to trim.
