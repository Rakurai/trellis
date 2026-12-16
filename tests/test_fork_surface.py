"""The whole fork surface starts no render (slice #198, R6), through real routes and real Git, with the engine a
substitute process whose launches are counted and the Studio Agent runtime a fake.

One drive uses everything a fork offers: the fork command, the view, the listing, the conversation, the proposal line,
a rename, a message, and the agent's every tool including a draft that changes the fork's proposal. The engine's launch
count is the same afterwards, and a version that exists only on the fork's line is still refused by Approve and go. The
exact set of mutating routes that can start a render is asserted in `test_baseline_approval` and `test_fork_idle`, which
list the title route in this slice.
"""

from baseline_support import BaselineProject, SubstituteEngine, open_studio, wait_until
from fake_agent import FakeAgent
from fork_support import (
    FORKS,
    CountingNodeTypes,
    error_of,
    finish_attempt,
    fork_entries,
    fork_send,
    fork_versions,
    last_reply,
    list_forks,
    make_fork,
    put_title,
)
from position_support import converse
from test_baseline_approval import approve
from test_fork_proposal import revision


def test_a_full_drive_of_the_fork_surface_leaves_the_launch_count_unchanged_and_a_fork_only_version_is_refused(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    agent = FakeAgent()
    with open_studio(baseline.path, engine, node_types=CountingNodeTypes(), agent=agent) as studio:
        converse(studio, agent, 1, "Before")
        attempt_id = finish_attempt(studio, engine, version)
        launches = engine.launch_count()

        fork_id = make_fork(studio, "request-0001", attempt_id)
        assert list_forks(studio).status_code == 200
        assert put_title(studio, fork_id, "Warmer palette").status_code == 200
        assert studio.get(f"{FORKS}/{fork_id}/conversation").status_code == 200
        assert studio.get(f"{FORKS}/{fork_id}/proposal/versions").status_code == 200
        assert fork_send(studio, fork_id, "Use every tool").status_code == 202
        reply = agent.reply(2)
        reply.call("list_references")
        reply.call("read_proposal_version", {"version_id": version})
        drafted = reply.call("draft_run_config", revision(version, "Only in the fork"))
        reply.complete()
        wait_until(lambda: last_reply(fork_entries(studio, fork_id))["state"] == "completed", "the fork's reply")
        assert put_title(studio, fork_id, "Cooler palette").status_code == 200
        assert list_forks(studio).status_code == 200

        new = str(drafted.content["version_id"])
        assert fork_versions(studio, fork_id)[0] == new
        refused = approve(studio, new)

        assert error_of(refused)[:2] == (409, "fork_is_idle")
        assert engine.launch_count() == launches
