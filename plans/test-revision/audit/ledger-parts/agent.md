# Ledger part: agent

Reasoning per row: `.test-audit/fragments/agent.md`. Column 'Adversary': upheld · contested→<action> · restored on reconcile · n/a (deleted by the audit, not retained so not challenged).

| Identifier | Disposition | Adversary |
| --- | --- | --- |
| tests/test_agent_adapter.py::test_a_new_session_is_created_under_the_threads_id_and_a_later_one_resumed | keep | upheld |
| tests/test_agent_adapter.py::test_the_agent_has_no_built_in_tools_settings_or_skills_and_runs_unprompted_in_dont_ask_mode | keep | upheld |
| tests/test_agent_adapter.py::test_the_agents_state_lives_inside_the_project_and_it_receives_only_trellis_chosen_variables | keep | upheld |
| tests/test_agent_adapter.py::test_runner_stderr_goes_to_the_registered_callback_and_any_tool_use_is_denied_by_name | delete | n/a |
| tests/test_agent_adapter.py::test_stream_messages_become_reply_events | keep | upheld |
| tests/test_agent_adapter.py::test_an_interrupt_is_keyed_on_the_terminal_reason_not_the_error_flag | keep | upheld |
| tests/test_agent_adapter.py::test_a_reply_stopped_during_a_tool_call_ends_as_stopped_whatever_the_runner_reports (both parametrize cases: error result with aborted_tools; no messages at all) | keep | upheld |
| tests/test_agent_adapter.py::test_a_reply_that_completed_before_the_stop_arrived_stays_completed | delete | n/a |
| tests/test_agent_adapter.py::test_exceptions_are_classified_without_their_text [CLINotFoundError, ProcessError cases] | keep | upheld |
| tests/test_agent_adapter.py::test_exceptions_are_classified_without_their_text [ValueError case] | delete | n/a |
| tests/test_agent_tools.py::test_the_agent_is_allowed_exactly_the_three_operations_through_one_in_process_server | consolidate | upheld |
| tests/test_agent_tools.py::test_the_server_offers_the_three_operations_and_nothing_else | delete | n/a |
| tests/test_agent_tools.py::test_a_tool_call_runs_the_operation_with_the_agents_arguments_and_returns_its_content | keep | upheld |
| tests/test_agent_tools.py::test_a_refused_operation_is_an_error_result_the_agent_can_read | consolidate | upheld |
| tests/test_agent_tools.py::test_an_operation_that_raises_is_reported_without_its_text_and_logged_by_class_only | keep | upheld |
| tests/test_agent_tools.py::test_each_reply_has_its_own_operations | delete | n/a |
| tests/test_agent_tools.py::test_the_hook_lets_an_allowed_operation_through [mcp__trellis__draft_run_config case] | keep | upheld |
| tests/test_agent_tools.py::test_the_hook_lets_an_allowed_operation_through [mcp__trellis__list_references, mcp__trellis__read_proposal_version cases] | delete | n/a |
| tests/test_agent_tools.py::test_the_hook_denies_every_other_tool_by_name_and_logs_only_the_name [Bash, mcp__trellis__approve, mcp__other__draft_run_config, draft_run_config cases] | keep | upheld |
| tests/test_agent_tools.py::test_the_hook_denies_every_other_tool_by_name_and_logs_only_the_name [Read, Write, WebFetch, Task, mcp__trellis__launch_render, mcp__trellis__run_again, mcp__trellis__rerun, "" cases] | delete | n/a |
| tests/test_agent_tools.py::test_the_agent_is_told_its_role_the_operations_and_that_trellis_alone_decides_readiness | delete | n/a |
| tests/test_agent_operations.py::test_the_agent_lists_references_by_identity_purpose_and_metadata_and_never_their_pixels | keep | upheld |
| tests/test_agent_operations.py::test_a_draft_is_a_full_save_in_the_version_store_attributed_to_the_agent | keep | upheld |
| tests/test_agent_operations.py::test_each_version_says_whether_it_came_from_the_agent_or_from_an_edit | delete | n/a |
| tests/test_agent_operations.py::test_an_incomplete_draft_is_saved_and_every_missing_piece_is_named | keep | upheld |
| tests/test_agent_operations.py::test_a_complete_draft_is_still_not_ready_while_the_installed_node_types_are_unavailable | delete | n/a |
| tests/test_agent_operations.py::test_a_draft_that_changes_nothing_creates_no_version | keep | upheld |
| tests/test_agent_operations.py::test_stale_link_counters_are_normalized_before_the_workflow_is_checked_and_stored | keep | upheld |
| tests/test_agent_operations.py::test_a_workflow_given_as_json_text_is_checked_like_one_given_as_an_object | keep | upheld |
| tests/test_agent_operations.py::test_a_workflow_that_is_not_ui_format_is_refused_with_an_explanation_and_creates_no_version [cases "this is not json", API-format object] | keep | upheld |
| tests/test_agent_operations.py::test_a_workflow_that_is_not_ui_format_is_refused_with_an_explanation_and_creates_no_version [cases {"nodes": []}, ["nodes"]] | delete | n/a |
| tests/test_agent_operations.py::test_malformed_draft_input_is_refused_at_the_boundary_and_its_values_are_never_echoed [cases: bad check kind, bad output_count, bad seeds, unknown field] | keep | upheld |
| tests/test_agent_operations.py::test_malformed_draft_input_is_refused_at_the_boundary_and_its_values_are_never_echoed [case: check with extra `weight` field] | delete | n/a |
| tests/test_agent_operations.py::test_draft_arguments_that_are_not_an_object_are_refused (None, "a string", ["a list"], 7) | delete | n/a |
| tests/test_agent_operations.py::test_a_draft_binding_an_unknown_reference_or_one_slot_twice_is_refused | delete | n/a |
| tests/test_agent_operations.py::test_a_draft_must_revise_the_newest_version_and_a_stale_one_is_refused_without_a_version | keep | upheld |
| tests/test_agent_operations.py::test_a_first_draft_without_a_workflow_is_refused | delete | n/a |
| tests/test_agent_operations.py::test_reading_a_version_gives_its_run_config_and_a_workflow_summary_without_text_or_paths | keep | upheld |
| tests/test_agent_operations.py::test_the_agent_reads_a_chosen_earlier_version_and_is_told_when_there_is_none_or_it_is_not_found | delete | contested→delete |
| tests/test_agent_operations.py::test_no_operation_the_agent_can_call_changes_main_the_working_tree_or_any_ref_but_the_proposal_for_a_draft | keep | upheld |
| tests/test_agent_operations.py::test_operations_refuse_once_their_reply_has_ended_and_change_nothing | keep | upheld |
| tests/test_agent_operations.py::test_nothing_the_agent_sends_or_reads_is_logged_beyond_operation_names_and_counts | keep | upheld |
| tests/test_agent_drafts_in_thread.py::test_a_saved_draft_is_reported_in_the_thread_by_trellis_with_the_version_it_made | keep | upheld |
| tests/test_agent_drafts_in_thread.py::test_a_refused_draft_is_reported_in_the_thread_in_words_and_creates_no_version | keep | upheld |
| tests/test_agent_drafts_in_thread.py::test_reading_does_not_add_a_note_and_a_reply_without_drafts_has_none | delete | n/a |
| tests/test_agent_drafts_in_thread.py::test_the_notes_are_restored_with_the_thread_when_the_project_is_reopened | keep | upheld |
| tests/test_agent_drafts_in_thread.py::test_a_reply_that_stops_or_fails_after_a_draft_leaves_the_saved_version_and_its_note [stopped, failed cases] | keep | upheld |
| tests/test_agent_drafts_in_thread.py::test_a_reply_that_stops_or_fails_after_a_draft_leaves_the_saved_version_and_its_note [crashed case] | delete | n/a |
| tests/test_agent_drafts_in_thread.py::test_a_reply_stopped_while_a_draft_is_being_saved_ends_with_one_whole_version_and_its_note | keep | upheld |
| tests/test_agent_drafts_in_thread.py::test_a_shutdown_while_a_draft_is_being_saved_waits_for_it_and_keeps_its_note_for_the_reopened_project | keep | upheld |
| tests/test_agent_drafts_in_thread.py::test_a_shutdown_after_a_stop_while_a_draft_is_still_being_saved_keeps_its_note_for_the_reopened_project | delete | n/a |
| tests/test_agent_drafts_in_thread.py::test_versions_saved_before_the_runtime_became_unavailable_stay_intact_and_the_failure_is_explained | delete | n/a |
| tests/test_comfyui_inspector.py::test_the_installed_node_types_are_the_ones_comfyui_lists_plus_those_only_its_frontend_draws | keep | upheld |
| tests/test_comfyui_inspector.py::test_comfyui_being_unreachable_is_unavailable_and_never_none_installed_and_says_where_it_looked | delete | n/a |
| tests/test_comfyui_inspector.py::test_a_comfyui_reply_that_cannot_be_read_is_unavailable_not_an_empty_catalogue [a reply that is not json; a node list that is not a catalogue] | keep | upheld |
| tests/test_comfyui_inspector.py::test_a_comfyui_reply_that_cannot_be_read_is_unavailable_not_an_empty_catalogue [a comfyui error response (500)] | delete | n/a |
| tests/test_comfyui_inspector.py::test_a_bad_address_is_named_at_startup | delete | n/a |
| tests/test_comfyui_inspector.py::test_the_default_address_is_local_comfyui | delete | n/a |
| tests/test_studio_node_types.py::test_a_complete_version_reads_as_ready_when_the_studios_comfyui_has_every_node_type | keep | upheld |
| tests/test_studio_node_types.py::test_a_node_type_that_comfyui_lacks_is_named_and_the_version_is_never_ready | delete | n/a |
| tests/test_studio_node_types.py::test_an_unreachable_comfyui_is_unavailable_with_its_own_explanation_and_never_none_installed | delete | n/a |
| web/src/Drafts.test.tsx::a version the agent drafts appears without a reload, while the displayed version, its selection and the operator's unsaved edits stay as they were | keep | upheld |
| web/src/Drafts.test.tsx::each version says whether the agent drafted it or the operator saved it, in the list and beside the displayed version | delete | contested→delete |
| web/src/Drafts.test.tsx::with no version displayed yet, an agent draft is listed and announced but not displayed, and the form keeps what the operator entered | keep | upheld |
| web/src/Drafts.test.tsx::a client that missed the announcement converges on the stored versions when its stream returns | keep | upheld |
| web/src/Drafts.test.tsx::the workspace opens one project event stream for the thread and the proposal and closes it when it goes away | delete | n/a |
| web/src/Drafts.test.tsx::the thread tells the operator that a version exists, with its readiness from the proposal, and opening it displays it | keep | upheld |
| web/src/Drafts.test.tsx::a draft that changed nothing is reported as such, and a refused one in words with no version to open | delete | n/a |
| web/src/Drafts.test.tsx::the agent saying a version is ready changes nothing: only the studio's own assessment is shown | delete | n/a |
