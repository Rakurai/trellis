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
from conftest import git, make_project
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


def summary_of(question_id: str, summary_id: str) -> dict[str, Any]:
    """A summary declaration of "must be true for every image" over a boolean question, spelled as the contract does."""
    return {
        "summary_id": summary_id,
        "question_id": question_id,
        "subject_scope": "output",
        "grouping": "all",
        "operation": "fraction",
        "predicate": {"comparator": "eq", "threshold": True},
    }


def test_the_fixture_draft_is_validated_as_the_request_the_form_shows_and_reports_optimuss_effective_count(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, project = started(start_server, tmp_path)
    draft_of(studio, agent)

    verdict = validate_draft(studio.http)

    assert verdict.status_code == 200
    assert verdict.json() == {
        "valid": True,
        "errors": [],
        "sample_count": 2,
        "removed": [],
        "every_image_removed": [],
    }
    assert sent(fake_clo) == {"branch": "main", "instruction": "Make it red", "context": DRAFT_CONTEXT}
    assert set(sent(fake_clo)) <= set(json.loads((FIXTURES / "request-change.json").read_text()))
    assert fake_clo.calls("clo", "optimize") == []
    assert git(project, "status", "--porcelain") == ""


def test_an_image_count_the_operator_sets_is_sent_as_sample_count_and_the_effective_count_follows_it(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    card = draft_of(studio, agent)
    assert edit_draft(studio.http, form_of(card, sample_count=4)).status_code == 200

    verdict = validate_draft(studio.http)

    assert sent(fake_clo)["sample_count"] == 4
    assert verdict.json()["sample_count"] == 4


def test_a_changed_row_is_a_replace_and_an_added_row_an_add_of_the_question_its_kind_makes(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    card = draft_of(studio, agent)
    rows = form_of(card)["rows"]
    assert isinstance(rows, list)
    rows[1] = {**rows[1], "text": "How many warnings?"}
    rows.append(new_row("dominant_style", "Which style?"))
    assert edit_draft(studio.http, form_of(card, rows=rows)).status_code == 200
    added = open_card(studio.http)["rows"][-1]["question_id"]  # type: ignore[index]

    assert validate_draft(studio.http).status_code == 200

    replace, add = sent(fake_clo)["rubric_edits"]
    assert set(add) == set(json.loads((FIXTURES / "request-change.json").read_text())["rubric_edits"][0])
    assert replace == {
        "op": "replace",
        "target": "question",
        "id": "q-warning-count",
        "definition": {
            "question_id": "q-warning-count",
            "text": "How many warnings?",
            "answer_type": "integer",
            "source": "run",
            "subject_scope": "execution",
            "measurement": "warning_count",
            "bounds": {"min": 0},
            "kind_id": "warning_count",
        },
    }
    assert add == {
        "op": "add",
        "target": "question",
        "id": added,
        "definition": {
            "question_id": added,
            "text": "Which style?",
            "answer_type": "text",
            "source": "vlm",
            "subject_scope": "output",
            "allowed_values": ["photographic", "illustrated", "diagrammatic"],
            "kind_id": "dominant_style",
        },
    }


def test_a_boolean_rows_flag_is_read_from_the_rubric_and_adds_or_removes_its_every_image_summary(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    card = draft_of(studio, agent)
    assert [row["every_image"] for row in card["rows"]] == [False, False, True, False, False]
    rows = form_of(card)["rows"]
    assert isinstance(rows, list)
    rows[2] = {**rows[2], "every_image": False}
    rows[4] = {**rows[4], "every_image": True}
    rows.append(new_row("subject_present", "Is fog visible?", every_image=True))
    assert edit_draft(studio.http, form_of(card, rows=rows)).status_code == 200
    fog = open_card(studio.http)["rows"][-1]["question_id"]  # type: ignore[index]

    assert validate_draft(studio.http).status_code == 200

    edits = sent(fake_clo)["rubric_edits"]
    assert [(edit["op"], edit["target"], edit["id"]) for edit in edits] == [
        ("remove", "summary", "s-lighthouse-fraction"),
        ("add", "question", fog),
        ("add", "summary", "s-cottage-visible-every-image"),
        ("add", "summary", f"s-{fog.removeprefix('q-')}-every-image"),
    ]
    assert "definition" not in edits[0]
    assert edits[2]["definition"] == summary_of("q-cottage-visible", "s-cottage-visible-every-image")
    assert edits[3]["definition"] == summary_of(fog, f"s-{fog.removeprefix('q-')}-every-image")


def test_removing_rows_removes_their_summaries_first_and_names_them_in_the_verdict_before_anything_is_sent(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    card = draft_of(studio, agent)
    kept = ("q-warning-count", "q-dominant-style")
    remaining = form_of({**card, "rows": [row for row in card["rows"] if row["question_id"] in kept]})
    assert edit_draft(studio.http, remaining).status_code == 200

    verdict = validate_draft(studio.http)

    assert [(edit["op"], edit["target"], edit["id"]) for edit in sent(fake_clo)["rubric_edits"]] == [
        ("remove", "summary", "s-duration-median"),
        ("remove", "summary", "s-lighthouse-fraction"),
        ("remove", "question", "q-duration"),
        ("remove", "question", "q-subject-present"),
        ("remove", "question", "q-cottage-visible"),
    ]
    assert verdict.json()["removed"] == [
        {"question_id": "q-duration", "text": "How long did the execution take?", "summaries": ["s-duration-median"]},
        {
            "question_id": "q-subject-present",
            "text": "Is a lighthouse visible?",
            "summaries": ["s-lighthouse-fraction"],
        },
        {"question_id": "q-cottage-visible", "text": "Is a keeper's cottage visible?", "summaries": []},
    ]
    assert fake_clo.calls("clo", "optimize") == []


def test_each_error_optimus_names_lands_on_its_field_with_its_correction_and_a_pathless_one_on_the_form(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    card = draft_of(studio, agent)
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
        ("execution_controls.steps", None, None, "FIELD_BOUNDS", "Steps run from 1 to 100."),
    ]
    assert edit_draft(studio.http, form_of(card)).status_code == 200


def test_a_form_that_repeats_a_question_id_is_refused_in_words_and_the_draft_keeps_what_it_had(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    card = draft_of(studio, agent)
    rows = form_of(card)["rows"]
    assert isinstance(rows, list)

    refused = edit_draft(studio.http, form_of(card, rows=[*rows, {**rows[0], "text": "Again"}]))

    assert refused.status_code == 422 and refused.json()["error"]["kind"] == "draft_invalid"
    assert "q-duration" in refused.json()["error"]["message"]
    kept = open_card(studio.http)
    assert kept is not None and len(kept["rows"]) == 5
    repeated = [{**rows[0]}, {**rows[0]}]
    written = agent_writes(studio, agent, draft_arguments(rows=repeated))
    assert written.refused and "q-duration" in str(written.content["message"])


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


def test_an_error_optimus_puts_on_one_supplied_file_lands_on_that_file(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, project = started(start_server, tmp_path)
    (one, _), (two, _) = uploaded(studio, project, "one.png", "two.png")
    draft_of(
        studio,
        agent,
        files=[{"attachment_id": one, "input": "pose_images"}, {"attachment_id": two, "input": "pose_images"}],
    )
    error = {"path": "inputs.pose_images[1]", "code": "INVALID_FILE", "correction": "Supply a PNG or JPEG image."}
    fake_clo.script(validate={"valid": False, "errors": [error], "effective": {"sample_count": 2}})

    body = validate_draft(studio.http).json()

    (found,) = body["errors"]
    assert (found["field"], found["attachment"], found["code"]) == ("files", two, "INVALID_FILE")
    assert found["correction"] == "Supply a PNG or JPEG image."


def test_a_row_whose_kind_leaves_boolean_removes_its_every_image_summary_and_unchecking_is_named_in_the_verdict(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    card = draft_of(studio, agent)
    rows = form_of(card)["rows"]
    assert isinstance(rows, list)
    rows[2] = {**rows[2], "kind_id": "dominant_style"}
    assert edit_draft(studio.http, form_of(card, rows=rows)).status_code == 200

    changed = validate_draft(studio.http)

    assert [(e["op"], e["target"], e["id"]) for e in sent(fake_clo)["rubric_edits"]] == [
        ("remove", "summary", "s-lighthouse-fraction"),
        ("replace", "question", "q-subject-present"),
    ]
    assert changed.json()["every_image_removed"] == []
    rows[2] = {**rows[2], "kind_id": "subject_present", "every_image": False}
    assert edit_draft(studio.http, form_of(card, rows=rows)).status_code == 200

    unchecked = validate_draft(studio.http)

    assert unchecked.json()["removed"] == []
    assert unchecked.json()["every_image_removed"] == [
        {
            "question_id": "q-subject-present",
            "text": "Is a lighthouse visible?",
            "summaries": ["s-lighthouse-fraction"],
        }
    ]
