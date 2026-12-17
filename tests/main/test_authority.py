"""Only the operator's acceptance advances Main, and a revision outlives the engine's files (slice #182, R1, R2, R7),
through real routes and real Git, with the substitute engine shaped to report real scores and the Studio Agent a fake.
No real render.

R1 is a whole-studio drive that never accepts. The routes it drives are recorded, so the test fails when a mutating
route exists that the drive does not reach, and the only mutating route it leaves out is the acceptance command. A new
route therefore has to be driven here, and shown not to move Main, before the suite passes.
"""

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import cast

import httpx
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from agent_support import complete_draft, refs
from attempt_support import approve, await_complete, run_again
from baseline_support import (
    BaselineProject,
    SubstituteEngine,
    as_retained_before_evaluator_kinds,
    open_studio,
    wait_until,
)
from conftest import git
from fake_agent import FakeAgent
from fork_support import fork_entries, fork_id_for, fork_ref, fork_send, fork_stop, get_fork, post_fork, put_title
from main_support import (
    EVIDENCE_RECORD,
    accept,
    attempt_image,
    blob,
    capture,
    finished_result,
    review_of,
    reviewed_token,
    revision_commits,
    sha256,
)
from position_support import converse
from proposal_support import PROPOSAL_REF, complete_body, saved
from studio_server import Studio
from substitute_engine import fake_png
from thread_support import THREAD, attach, entries, set_role, stop
from trellis_studio.agent.operations import OPERATION_NAMES
from trusted_support import register, unregister

ACCEPT_ROUTE = ("post", "/api/project/attempts/{attempt_id}/acceptance")
REVISIONS = "/api/project/main/revisions"


def mutating_routes(studio: TestClient) -> set[tuple[str, str]]:
    return {
        (method, path)
        for path, operations in studio.app.openapi()["paths"].items()  # type: ignore[attr-defined]
        for method in operations
        if method in {"post", "put", "patch", "delete"}
    }


def record_routes(studio: TestClient) -> set[tuple[str, str]]:
    """Every (method, route template) the studio is asked for from now on, matched to the route that served it."""
    routes = [route for route in studio.app.routes if isinstance(route, APIRoute)]  # type: ignore[attr-defined]
    driven: set[tuple[str, str]] = set()

    def note(request: httpx.Request) -> None:
        for route in routes:
            if request.method in (route.methods or ()) and route.path_regex.match(request.url.path):
                driven.add((request.method.lower(), route.path))

    studio.event_hooks["request"].append(note)
    return driven


def test_driving_the_whole_studio_through_a_baseline_without_accepting_leaves_main_untouched(
    baseline: BaselineProject, engine: SubstituteEngine, start_server: Callable[..., Studio], tmp_path: Path
) -> None:
    marker_commit = git(baseline.path, "rev-parse", "refs/heads/main")
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        driven = record_routes(studio)
        http = cast(httpx.Client, studio)  # a test client is an HTTP client; the helpers are typed for the base class
        before = capture(baseline.path)
        refs_before = refs(baseline.path)

        # Drafting: a reference, a conversation, the operator's own proposal versions and an edit of the newest.
        reference = attach(http, "structure").json()["id"]
        assert set_role(http, reference, "palette").status_code == 200
        converse(studio, agent, 1, "Draft a baseline")
        first = saved(http, complete_body(reference))
        newest = saved(http, complete_body(reference) | {"seeds": [21, 22], "based_on": first["id"]})

        # Every tool in the agent's allow-list, called by the agent inside a reply, and a reply the operator stops.
        assert studio.post(f"{THREAD}/messages", json={"text": "Use your tools"}).status_code == 202
        reply = agent.reply(2)
        arguments: dict[str, object | None] = {
            "list_references": None,
            "read_proposal_version": {"version_id": newest["id"]},
            "draft_run_config": complete_draft(reference, based_on=str(newest["id"])),
            "list_trusted_handles": None,
            "read_result": {"attempt_id": "0" * 32},
            "list_main_revisions": None,
            "list_forks": None,
            "list_installed_resources": {"kind": None},
        }
        assert set(arguments) == set(OPERATION_NAMES)
        for name in OPERATION_NAMES:
            refused = reply.call(name, arguments[name]).refused
            assert refused is (name == "read_result"), name  # no attempt exists yet, and that is refused in words
        reply.complete()
        wait_until(lambda: entries(http)[-1]["state"] == "completed", "the reply to complete")
        assert studio.post(f"{THREAD}/messages", json={"text": "Keep going"}).status_code == 202
        agent.reply(3)
        stop(http, entries(http)[-1]["id"])

        # Approval, a retried approval, a failed run and Run again, then a result that qualifies.
        version = baseline.commit()
        engine.report(ending="failed")
        failed = str(approve(studio, version).json()["attempt_id"])
        assert approve(studio, version).json()["attempt_id"] == failed
        engine.await_launches(1)
        engine.release_render()
        wait_until(lambda: studio.get(f"/api/project/attempts/{failed}").json()["state"] == "complete", "the end")
        engine.report()
        attempt_id = str(run_again(studio, failed).json()["attempt_id"])
        await_complete(studio, attempt_id)
        as_retained_before_evaluator_kinds(baseline.path, attempt_id)

        # Viewing: the result, its image (R7: it needs no acceptance), the review, a revision that does not exist,
        # the recorded locations, the project, and the two project routes that refuse while a project is open.
        image = studio.get(f"/api/project/attempts/{attempt_id}/outputs/output-1/image")
        assert (image.status_code, image.content) == (200, fake_png(1234))
        assert image.headers["content-type"] == "image/png"
        assert review_of(studio, attempt_id).json()["offer"] == {"kind": "acceptable"}
        assert studio.get(f"{REVISIONS}/1").status_code == 404
        for location in (f"results/{attempt_id}", "integration"):
            assert studio.put("/api/project/location", json={"location": location}).status_code == 200
        assert studio.get("/api/studio").json()["project"]["main"] == {"kind": "empty", "revision_count": 0}
        assert studio.post("/api/projects", json={"directory": str(tmp_path / "other")}).status_code == 409
        assert studio.post("/api/projects/open", json={"directory": str(baseline.path)}).status_code == 409

        # Forking the result, messaging the fork and stopping its reply: a fork has its own thread and proposal line
        # and no way to launch or to move Main.
        fork_id = fork_id_for("drive-fork")
        assert post_fork(studio, "drive-fork", attempt_id).status_code == 200
        assert get_fork(studio, fork_id).status_code == 200
        assert put_title(studio, fork_id, "Another direction").status_code == 200
        assert fork_send(studio, fork_id, "Try another direction").status_code == 202
        agent.reply(4)
        fork_stop(studio, fork_id, fork_entries(studio, fork_id)[-1]["id"])

        # Registering and deleting a trusted value touches only the credential store and its handle record.
        assert register(http, "drive-handle", "a distinctive drive value").status_code == 200
        assert unregister(http, "drive-handle").status_code == 200

        assert engine.launch_count() == 2
        assert mutating_routes(studio) - driven == {ACCEPT_ROUTE}, "a mutating route the drive does not reach"

    assert git(baseline.path, "rev-parse", "refs/heads/main") == marker_commit
    assert git(baseline.path, "rev-list", "--count", "refs/heads/main") == "1"
    assert revision_commits(baseline.path) == []
    assert capture(baseline.path) == before
    refs_after = refs(baseline.path)
    assert {ref for ref in refs_after if refs_after[ref] != refs_before.get(ref)} == {PROPOSAL_REF, fork_ref(fork_id)}

    # An event-stream reconnect and a restart converge on the same empty Main.
    served = start_server(baseline.path, None, None)
    for _ in range(2):
        with served.events() as stream:
            assert stream.next_event()[0] == "ready"
    assert served.http.get("/api/studio").json()["project"]["main"] == {"kind": "empty", "revision_count": 0}
    assert git(baseline.path, "rev-parse", "refs/heads/main") == marker_commit


