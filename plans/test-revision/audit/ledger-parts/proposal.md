# Ledger part: proposal

Reasoning per row: `.test-audit/fragments/proposal.md`. Column 'Adversary': upheld · contested→<action> · restored on reconcile · n/a (deleted by the audit, not retained so not challenged).

| Identifier | Disposition | Adversary |
| --- | --- | --- |
| tests/test_proposal_versions.py::test_saving_a_workflow_commits_the_first_version_with_the_workflow_and_a_baseline_only_change | delete | contested→delete |
| tests/test_proposal_versions.py::test_a_workflow_that_is_not_ui_format_json_is_refused_in_words_and_creates_no_version[not json], [not an object], [api format] | keep | upheld |
| tests/test_proposal_versions.py::test_a_refused_first_save_creates_no_version_and_the_first_save_needs_a_workflow | delete | n/a |
| tests/test_proposal_versions.py::test_bindings_take_the_reference_own_purpose_and_the_save_stores_checks_seeds_outputs_and_constraints | keep | upheld |
| tests/test_proposal_versions.py::test_a_version_with_changed_checks_has_a_different_evaluation_version_and_unchanged_checks_keep_theirs | keep | upheld |
| tests/test_proposal_versions.py::test_a_save_binding_an_unknown_reference_or_one_slot_twice_is_refused_and_changes_nothing[unknown reference], [slot bound twice] | keep | contested→keep (kept over objection) |
| tests/test_proposal_versions.py::test_a_save_that_changes_nothing_creates_no_version_and_a_change_creates_the_next_one | delete | contested→delete |
| tests/test_proposal_versions.py::test_earlier_versions_stay_viewable_and_each_shows_its_own_content_and_identifier | delete | contested→delete |
| tests/test_proposal_versions.py::test_every_version_and_its_content_are_present_after_reopening_and_a_branch_rename | keep | upheld |
| tests/test_proposal_versions.py::test_saving_ignores_user_git_hooks_signing_and_identity | delete | n/a |
| tests/test_proposal_versions.py::test_simultaneous_saves_each_become_a_version_in_one_line_of_history | keep | upheld |
| tests/test_proposal_versions.py::test_the_proposal_routes_need_an_open_project | delete | n/a |
| tests/test_proposal_events.py::test_a_saved_version_is_announced_with_its_identifier_and_no_content | delete | contested→delete |
| tests/test_proposal_events.py::test_only_a_new_version_is_announced_never_a_save_that_changed_nothing_or_was_refused | delete | n/a |
| tests/test_proposal_events.py::test_an_agent_draft_is_announced_like_any_other_new_version_and_a_refused_one_is_not | keep | upheld |
| tests/test_proposal_events.py::test_a_client_that_connects_after_a_version_was_saved_is_sent_ready_and_finds_it_by_refetching | delete | n/a |
| tests/test_proposal_readiness.py::test_only_a_complete_version_is_ready_and_an_incomplete_one_names_each_missing_piece | delete | contested→delete |
| tests/test_proposal_readiness.py::test_a_complete_version_is_not_ready_when_its_node_types_are_unavailable_or_not_installed[no source configured], [a node type is not installed] | keep | upheld |
| tests/test_proposal_readiness.py::test_a_complete_version_is_not_ready_when_its_node_types_are_unavailable_or_not_installed[source cannot say] | delete | n/a |
| tests/test_proposal_readiness.py::test_a_stored_version_that_cannot_be_read_is_shown_as_unreadable_and_never_as_ready | keep | upheld |
| tests/test_proposal_readiness.py::test_each_version_shows_its_own_stored_run_config_and_workflow_graph | delete | contested→delete |
| tests/test_run_config_example.py::test_the_committed_example_is_judged_complete | delete | n/a |
| tests/test_run_config_example.py::test_the_example_covers_what_the_contract_names | delete | n/a |
| tests/test_run_config_example.py::test_each_missing_piece_is_named_when_removed_from_the_example[_without_bindings], [_without_seeds], [_without_required_checks], [_without_per_output_checks], [_with_a_link_to_a_missing_node] | delete | n/a |
| tests/test_run_config_types.py::test_a_check_with_a_weight_is_refused | delete | n/a |
| tests/test_run_config_types.py::test_a_forbidden_element_is_a_required_check_that_holds_when_the_detection_is_absent | delete | n/a |
| tests/test_run_config_types.py::test_a_score_threshold_states_its_direction_and_a_run_config_survives_json | delete | n/a |
| tests/test_run_config_view.py::test_each_incomplete_case_is_shown_with_the_named_item_and_cannot_be_approved[all INCOMPLETE_CASES ids] | delete | n/a |
| tests/test_run_config_view.py::test_a_complete_run_config_shows_its_version_and_render_count_with_no_cost | keep | restored on reconcile (cycle) |
| tests/test_run_config_view.py::test_the_version_is_the_newest_commit_of_the_proposal_ref_whatever_else_is_committed | delete | n/a |
| tests/test_run_config_view.py::test_the_view_reads_committed_content_and_not_the_working_tree | delete | n/a |
| tests/test_run_config_view.py::test_a_run_config_on_the_integration_branch_is_not_a_version | delete | n/a |
| tests/test_run_config_view.py::test_a_project_with_no_proposal_version_is_a_visible_absence | keep | upheld |
| tests/test_run_config_view.py::test_a_run_config_that_does_not_parse_is_a_visible_failure_not_an_empty_config | delete | n/a |
| tests/test_run_config_view.py::test_a_file_that_is_not_json_is_a_visible_failure | delete | n/a |
| tests/test_run_config_view.py::test_a_workflow_that_is_not_in_the_tree_is_named_as_a_problem | delete | n/a |
| tests/test_run_config_view.py::test_the_view_needs_an_open_project | delete | n/a |
| tests/test_completeness_evaluation.py::test_a_fully_stated_config_is_complete | delete | n/a |
| tests/test_completeness_evaluation.py::test_missing_seeds_are_named | delete | n/a |
| tests/test_completeness_evaluation.py::test_an_output_count_below_one_is_named_and_no_output_is_reported_unscored[None, 0, -1] | keep | upheld |
| tests/test_completeness_evaluation.py::test_no_checks_names_the_missing_required_check_and_every_unscored_output | delete | contested→delete |
| tests/test_completeness_evaluation.py::test_only_optional_targets_leave_no_required_check_but_still_score_the_outputs | delete | contested→delete |
| tests/test_completeness_evaluation.py::test_an_aggregate_check_never_scores_an_output_for_a_per_output_requirement | keep | upheld |
| tests/test_completeness_evaluation.py::test_a_required_check_missing_a_piece_names_that_piece[measure None], [measure blank], [threshold None], [evidence None] | keep | upheld |
| tests/test_completeness_evaluation.py::test_an_underspecified_required_check_does_not_score_the_outputs | delete | contested→delete |
| tests/test_completeness_evaluation.py::test_an_optional_target_may_stay_underspecified | delete | n/a |
| tests/test_completeness_evaluation.py::test_a_threshold_that_its_evidence_kind_cannot_supply_is_named[score+detection], [detection+axis_score] | keep | upheld |
| tests/test_completeness_evaluation.py::test_two_checks_with_one_identifier_are_named | keep | upheld |
| tests/test_completeness_workflow.py::test_a_link_whose_node_does_not_exist_is_named | keep | upheld |
| tests/test_completeness_workflow.py::test_a_node_input_that_points_at_a_link_that_does_not_exist_is_named | keep | upheld |
| tests/test_completeness_workflow.py::test_a_node_type_that_is_not_installed_is_named_once | delete | contested→delete |
| tests/test_completeness_workflow.py::test_node_types_the_provider_could_not_report_are_unavailable_and_never_all_missing | delete | contested→delete |
| tests/test_completeness_workflow.py::test_unavailable_node_types_are_explained_as_having_no_configured_source_and_not_as_a_fault | delete | n/a |
| tests/test_completeness_workflow.py::test_a_provider_that_says_why_it_cannot_report_has_that_reason_shown_in_place_of_the_no_source_wording | delete | n/a |
| tests/test_completeness_workflow.py::test_a_workflow_with_no_output_node_is_named | delete | n/a |
| tests/test_completeness_workflow.py::test_a_missing_workflow_file_is_the_only_workflow_problem_and_slot_checks_are_not_guessed | delete | n/a |
| tests/test_completeness_workflow.py::test_a_document_that_is_not_a_ui_format_workflow_is_unreadable[[], "nodes", nodes-not-list, nodes-only] | delete | n/a |
| tests/test_completeness_workflow.py::test_an_image_input_slot_with_no_binding_is_named_by_its_title | keep | restored on reconcile (cycle) |
| tests/test_completeness_workflow.py::test_an_untitled_image_input_slot_is_named_by_its_type_and_id | delete | n/a |
| tests/test_completeness_workflow.py::test_a_binding_for_a_slot_the_workflow_does_not_have_is_named | keep | restored on reconcile (cycle) |
| tests/test_completeness_workflow.py::test_a_binding_to_a_reference_that_does_not_exist_is_named | delete | n/a |
| tests/test_completeness_workflow.py::test_two_image_input_slots_with_one_name_are_ambiguous | keep | restored on reconcile (cycle) |
| tests/test_completeness_workflow.py::test_a_workflow_with_no_image_input_needs_no_binding | delete | n/a |
| web/src/Proposal.test.tsx::supplying a UI-format workflow creates the first version, shown with its identifier and image inputs | keep | upheld |
| web/src/Proposal.test.tsx::a workflow that is not UI format is refused in words and no version appears | delete | contested→delete |
| web/src/Proposal.test.tsx::binding a reference shows its own purpose, and saving adds a version while the earlier one stays reviewable | keep | upheld |
| web/src/Proposal.test.tsx::saving with nothing changed says so and adds no version | delete | contested→delete |
| web/src/Proposal.test.tsx::the summary states the references, the change, the checks and targets and the number of renders in plain terms | keep | upheld |
| web/src/Proposal.test.tsx::an incomplete version names what is missing and is never shown as ready, while a complete one is | keep | upheld |
| web/src/Proposal.test.tsx::a stored version that cannot be read is shown as unreadable in words and never as ready | delete | contested→delete |
| web/src/Proposal.test.tsx::graph and evaluation detail open on demand and show the version being displayed | keep | upheld |
| web/src/Proposal.test.tsx::editing the checks, seeds and output count saves a new version that shows them | delete | contested→delete |
| web/src/Proposal.test.tsx::seeds that are not whole numbers are refused in words and nothing is saved | delete | n/a |
| web/src/Proposal.test.tsx::the result of a save never shows while an earlier version is still displayed | delete | n/a |
| web/e2e/proposal.spec.ts::two saved versions of a proposal are both present, with their content, after the studio restarts, and neither is ready without a node type source | delete | n/a |
