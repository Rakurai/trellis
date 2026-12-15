# Ledger part: approval

Reasoning per row: `.test-audit/fragments/approval.md`. Column 'Adversary': upheld · contested→<action> · restored on reconcile · n/a (deleted by the audit, not retained so not challenged).

| Identifier | Disposition | Adversary |
| --- | --- | --- |
| tests/test_baseline_approval.py::test_approving_a_complete_run_config_starts_one_attempt_and_its_result_opens_from_a_stable_link | keep | upheld |
| tests/test_baseline_approval.py::test_retrying_the_same_approval_returns_the_same_attempt_and_launches_once | keep | upheld |
| tests/test_baseline_approval.py::test_simultaneous_approvals_of_one_version_start_a_single_attempt | delete | n/a |
| tests/test_baseline_approval.py::test_a_branch_has_at_most_one_active_attempt_and_the_next_version_waits_for_it | delete | n/a |
| tests/test_baseline_approval.py::test_an_incomplete_run_config_cannot_be_approved_and_each_missing_piece_is_named | consolidate | upheld |
| tests/test_baseline_approval.py::test_a_version_edited_after_it_was_shown_cannot_be_approved<br>tests/test_baseline_approval.py::test_a_commit_that_is_not_a_version_of_the_run_config_cannot_be_approved | delete | n/a |
| tests/test_baseline_approval.py::test_approval_discloses_the_number_of_renders_and_no_cost | delete | n/a |
| tests/test_baseline_approval.py::test_an_approval_declaring_more_outputs_than_the_engine_supports_is_refused_before_launch | keep | upheld |
| tests/test_baseline_approval.py::test_the_attempt_records_what_was_approved_and_the_engine_runs_exactly_the_committed_workflow | keep | upheld |
| tests/test_baseline_approval.py::test_viewing_drafting_and_navigating_never_start_a_render | keep | upheld |
| tests/test_baseline_approval.py::test_approval_and_run_again_are_the_only_operations_that_can_start_a_render | delete | contested→delete |
| tests/test_approval_reconcile.py::test_the_next_version_is_approved_after_the_first_finished_without_anyone_opening_its_result | keep | upheld |
| tests/test_approval_comfyui_unreachable.py::test_an_unreachable_comfyui_is_told_to_the_operator_and_starts_nothing | keep | upheld |
| tests/test_approval_comfyui_unreachable.py::test_a_reachable_comfyui_that_has_every_node_type_makes_a_complete_version_approvable | delete | n/a |
| tests/test_approval_comfyui_unreachable.py::test_an_attempt_is_read_without_asking_comfyui_so_it_survives_comfyui_being_down | keep | upheld |
| tests/test_approval_engine_unavailable.py::test_an_unavailable_engine_command_is_a_clear_failure_that_leaves_no_active_attempt | delete | n/a |
| tests/test_baseline_run_again.py::test_run_again_on_a_failed_attempt_records_a_new_attempt_and_leaves_the_earlier_one_untouched | keep | upheld |
| tests/test_baseline_run_again.py::test_an_attempt_whose_only_output_failed_evaluation_with_an_image_is_failed_and_can_be_run_again | keep | upheld |
| tests/test_baseline_run_again.py::test_a_complete_attempt_with_no_usable_output_is_failed_and_can_be_run_again | delete | n/a |
| tests/test_baseline_run_again.py::test_run_again_on_an_interrupted_attempt_keeps_its_outputs_and_record_as_they_were | keep | upheld |
| tests/test_baseline_run_again.py::test_a_failed_attempt_is_run_again_only_through_the_one_route | delete | n/a |
| tests/test_baseline_run_again.py::test_run_again_is_refused_for_an_attempt_that_finished_successfully_even_when_it_does_not_qualify | consolidate | upheld |
| tests/test_baseline_run_again.py::test_run_again_is_refused_while_the_attempt_is_running | delete | n/a |
| tests/test_baseline_run_again.py::test_run_again_is_refused_for_an_attempt_that_does_not_exist | delete | n/a |
| tests/test_baseline_run_again.py::test_run_again_is_refused_for_a_version_that_is_not_the_current_one_with_the_stale_refusal_of_approve | keep | upheld |
| tests/test_baseline_run_again.py::test_retrying_run_again_returns_the_attempt_it_recorded_and_launches_once | delete | n/a |
| tests/test_baseline_run_again.py::test_simultaneous_run_again_requests_record_one_attempt_and_return_it_to_both | keep | upheld |
| tests/test_baseline_run_again.py::test_a_branch_keeps_one_active_attempt_while_a_run_again_runs_and_approve_still_returns_the_original | keep | upheld |
| tests/test_baseline_run_again.py::test_several_attempts_of_a_version_are_each_reachable_by_link_the_latest_is_named_and_approve_returns_the_first | keep | upheld |
| tests/test_baseline_run_again.py::test_an_attempt_recorded_as_running_whose_engine_died_offline_is_reconciled_before_run_again_judges_it | keep | upheld |
| tests/test_baseline_run_again.py::test_an_attempt_recorded_as_running_whose_engine_finished_offline_is_a_success_and_is_not_run_again | delete | contested→delete |
| tests/test_baseline_run_again.py::test_the_run_again_route_is_a_post_on_an_attempt_and_takes_no_body | delete | n/a |
| tests/test_baseline_position.py::test_an_approval_records_the_thread_tip_it_saw_and_the_conversation_moving_on_never_changes_it | keep | upheld |
| tests/test_baseline_position.py::test_an_approval_before_any_message_records_an_empty_position_that_later_messages_leave_alone | delete | n/a |
| tests/test_baseline_position.py::test_a_message_sent_while_the_approval_is_still_being_judged_is_after_the_approval_and_not_in_its_position | delete | n/a |
| tests/test_baseline_position.py::test_run_again_records_its_own_position_and_the_earlier_attempt_keeps_the_one_it_had | keep | upheld |
| tests/test_baseline_position.py::test_an_attempt_recorded_before_positions_existed_reads_as_unknown_and_is_never_guessed | delete | n/a |
| tests/test_baseline_position.py::test_an_unreadable_thread_fails_a_launch_in_its_own_words_and_launches_and_records_nothing | delete | n/a |
| tests/test_baseline_position.py::test_an_unreadable_thread_does_not_stop_reading_an_attempt_or_approving_it_again_but_stops_run_again | keep | upheld |
| tests/test_baseline_position.py::test_simultaneous_approvals_and_a_message_record_one_attempt_with_a_position_the_thread_actually_had | keep | upheld |
| tests/test_baseline_proposal_versions.py::test_a_version_saved_in_the_studio_is_approved_and_run_exactly_as_saved_with_the_reference_it_attached | keep | upheld |
| tests/test_baseline_proposal_versions.py::test_a_version_that_is_not_the_newest_on_the_proposal_ref_cannot_be_approved<br>tests/test_baseline_proposal_versions.py::test_a_commit_that_is_not_on_the_proposal_ref_cannot_be_approved_even_when_it_holds_a_run_config | keep | upheld |
| tests/test_baseline_proposal_versions.py::test_approving_when_no_version_has_been_saved_is_a_visible_absence_and_starts_nothing | delete | n/a |
| tests/test_baseline_proposal_versions.py::test_a_reference_the_studio_attached_exists_and_one_it_never_attached_does_not | delete | n/a |
| tests/test_baseline_proposal_versions.py::test_the_attempt_names_the_version_by_the_commit_it_was_approved_at_and_not_by_a_branch | delete | n/a |
| tests/test_baseline_proposal_versions.py::test_an_attempt_whose_approved_version_cannot_be_read_is_a_declared_422_not_an_empty_result | delete | n/a |
| tests/test_baseline_slots.py::test_a_mask_input_without_a_title_is_a_slot_named_by_its_type_and_id_and_the_launch_binds_that_name | keep | upheld |
| tests/test_baseline_slots.py::test_an_input_named_by_its_node_id_alone_is_not_a_slot_so_the_mask_is_unbound_and_the_binding_unknown<br>tests/test_baseline_slots.py::test_two_inputs_with_one_title_are_ambiguous_and_the_version_cannot_be_approved | delete | n/a |
| tests/test_baseline_slots.py::test_a_workflow_whose_only_output_is_not_a_save_image_node_is_incomplete_and_never_approved | keep | upheld |
| web/src/Approval.test.tsx::a complete run config offers Approve and go with the number of renders and no cost estimate | keep | upheld |
| web/src/Approval.test.tsx::approving shows the running attempt with its progress and a link to its result | keep | upheld |
| web/src/Approval.test.tsx::a second click on Approve and go never approves a different version | delete | n/a |
| web/src/Approval.test.tsx::an incomplete run config names each missing piece and cannot be approved | keep | upheld |
| web/src/Approval.test.tsx::an approval declaring more outputs than the engine supports is refused with the reason before it is sent | delete | n/a |
| web/src/Approval.test.tsx::a version that already has an attempt links to it and offers no second approval | delete | contested→delete |
| web/src/Approval.test.tsx::the result address shows one slot per output with its retained image, scores and evaluation version | delete | n/a |
| web/src/Approval.test.tsx::a running attempt keeps refreshing and stops saying running once the server reports it complete | keep | upheld |
| web/src/Approval.test.tsx::a project with no proposal version yet shows no run config card and no error for it | keep | upheld |
| web/src/Approval.test.tsx::a run config that cannot be read is still reported in the studio's own words | keep | upheld |
| web/src/RunAgain.test.tsx::a failed latest attempt says Failed and offers Run again beside it, and nothing else | keep | upheld |
| web/src/RunAgain.test.tsx::an interrupted latest attempt says Interrupted and offers Run again | delete | n/a |
| web/src/RunAgain.test.tsx::choosing Run again asks for the attempt shown, then shows the new running attempt and its link without the button | keep | upheld |
| web/src/RunAgain.test.tsx::every attempt of the version is reachable by its own link and only the latest is marked | delete | n/a |
| web/src/RunAgain.test.tsx::%s has no Run again and no other action | consolidate | upheld |
| web/src/RunAgain.test.tsx::a refused Run again is shown in the studio's own words and the card keeps its state | keep | upheld |
| web/src/RunAgain.test.tsx::the result address of a %s attempt offers no action | delete | contested→delete |
| web/src/Position.test.tsx::the result says where in the conversation it came from, in words: %j | consolidate | upheld |
| web/src/Position.test.tsx::an attempt still running already says its conversation position, and the line adds no action | keep | upheld |
