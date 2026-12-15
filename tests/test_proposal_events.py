"""A new proposal version is announced on the project event stream, whoever saved it."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agent_support import StartServer, draft_input, start_session, workflow_document
from proposal_support import FakeNodeTypes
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


def test_an_agent_draft_is_announced_like_any_other_new_version_and_a_refused_one_is_not(
    start_server: StartServer, tmp_path: Path
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())
    with session.studio.events() as stream:
        session.reply.call("draft_run_config", draft_input(workflow="not json"))
        drafted = session.reply.call("draft_run_config", draft_input(workflow=workflow_document()))

        assert next_proposal_event(stream) == {"newest": drafted.content["version_id"]}

