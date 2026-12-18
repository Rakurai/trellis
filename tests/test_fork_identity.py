"""Identity, idempotency, crash safety and the stable address of a fork, through real routes, real Git and real files,
with the engine a substitute process. The contract is in `fork_support`.

A retry, a restart and a double click return one workspace, and two request ids on one source make two. `fork.json` is
written last, so a fork interrupted before it is never shown, and the retry completes it at the same paths. The
workspace's address `forks/<fork-id>` is a location the backend decides exists and it is the last viewed one after a
restart.
"""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from baseline_support import BaselineProject, SubstituteEngine, open_studio
from conftest import git
from fork_support import (
    FORKS,
    error_of,
    finish_attempt,
    fork_directory,
    fork_id_for,
    fork_ref,
    get_fork,
    post_fork,
    refs_of,
    snapshot,
    state_dir,
)


def fork_directories(project: Path) -> list[str]:
    threads = state_dir(project) / "threads"
    return sorted(entry.name for entry in threads.iterdir() if entry.name != "integration") if threads.is_dir() else []


def fork_refs(project: Path) -> list[str]:
    prefix = "refs/trellis/proposal/"
    return sorted(ref for ref in refs_of(project) if ref.startswith(prefix) and not ref.endswith("/integration"))


def outside_fork(project: Path, fork_id: str) -> dict[str, tuple[bytes, int] | None]:
    """The project's state files other than the fork's own."""
    own = f"threads/{fork_id}"
    return {path: item for path, item in snapshot(state_dir(project)).items() if not path.startswith(own)}


def test_one_request_is_one_workspace_after_retries_and_a_restart_and_two_requests_are_two(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        first = post_fork(studio, "request-0001", attempt_id)
        again = post_fork(studio, "request-0001", attempt_id)
        second = post_fork(studio, "request-0002", attempt_id)

        assert (first.status_code, again.status_code, second.status_code) == (200, 200, 200)
        assert first.json() == again.json()
        assert first.json()["fork_id"] == fork_id_for("request-0001")
        assert second.json()["fork_id"] == fork_id_for("request-0002") != first.json()["fork_id"]
    assert fork_directories(baseline.path) == sorted([fork_id_for("request-0001"), fork_id_for("request-0002")])
    assert fork_refs(baseline.path) == sorted(
        [fork_ref(fork_id_for("request-0001")), fork_ref(fork_id_for("request-0002"))]
    )

    with open_studio(baseline.path, engine) as reopened:
        after_restart = post_fork(reopened, "request-0001", attempt_id)
        assert after_restart.json() == first.json()
        assert get_fork(reopened, first.json()["fork_id"]).json() == first.json()
        assert reopened.get(f"/api/project/attempts/{attempt_id}").json()["link"] == first.json()["origin"]["link"]
    assert fork_directories(baseline.path) == sorted([fork_id_for("request-0001"), fork_id_for("request-0002")])


def test_simultaneous_requests_with_one_id_make_one_workspace(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    together = threading.Barrier(8)
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)

        def fork_together() -> tuple[int, object]:
            together.wait()
            response = post_fork(studio, "request-0001", attempt_id)
            return response.status_code, response.json()

        with ThreadPoolExecutor(8) as pool:
            answers = [future.result(30) for future in [pool.submit(fork_together) for _ in range(8)]]

    assert {status for status, _ in answers} == {200}
    assert len({str(body) for _, body in answers}) == 1
    assert fork_directories(baseline.path) == [fork_id_for("request-0001")]
    assert fork_refs(baseline.path) == [fork_ref(fork_id_for("request-0001"))]


def test_a_fork_interrupted_before_its_record_is_never_shown_and_the_retry_completes_it_at_the_same_paths(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    fork_id = fork_id_for("request-0001")
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        newer = baseline.commit()
    # What a crash after the copy and the ref but before `fork.json` leaves: a longer, wrong log and a ref elsewhere.
    leftover = fork_directory(baseline.path, fork_id)
    leftover.mkdir(parents=True)
    (leftover / "turns.jsonl").write_bytes(b'{"kind": "operator_message", "id": "stale"}\n' * 5)
    git(baseline.path, "update-ref", fork_ref(fork_id), newer)
    outside = outside_fork(baseline.path, fork_id)
    other_refs = {ref: sha for ref, sha in refs_of(baseline.path).items() if ref != fork_ref(fork_id)}

    with open_studio(baseline.path, engine) as reopened:
        assert error_of(get_fork(reopened, fork_id))[:2] == (404, "fork_not_found")

        completed = post_fork(reopened, "request-0001", attempt_id)

        assert completed.status_code == 200
        assert completed.json()["fork_id"] == fork_id
        assert completed.json()["proposal_version"] == version
        assert get_fork(reopened, fork_id).json() == completed.json()
    assert git(baseline.path, "rev-parse", fork_ref(fork_id)) == version
    completed_log = (leftover / "turns.jsonl").read_text().splitlines()
    assert [json.loads(line)["kind"] for line in completed_log] == ["fork_divider"]
    assert (leftover / "fork.json").is_file()
    assert outside_fork(baseline.path, fork_id) == outside
    assert {ref: sha for ref, sha in refs_of(baseline.path).items() if ref != fork_ref(fork_id)} == other_refs


def test_the_workspace_address_is_a_location_the_backend_decides_and_it_is_the_last_viewed_after_a_restart(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        fork_id = post_fork(studio, "request-0001", attempt_id).json()["fork_id"]

        unknown = studio.put("/api/project/location", json={"location": "forks/nowhere"})
        recorded = studio.put("/api/project/location", json={"location": f"forks/{fork_id}"})

        assert (unknown.status_code, unknown.json()["error"]["kind"]) == (404, "location_not_found")
        assert recorded.status_code == 200 and recorded.json() == {"location": f"forks/{fork_id}"}
        missing = get_fork(studio, "nowhere")
        assert error_of(missing)[:2] == (404, "fork_not_found")
        assert studio.get(f"{FORKS}/nowhere/conversation").status_code == 404

    with open_studio(baseline.path, engine) as reopened:
        assert reopened.get("/api/studio").json()["location"] == f"forks/{fork_id}"
        assert get_fork(reopened, fork_id).status_code == 200
