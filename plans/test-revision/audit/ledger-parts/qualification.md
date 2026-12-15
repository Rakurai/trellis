# Ledger part: qualification

Reasoning per row: `.test-audit/fragments/qualification.md`. Column 'Adversary': upheld · contested→<action> · restored on reconcile · n/a (deleted by the audit, not retained so not challenged).

| Identifier | Disposition | Adversary |
| --- | --- | --- |
| tests/test_qualification.py::test_a_passing_aggregate_does_not_hide_one_output_that_fails_its_per_output_check | keep | upheld |
| tests/test_qualification.py::test_a_check_holds_at_its_own_threshold_in_its_own_direction (all 5 cases) | keep | upheld |
| tests/test_qualification.py::test_each_check_is_judged_against_its_own_threshold_with_no_composite | delete | n/a |
| tests/test_qualification.py::test_a_check_without_evidence_of_its_kind_is_unverified_and_never_passes (3 cases) | keep | upheld |
| tests/test_qualification.py::test_an_aggregate_never_satisfies_a_per_output_check_and_outputs_never_satisfy_an_aggregate_check | delete | contested→delete |
| tests/test_qualification.py::test_an_aggregate_check_with_no_aggregates_reported_is_unverified | keep | upheld |
| tests/test_qualification.py::test_an_aggregate_check_is_judged_once_against_the_reported_aggregate | keep | upheld |
| tests/test_qualification.py::test_a_detection_check_holds_when_the_element_is_in_the_state_it_requires (5 cases) | keep | upheld |
| tests/test_qualification.py::test_a_missing_detection_report_is_no_evidence_for_either_state (2 cases) | delete | contested→delete |
| tests/test_qualification.py::test_a_missed_optional_target_stays_visible_and_never_disqualifies | keep | upheld |
| tests/test_qualification.py::test_a_result_with_no_required_check_qualifies_vacuously_even_when_a_slot_is_missing (2 cases) | delete | n/a |
| tests/test_qualification.py::test_a_result_qualifies_only_when_every_required_check_holds_for_every_slot_it_covers | delete | n/a |
| tests/test_qualification.py::test_the_reason_names_every_required_check_and_slot_that_does_not_hold_and_its_cause | delete | n/a |
| tests/test_qualification_missing_slots.py::test_an_aggregate_that_holds_does_not_stand_in_for_a_slot_with_no_evidence | keep | upheld |
| tests/test_qualification_missing_slots.py::test_a_missing_slot_makes_an_optional_aggregate_unverified_without_a_reason_and_leaves_other_checks_alone | delete | n/a |
| tests/test_qualification_run_config.py::test_a_required_detection_check_counts_as_fully_specified_so_the_version_can_be_approved (2 cases) | delete | n/a |
| tests/test_qualification_run_config.py::test_a_threshold_that_is_neither_a_score_nor_a_detection_state_is_a_visible_failure (3 cases) | delete | n/a |
| tests/test_baseline_qualification.py::test_each_check_shows_its_verdict_for_its_slot_or_for_the_aggregate_and_a_result_that_holds_qualifies | keep | upheld |
| tests/test_baseline_qualification.py::test_trellis_judges_the_threshold_itself_and_never_the_engines_own_pass_or_fail (4 cases) | keep | upheld |
| tests/test_baseline_qualification.py::test_a_failed_required_check_disqualifies_and_the_reason_names_the_check_the_slot_and_the_failure | delete | n/a |
| tests/test_baseline_qualification.py::test_a_check_with_no_evidence_is_unverified_and_the_reason_says_the_evidence_is_missing_not_that_it_failed | delete | n/a |
| tests/test_baseline_qualification.py::test_an_aggregate_never_stands_in_for_a_per_output_check_nor_the_per_output_scores_for_an_aggregate_check | keep | upheld |
| tests/test_baseline_qualification.py::test_a_required_check_that_an_element_is_absent_holds_only_when_the_engine_reports_no_such_detection (3 cases) | keep | upheld |
| tests/test_baseline_qualification.py::test_a_missed_optional_target_stays_visible_with_its_outcome_and_the_result_still_qualifies | delete | n/a |
| tests/test_baseline_qualification.py::test_verdicts_are_the_approved_checks_applied_to_retained_evidence_after_the_engine_files_are_gone_and_a_reopen | keep | upheld |
| tests/test_baseline_partial.py::test_a_missing_output_keeps_its_slot_in_place_and_never_renumbers_the_outputs_after_it (2 cases) | delete | contested→delete |
| tests/test_baseline_partial.py::test_a_check_covering_a_missing_slot_is_unverified_never_failed_or_passed_and_the_reason_names_it | delete | n/a |
| tests/test_baseline_partial.py::test_every_failure_kind_and_a_low_score_are_distinct_and_an_evaluation_failure_with_an_image_keeps_it | keep | upheld |
| tests/test_baseline_partial.py::test_a_run_that_ends_without_usable_outputs_shows_every_declared_slot_as_missing_and_does_not_qualify (2 cases) | keep | upheld |
| tests/test_baseline_partial.py::test_the_engines_free_text_about_a_failure_reaches_no_response_record_or_log (3 cases) | keep | upheld |
| tests/test_baseline_partial.py::test_a_manifest_with_an_unknown_output_status_is_a_malformed_report_that_repeats_none_of_it | keep | upheld |
| tests/test_baseline_result.py::test_the_result_has_a_slot_per_declared_output_and_keeps_its_images_after_the_engine_files_are_gone | keep | upheld |
| tests/test_baseline_result.py::test_progress_shows_while_running_and_a_finished_attempt_is_never_left_running_by_a_lingering_engine | delete | contested→delete |
| tests/test_baseline_trust.py::test_a_finished_attempt_carries_no_trusted_value_in_any_response_log_or_record_and_its_position_is_a_revision | keep | upheld |
| tests/test_baseline_trust.py::test_a_failed_attempt_and_the_run_again_after_it_carry_no_trusted_value | delete | contested→delete |
| tests/test_baseline_trust.py::test_an_interrupted_attempt_and_the_run_again_after_it_carry_no_trusted_value | keep | upheld |
| tests/test_baseline_trust.py::test_a_malformed_engine_file_of_a_live_engine_is_a_failure_that_repeats_none_of_it (2 cases) | keep | upheld |
| tests/test_baseline_trust.py::test_an_engine_that_cannot_start_is_reported_without_repeating_what_the_runner_said | delete | n/a |
| tests/test_baseline_trust.py::test_a_comfyui_failure_at_approval_or_run_again_carries_no_part_of_its_response (3 cases) | keep | upheld |
| tests/test_baseline_trust.py::test_an_unreadable_thread_refuses_a_launch_without_repeating_what_the_thread_held | keep | upheld |
| tests/test_baseline_trust.py::test_the_marker_helpers_would_notice_a_leak | delete | n/a |
| tests/test_baseline_unmeasured_check.py::test_an_optional_check_with_no_measure_is_not_sent_to_the_engine_and_is_unverified_without_disqualifying | keep | upheld |
| tests/test_baseline_unreadable_report.py::test_an_engine_that_died_leaving_an_unreadable_report_is_interrupted_and_releases_the_branch (8 cases) | consolidate | contested→consolidate (kept over objection) |
| tests/test_baseline_unreadable_report.py::test_run_again_after_an_unreadable_report_runs_a_new_attempt_to_completion | delete | n/a |
| web/src/Qualification.test.tsx::each check shows its verdict in words for its slot or for the aggregate, and a passing aggregate does not hide a failing output | keep | upheld |
| web/src/Qualification.test.tsx::a result that does not qualify says so and names each check, slot and whether it failed or lacked evidence | keep | upheld |
| web/src/Qualification.test.tsx::a result that qualifies says so, and a missed optional target stays visible with its outcome | delete | contested→delete |
| web/src/Qualification.test.tsx::the evaluation version stays with the verdicts | delete | n/a |
| web/src/Qualification.test.tsx::an attempt still running shows no verdict and no qualification | delete | n/a |
| web/src/PartialResult.test.tsx::every slot keeps its place and each failure kind and a low score is explained in its own words | keep | upheld |
| web/src/PartialResult.test.tsx::an evaluation failure with an image keeps the image, and a slot without one shows no image and no score | keep | upheld |
| web/src/PartialResult.test.tsx::an image that has gone missing from the project shows as unavailable while the rest of the result opens | keep | upheld |
| web/src/PartialResult.test.tsx::a run that produced no usable output says so and shows every declared slot as missing | delete | contested→delete |
| web/src/PartialResult.test.tsx::a result with at least one produced slot does not claim the run produced nothing | keep | upheld |
