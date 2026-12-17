"""Browsing an external target is passive, and its private text stays out of agent reads (slice #234, S1.4, R6).

Passive includes the Git directory: the snapshot covers every file under `.git`, so a lock file, a studio state
directory, a rewritten index or a new ref is a failure. Real routes and real Git. The engine commands are a script
that records any launch, and the Studio Agent is a fake that records any reply it is asked to start, so a launch or
an agent call by browsing is visible.
"""

import stat
from pathlib import Path

from fastapi.testclient import TestClient

from agent_support import StartServer
from browse_support import RUNS, available_image, experiment_url, open_target, whole_text
from fake_agent import FakeAgent
from optimus_target_support import NEWER, OLDER, PRIVATE_NOTE, ExperimentSpec, build_target, observable_state, two_runs
from read_only_support import marked_with_runs
from thread_support import send
from trellis_studio.app import create_app
from trellis_studio.engine_adapter import EngineCommands

ARGUMENT_FREE = ("list_references", "list_trusted_handles", "list_main_revisions", "list_forks")


def test_browsing_every_thread_experiment_and_image_launches_nothing_and_changes_nothing(tmp_path: Path) -> None:
    target = two_runs(tmp_path / "target")
    launched = tmp_path / "launched"
    engine = tmp_path / "engine.sh"
    engine.write_text(f'#!/bin/sh\necho "$@" >> "{launched}"\n')
    engine.chmod(engine.stat().st_mode | stat.S_IEXEC)
    agent = FakeAgent()
    before = observable_state(target.path)
    app = create_app(
        project_path=target.path, agent=agent, engine_commands=EngineCommands((str(engine),), (str(engine),))
    )

    with TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000)) as studio:
        assert studio.get("/api/studio").json()["open_failure"] is None
        listed = studio.get(RUNS)
        assert listed.status_code == 200, listed.text
        browsed = 0
        for run in listed.json()["runs"]:
            for experiment in run["experiments"]:
                detail = studio.get(experiment_url(run, experiment["commit"]))
                assert detail.status_code == 200, detail.text
                available_image(studio, detail.json())
                browsed += 1
        assert browsed == 5
        routes = {path: set(methods) for path, methods in app.openapi()["paths"].items() if path.startswith(RUNS)}

    assert routes and all(methods == {"get"} for methods in routes.values())
    assert agent.requests == []
    assert not launched.exists()
    assert observable_state(target.path) == before


def test_the_calls_the_workspace_makes_when_it_shows_an_opened_target_write_nothing(
    client: TestClient, tmp_path: Path
) -> None:
    target = two_runs(tmp_path / "target")
    before = observable_state(target.path)

    assert open_target(client, target).status_code == 200
    viewed = client.put("/api/project/location", json={"location": "integration"})
    conversation = client.get("/api/project/conversations/integration")
    forks = client.get("/api/project/forks")

    assert [viewed.status_code, conversation.status_code, forks.status_code] == [200, 200, 200]
    assert observable_state(target.path) == before


def test_the_agent_reads_nothing_an_experiment_record_authored(start_server: StartServer, tmp_path: Path) -> None:
    # Slice #260: an external target now refuses a message, so the probe runs on a marked project that holds the same
    # records, where the agent can still be started. test_read_only_external covers the external refusal.
    target = marked_with_runs(tmp_path / "target")
    agent = FakeAgent()
    studio = start_server(target.path, agent)
    send(studio.http, "What can you read?")
    reply = agent.reply()
    commits = [experiment.commit for experiment in target.experiments.values()]

    results = [reply.call(name) for name in ARGUMENT_FREE]
    results.append(reply.call("read_result", {"attempt_id": commits[0]}))
    results.append(reply.call("read_proposal_version", {"version_id": commits[0]}))

    seen = whole_text([result.content for result in results])
    assert PRIVATE_NOTE not in seen
    assert not any(token in seen for token in (*commits, OLDER, NEWER, str(tmp_path)))


def test_an_experiment_without_retained_media_is_browsed_without_writing_the_missing_image(tmp_path: Path) -> None:
    incomplete = [ExperimentSpec(1, write_artifacts=False), ExperimentSpec(2, record_output=False)]
    target = build_target(tmp_path / "target", {OLDER: incomplete})
    before = observable_state(target.path)
    app = create_app(project_path=target.path)

    with TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000)) as studio:
        for run in studio.get(RUNS).json()["runs"]:
            for experiment in run["experiments"]:
                assert studio.get(experiment_url(run, experiment["commit"])).status_code == 200

    assert observable_state(target.path) == before