def test_a_qualifying_result_is_accepted_after_the_engines_run_directory_is_gone_and_its_revision_reads_in_full(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        version, attempt_id = finished_result(studio, baseline, engine)
        (launch,) = engine.invocations()
        shutil.rmtree(launch.run_dir)
        assert not launch.run_dir.exists()

        token = reviewed_token(studio, attempt_id)
        accepted = accept(studio, attempt_id, token)
        assert accepted.status_code == 200
        revision = studio.get(f"{REVISIONS}/1").json()

    assert revision["evaluation_version"] == "ev-1"
    assert revision["source"]["link"] == f"/results/{attempt_id}"
    assert [node["type"] for node in revision["workflow"]["nodes"]] == ["LoadImage", "SaveImage"]
    assert [(check["check_id"], check["verdict"]) for check in revision["verdicts"]] == [
        ("aesthetic-floor", "passed")
    ]
    (output,) = revision["outputs"]
    assert output["scores"] == {"aesthetic": 0.8125} and output["image"]["kind"] == "available"
    tip = git(baseline.path, "rev-parse", "refs/heads/main")
    assert blob(baseline.path, tip, "run-config.json") == blob(baseline.path, version, "run-config.json")
    evidence = json.loads(blob(baseline.path, tip, EVIDENCE_RECORD))
    assert evidence["outputs"][0]["image"]["sha256"] == sha256(fake_png(1234))
    assert len(revision_commits(baseline.path)) == 1


def test_a_removed_retained_image_reads_as_unavailable_with_its_evidence_and_digest_intact(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        accept(studio, attempt_id, reviewed_token(studio, attempt_id)).raise_for_status()
        tip = git(baseline.path, "rev-parse", "refs/heads/main")
        evidence_before = blob(baseline.path, tip, EVIDENCE_RECORD)
        shown = studio.get(f"{REVISIONS}/1").json()

        attempt_image(baseline.path, attempt_id).unlink()
        gone = studio.get(f"{REVISIONS}/1")
        again = accept(studio, attempt_id, "a-token-from-before")

    assert gone.status_code == 200
    (output,) = gone.json()["outputs"]
    assert output["image"] == {"kind": "unavailable"}
    assert output["scores"] == {"aesthetic": 0.8125} and output["status"] == "scored"
    assert {key: gone.json()[key] for key in ("verdicts", "workflow", "source")} == {
        key: shown[key] for key in ("verdicts", "workflow", "source")
    }
    assert blob(baseline.path, tip, EVIDENCE_RECORD) == evidence_before
    assert json.loads(evidence_before)["outputs"][0]["image"]["sha256"] == sha256(fake_png(1234))
    assert (again.status_code, again.json()["number"]) == (200, 1), "the revision is returned, not re-published"
    assert git(baseline.path, "rev-parse", "refs/heads/main") == tip
