"""A fork only reads its source and moves nothing but its own ref (slice #170, R5 and R6), through real routes and real
Git, with the engine a substitute process.

- R5: the fork reads the source thread's first N records and writes nothing to the source, including the torn-tail
  repair the thread's first load performs. The source's turn log, thread record and files are byte-identical, and the
  Integration thread's own first load still repairs as it did.
- R6: `refs/trellis/proposal/<fork-id>` is created at the commit of the version the attempt ran. No other ref, the
  working tree, the index or the checked-out branch moves, and the source attempt record is byte-identical.
"""

from baseline_support import BaselineProject, SubstituteEngine, open_studio
from conftest import git
from fake_agent import FakeAgent
from fork_support import (
    INTEGRATION_REF,
    finish_attempt,
    fork_directory,
    fork_id_for,
    fork_ref,
    integration_log,
    post_fork,
    refs_of,
    snapshot,
    state_dir,
    stored_lines,
)
from position_support import converse, thread_revision
from test_baseline_restart import record_of
from thread_support import repository_state

TORN = b'{"kind": "operator_message", "id": "torn-by-a-cra'


def test_the_fork_reads_the_source_log_without_repairing_it_and_the_thread_still_repairs_on_its_own_first_load(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as first:
        converse(first, agent, 1, "First")
        attempt_id = finish_attempt(first, engine, version)
        converse(first, agent, 2, "Second")
    with integration_log(baseline.path).open("ab") as log:
        log.write(TORN)
    thread_directory = state_dir(baseline.path) / "threads" / "integration"
    source = snapshot(thread_directory)

    with open_studio(baseline.path, engine, agent=FakeAgent()) as reopened:
        shown = post_fork(reopened, "request-0001", attempt_id)

        assert shown.status_code == 200
        assert shown.json()["prefix"]["records"] == 4
        assert snapshot(thread_directory) == source
        assert integration_log(baseline.path).read_bytes().endswith(TORN)
        stored = stored_lines(fork_directory(baseline.path, shown.json()["fork_id"]) / "turns.jsonl")
        assert stored[:4] == stored_lines(integration_log(baseline.path))[:4]

        # The Integration thread's own first read keeps the behavior it had: it drops the torn record.
        assert thread_revision(reopened) == 8
    assert not integration_log(baseline.path).read_bytes().endswith(TORN)


def test_the_fork_line_starts_at_the_attempts_version_and_no_other_ref_file_or_record_changes(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        approved = finish_attempt(studio, engine, version)
        newer = baseline.commit()
        assert git(baseline.path, "rev-parse", INTEGRATION_REF) == newer != version
        refs = refs_of(baseline.path)
        working = repository_state(baseline.path)
        record = record_of(baseline, approved).read_bytes()
        main = git(baseline.path, "rev-parse", "main")

        shown = post_fork(studio, "request-0001", approved).json()

        fork_id = shown["fork_id"]
        assert fork_id == fork_id_for("request-0001")
        after = refs_of(baseline.path)
        assert after.pop(fork_ref(fork_id)) == version
        assert after == refs
        assert git(baseline.path, "rev-parse", INTEGRATION_REF) == newer
        assert git(baseline.path, "rev-parse", "main") == main
        assert repository_state(baseline.path) == working
        assert record_of(baseline, approved).read_bytes() == record
