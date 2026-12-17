"""Reading or taking a download changes nothing (slice #266, R3). Listing downloads, saving a clean image and being
refused an unsafe one write no project file or Git state, start no engine run, add no attempt and touch no conversation,
and a repeated save returns the same bytes. Saving is a plain request the operator's browser makes: nothing here
approves, selects or asks the agent.
"""

import pytest

from attempt_support import ATTEMPT, check
from baseline_support import BaselineProject, SubstituteEngine, allow_outputs, batch_config, open_studio
from conftest import git
from download_support import downloads, finish_attempt, tree_state
from qualification_support import at_least
from substitute_engine import synthetic_png


def test_listing_saving_and_being_refused_write_nothing_start_nothing_and_save_the_same_bytes_again(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow_outputs(2, monkeypatch, engine)
    engine.report(outputs=[{"png": "clean"}, {"png": "text"}])
    version = baseline.commit(batch_config(check("floor", "aesthetic", at_least(0.5)), seeds=(11, 22)))
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        before_files = tree_state(baseline.path)
        before_refs = git(baseline.path, "for-each-ref")
        launches = engine.launch_count()
        attempts_before = studio.get(f"{ATTEMPT}/{attempt_id}").json()

        offered = downloads(studio, attempt_id)
        first = studio.get(offered["output-1"]["url"])
        second = studio.get(offered["output-1"]["url"])
        refused = studio.get(f"{ATTEMPT}/{attempt_id}/outputs/output-2/download")
        listed_again = downloads(studio, attempt_id)

        after_files = tree_state(baseline.path)
        after_refs = git(baseline.path, "for-each-ref")
        attempts_after = studio.get(f"{ATTEMPT}/{attempt_id}").json()

    assert first.content == second.content == synthetic_png(11, 0, "clean")
    assert refused.status_code == 422
    assert listed_again == offered
    assert after_files == before_files
    assert after_refs == before_refs
    assert engine.launch_count() == launches == 1
    assert attempts_after == attempts_before
    assert git(baseline.path, "status", "--porcelain") == ""
