# Ledger part: thread-references

Reasoning per row: `.test-audit/fragments/thread-references.md`. Column 'Adversary': upheld · contested→<action> · restored on reconcile · n/a (deleted by the audit, not retained so not challenged).

| Identifier | Disposition | Adversary |
| --- | --- | --- |
| tests/test_thread.py::test_a_sent_message_records_its_subject_and_the_reply_streams_to_the_end | keep | upheld |
| tests/test_thread.py::test_a_blank_message_is_refused_and_a_second_message_waits_for_the_streaming_reply | keep | upheld |
| tests/test_thread.py::test_stopping_a_reply_keeps_its_text_the_thread_and_the_references_and_the_next_message_continues | keep | upheld |
| tests/test_thread.py::test_a_stop_is_shown_as_stopping_until_it_takes_effect_and_a_reply_that_finishes_first_is_completed | delete | n/a |
| tests/test_thread.py::test_stopping_an_unknown_or_finished_reply_is_refused | delete | n/a |
| tests/test_thread.py::test_an_unavailable_runtime_is_explained_in_the_thread_and_the_project_stays_usable | delete | contested→delete |
| tests/test_thread.py::test_a_studio_with_no_agent_runtime_fails_each_reply_as_unavailable_without_blocking_the_thread | keep | upheld |
| tests/test_thread.py::test_a_raw_runner_error_is_classified_and_never_shown_stored_or_logged | keep | upheld |
| tests/test_thread.py::test_with_no_project_open_the_thread_cannot_be_written | delete | n/a |
| tests/test_thread_log.py::test_a_torn_final_record_is_ignored_and_its_reply_is_partial | keep | upheld |
| tests/test_thread_log.py::test_a_malformed_record_before_the_end_is_a_visible_failure_not_a_shorter_thread | keep | upheld |
| tests/test_thread_log.py::test_a_record_for_a_reply_that_never_started_is_a_visible_failure | delete | n/a |
| tests/test_thread_log.py::test_a_stream_client_that_disconnects_releases_its_subscription | delete | n/a |
| tests/test_thread_recovery.py::test_reopening_restores_turns_and_references_without_starting_an_agent_and_resumes_the_same_session | keep | upheld |
| tests/test_thread_recovery.py::test_a_reply_in_flight_when_the_studio_stopped_is_shown_as_partial_and_the_thread_continues | keep | upheld |
| tests/test_thread_recovery.py::test_a_session_that_never_started_is_created_again_not_resumed | keep | upheld |
| tests/test_reference_store.py::test_an_attach_interrupted_after_the_media_is_written_lists_nothing_and_leaves_no_files | delete | n/a |
| tests/test_reference_store.py::test_media_left_without_metadata_by_a_crash_is_not_listed_and_the_next_attach_succeeds | keep | upheld |
| tests/test_references.py::test_an_attached_reference_has_its_purpose_a_stable_identity_and_its_media_outside_git | keep | upheld |
| tests/test_references.py::test_references_get_distinct_identities_even_for_identical_files | delete | contested→delete |
| tests/test_references.py::test_a_reference_keeps_its_identity_purpose_and_media_after_the_project_is_reopened | delete | n/a |
| tests/test_references.py::test_a_reference_without_a_purpose_or_an_image_is_refused_and_nothing_is_stored | keep | upheld |
| tests/test_references.py::test_an_oversized_reference_is_refused_in_words_and_nothing_is_stored | delete | n/a |
| tests/test_references.py::test_an_unknown_reference_is_not_found_and_attaching_needs_an_open_project | delete | n/a |
| web/src/Thread.test.tsx::a sent message appears, the composer clears and the reply streams in as it grows | keep | upheld |
| web/src/Thread.test.tsx::new streamed text leaves the draft being typed untouched | keep | upheld |
| web/src/Thread.test.tsx::Stop reply is offered only while a reply streams, keeps the partial text and shows the reply as stopped | keep | upheld |
| web/src/Thread.test.tsx::a failed reply says what failed and what still works, and the conversation stays usable | keep | upheld |
| web/src/Thread.test.tsx::a reopened thread shows its stored turns, with an interrupted reply marked incomplete, and starts nothing | keep | upheld |
| web/src/Thread.test.tsx::after the event stream drops and returns, the thread shows the stored state, not what the stream last said | keep | upheld |
| web/src/References.test.tsx::an attached image with its purpose appears in the workspace as a reference | delete | contested→delete |
| web/src/References.test.tsx::references the studio already stores are listed when the project opens | delete | n/a |
| web/src/References.test.tsx::a reference the studio refuses is explained in words and is not listed | keep | upheld |
| web/e2e/references.spec.ts::an attached reference with its purpose is still there, with its media, after the studio restarts | keep | upheld |
