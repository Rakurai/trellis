"""The change draft as the request Optimus validates: what the form becomes as `clo validate change` input, what
Optimus's verdict says on the fields, and the effective image count, through the real routes with the fake `clo`.

The expected requests are spelled out from Optimus's caller contract and fixtures (`request-change.json`,
`rubric.json`, `validate-result.json`); the mapping is recorded in
`docs/stories/editable-change-draft/notes.md` ("Slice 2 design decisions").
A request is read from the fake's call log, so what Trellis sent is what is asserted."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from card_support import agent_writes, draft_arguments, edit_draft, form_of, open_card, uploaded, validate_draft
from clo_support import FakeClo
from conftest import make_project
from fake_agent import FakeAgent
from studio_server import Studio

StartServer = Callable[..., Studio]

FIXTURES = Path(__file__).parent / "fixtures" / "caller"
DRAFT_CONTEXT = "The reference shows a lighthouse"


def started(start_server: StartServer, tmp_path: Path) -> tuple[Studio, FakeAgent, Path]:
    agent = FakeAgent()
    project = make_project(tmp_path / "project")
    return start_server(project, agent), agent, project


def draft_of(studio: Studio, agent: FakeAgent, **fields: object) -> dict[str, Any]:
    agent_writes(studio, agent, draft_arguments(context=DRAFT_CONTEXT, **fields))
    card = open_card(studio.http)
    assert card is not None
    return card


def sent(fake_clo: FakeClo) -> dict[str, Any]:
    """The request of the one `clo validate change` call, as Trellis sent it."""
    calls = fake_clo.calls("clo", "validate")
    assert len(calls) == 1
    argv, request = calls[0]["argv"], calls[0]["request"]
    assert isinstance(argv, list) and argv[:2] == ["validate", "change"]
    assert isinstance(request, dict)
    return request


def new_row(kind_id: str, text: str, *, every_image: bool = False) -> dict[str, object]:
    """A row the form adds: no question id yet, the studio assigns one on save."""
    return {"question_id": None, "kind_id": kind_id, "text": text, "value": None, "every_image": every_image}


def test_each_error_optimus_names_lands_on_its_field_with_its_correction_and_a_pathless_one_on_the_form(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, project = started(start_server, tmp_path)
    (one, _), (two, _) = uploaded(studio, project, "one.png", "two.png")
    card = draft_of(
        studio,
        agent,
        files=[{"attachment_id": one, "input": "pose_images"}, {"attachment_id": two, "input": "pose_images"}],
    )
    rows = form_of(card)["rows"]
    assert isinstance(rows, list)
    rows.append(new_row("dominant_style", "Style?"))
    assert edit_draft(studio.http, form_of(card, rows=rows, sample_count=0)).status_code == 200
    added = open_card(studio.http)["rows"][-1]["question_id"]  # type: ignore[index]
    errors = [
        {"path": "instruction", "code": "FIELD_VALUE", "correction": "Say what to change in a sentence or two."},
        {"path": "context", "code": "FIELD_TYPE", "correction": "Context is text."},
        {"path": "sample_count", "code": "FIELD_BOUNDS", "correction": "Use a whole number of at least 1."},
        {"path": "inputs.reference_image", "code": "INPUT_UNDECLARED", "correction": "No such input."},
        {"path": "rubric_edits[0].definition.text", "code": "FIELD_VALUE", "correction": "Ask about one property."},
        {"path": "inputs.pose_images[1]", "code": "INVALID_FILE", "correction": "Supply a PNG or JPEG image."},
        {"path": "execution_controls.steps", "code": "FIELD_BOUNDS", "correction": "Steps run from 1 to 100."},
    ]
    fake_clo.script(validate={"valid": False, "errors": errors, "effective": {"sample_count": 3}})

    verdict = validate_draft(studio.http)

    body = verdict.json()
    assert verdict.status_code == 200 and body["valid"] is False and body["sample_count"] == 3
    assert [(e["path"], e["field"], e["question_id"], e["code"], e["correction"]) for e in body["errors"]] == [
        ("instruction", "change", None, "FIELD_VALUE", "Say what to change in a sentence or two."),
        ("context", "context", None, "FIELD_TYPE", "Context is text."),
        ("sample_count", "sample_count", None, "FIELD_BOUNDS", "Use a whole number of at least 1."),
        ("inputs.reference_image", "files", None, "INPUT_UNDECLARED", "No such input."),
        ("rubric_edits[0].definition.text", "row", added, "FIELD_VALUE", "Ask about one property."),
        ("inputs.pose_images[1]", "files", None, "INVALID_FILE", "Supply a PNG or JPEG image."),
        ("execution_controls.steps", None, None, "FIELD_BOUNDS", "Steps run from 1 to 100."),
    ]
    assert body["errors"][5]["attachment"] == two
    assert edit_draft(studio.http, form_of(card)).status_code == 200


def test_supplied_files_are_sent_under_the_declared_input_each_is_assigned_to_and_an_unassigned_file_is_not(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, project = started(start_server, tmp_path)
    (lighthouse, lighthouse_path), (one, one_path), (two, two_path), (spare, _) = uploaded(
        studio, project, "lighthouse.png", "one.png", "two.png", "spare.png"
    )
    files: list[dict[str, str | None]] = [
        {"attachment_id": lighthouse, "input": "reference_image"},
        {"attachment_id": one, "input": "pose_images"},
        {"attachment_id": spare, "input": None},
        {"attachment_id": two, "input": "pose_images"},
    ]
    draft_of(studio, agent, files=files)

    assert validate_draft(studio.http).status_code == 200

    request = sent(fake_clo)
    assert request["inputs"] == {"reference_image": [lighthouse_path], "pose_images": [one_path, two_path]}
    assert set(request) <= set(json.loads((FIXTURES / "request-change.json").read_text()))
    assert "workflow.json" not in json.dumps(request) and "spare.png" not in json.dumps(request)
    card = open_card(studio.http)
    assert card is not None
    assert [(f["attachment"], f["input"]) for f in card["files"]] == [(f["attachment_id"], f["input"]) for f in files]
