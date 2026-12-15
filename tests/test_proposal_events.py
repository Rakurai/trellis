"""A new proposal version is announced on the project event stream, whoever saved it."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agent_support import StartServer, draft_input, identifier, start_session, workflow_document
from conftest import make_project
from fake_agent import FakeAgent
from proposal_support import FakeNodeTypes, save, save_body, saved, workflow_text
from studio_server import EventStream


def next_proposal_event(stream: EventStream, timeout: float = 10) -> dict[str, object]:
    """The next `proposal` event, skipping the thread's own. Fails when none arrives, so it never hangs."""

    def read() -> dict[str, object]:
        while True:
            name, data = stream.next_event()
            if name == "proposal":
                return data

    pool = ThreadPoolExecutor(max_workers=1)
    try:
        return pool.submit(read).result(timeout)
    except TimeoutError:
        raise AssertionError("the studio announced no new version") from None
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def test_a_saved_version_is_announced_with_its_identifier_and_no_content(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio = start_server(make_project(tmp_path / "project"), FakeAgent(), FakeNodeTypes())
    with studio.events() as stream:
        assert stream.next_event()[0] == "ready"

        version = saved(studio.http, save_body(workflow_text(), seeds=[7]))

        assert next_proposal_event(stream) == {"newest": identifier(version)}


def test_only_a_new_version_is_announced_never_a_save_that_changed_nothing_or_was_refused(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio = start_server(make_project(tmp_path / "project"), FakeAgent(), FakeNodeTypes())
    with studio.events() as stream:
        first = saved(studio.http, save_body(workflow_text(), seeds=[1]))
        assert next_proposal_event(stream) == {"newest": identifier(first)}

        unchanged = save(studio.http, save_body(None, seeds=[1]))
        refused = save(studio.http, save_body("this is not json"))
        second = saved(studio.http, save_body(None, seeds=[2]))

        assert (unchanged.json()["created"], refused.status_code) == (False, 422)
        assert next_proposal_event(stream) == {"newest": identifier(second)}


def test_an_agent_draft_is_announced_like_any_other_new_version_and_a_refused_one_is_not(
    start_server: StartServer, tmp_path: Path
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())
    with session.studio.events() as stream:
        session.reply.call("draft_run_config", draft_input(workflow="not json"))
        drafted = session.reply.call("draft_run_config", draft_input(workflow=workflow_document()))

        assert next_proposal_event(stream) == {"newest": drafted.content["version_id"]}


def test_a_client_that_connects_after_a_version_was_saved_is_sent_ready_and_finds_it_by_refetching(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio = start_server(make_project(tmp_path / "project"), FakeAgent(), FakeNodeTypes())
    version = saved(studio.http, save_body(workflow_text(), seeds=[7]))

    with studio.events() as stream:
        name, data = stream.next_event()

    assert name == "ready" and data["threads"] == {"integration": 0}
    assert studio.http.get("/api/project/proposal/versions").json()["versions"][0]["id"] == identifier(version)
