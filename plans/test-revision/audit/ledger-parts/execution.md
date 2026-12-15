# Ledger part: execution

Reasoning per row: `.test-audit/fragments/execution.md`. Column 'Adversary': upheld · contested→<action> · restored on reconcile · n/a (deleted by the audit, not retained so not challenged).

| Identifier | Disposition | Adversary |
| --- | --- | --- |
| tests/test_attempt_store.py::test_a_running_attempt_on_another_branch_does_not_block | keep | upheld |
| tests/test_attempt_store.py::test_an_unknown_attempt_is_absent | keep | upheld |
| tests/test_attempt_store.py::test_a_corrupt_record_is_a_failure_not_an_absence | keep | upheld |
| tests/test_attempt_store.py::test_retained_image_bytes_round_trip_unknown_slots_are_absent_and_an_unsafe_slot_is_refused | keep | contested→keep (kept over objection) |
| tests/test_attempt_store.py::test_concurrent_retains_of_a_finishing_attempt_copy_once_and_leave_one_complete_record | keep | upheld |
| tests/test_attempt_store_interrupted.py::test_the_first_terminal_outcome_stands | keep | upheld |
| tests/test_attempt_store_outcomes.py::test_every_slot_is_retained_in_order_with_its_status_and_only_slots_with_an_image_have_one | delete | contested→delete |
| tests/test_attempt_store_evidence.py::test_detections_and_aggregates_survive_a_reopen_and_none_stays_distinct_from_nothing_found | delete | contested→delete |
| tests/test_attempt_store.py::test_the_same_version_returns_the_first_attempt_and_launches_once, ::test_simultaneous_callers_for_one_version_get_one_attempt, ::test_another_version_is_refused_while_running_and_allowed_once_complete, ::test_an_older_version_still_returns_its_attempt_after_a_newer_one_exists, ::test_a_failed_launch_leaves_no_active_attempt | delete | n/a |
| tests/test_attempt_store.py::test_the_attempt_is_found_again_after_the_store_is_reopened | delete | n/a |
| tests/test_attempt_store.py::test_completion_retains_the_result_and_the_creation_time_across_reopen | delete | n/a |
| tests/test_attempt_store_evidence.py::test_a_result_retained_without_aggregates_has_none_not_an_empty_report | delete | n/a |
| tests/test_attempt_store_interrupted.py::test_the_engine_process_start_time_is_kept_with_the_attempt_across_a_reopen, ::test_an_interrupted_attempt_keeps_its_finished_outputs_and_images_across_a_reopen, ::test_an_interrupted_attempt_no_longer_holds_the_branch_and_still_answers_for_its_version | delete | n/a |
| tests/test_attempt_store_outcomes.py::test_a_run_that_produced_nothing_is_retained_as_a_complete_attempt_of_missing_slots | delete | n/a |
| tests/test_attempt_store_outcomes.py::test_a_record_written_before_slot_statuses_existed_is_read_as_scored | delete | n/a |
| tests/test_engine_adapter.py::test_launch_hands_the_engine_a_byte_exact_workflow_and_the_goal_and_reports_progress_then_images | delete | contested→delete |
| tests/test_engine_adapter.py::test_a_malformed_status_or_manifest_is_a_typed_failure_while_the_engine_process_is_alive | keep | upheld |
| tests/test_engine_adapter.py::test_a_lingering_engine_process_after_the_terminal_status_still_reads_as_finished | delete | n/a |
| tests/test_engine_adapter.py::test_a_running_status_never_overrides_a_manifest_backed_finish | delete | n/a |
| tests/test_engine_adapter.py::test_nothing_written_yet_is_not_yet_reported_while_the_engine_is_alive | delete | n/a |
| tests/test_engine_adapter.py::test_a_nonexistent_engine_command_is_a_typed_failure_with_no_runner_detail | delete | n/a |
| tests/test_engine_adapter_evidence.py::test_detections_and_aggregates_are_read_with_their_evidence_references | delete | contested→delete |
| tests/test_engine_adapter_evidence.py::test_no_detection_key_is_no_evidence_and_an_empty_list_is_a_report_that_nothing_was_found | delete | contested→delete |
| tests/test_engine_adapter_evidence.py::test_a_malformed_detection_is_a_typed_failure_not_a_dropped_item | keep | upheld |
| tests/test_engine_adapter_evidence.py::test_the_engines_own_check_results_are_not_part_of_what_the_adapter_reports, ::test_aggregates_that_are_not_numbers_are_a_typed_failure, ::test_evidence_the_substitute_engine_writes_reaches_the_adapter | delete | n/a |
| tests/test_engine_adapter_liveness.py::test_a_process_that_is_gone_with_nothing_reported_is_interrupted_with_no_outputs | delete | contested→delete |
| tests/test_engine_adapter_liveness.py::test_a_malformed_record_of_finished_outputs_is_a_typed_failure_while_the_engine_is_alive | keep | upheld |
| tests/test_engine_adapter_liveness.py::test_an_engine_that_is_alive_is_never_interrupted_before_or_after_it_first_reports, ::test_an_interrupted_run_reports_the_outputs_its_status_records_as_finished | delete | n/a |
| tests/test_engine_adapter_outcomes.py::test_each_output_status_is_read_as_its_own_outcome_and_the_engines_message_is_not_read | delete | contested→delete |
| tests/test_engine_adapter_outcomes.py::test_a_manifest_outside_the_assumed_shape_is_a_malformed_report_that_repeats_none_of_it | keep | upheld |
| tests/test_engine_adapter_outcomes.py::test_a_failed_run_with_no_manifest_ended_without_output_even_when_its_recorded_outputs_are_malformed | consolidate | upheld |
| tests/test_engine_adapter_outcomes.py::test_a_failed_run_with_no_manifest_is_a_run_that_ended_without_output_and_not_a_malformed_report | delete | n/a |
| tests/test_engine_adapter_unreadable.py::test_a_killed_engine_whose_manifest_is_unreadable_keeps_none_of_the_outputs_its_status_recorded | keep | upheld |
| tests/test_engine_adapter_unreadable.py::test_a_malformed_status_or_manifest_of_a_process_that_is_gone_is_interrupted_with_no_outputs, ::test_a_process_id_held_by_a_process_with_another_start_time_is_gone_for_an_unreadable_report_too, ::test_a_killed_engine_whose_status_is_unreadable_is_interrupted_with_no_outputs, ::test_the_log_for_an_unreadable_report_of_a_gone_process_names_the_run_and_repeats_none_of_it | delete | n/a |
| tests/test_baseline_restart.py::test_a_restart_while_the_engine_runs_shows_the_same_attempt_and_its_progress_and_launches_nothing | keep | upheld |
| tests/test_baseline_restart.py::test_an_engine_that_finishes_while_the_studio_is_offline_shows_its_retained_result_on_the_first_read | keep | upheld |
| tests/test_baseline_restart.py::test_an_engine_that_is_gone_before_any_terminal_report_is_interrupted_and_never_relaunched | keep | upheld |
| tests/test_baseline_restart.py::test_a_run_that_ended_failed_with_no_output_is_complete_with_missing_slots_and_not_interrupted | keep | upheld |
| tests/test_baseline_restart.py::test_a_manifest_decides_finished_even_when_the_status_still_says_running_and_the_process_is_gone | keep | upheld |
| tests/test_baseline_restart.py::test_an_interrupted_batch_keeps_the_outputs_the_engine_finished_and_shows_the_rest_missing | keep | upheld |
| tests/test_baseline_restart.py::test_an_interrupted_attempt_that_finished_every_output_qualifies_from_that_evidence_and_says_interrupted | keep | upheld |
| tests/test_baseline_restart.py::test_an_aggregate_check_of_an_interrupted_attempt_stays_unverified_because_no_aggregates_were_reported | delete | contested→delete |
| tests/test_baseline_restart.py::test_a_different_process_that_reuses_the_engines_process_id_does_not_keep_the_attempt_running | keep | upheld |
| tests/test_baseline_restart.py::test_an_interrupted_attempt_does_not_hold_the_branch_and_recovery_signals_no_other_process | delete | contested→delete |
| tests/test_baseline_restart.py::test_a_record_less_attempt_directory_is_reported_once_by_name_and_ignored_and_its_engine_is_left_alone | keep | upheld |
| tests/test_baseline_restart.py::test_a_slow_engine_that_is_still_alive_is_never_interrupted_however_long_its_status_stays_unchanged | delete | n/a |
| tests/test_baseline_unavailable.py::test_a_retained_image_that_has_gone_missing_is_unavailable_and_the_rest_of_the_result_still_opens | keep | upheld |
| tests/test_baseline_unavailable.py::test_an_evaluation_failure_whose_retained_image_has_gone_missing_is_unavailable_and_keeps_its_status | delete | n/a |
| web/src/Interrupted.test.tsx::the result of an interrupted attempt says so in words, keeps what finished and offers no action | keep | upheld |
| web/src/Interrupted.test.tsx::an interrupted attempt whose finished outputs satisfy every check shows Qualifies beside its interrupted status | keep | upheld |
| web/src/Interrupted.test.tsx::an interrupted attempt with nothing finished is not described as a run that ended without output | delete | n/a |
| web/src/Interrupted.test.tsx::the run config card shows an interrupted attempt in words with a link to it and Run again beside it | delete | n/a |
| web/src/Interrupted.test.tsx::an interrupted attempt that does not qualify says the same beside its verdict, ::a complete attempt's qualification does not mention an interruption | delete | n/a |
