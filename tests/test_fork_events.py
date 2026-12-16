"""Creating a fork is announced on the project event stream and a reconnecting client converges on durable state
(slice #170, R11), over a real server and a real event stream, with the engine a substitute process.

Wire contract. The stream gains an event named `fork` whose data is `{"fork_id": str}`, sent once when a fork becomes
visible. The `ready` event and the thread and proposal events are unchanged. After a reconnect the client reads the
fork from `GET /api/project/forks/{fork_id}`, which answers what it answered when the fork was announced.
"""

from collections.abc import Callable

from baseline_support import BaselineProject, SubstituteEngine, open_studio
from fork_support import FORKS, finish_attempt, fork_id_for
from studio_server import Studio

StartServer = Callable[..., Studio]


def test_a_new_fork_is_announced_once_and_a_reconnecting_client_reads_the_same_workspace(
    baseline: BaselineProject, engine: SubstituteEngine, start_server: StartServer
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as seeding:
        attempt_id = finish_attempt(seeding, engine, version)
    studio = start_server(baseline.path)
    body = {"request_id": "request-0001", "attempt_id": attempt_id}

    with studio.events() as stream:
        assert stream.next_event()[0] == "ready"

        created = studio.http.post(FORKS, json=body)

        assert created.status_code == 200
        announced = stream.next_event()
        assert announced == ("fork", {"fork_id": fork_id_for("request-0001")})

    with studio.events() as reconnected:
        assert reconnected.next_event()[0] == "ready"
        assert studio.http.get(f"{FORKS}/{announced[1]['fork_id']}").json() == created.json()
