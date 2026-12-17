"""A reference is attached with the operator's own purpose and its file, and the purpose and file details reach the
operator, the agent and the binding as written, for a new reference and for one attached earlier (project-content
R1). Real routes and real Git, the runtime a fake. Only synthetic images and text.
"""

import json
from pathlib import Path
from typing import Any, cast

from agent_support import complete_draft, start_session
from baseline_support import PNG as STORED_PNG
from baseline_support import REFERENCE, SLOT, BaselineProject, SubstituteEngine, complete_run_config, open_studio
from fake_agent import FakeAgent
from fork_support import parent_send, state_dir
from proposal_support import VERSIONS, FakeNodeTypes
from thread_support import PNG, references

PURPOSE = "Keep the harbour wall's rust-orange glow from the 1987 postcard — but not its haze; mainly mood & colour."
OLDER_PURPOSE = "the keeper's cottage, only the roofline"
SECOND = "cd" * 16
SECOND_PNG = STORED_PNG + b"-second"
SECOND_SLOT = "palette_ref"
REFERENCES = "/api/project/references"


def attach_by_purpose(http: Any, purpose: str, filename: str = "../harbour/postcard.png") -> Any:
    return http.post(REFERENCES, data={"purpose": purpose}, files={"file": (filename, PNG)})


def test_a_reference_attaches_with_its_free_text_purpose_and_file_alone(start_server: Any, tmp_path: Path) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())

    response = attach_by_purpose(session.http, PURPOSE)

    assert response.status_code == 201, response.text
    created = response.json()
    assert {key: created[key] for key in ("purpose", "filename", "media_type", "size_bytes")} == {
        "purpose": PURPOSE,
        "filename": "postcard.png",
        "media_type": "image/png",
        "size_bytes": len(PNG),
    }
    assert references(session.http) == [created]
    media = session.http.get(f"{REFERENCES}/{created['id']}/media")
    assert (media.status_code, media.content) == (200, PNG)


def test_the_purpose_and_file_details_reach_the_agent_and_the_binding_it_drafts(
    start_server: Any, tmp_path: Path
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())
    created = attach_by_purpose(session.http, PURPOSE).json()

    listing = session.reply.call("list_references")

    assert listing.refused is False
    (seen,) = cast(list[dict[str, Any]], listing.content["references"])
    assert {key: seen[key] for key in ("id", "purpose", "filename", "media_type")} == {
        "id": created["id"],
        "purpose": PURPOSE,
        "filename": "postcard.png",
        "media_type": "image/png",
    }
    drafted = session.reply.call("draft_run_config", complete_draft(created["id"]))
    assert drafted.refused is False, drafted.content
    binding = {"reference_id": created["id"], "purpose": PURPOSE, "slot": "Structure"}
    stored = session.http.get(f"{VERSIONS}/{drafted.content['version_id']}").json()
    assert stored["run_config"]["bindings"] == [binding]
    read = session.reply.call("read_proposal_version", {"version_id": drafted.content["version_id"]})
    assert cast(dict[str, Any], read.content["run_config"])["bindings"] == [binding]


def test_references_attached_earlier_reopen_with_their_purpose_file_binding_and_media_untouched(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    baseline.add_reference(SECOND, SECOND_PNG)
    older = state_dir(baseline.path) / "references" / REFERENCE / "reference.json"
    second_path = state_dir(baseline.path) / "references" / SECOND / "reference.json"
    first = json.loads(older.read_text())
    first["reference"] |= {"purpose": OLDER_PURPOSE, "filename": "cottage.png"}
    older.write_text(json.dumps(first))
    second = json.loads(second_path.read_text())
    second["reference"] |= {"purpose": PURPOSE, "filename": "postcard.png", "extra": "synthetic"}
    second_path.write_text(json.dumps(second))
    bindings = [
        {"reference_id": REFERENCE, "purpose": OLDER_PURPOSE, "slot": SLOT},
        {"reference_id": SECOND, "purpose": PURPOSE, "slot": SECOND_SLOT},
    ]
    baseline.commit(complete_run_config(bindings=bindings))
    stored_bytes = {path: path.read_bytes() for path in (older, second_path)}
    agent = FakeAgent()

    with open_studio(baseline.path, engine, agent=agent) as studio:
        operator_view = references(studio)  # type: ignore[arg-type]  # a test client is an HTTP client
        assert parent_send(studio, "Look at the references").status_code == 202
        reply = agent.reply(1)
        listing = reply.call("list_references")
        version = reply.call("read_proposal_version", {"version_id": None})
        media = [studio.get(f"{REFERENCES}/{identifier}/media").content for identifier in (REFERENCE, SECOND)]

    expected = [
        {"id": REFERENCE, "purpose": OLDER_PURPOSE, "filename": "cottage.png", "media_type": "image/png"},
        {"id": SECOND, "purpose": PURPOSE, "filename": "postcard.png", "media_type": "image/png"},
    ]
    keys = tuple(expected[0])
    assert [{key: item[key] for key in keys} for item in operator_view] == expected
    agent_view = cast(list[dict[str, Any]], listing.content["references"])
    assert [{key: item[key] for key in keys} for item in agent_view] == expected
    assert cast(dict[str, Any], version.content["run_config"])["bindings"] == bindings
    assert media == [STORED_PNG, SECOND_PNG]
    assert {path: path.read_bytes() for path in stored_bytes} == stored_bytes
