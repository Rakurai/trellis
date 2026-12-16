"""A finished attempt releases its branch without anyone having to open it (slice #65, R5, review finding D1)."""

from baseline_support import BaselineProject, SubstituteEngine, complete_run_config, open_studio, wait_until
from test_baseline_approval import approve


def test_the_next_version_is_approved_after_the_first_finished_without_anyone_opening_its_result(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    first_version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        first = approve(studio, first_version).json()
        invocation = engine.await_launches(1)[0]
        engine.release_render()
        wait_until(lambda: (invocation.evaluation_dir / "manifest.json").exists(), "the engine's manifest")
        second_version = baseline.commit(complete_run_config(budget={"seeds": [99], "output_count": 1}))

        later = approve(studio, second_version)

        assert later.status_code == 200
        assert later.json()["attempt_id"] != first["attempt_id"]
        engine.await_launches(2)
    assert engine.launch_count() == 2
