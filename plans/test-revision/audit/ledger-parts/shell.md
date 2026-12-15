# Ledger part: shell

Reasoning per row: `.test-audit/fragments/shell.md`. Column 'Adversary': upheld · contested→<action> · restored on reconcile · n/a (deleted by the audit, not retained so not challenged).

| Identifier | Disposition | Adversary |
| --- | --- | --- |
| tests/test_create_project.py::test_create_in_a_new_nested_directory_opens_a_project_with_empty_main; tests/test_create_project.py::test_created_repository_is_valid_with_the_marker_as_its_only_committed_file | keep | upheld |
| tests/test_create_project.py::test_an_existing_empty_directory_is_accepted | keep | upheld |
| tests/test_create_project.py::test_created_repository_shares_no_history_with_the_repository_that_contains_it | delete | contested→delete |
| tests/test_create_project.py::test_creation_ignores_user_git_configuration_for_signing_and_default_branch | delete | contested→delete |
| tests/test_create_project.py::test_a_directory_that_already_holds_files_is_refused_and_left_byte_identical[populate_hidden_only]; tests/test_create_project.py::test_a_directory_that_already_holds_files_is_refused_and_left_byte_identical[populate_git_repository] | keep | upheld |
| tests/test_create_project.py::test_a_directory_that_already_holds_files_is_refused_and_left_byte_identical[populate_files] | delete | n/a |
| tests/test_create_project.py::test_a_relative_path_is_refused_and_creates_nothing | keep | upheld |
| tests/test_create_project.py::test_simultaneous_creations_open_exactly_one_project | keep | upheld |
| tests/test_create_project.py::test_studio_without_a_project_suggests_a_default_location | delete | n/a |
| tests/test_create_project.py::test_after_a_refusal_the_operator_can_create_in_a_different_directory | delete | n/a |
| tests/test_create_project.py::test_a_path_that_is_a_file_is_refused_without_change | delete | n/a |
| tests/test_create_project.py::test_only_one_project_is_open_and_a_second_creation_changes_nothing | delete | n/a |
| tests/test_create_project.py::test_the_integration_thread_is_unavailable_until_a_project_is_open | delete | n/a |
| tests/test_create_project.py::test_user_git_hooks_do_not_block_creation | delete | n/a |
| tests/test_create_project.py::test_an_existing_directory_the_studio_cannot_read_is_refused_in_words_and_left_unchanged | delete | n/a |
| tests/test_interrupted_creation.py::test_a_creation_interrupted_before_the_marker_commit_is_refused_as_not_a_trellis_project_and_left_alone[init_only]; [marker_written]; [marker_staged]; [marker_untracked_beside_another_commit] | keep | upheld |
| tests/test_interrupted_creation.py::test_a_partly_drafted_project_reopens_with_every_file_and_staged_change_unchanged | keep | upheld |
| tests/test_interrupted_creation.py::test_a_created_project_never_drafted_reopens_unchanged_after_the_studio_is_killed | delete | n/a |
| tests/test_open_project.py::test_opening_a_project_shows_the_same_workspace_state_as_a_created_one | keep | upheld |
| tests/test_open_project.py::test_opening_leaves_history_committed_files_and_working_tree_status_unchanged | delete | contested→delete |
| tests/test_open_project.py::test_a_trailing_slash_or_symlinked_path_opens_the_project_at_its_resolved_location | keep | upheld |
| tests/test_open_project.py::test_a_directory_that_is_not_an_openable_project_is_refused_in_words_and_left_unchanged[refuse_missing-404-directory_missing]; [refuse_plain_directory-422-not_a_trellis_project]; [refuse_repository_without_marker-422-not_a_trellis_project]; [refuse_directory_inside_a_project-422-not_a_trellis_project]; [refuse_marker_without_repository-422-not_a_trellis_project] | keep | upheld |
| tests/test_open_project.py::test_a_directory_that_is_not_an_openable_project_is_refused_in_words_and_left_unchanged[refuse_moved-404-directory_missing] | delete | n/a |
| tests/test_open_project.py::test_a_marker_the_studio_cannot_accept_is_reported_as_a_marker_problem_and_nothing_opens[not json]; [{"format": 2}] | keep | upheld |
| tests/test_open_project.py::test_a_marker_the_studio_cannot_accept_is_reported_as_a_marker_problem_and_nothing_opens[[1]]; [{}] | delete | n/a |
| tests/test_open_project.py::test_a_directory_the_studio_cannot_read_is_refused_and_its_permissions_are_unchanged | delete | contested→delete |
| tests/test_open_project.py::test_a_path_that_is_a_file_or_is_relative_is_refused_as_an_invalid_directory | keep | upheld |
| tests/test_open_project.py::test_with_a_project_open_a_second_open_is_refused_and_the_first_stays_open; tests/test_open_project.py::test_creating_with_a_project_opened_is_refused | delete | contested→delete |
| tests/test_open_project.py::test_each_refusal_has_its_own_message_so_the_operator_can_tell_the_causes_apart | delete | n/a |
| tests/test_open_project.py::test_after_a_refusal_the_operator_can_open_a_project | delete | n/a |
| tests/test_open_project.py::test_simultaneous_opens_open_exactly_one_project | delete | n/a |
| tests/test_open_project.py::test_opening_and_refusing_are_logged_with_their_outcome | delete | n/a |
| tests/test_project_lock.py::test_a_project_open_in_one_studio_is_reported_as_open_elsewhere_by_a_second | keep | upheld |
| tests/test_project_lock.py::test_a_lock_left_by_a_studio_that_was_killed_does_not_block_opening | delete | contested→delete |
| tests/test_project_lock.py::test_a_project_created_by_one_studio_is_held_against_a_second | keep | upheld |
| tests/test_project_lock.py::test_holding_a_project_leaves_its_committed_state_untouched | delete | n/a |
| tests/test_project_lock.py::test_the_second_studio_can_still_open_a_different_project | delete | n/a |
| tests/test_project_lock.py::test_a_project_created_by_a_studio_that_was_killed_can_be_opened | delete | n/a |
| tests/test_last_project.py::test_creating_a_project_records_it_in_the_per_user_directory_and_not_in_the_project | delete | contested→delete |
| tests/test_last_project.py::test_a_restarted_studio_given_no_path_reopens_the_recorded_project[crash]; [stop] | keep | upheld |
| tests/test_last_project.py::test_a_path_given_at_startup_opens_that_project_and_takes_precedence_over_the_record | keep | upheld |
| tests/test_last_project.py::test_a_relative_startup_path_is_resolved_against_the_working_directory | keep | upheld |
| tests/test_last_project.py::test_a_startup_path_that_cannot_be_opened_is_reported_and_the_record_is_not_used_instead | keep | upheld |
| tests/test_last_project.py::test_each_cause_a_recorded_project_cannot_open_is_reported_with_its_own_message_and_nothing_opens | delete | contested→delete |
| tests/test_last_project.py::test_a_missing_or_malformed_record_means_no_project_recorded_and_says_nothing[None]; [not json]; [{"format": 1, "path": "relative/project"}] | keep | upheld |
| tests/test_last_project.py::test_a_missing_or_malformed_record_means_no_project_recorded_and_says_nothing[""]; [[1]]; [{"format": 2, "path": "/somewhere"}]; [{"format": 1}]; [{"format": 1, "path": ""}] | delete | n/a |
| tests/test_last_project.py::test_a_malformed_record_is_replaced_when_a_project_is_opened | delete | contested→delete |
| tests/test_last_project.py::test_a_record_that_cannot_be_written_does_not_stop_a_project_opening | keep | upheld |
| tests/test_last_project.py::test_opening_a_project_records_it_and_a_later_open_elsewhere_replaces_the_record | delete | n/a |
| tests/test_last_project.py::test_the_operator_can_create_a_project_after_a_recorded_project_failed_to_open | delete | n/a |
| tests/test_last_project.py::test_an_unreadable_record_means_no_project_recorded_and_says_nothing | delete | n/a |
| tests/test_last_project.py::test_a_recorded_project_that_was_deleted_is_reported_and_never_shown_as_an_empty_project | delete | n/a |
| tests/test_location.py::test_a_project_opens_at_integration_and_viewing_it_is_recorded_outside_git | keep | upheld |
| tests/test_location.py::test_a_location_that_does_not_exist_is_refused_in_words_and_nothing_is_recorded | delete | contested→delete |
| tests/test_location.py::test_a_location_file_the_studio_cannot_use_opens_the_project_at_integration_and_is_repaired_by_viewing[not json]; [{"format": 1, "location": "branch-9"}] | keep | upheld |
| tests/test_location.py::test_a_location_file_the_studio_cannot_use_opens_the_project_at_integration_and_is_repaired_by_viewing[]; [[]]; [{"format": 2, "location": "integration"}]; [{"format": 1}] | delete | n/a |
| tests/test_location.py::test_with_no_project_open_there_is_no_location_and_none_can_be_recorded | delete | n/a |
| tests/test_loopback.py::test_a_request_from_a_non_loopback_address_is_refused | keep | upheld |
| tests/test_loopback.py::test_a_loopback_client_with_a_foreign_host_header_is_refused | keep | upheld |
| tests/test_loopback.py::test_loopback_host_names_are_served[http://localhost:8000]; [http://[::1]:8000] | keep | upheld |
| tests/test_loopback.py::test_the_started_studio_listens_on_loopback_and_not_on_the_network_interface | keep | contested→keep (kept over objection) |
| tests/test_loopback.py::test_a_refused_creation_has_no_effect | delete | n/a |
| tests/test_loopback.py::test_loopback_host_names_are_served[http://127.0.0.1:8000] | delete | n/a |
| tests/test_web_app.py::test_assets_and_client_routes_are_served_from_the_build | keep | upheld |
| tests/test_web_app.py::test_a_path_escaping_the_build_does_not_serve_outside_files | delete | contested→delete |
| tests/test_web_app.py::test_an_unknown_api_path_stays_a_not_found_rather_than_html | delete | n/a |
| tests/test_web_app.py::test_without_a_build_the_api_still_answers_and_other_paths_are_not_found | delete | n/a |
| tests/test_openapi_contract.py::test_committed_openapi_document_matches_the_application | keep | upheld |
| tests/test_openapi_contract.py::test_getting_an_attempt_declares_the_unreadable_run_config_failure | delete | n/a |
| tests/test_event_stream.py::test_the_stream_announces_a_change_made_between_a_client_fetching_and_connecting | keep | upheld |
| tests/test_event_stream.py::test_a_client_that_reconnects_during_a_reply_converges_on_the_stored_thread | delete | n/a |
| tests/test_event_stream.py::test_the_stream_needs_an_open_project | delete | n/a |
| web/src/App.test.tsx::creating a project replaces the form with the workspace regions | delete | contested→delete |
| web/src/App.test.tsx::a refusal is shown in an alert, the path stays editable, and a different directory succeeds | keep | upheld |
| web/src/App.test.tsx::the form is prefilled with the suggested directory | delete | n/a |
| web/src/App.test.tsx::while the studio decides, the form is locked | delete | n/a |
| web/src/OpenProject.test.tsx::opening a typed path shows the workspace a created project shows | keep | upheld |
| web/src/OpenProject.test.tsx::a plain-text create failure (500) shows a generic alert in words and the form stays editable | keep | upheld |
| web/src/OpenProject.test.tsx::a plain-text create failure (403) shows a generic alert in words and the form stays editable; web/src/OpenProject.test.tsx::a plain-text open failure (500) shows a generic alert in words and the form stays editable | delete | n/a |
| web/src/OpenProject.test.tsx::a 404 directory_missing refusal is shown in words, never as a project, and the path stays editable; web/src/OpenProject.test.tsx::a 422 directory_unreadable refusal is shown in words, never as a project, and the path stays editable; web/src/OpenProject.test.tsx::a 422 not_a_trellis_project refusal is shown in words, never as a project, and the path stays editable; web/src/OpenProject.test.tsx::a 409 project_open_elsewhere refusal is shown in words, never as a project, and the path stays editable | delete | n/a |
| web/src/OpenProject.test.tsx::the operator can switch to opening a project and the path field offers the suggested directory | delete | n/a |
| web/src/OpenProject.test.tsx::while the studio decides, the open form is locked | delete | n/a |
| web/src/OpenProject.test.tsx::an open refusal does not carry over to the create form | delete | n/a |
| web/src/Location.test.tsx::the root address redirects to the stored location and shows that view | keep | upheld |
| web/src/Location.test.tsx::a location's own address shows the same view, with the sidebar entry marked as current | keep | upheld |
| web/src/Location.test.tsx::the address /nowhere names no location, so the operator is told in words and no empty view is shown | keep | upheld |
| web/src/Location.test.tsx::the address /integration/extra names no location, so the operator is told in words and no empty view is shown | delete | n/a |
| web/src/Location.test.tsx::a project that failed to open is reported in the studio's words with both choices still available | keep | upheld |
| web/src/Location.test.tsx::opening a project after a failure clears the report and lands on the project's location | keep | upheld |
| web/src/Location.test.tsx::a location's address with no project open shows the first screen, never an empty workspace | delete | n/a |
| web/src/Panels.test.tsx::both panels start expanded with a labelled toggle that reports its state; web/src/Panels.test.tsx::the sidebar collapses to its toggle and expands again, leaving the conversation alone; web/src/Panels.test.tsx::the conversation hides to its toggle and shows again, leaving the sidebar alone; web/src/Panels.test.tsx::with both panels collapsed the status stays readable in words | delete | n/a |
| web/e2e/create-project.spec.ts::the operator creates a project and sees an empty Main and an empty Integration thread | keep | upheld |
| web/e2e/arrival.spec.ts::a version saved elsewhere appears in an open page without a reload, and leaves its displayed version and unsaved entries alone | delete | contested→delete |
| web/e2e/create-project.spec.ts::creating in a directory that holds files tells the operator and leaves the files unchanged | delete | n/a |
| web/e2e/open-project.spec.ts::the operator opens an existing project by typing its path and sees the empty workspace | delete | n/a |
| web/e2e/open-project.spec.ts::directories that cannot be opened each say why, show no project and stay unchanged | delete | n/a |
| web/e2e/return-to-project.spec.ts::closing the browser and restarting the studio return to the same project and location | delete | n/a |
| web/e2e/return-to-project.spec.ts::a project path given at startup opens instead of the recorded project | delete | n/a |
| web/e2e/return-to-project.spec.ts::a recorded project whose directory is gone is reported, never shown as empty, and the choices remain | delete | n/a |
| web/e2e/return-to-project.spec.ts::an address naming no location says so in words | delete | n/a |
| web/e2e/return-to-project.spec.ts::each panel collapses and expands, at the board widths, and the status stays in words | delete | n/a |
