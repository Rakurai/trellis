"""The conversation position of an attempt and its result, through real routes and real Git,
with the thread run by the real IntegrationThread and the fake agent, and the engine a substitute process. No real
render.

Wire contract (Pydantic owns it; the generated OpenAPI document and TypeScript types are regenerated, never edited).

- `AttemptView.conversation_position` and, once the attempt has a result, `AttemptView.result.conversation_position`
  carry the same value, one of:
  - `{"kind": "at_revision", "revision": N}`: the Integration thread had N records when the position was taken;
  - `{"kind": "empty"}`: the thread had no record at all, which is a position.
- A17 (PROVISIONAL, flagged for the lead, kept in one module `trellis_studio/conversation_position.py`): `docs/model.md`
  says "the tip of the thread when the operator approved" and names no identifier. The thread's entry ids are uuids and
  one agent entry grows while it streams, so an entry id cannot say how much of a reply was there. The one measure that
  orders the thread and fixes a prefix of its append-only turn log is `ThreadView.revision`, the count of turn log
  records, which the thread route and the event stream already carry. The position is that count; 0 is `empty`. No new
  field is added to the thread. It is the thread's `revision` at the instant the approval or Run again arrived, read
  under the thread's lock, so it never falls between a message and the start of its reply.
- The position is taken when the request arrives, before the run config is judged. A message sent while the check of
  installed node types is still in flight is after the approval and is not in the position. It is stored once on the
  attempt record and never rewritten. Approving the same version again, and Run again on an attempt that already has a
  successor, answer the attempt recorded earlier with the position it recorded.
- Run again records its own position, the thread tip when Run again arrived, on the new
  attempt. The earlier attempt keeps its own.
- A thread record that cannot be read fails an approval or Run again that would launch with
  `thread_unreadable` (500, the thread's own explanation) and launches and records nothing. An approval that would
  be refused for another reason is refused for that reason first, and one that returns an attempt already recorded
  never reads the thread.
"""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from attempt_support import approve, await_complete, error_kind, fail_attempt, record_of, run_again, view
from baseline_support import BaselineProject, SubstituteEngine, open_studio, wait_until
from fake_agent import FakeAgent
from position_support import EMPTY, at_revision, converse, thread_revision
from thread_support import THREAD


def positions(attempt: dict[str, Any]) -> tuple[object, object]:
    """The position on the attempt and on its result, `None` for a result that does not exist yet."""
    result = attempt["result"]
    return attempt["conversation_position"], None if result is None else result["conversation_position"]


def test_an_approval_records_the_thread_tip_it_saw_and_the_conversation_moving_on_never_changes_it(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        converse(studio, agent, 1, "Make it moodier")
        assert thread_revision(studio) == 4  # the message, the reply's start, its text and its end; not 2 entries

        started = approve(studio, version).json()

        assert positions(started) == (at_revision(4), None)
        converse(studio, agent, 2, "Now warmer")
        assert thread_revision(studio) == 8
        engine.await_launches(1)
        engine.release_render()
        finished = await_complete(studio, started["attempt_id"])
        assert positions(finished) == (at_revision(4), at_revision(4))
        assert positions(approve(studio, version).json()) == (at_revision(4), at_revision(4))
        assert positions(view(studio, started["attempt_id"])) == (at_revision(4), at_revision(4))
    reopened_agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=reopened_agent) as reopened:
        assert thread_revision(reopened) == 8
        assert reopened.get(f"/api/project/attempts/{started['attempt_id']}").json() == finished
    assert engine.launch_count() == 1


@pytest.mark.parametrize(
    ("before_approval", "first_position", "second_position"),
    [
        pytest.param(0, EMPTY, at_revision(4), id="approved before any message"),
        pytest.param(1, at_revision(4), at_revision(8), id="approved after a message"),
    ],
)
def test_run_again_records_its_own_position_and_the_earlier_attempt_keeps_the_one_it_had(
    baseline: BaselineProject,
    engine: SubstituteEngine,
    before_approval: int,
    first_position: dict[str, object],
    second_position: dict[str, object],
) -> None:
    version = baseline.commit()
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        if before_approval:
            converse(studio, agent, 1, "First")
        first_id = fail_attempt(studio, engine, version)
        first = view(studio, first_id)
        assert positions(first) == (first_position, first_position)
        record = record_of(baseline, first_id).read_bytes()

        converse(studio, agent, before_approval + 1, "Second")
        # The first render has finished and its release flag still stands; withdraw it so the second render waits
        # until the test releases it and the pending position is read while the attempt has no result.
        (engine.control / "release-render").unlink()
        engine.report()
        second = run_again(studio, first_id).json()

        assert second["attempt_id"] != first_id
        assert positions(second) == (second_position, None)
        converse(studio, agent, before_approval + 2, "Third")
        again = run_again(studio, first_id)
        assert again.json()["attempt_id"] == second["attempt_id"]
        assert again.json()["conversation_position"] == second_position
        engine.await_launches(2)
        engine.release_render()
        finished = await_complete(studio, second["attempt_id"])
        assert positions(finished) == (second_position, second_position)
        assert view(studio, first_id) == first
        assert record_of(baseline, first_id).read_bytes() == record
    assert engine.launch_count() == 2


def corrupt_thread(project: Path, file: str = "turns.jsonl") -> Path:
    """Damage the stored thread: its turn log holds a line that is no record, or its thread record is not JSON."""
    damaged = project / ".git" / "trellis-studio" / "threads" / "integration" / file
    damaged.parent.mkdir(parents=True, exist_ok=True)
    damaged.write_text("this line is not a turn log record\n" if file == "turns.jsonl" else "{")
    return damaged


def test_an_unreadable_thread_does_not_stop_reading_an_attempt_or_approving_it_again_but_stops_run_again(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine, agent=FakeAgent()) as studio:
        first_id = fail_attempt(studio, engine, version)
    corrupt_thread(baseline.path)

    with open_studio(baseline.path, engine, agent=FakeAgent()) as reopened:
        assert positions(view(reopened, first_id)) == (EMPTY, EMPTY)
        assert approve(reopened, version).json()["attempt_id"] == first_id
        refused = run_again(reopened, first_id)

        assert (refused.status_code, error_kind(refused)) == (500, "thread_unreadable")
        assert reopened.get("/api/project/run-config").json()["attempts"] == [
            {"attempt_id": first_id, "link": f"/results/{first_id}"}
        ]
    assert engine.launch_count() == 1


def test_simultaneous_approvals_and_a_message_record_one_attempt_with_a_position_the_thread_actually_had(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    agent = FakeAgent()
    together = threading.Barrier(5)

    with open_studio(baseline.path, engine, agent=agent) as studio:

        def approve_together() -> dict[str, Any]:
            together.wait()
            return dict(approve(studio, version).json())

        def send_together() -> int:
            together.wait()
            return studio.post(f"{THREAD}/messages", json={"text": "At the same moment"}).status_code

        with ThreadPoolExecutor(5) as pool:
            approvals = [pool.submit(approve_together) for _ in range(4)]
            sent = pool.submit(send_together)
            bodies = [future.result(30) for future in approvals]
            assert sent.result(30) == 202

        assert len({body["attempt_id"] for body in bodies}) == 1
        assert len({json.dumps(body["conversation_position"]) for body in bodies}) == 1
        # A message is its record and its reply's start together, so no position falls between them.
        assert bodies[0]["conversation_position"] in (EMPTY, at_revision(2))
        wait_until(lambda: engine.launch_count() == 1, "the engine launch")
    assert engine.launch_count() == 1
